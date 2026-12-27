"""离线检查临时行情库。所有时间、联网入口和写入确认均受控。"""

import json
import threading
import unittest
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from radar.base import sessions as trading
from radar.market import bar_quality as quality
from radar.market import demo
from radar.market import quotes as feeds
from radar.market.store import Store

DAY = "2026-12-11"
CODE = "600001"


def sessions(n=70, end=DAY):
    days = [date.fromisoformat(end)]
    while len(days) < n:
        days.append(trading.previous_session(days[-1]))
    return [d.isoformat() for d in reversed(days)]


def bar(day, **extra):
    return {**dict(date=day, open=9, low=8, high=12, close=10, volume=200), **extra}


def quote(code=CODE, **extra):
    return {
        **dict(
            code=code,
            name="样本",
            open=10,
            low=9,
            high=12,
            price=11,
            prev=10,
            time=DAY + " 15:00:00",
            volume=500,
            amount=5500,
        ),
        **extra,
    }


class QualityTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "行情 #1.sqlite3"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.db = self.store.connection
        self.days = sessions()
        self.cancel = threading.Event()
        self.progress = []

        def mock(module, key, *args, **kwargs):
            p = patch.object(module, key, *args, **kwargs)
            self.addCleanup(p.stop)
            return p.start()

        mock(quality, "_INTERVAL", 0)
        self.clock = mock(quality, "now", return_value=datetime(2026, 12, 11, 16))
        self.quotes = mock(feeds, "fetch_quotes", side_effect=lambda codes: [quote(c) for c in codes])
        self.history = mock(feeds, "fetch_history", return_value=[bar(d) for d in self.days])
        mock(feeds, "urlopen", side_effect=AssertionError("禁止联网"))
        self.commit = Mock(side_effect=self.save)

    def save(self, batch):
        for c, bars in batch:
            self.store.save_bars(c, bars)
        return {c for c, _ in batch}

    def check(self, **kwargs):
        params = dict(cancel=self.cancel, progress=self.progress.append, commit=self.commit)
        result = quality.run(self.path, **{**params, **kwargs})
        self.assertEqual(self.progress[-1], {k: v for k, v in result.items() if k != "rows"})
        self.assertLessEqual(result["done"], result["total"])
        self.assertEqual(result["issues"], sum(bool(row["reason"]) for row in result["rows"]))
        json.dumps(result, allow_nan=False)
        return result

    def test_read_only_scope_and_filter(self):
        self.store.save_bars(CODE, [bar(d) for d in self.days])
        self.store.save_quotes([quote("000001"), quote("sh000001"), quote("920001")])
        self.store.watch("300001", "重点关注")
        self.store.position("688001", 12, 200)
        before = self.path.read_bytes()
        info = self.check()
        self.assertEqual((info["status"], info["date"], info["total"]), ("complete", DAY, 4))
        self.assertEqual((info["issues"], info["missing"], info["short"]), (3, 3, 3))
        self.assertEqual([r["code"] for r in info["rows"]], ["000001", "300001", "688001"])
        self.assertEqual(info["rows"][0]["name"], "样本")
        self.assertEqual(self.check(codes=[CODE, CODE, "bad"])["rows"], [])
        self.assertEqual(self.path.read_bytes(), before)
        for mock in (self.commit, self.quotes, self.history):
            mock.assert_not_called()

    def test_bad_days_ohlc_volume_and_payload_are_detected_without_deleting_them(self):
        days = self.days
        rows = [bar(d) for d in days[:-5]] + [
            bar(days[-5], amount=-1),
            bar(days[-4], volume=0),
            bar(days[-3], high=9),
            bar(days[-2], finalized=False),
            bar(DAY),
            bar("2026-12-06"),
            bar("2026-12-14"),
            bar("2026-02-30"),
        ]
        self.store.save_bars(CODE, rows)
        with self.db:
            self.db.execute("UPDATE bars SET data='[]' WHERE date=?", (days[-6],))
            self.db.execute("UPDATE bars SET data=? WHERE date=?", (json.dumps(bar(DAY)), days[-7]))
        before = self.path.read_bytes()
        report = self.check()
        self.assertEqual((report["invalid"], report["unconfirmed"], report["missing"]), (8, 1, 0))
        row = report["rows"][0]
        self.assertEqual((row["count"], row["last"]), (64, DAY))
        self.assertIn("待确认", row["reason"])
        self.assertEqual(self.path.read_bytes(), before)

    def test_repair_only_bad_or_missing_then_verify_and_recheck(self):
        days = self.days
        rows = [bar(d) for d in days[:-5]]
        rows += [bar(days[-5], amount=2000), bar(days[-3], high=5), bar(days[-2], finalized=False)]
        self.store.save_bars(CODE, rows)
        with self.db:
            self.db.execute("UPDATE bars SET data='{' WHERE date=?", (days[-7],))
            self.db.execute("UPDATE bars SET close=999 WHERE date=?", (days[-6],))
        before = self.check()
        self.assertEqual((before["missing"], before["invalid"], before["unconfirmed"]), (2, 3, 1))
        self.assertIn(days[-4], before["rows"][0]["reason"])
        info = self.check(repair=True)
        self.assertEqual((info["status"], info["repaired"], info["issues"]), ("complete", 6, 0))
        self.history.assert_called_once_with(CODE, limit=9, include_source=True)
        self.quotes.assert_called_once_with([CODE])
        self.assertEqual(info["rows"][0]["count"], 70)
        changed = self.commit.call_args.args[0][0][1]
        self.assertEqual([b["date"] for b in changed], [d for d in days[-7:] if d != days[-5]])
        stored = self.store.bars(CODE)
        self.assertEqual(stored[-5]["amount"], 2000)
        self.assertEqual((stored[-1]["close"], stored[-1]["amount"]), (11, 5500))
        self.assertEqual(stored[-1]["source"], "收盘报价")
        self.assertEqual(self.check(repair=True)["rows"], [])
        for mock in (self.commit, self.quotes, self.history):
            self.assertEqual(mock.call_count, 1)

    def test_intraday_and_stale_ticks_never_finalize_by_age(self):
        self.store.save_bars(CODE, [bar(d) for d in self.days[:-1]] + [bar(DAY, finalized=False)])
        self.clock.return_value = datetime(2026, 12, 11, 14, 59, 59)
        result = self.check(repair=True)
        self.assertEqual((result["date"], result["unconfirmed"]), ("2026-12-10", 1))
        self.quotes.assert_not_called()
        self.clock.return_value = datetime(2026, 12, 11, 16)
        for tick in (
            quote(time="2026-12-10 15:00:00"),
            quote(time=DAY + " 14:59:59"),
            quote(time=DAY + " 16:00:01"),
            quote(time=""),
            quote(price=99),
            quote("600002"),
            quote(suspended=True),
            quote(volume=0),
        ):
            with self.subTest(tick=tick):
                self.quotes.side_effect = None
                self.quotes.return_value = [tick]
                result = self.check(repair=True)
                self.assertEqual((result["unconfirmed"], result["repaired"]), (1, 0))
        self.history.assert_not_called()
        self.commit.assert_not_called()
        self.assertFalse(self.store.bars(CODE)[-1]["finalized"])

    def test_short_series_repaired_while_today_stays_pending_without_confirmed_quote(self):
        self.store.save_bars(CODE, [bar(DAY, finalized=False)])
        self.quotes.side_effect = feeds.FeedError("未收盘")
        result = self.check(repair=True)
        self.assertEqual((result["status"], result["failed"], result["repaired"]), ("partial", 1, 69))
        self.assertEqual((result["short"], result["unconfirmed"]), (0, 1))
        self.assertFalse(self.store.bars(CODE)[-1]["finalized"])
        self.assertIn("当日收盘报价", result["rows"][0]["error"])

    def test_holiday_does_not_fill_suspension_or_missing_sessions_from_bad_data(self):
        self.clock.return_value = datetime(2026, 2, 23, 16)
        stamp = "2026-02-13"
        days = sessions(end=stamp)
        self.store.save_quotes([quote(time=stamp + " 15:00:00", suspended=True)])
        self.store.save_bars(CODE, [bar(d) for d in days[:-1] if d != days[-3]])
        info = self.check()
        self.assertEqual((info["date"], info["missing"]), (stamp, 1))
        self.history.return_value = [
            bar("2026-02-20"),
            bar(stamp),
            bar(days[-3], volume=0),
            bar(days[-3], finalized=False),
            bar(days[-3], suspended=True),
            bar(days[-3], low=11),
            bar(days[-3], code="600002"),
        ]
        before = self.path.read_bytes()
        result = self.check(repair=True)
        self.assertEqual((result["missing"], result["repaired"], result["failed"]), (1, 0, 1))
        self.assertEqual(self.path.read_bytes(), before)
        self.quotes.assert_not_called()
        self.commit.assert_not_called()

    def test_one_feed_failure_preserves_old_bars_and_other_stock_is_repaired(self):
        old = [bar(d) for d in self.days if d != self.days[-4]]
        for code in (CODE, "600002"):
            self.store.save_bars(code, old)
        self.history.side_effect = [TimeoutError("超时"), [bar(self.days[-4])]]
        result = self.check(repair=True)
        self.assertEqual((result["status"], result["failed"], result["repaired"]), ("partial", 1, 1))
        self.assertIn("超时", result["rows"][0]["error"])
        self.assertEqual(self.store.bars(CODE), old)
        self.assertEqual(self.store.bars("600002"), [bar(d) for d in self.days])
        self.quotes.assert_not_called()

    def test_old_gap_is_reported_beyond_provider_repair_horizon(self):
        days = sessions(n=670)
        self.store.save_bars(CODE, [bar(d) for d in days if d != days[5]])
        result = self.check(repair=True, codes=CODE)
        self.assertEqual((result["done"], result["missing"], result["repaired"]), (1, 1, 0))
        self.assertIn(days[5], result["rows"][0]["reason"])
        for mock in (self.quotes, self.history, self.commit):
            mock.assert_not_called()

    def test_unverified_year_has_no_inferred_internal_holiday_gaps(self):
        self.clock.return_value = datetime(2032, 1, 7, 16)
        self.store.save_bars(CODE, [bar("2032-01-05"), bar("2032-01-07")])
        result = self.check()
        self.assertFalse(result["verified"])
        self.assertIn("估算", result["message"])
        self.assertEqual(result["missing"], 0)

    def test_no_write_confirmation_or_wrong_write_cannot_claim_success(self):
        self.store.save_bars(CODE, [bar(d) for d in self.days[:-1]])
        for accepted in (set(), {CODE}, {CODE: False}, None):
            result = self.check(repair=True, commit=lambda batch: accepted)
            self.assertEqual((result["failed"], result["repaired"], result["missing"]), (1, 0, 1))
            self.assertIn("核对失败", result["rows"][0]["error"])
        self.commit.side_effect = RuntimeError("磁盘写入失败")
        result = self.check(repair=True)
        self.assertEqual(result["status"], "error")
        self.assertIn("磁盘", result["message"])
        self.assertEqual(len(self.store.bars(CODE)), 69)

    def test_pause_after_first_commit_still_verifies_saved_batch(self):
        for i in range(9):
            self.store.save_bars(f"60000{i}", [bar(d) for d in self.days[:-1]])

        def pause(batch):
            self.cancel.set()
            return self.save(batch)

        report = self.check(repair=True, commit=pause)
        self.assertEqual((report["status"], report["done"], report["repaired"]), ("paused", 8, 8))
        self.assertEqual(self.quotes.call_count, 1)
        self.cancel.clear()
        self.assertEqual(self.check(repair=True)["repaired"], 1)
        self.assertEqual(self.quotes.call_args.args[0], ["600008"])

    def test_pause_during_download_skips_uncommitted_batch(self):
        self.store.watch(CODE, "自选")

        def stop(*args, **kwargs):
            self.cancel.set()
            return [bar(d) for d in self.days]

        self.history.side_effect = stop
        result = self.check(repair=True)
        self.assertEqual((result["status"], result["done"]), ("paused", 0))
        self.commit.assert_not_called()
        self.assertFalse(self.store.bars(CODE))

    def test_demo_never_uses_network_or_wall_clock(self):
        stocks = [q for q in demo.quotes() if len(q["code"]) == 6]
        self.store.save_quotes(stocks)
        for i, q in enumerate(stocks):
            bars = demo.history(q["code"])
            if i == 0:
                del bars[-1]
                del bars[-5]
            self.store.save_bars(q["code"], bars)
        result = self.check(repair=True, simulate=True)
        self.assertEqual((result["date"], result["total"], result["issues"]), (demo.AS_OF[:10], 48, 0))
        self.assertEqual(result["repaired"], 2)
        for mock in (self.clock, self.quotes, self.history):
            mock.assert_not_called()

    def test_bad_path_and_missing_writer_fail_without_network_or_creation(self):
        path = self.path.with_name("不存在.sqlite3")
        self.assertEqual(quality.run(path)["status"], "error")
        self.assertFalse(path.exists())
        self.assertEqual(self.check(repair=True, commit=None)["status"], "error")
        self.history.assert_not_called()
        self.quotes.assert_not_called()

    def test_large_scope_limits_progress_payload(self):
        codes = [f"{p}{i:03d}" for p in ("000", "001", "002", "600", "603") for i in range(1000)]
        with self.db:
            self.db.executemany("INSERT INTO watch VALUES (?, '自选', '')", ((c,) for c in codes))
        result = self.check()
        self.assertEqual((result["done"], result["issues"], result["short"]), (5000, 5000, 5000))
        self.assertLess(len(self.progress), 150)
        self.assertTrue(all("rows" not in p for p in self.progress))
        self.history.assert_not_called()
        self.quotes.assert_not_called()
