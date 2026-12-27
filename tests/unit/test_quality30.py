"""Offline, fixed-clock coverage of the V3 current-cache checklist."""

import json
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

from radar.app.core import Core
from radar.market import (
    capital_flows,
    chart_adjustments,
    demo,
    flow_reports,
    fundamentals,
    minute_archive,
    statements,
    watchlist_quality,
)

CODE = "600519"
DAYS = [f"2026-12-{d:02}" for d in range(7, 12)]
FRIDAY = DAYS[-1]
NOW = datetime(2026, 12, 13, 12)


def tick(stamp=FRIDAY + " 15:00:00", **changes):
    return dict(
        dict(
            code=CODE,
            name="样本",
            source="报价样本",
            time=stamp,
            prev=9,
            price=10,
            open=9,
            low=8,
            high=11,
            volume=100,
            amount=1000,
        ),
        **changes,
    )


def bar(day, **changes):
    return dict(
        dict(date=day, open=9, low=8, high=11, close=10, volume=100, source="日线样本"),
        **changes,
    )


def financial(kind="report", period="2026-09-30", notice="2026-10-30", **changes):
    fields = (
        dict(pe=-4, pb=0)
        if kind == "value"
        else dict(roe=0, revenueGrowth=-20, profitGrowth=0, debt=0, cashflow=0, margin=0)
    )
    return statements._record(
        kind, CODE, "样本", period, notice, "公告样本", "2026-12-11 16:00:00", dict(fields, **changes)
    )


