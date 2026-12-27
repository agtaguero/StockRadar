"""Offline coverage, repair, minute storage and scheduled retries at a fixed exchange clock."""

import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.app.core import Core
from radar.base import database
from radar.market import data_center, gap_repair, minute_archive
from radar.market import quotes as feeds

CODE = "600519"
DAY = "2026-03-27"
NOW = datetime(2026, 3, 27, 16, 15)


def candle(day, **overrides):
    return dict(dict(date=day, open=10, high=11, low=9, close=10.3, volume=1000), **overrides)


def minute(stamp="09:31", day=DAY, **changes):
    r = dict(time=f"{day} {stamp}:00", open=10, high=11, low=9, close=10.3, volume=100, amount=1030)
    return dict(r, **changes)


def packet(*rows, source="新浪财经", mode="live"):
    return dict(code=CODE, source=source, mode=mode, rows=list(rows))


class Data25(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        (self.home / "mode").write_text("live")
        self.c = Core(self.home)
        self.addCleanup(lambda: self.c.db.close())
        self.db = self.c.db.connection
        now = patch("radar.base.timing.now", return_value=NOW)
        self.clock = now.start()
        self.addCleanup(now.stop)
        no_network = patch("radar.market.quotes.urlopen", side_effect=AssertionError("offline"))
        self.http = no_network.start()
        self.addCleanup(no_network.stop)
        services = Mock()
        services.scanner_active.return_value = services.has_writer.return_value = False
        self.b = SimpleNamespace(
            core=self.c,
            services=services,
            jobs={},
            hub=Mock(),
            send=Mock(),
            snapshot=Mock(return_value={}),
        )
        self.b.hub.run.side_effect = self.submit
        self.desk = gap_repair.Desk(self.b)

    def tearDown(self):
        self.http.assert_not_called()

    def submit(self, name, work):
        self.token = self.b.jobs[name] = Event()
        self.work = work
        return dict(jobs=list(self.b.jobs))

    def post(self, event, data):
        self.desk.receive(gap_repair.JOB, event, data, self.token)

    def state(self, when, kind):
        return minute_archive.change_state(
            self.c, dict(code=CODE, day=when, kind=kind, source="交易所公告")
        )

    def test_calendar_bounds_and_preclose(self):
        self.assertEqual(minute_archive.bounds(self.c, 1), (date(2025, 3, 28), NOW.date()))
        self.clock.return_value = NOW.replace(hour=14)
        self.assertEqual(minute_archive.bounds(self.c, 3)[1], date(2026, 3, 26))
        self.clock.return_value = datetime(2026, 10, 7, 17)
        self.assertEqual(minute_archive.bounds(self.c, 5)[1], date(2026, 9, 30))
        self.assertEqual(
            minute_archive.calendar(date(2026, 9, 30), date(2026, 10, 8)), ["2026-09-30", "2026-10-08"]
        )
        for years in (True, 2, "10", None):
            with self.assertRaises(ValueError):
                minute_archive.bounds(self.c, years)

    def test_inferred_session_history(self):
        self.assertEqual(
            minute_archive.calendar(date(2020, 1, 23), date(2020, 2, 3)), ["2020-01-23", "2020-02-03"]
        )
        self.assertEqual(len(minute_archive.calendar(date(2016, 1, 1), date(2023, 12, 31))), 1945)
        self.assertEqual(len(minute_archive.calendar(date(2016, 12, 12), date(2026, 12, 11))), 2429)
        with self.assertRaises(ValueError):
            minute_archive.ticker("600５１９")

    def test_listing_halt_resume_delisting_and_interim_daily(self):
        days = minute_archive.calendar(date(2026, 3, 16), NOW.date())
        self.state("2026-03-17", "上市")
        self.state("2026-03-19", "停牌")
        self.state("2026-03-24", "复牌")
        self.state("2026-03-26", "退市")
        self.c.save_bars(
            CODE, [candle("2026-03-17"), candle("2026-03-18", finalized=False), candle("2026-03-24")]
        )
        detail, gaps = minute_archive.coverage(self.c, CODE, days, deep=True)
        self.assertEqual(gaps, ["2026-03-18", "2026-03-25"])
        self.assertEqual((detail["present"], detail["expected"], detail["excluded"]), (2, 4, 6))
        self.assertEqual(detail["state"], "退市")
        self.assertEqual(detail["gaps"], gaps)
        with self.assertRaises(ValueError):
            self.state("2026-03-26", "复牌")
        with self.assertRaises(ValueError):
            self.state("2026-03-30", "上市")
        key = detail["events"][0]["id"]
        with self.assertRaises(ValueError):
            minute_archive.change_state(self.c, dict(code="000001", remove=key))
        minute_archive.change_state(self.c, dict(code=CODE, remove=key))
        self.assertEqual(minute_archive.coverage(self.c, CODE, days)[1][-2:], ["2026-03-26", DAY])

    def test_existing_corporate_action_and_resume(self):
        event = dict(kind="停牌", date="2026-03-23", resume="2026-03-26", source="人工导入")
        with self.db:
            self.db.execute(
                "INSERT INTO actions17 VALUES(?,?,?,?)", (CODE, "停牌", event["date"], json.dumps(event))
            )
        days = minute_archive.calendar(date(2026, 3, 23), NOW.date())
        detail, missing = minute_archive.coverage(self.c, CODE, days, True)
        self.assertEqual(missing, ["2026-03-26", DAY])
        self.assertEqual(detail["events"][0]["kind"], "复牌")

    @patch("radar.market.quotes.fetch_history_range")
    def test_history_requests_only_missing_and_confirms_close(self, fetch):
        first = "2026-03-23"
        fetch.return_value = [
            candle(first, source="日线来源"),
            candle("2026-03-24", adjusted=True),
            candle("2026-03-25", volume=0),
            candle("2026-03-26", code="000001"),
            candle("2026-03-28"),
            candle(DAY),
        ]
        self.assertFalse(minute_archive.verified_history(CODE, [], {}, NOW))
        fetch.assert_not_called()
        gaps = [first, "2026-03-24", "2026-03-25", "2026-03-26", DAY]
        q = dict(
            code=CODE,
            price=10.6,
            open=10,
            low=9,
            high=11,
            volume=1500,
            amount=15300,
            time=DAY + " 15:00:03",
            source="收盘来源",
        )
        prior = minute_archive.verified_history(CODE, gaps, q, NOW.replace(hour=14))
        self.assertEqual([r["date"] for r in prior], [first])
        token = Event()
        final = minute_archive.verified_history(CODE, gaps, q, NOW, token)
        fetch.assert_called_with(CODE, first, DAY, cancel=token, include_source=True)
        self.assertEqual([r["date"] for r in final], [first, DAY])
        self.assertEqual([r["source"] for r in final], ["日线来源", "收盘来源"])
        self.assertEqual(final[-1]["close"], 10.6)
        other = dict(q, code="600036", price=10.3)
        self.assertEqual(minute_archive.verified_history(CODE, [DAY], other, NOW), [])
        self.assertTrue(all(r["finalized"] for r in final))

    def test_commit_keeps_existing_verified_candle(self):
        self.c.db.watch(CODE, "自选")
        self.desk.request("startData25", dict(kind="daily"))
        self.c.save_bars(CODE, [candle("2026-03-25", close=10.8)])
        self.post("daily", (CODE, {}, [candle("2026-03-25"), candle("2026-03-26")]))
        self.post("done", [])
        self.assertEqual([r["close"] for r in self.c.db.bars(CODE)], [10.8, 10.3])
        self.assertFalse(self.b.jobs)
        self.assertEqual(data_center.read(self.db, "log25")["status"], "完成")

    def test_pool_pagination_dedup_and_blacklist(self):
        self.c.db.position(CODE, 10, 100)
        self.c.db.watch(CODE, "自选")
        self.c.db.watch("600518", "黑名单")
        for i in range(gap_repair.CAP):
            self.c.db.watch(f"600{i:03}", "自选")
        first, count, page, pages = gap_repair.selection(self.c, {})
        self.assertEqual((len(first), count, page, pages), (gap_repair.CAP, gap_repair.CAP + 1, 1, 2))
        self.assertEqual(first[0], CODE)
        self.assertEqual(len(gap_repair.selection(self.c, dict(page=8))[0]), 1)
        self.assertEqual(
            gap_repair.selection(self.c, dict(pool="custom", codes="600519，600518;600519"))[0], [CODE]
        )
        for x in (
            dict(page=True),
            dict(pool="custom", codes="920185"),
            dict(pool="custom", codes="510300"),
            dict(pool="custom", codes="600519 " * (gap_repair.CAP + 1)),
        ):
            with self.assertRaises(ValueError):
                gap_repair.selection(self.c, x)

    def test_minute_reopen_corrections_and_source_isolation(self):
        rows = [minute(f"09:{m}") for m in range(31, 36)]
        p = packet(*rows)
        self.assertEqual(
            minute_archive.record_minutes(self.c, [p, p, packet(minute(day="2026-03-26"))]), 6
        )
        self.assertEqual(minute_archive.record_minutes(self.c, [p]), 0)
        minute_archive.record_minutes(self.c, [packet(minute(volume=150))])
        minute_archive.record_minutes(self.c, [packet(minute(volume=5000), source="其他来源")])
        self.c.db.close()
        self.c = Core(self.home)
        result = minute_archive.minutes(self.c, dict(code=CODE, period=5))
        self.assertEqual(result["sources"], ["新浪财经"])
        self.assertEqual(result["dates"], [dict(day=DAY, n=5), dict(day="2026-03-26", n=1)])
        self.assertTrue(result["rows"][0]["complete"])
        self.assertEqual(result["rows"][0]["volume"], 550)
        self.assertEqual(
            minute_archive.minutes(self.c, dict(code=CODE, day="2026-03-26", period=1))["count"], 1
        )
        self.assertEqual(self.c.bars(CODE), [])

    def test_mid_batch_archive_failure_rolls_back_and_retry_counts_only_new_rows(self):
        rows = [packet(minute("09:31"), minute("09:32"))]
        self.db.execute("""CREATE TEMP TRIGGER fail_second BEFORE INSERT ON minute25
                          WHEN EXISTS(SELECT 1 FROM minute25)
                          BEGIN SELECT RAISE(ABORT, 'second minute'); END""")
        with self.assertRaisesRegex(database.IntegrityError, "second minute"):
            minute_archive.record_minutes(self.c, rows)
        self.assertFalse(self.db.in_transaction)
        self.assertEqual(minute_archive.minutes(self.c, {"code": CODE})["count"], 0)
        self.db.execute("DROP TRIGGER fail_second")
        self.assertEqual(minute_archive.record_minutes(self.c, rows), 2)
        self.assertEqual(minute_archive.record_minutes(self.c, rows), 0)

    def test_archive_reads_leave_the_callers_transaction_open(self):
        self.db.execute("BEGIN")
        try:
            self.db.execute(
                "INSERT INTO states25(code,day,kind,source) VALUES(?,?,?,?)", (CODE, DAY, "停牌", "样例")
            )
            detail, _ = minute_archive.coverage(self.c, CODE, [DAY], deep=True)
            self.assertEqual(detail["state"], "停牌")
            minute_archive.minutes(self.c, {"code": CODE})
            self.assertTrue(self.db.in_transaction)
        finally:
            self.db.rollback()
        self.assertIsNone(self.c.db.one("SELECT 1 FROM states25 WHERE code=?", (CODE,)))

    def test_bad_minute_packet_is_atomic(self):
        for bad in (
            packet(minute(), mode="demo"),
            packet(minute("12:30")),
            packet(minute(day="2026-03-28")),
            packet(minute(), minute()),
            packet(minute(high=9)),
            packet(minute(volume=1.5)),
        ):
            with self.assertRaises(ValueError):
                minute_archive.record_minutes(self.c, [packet(minute()), bad])
        self.assertFalse(minute_archive.minutes(self.c, dict(code=CODE))["rows"])
        with self.assertRaises(ValueError):
            minute_archive.minutes(self.c, dict(code=CODE, period=True))

    @patch("radar.market.quotes.get_text")
    def test_multiday_minutes_filter_and_fallback(self, get):
        items = [minute(), minute("12:35"), minute(day="2026-03-26"), minute(day="2026-03-28")]
        for r in items:
            r["day"] = r.pop("time")
        get.return_value = json.dumps(items)
        packets = minute_archive.fetch_minutes(CODE)
        self.assertEqual([p["rows"][0]["time"][:10] for p in packets], ["2026-03-26", DAY])
        self.assertTrue(all(len(p["rows"]) == 1 for p in packets))
        get.side_effect = feeds.FeedError("暂不可用")
        with patch("radar.market.intraday.fetch", return_value=packet(minute())) as single:
            self.assertEqual(minute_archive.fetch_minutes(CODE), [packet(minute())])
            single.assert_called_once_with(CODE, {}, [], "live")

    def enable(self):
        self.c.db.watch(CODE, "自选")
        self.desk.request("settings25", dict(settings=dict(gap_repair.DEFAULT, auto=True)))

    def test_auto_retry_backoff_limit_and_next_session(self):
        self.enable()
        self.desk.poll(NOW.replace(hour=15))
        self.assertFalse(self.b.jobs)
        clock = NOW
        for attempt in (1, 2, 3):
            self.clock.return_value = clock
            self.desk.poll(clock)
            self.assertIn(gap_repair.JOB, self.b.jobs)
            self.post("done", ["数据源缺日线"])
            self.assertEqual(self.desk.attempts, attempt)
            self.assertFalse(data_center.read(self.db, "maintained25"))
            clock += timedelta(minutes=5 * attempt)
            self.desk.poll(clock - timedelta(seconds=1))
            self.assertFalse(self.b.jobs)
        self.desk.poll(clock)
        self.assertFalse(self.b.jobs)
        self.clock.return_value = NOW + timedelta(days=3)
        self.desk.poll(self.clock())
        self.assertIn(gap_repair.JOB, self.b.jobs)
        self.post("done", [])
        self.assertEqual(data_center.read(self.db, "maintained25"), "2026-03-30")
        self.desk.poll(self.clock())
        self.assertFalse(self.b.jobs)

    def test_cancel_drops_late_packets(self):
        self.enable()
        self.desk.poll(NOW)
        self.desk.receive(gap_repair.JOB, "done", [], Event())
        self.assertIn(gap_repair.JOB, self.b.jobs)
        self.desk.request("stopData25", {})
        self.assertTrue(self.token.is_set())
        self.post("minutes", [packet(minute())])
        self.post("done", [])
        self.assertFalse(minute_archive.minutes(self.c, dict(code=CODE))["count"])
        self.assertEqual(data_center.read(self.db, "log25")["status"], "已暂停")
        self.desk.poll(NOW + timedelta(hours=1))
        self.assertFalse(self.b.jobs)

    @patch("radar.market.quotes.fetch_quotes", side_effect=feeds.FeedError("断网"))
    @patch("radar.market.minute_archive.verified_history", return_value=[candle("2026-03-26")])
    def test_partial_history_keeps_valid_rows_for_retry(self, fetch, quotes):
        post = Mock()
        errors = gap_repair.fill({CODE: ["2026-03-26", DAY]}, DAY, {"daily"}, Event(), post)
        self.assertTrue(any("断网" in err for err in errors))
        self.assertTrue(any(CODE in err for err in errors))
        post.assert_any_call("daily", (CODE, {}, [candle("2026-03-26")]))
        self.assertTrue(fetch.called and quotes.called)