class Checklist(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        (home / "mode").write_text("live")
        self.c = Core(home)
        self.addCleanup(lambda: self.c.db.close())
        self.db = self.c.db.connection
        now = patch("radar.base.timing.now", return_value=NOW)
        self.clock = now.start()
        self.addCleanup(now.stop)
        offline = patch("radar.market.quotes.urlopen", side_effect=AssertionError("network"))
        self.network = offline.start()
        self.addCleanup(offline.stop)

    def tearDown(self):
        self.network.assert_not_called()

    def items(self, clock=None):
        row = watchlist_quality.inspect(self.c, CODE, clock=clock)
        json.dumps(row, allow_nan=False)
        self.assertEqual([i["kind"] for i in row["items"]], list(watchlist_quality.KINDS))
        return {i["kind"]: i for i in row["items"]}

    def flows(self, days):
        rows = [flow_reports.record("stock", CODE, "样本", d, [0, 3, -3], "资金样本") for d in days]
        capital_flows._save(self.db, rows, True)

    def test_empty_scopes_deduplication_blacklist_and_privacy(self):
        empty = watchlist_quality.snapshot(self.c)
        self.assertEqual((empty["rows"], empty["total"], empty["issues"]), ([], 0, 0))
        self.assertEqual(sum(empty["counts"].values()), 0)
        for code in ("000001", CODE, "510300", "920001", "600５１９", "sh000001"):
            self.c.db.watch(code, "重点关注", "私密备注")
        self.c.db.watch("300001", "黑名单")
        for code in (CODE, "688001", "300001", "920002"):
            self.c.db.position(code, 432.1, 12300)
        self.assertEqual(watchlist_quality.pool(self.c), ["000001", CODE, "688001"])
        self.assertEqual(watchlist_quality.pool(self.c, "watch"), ["000001", CODE])
        self.assertEqual(watchlist_quality.pool(self.c, "positions"), [CODE, "688001"])
        s = watchlist_quality.snapshot(self.c)
        self.assertEqual((s["blocked"], s["total"], s["issues"], s["counts"]["missing"]), (1, 3, 3, 15))
        self.assertEqual(
            [(r["watch"], r["position"]) for r in s["rows"]],
            [(True, False), (True, True), (False, True)],
        )
        for word in ("300001", "私密备注", "12300", "432.1"):
            self.assertNotIn(word, str(s))
        for bad in ("local", [], None, "positions "):
            with self.assertRaises(ValueError):
                watchlist_quality.snapshot(self.c, bad)
        with self.assertRaises(ValueError):
            watchlist_quality.inspect(self.c, "sh000001")

    def test_weekend_complete_read_only_zeroes_and_negative_numbers(self):
        self.c.db.position(CODE, 10, 100)
        self.c.db.save_quotes([tick()])
        self.c.save_bars(CODE, [bar(d) for d in DAYS])
        self.flows(DAYS)
        fundamentals._save(self.db, [financial(), financial("value", FRIDAY, None)])
        self.db.execute("PRAGMA query_only=1")
        s = watchlist_quality.snapshot(self.c)
        self.assertEqual((s["target"], s["verified"], s["reportTarget"]), (FRIDAY, True, "2026-09-30"))
        self.assertEqual((s["counts"]["ok"], s["issues"]), (5, 0))
        data = self.items()
        self.assertEqual(data["quote"]["reason"], "上次收盘")
        self.assertEqual(data["bars"]["source"], "日线样本")
        self.assertEqual(data["stock"]["date"], FRIDAY)
        self.assertEqual(data["stock"]["observed"], str(NOW))
        self.assertEqual(data["report"]["notice"], "2026-10-30")
        self.assertIn("次日", data["report"]["reason"])
        self.assertEqual(data["value"]["date"], FRIDAY)

    def test_quote_windows_lunch_close_and_bad_payloads(self):
        def result(now, stamp, **extra):
            q = tick(FRIDAY + " " + stamp, **extra)
            return watchlist_quality.check_quote(
                self.c, CODE, q, clock=datetime.fromisoformat(FRIDAY + " " + now)
            )

        for now, stamp, expected in [
            ("10:00:00", "09:58:00", "ok"),
            ("10:00:00", "09:57:59", "stale"),
            ("10:00:00", "10:00:01", "partial"),
            ("12:45:00", "11:30:00", "ok"),
            ("12:45:00", "11:20:00", "stale"),
            ("13:00:00", "11:30:00", "stale"),
            ("15:00:00", "14:59:59", "stale"),
            ("15:00:00", "15:00:00", "ok"),
        ]:
            with self.subTest(now=now, stamp=stamp):
                self.assertEqual(result(now, stamp)["status"], expected)
        for changes in [
            dict(code="000001"),
            dict(price=True),
            dict(price=12),
            dict(prev=None),
            dict(name=""),
            dict(source=demo.SOURCE),
            dict(volume=-1),
            dict(amount=float("nan")),
        ]:
            self.assertEqual(result("16:00:00", "15:00:00", **changes)["status"], "partial")
        self.assertEqual(watchlist_quality.check_quote(self.c, CODE, None)["status"], "missing")

    def test_spring_festival_intraday_and_utc_conversion(self):
        self.c.db.watch(CODE, "自选")
        self.c.q[CODE] = tick("2026-02-13 15:00:00")
        for clock in [datetime(2026, 2, 21, 12), datetime(2026, 2, 24, 9, 29)]:
            self.assertEqual(watchlist_quality.snapshot(self.c, clock=clock)["target"], "2026-02-13")
            self.assertEqual(self.items(clock)["quote"]["status"], "ok")
        utc = datetime(2026, 2, 24, 1, 30, tzinfo=timezone.utc)
        self.assertEqual(self.items(utc)["quote"]["status"], "stale")
        self.c.q[CODE] = tick("2026-02-24 09:30:00")
        self.c.save_bars(CODE, [bar("2026-02-13"), bar("2026-02-24", finalized=False)])
        before = self.items(utc)
        self.assertEqual(before["quote"]["status"], "ok")
        self.assertEqual(before["bars"]["date"], "2026-02-13")
        self.assertEqual(before["stock"]["gaps"], [f"2026-02-{d:02}" for d in range(9, 14)])
        after = self.items(datetime(2026, 2, 24, 15))
        self.assertIn("尚未确认", after["bars"]["reason"])
        self.assertEqual(after["bars"]["date"], "2026-02-13")
        self.assertIn("2026-02-24", after["bars"]["gaps"])
        self.assertFalse(watchlist_quality.snapshot(self.c, clock=datetime(2070, 1, 10))["verified"])

    def test_internal_gaps_and_stale_latest_record(self):
        self.c.save_bars(CODE, [bar(d) for d in DAYS if d != DAYS[1]])
        self.flows(DAYS[:-1])
        fundamentals._save(self.db, [financial("value", DAYS[-2], None), financial(period="2026-06-30")])
        items = self.items()
        self.assertEqual((items["bars"]["status"], items["bars"]["gaps"]), ("partial", [DAYS[1]]))
        self.assertEqual((items["stock"]["status"], items["stock"]["gaps"]), ("stale", [FRIDAY]))
        self.assertEqual(items["stock"]["source"], "资金样本")
        self.assertEqual(items["value"]["status"], "stale")
        self.assertEqual(items["report"]["status"], "stale")
        self.assertIn("2026-09-30", items["report"]["reason"])

    def test_quote_and_end_of_day_data_roll_over_at_different_times(self):
        self.c.q[CODE] = tick("2026-12-14 14:59:59")
        self.c.save_bars(CODE, [bar(d) for d in DAYS])
        self.flows(DAYS)
        fundamentals._save(self.db, [financial("value", FRIDAY, None), financial()])
        before = self.items(datetime(2026, 12, 14, 14, 59, 59))
        self.assertTrue(all(i["status"] == "ok" for i in before.values()))
        after = self.items(datetime(2026, 12, 14, 15))
        for kind in ("quote", "bars", "stock", "value"):
            self.assertEqual(after[kind]["status"], "stale")
        self.assertEqual(after["report"]["status"], "ok")

    def test_incomplete_latest_flow_cannot_borrow_prior_numbers(self):
        self.flows(DAYS)
        with self.db:
            self.db.execute(
                "UPDATE funds28 SET data=json_set(data,'$.super',NULL) WHERE day=?", (FRIDAY,)
            )
        item = self.items()["stock"]
        self.assertEqual((item["status"], item["date"], item["gaps"]), ("partial", FRIDAY, [FRIDAY]))
        self.assertIn("超大单净额", item["reason"])
        self.assertEqual(item["source"], "资金样本")

    def test_weekend_row_cannot_displace_a_real_session(self):
        self.c.save_bars(CODE, [bar(d) for d in [*DAYS, "2026-12-12", "2026-12-14"]])
        self.flows(DAYS)
        with self.db:
            self.db.execute(
                "INSERT INTO funds28 VALUES('stock',?,'2026-12-13','',0,'{}',?)",
                (CODE, str(NOW)),
            )
        monday = self.items(datetime(2026, 12, 14, 15, 30))
        self.assertEqual((monday["bars"]["status"], monday["bars"]["gaps"]), ("ok", []))
        self.assertEqual(monday["stock"]["gaps"], ["2026-12-14"])

    def test_unavailable_gross_margin_explains_industry_limit(self):
        fundamentals._save(self.db, [financial(margin=None)])
        report = self.items()["report"]
        self.assertEqual(report["status"], "partial")
        self.assertIn("毛利率未提供，部分行业不适用", report["reason"])
        fundamentals._save(self.db, [financial(margin=None, debt=None)])
        reason = self.items()["report"]["reason"]
        self.assertIn("毛利率", reason)
        self.assertIn("资产负债率", reason)
        self.assertNotIn("部分行业", reason)

    def test_listing_halt_and_resume_exclude_only_nontrading_dates(self):
        chart_adjustments.import_actions(
            self.db,
            CODE,
            "kind,date,cash,bonus,transfer,resume,source\n"
            "上市,2026-12-08,,,,,样本\n停牌,2026-12-09,,,,2026-12-11,样本",
        )
        self.c.save_bars(CODE, [bar("2026-12-08"), bar(FRIDAY)])
        self.flows(["2026-12-08", FRIDAY])
        for kind in ("bars", "stock"):
            self.assertEqual(self.items()[kind]["status"], "ok")
        minute_archive.change_state(
            self.c, dict(code=CODE, day=FRIDAY, kind="停牌", source="临时公告样本")
        )
        stopped = self.items()
        for kind in ("quote", "bars", "stock", "value"):
            self.assertEqual(stopped[kind]["status"], "suspended")
            self.assertIn("临时公告样本", stopped[kind]["reason"])
        self.assertEqual(stopped["report"]["status"], "missing")

    def test_old_suspension_does_not_excuse_a_new_missing_close(self):
        self.c.q[CODE] = tick(DAYS[-2] + " 15:00:00", suspended=True, volume=0)
        items = self.items()
        self.assertEqual(items["quote"]["status"], "stale")
        self.assertIn(FRIDAY, items["bars"]["gaps"])
        self.c.q[CODE] = tick(volume=0)
        items = self.items()
        self.assertEqual(items["quote"]["status"], "suspended")
        self.assertNotIn(FRIDAY, items["stock"]["gaps"])
        self.assertNotIn(FRIDAY, items["bars"]["gaps"])
        self.assertEqual(
            watchlist_quality.check_quote(
                self.c, CODE, tick("2026-12-11 09:30:00", volume=0), clock=datetime(2026, 12, 11, 9, 30)
            )["status"],
            "partial",
        )

    def test_report_deadlines_and_disclosure_precision(self):
        for day, target in [
            ("2026-01-01", "2025-09-30"),
            ("2026-04-30", "2025-09-30"),
            ("2026-05-01", "2026-03-31"),
            ("2026-08-31", "2026-03-31"),
            ("2026-09-01", "2026-06-30"),
            ("2026-10-31", "2026-06-30"),
            ("2026-11-01", "2026-09-30"),
        ]:
            self.assertEqual(watchlist_quality.report_target(date.fromisoformat(day)), target)
        fundamentals._save(self.db, [financial(notice=None), financial("value", FRIDAY, None, pb=None)])
        records = self.items()
        self.assertIn("公告日", records["report"]["reason"])
        self.assertIn("PB", records["value"]["reason"])
        when = "2026-10-30 18:02:15.125000"
        fundamentals._save(self.db, [financial(notice=when, cashflow=None)])
        report = self.items()["report"]
        self.assertEqual((report["notice"], report["status"]), (when, "partial"))
        self.assertIn("经营现金流", report["reason"])
        self.assertNotIn("披露时刻", report["reason"])
        fundamentals._save(self.db, [financial(notice=when)])
        self.assertEqual(self.items()["report"]["status"], "ok")

    def test_future_samples_and_broken_records_are_not_reported_as_fresh(self):
        self.flows(DAYS)
        self.c.save_bars(CODE, [bar(d) for d in DAYS])
        fundamentals._save(self.db, [financial(), financial("value", FRIDAY, None)])
        early = self.items(datetime(2026, 12, 11, 15, 45))
        self.assertEqual(early["stock"]["status"], "missing")
        self.assertEqual(early["value"]["status"], "missing")
        self.assertEqual(early["report"]["status"], "missing")
        with self.db:
            self.db.execute("UPDATE bars SET close=8 WHERE date=?", (FRIDAY,))
            self.db.execute("UPDATE funds28 SET data='[]' WHERE day=?", (FRIDAY,))
            self.db.execute("UPDATE finance28 SET data='{'")
        self.db.execute("PRAGMA query_only=1")
        result = self.items()
        for kind in ("bars", "stock", "value", "report"):
            self.assertEqual(result[kind]["status"], "partial")
        self.assertEqual(result["bars"]["date"], DAYS[-2])
        self.assertEqual(result["stock"]["gaps"], [FRIDAY])

    def test_switch_resets_clock_and_never_uses_demo_as_live_fallback(self):
        self.c.db.watch(CODE, "自选")
        self.c.switch("demo")
        s = watchlist_quality.snapshot(self.c, clock=NOW)
        self.assertEqual((s["checked"], s["target"], s["issues"]), (demo.AS_OF, demo.AS_OF[:10], 0))
        self.assertGreater(s["counts"]["ok"], 0)
        self.assertEqual(self.items()["stock"]["source"], capital_flows.SAMPLE)
        self.c.switch("live")
        s = watchlist_quality.snapshot(self.c)
        self.assertEqual((s["checked"], s["target"], s["counts"]["missing"]), (str(NOW), FRIDAY, 5))

    def test_large_pool_bounded_sql_no_full_snapshot(self):
        codes = [f"600{i:03}" for i in range(1000)] + ["000001"]
        with self.db:
            self.db.executemany("INSERT INTO watch VALUES (?, '自选', '')", ((c,) for c in codes))
        self.c.db.save_quotes([tick(code=code, name="样本" + code) for code in codes])
        self.c.db.save_bars("600999", [bar(d) for d in DAYS])
        queries = []
        self.db.set_trace_callback(queries.append)
        self.addCleanup(self.db.set_trace_callback, None)
        with patch.object(self.c.db, "snapshot", side_effect=AssertionError("full state")):
            result = watchlist_quality.snapshot(self.c)
        self.assertEqual(result["counts"]["missing"], len(codes) * 4 - 1)
        self.assertEqual(result["counts"]["ok"], len(codes) + 1)
        self.assertEqual(result["rows"][-1]["issues"], 3)
        self.assertTrue(all(r["name"] == "样本" + r["code"] for r in result["rows"]))
        self.assertEqual([r["code"] for r in result["rows"]], sorted(codes))
        self.assertLessEqual(len(queries), 30)
