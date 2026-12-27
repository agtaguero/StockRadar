"""覆盖统计的离线验收。全部读写仅在临时库进行。"""

import json
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.app import core
from radar.app import dispatch as service27
from radar.market import demo, history_versions
from radar.market import flow_reports as flowfeeds28
from radar.market import statements as statements28
from radar.strategy import coverage_calendar as cal

A, B, C = "000001", "000002", "300308"
DAYS = ["2025-10-09", "2025-10-10", "2025-10-13", "2025-10-14", "2025-10-15"]
REPORT = dict(roe=0, debt=0, profitGrowth=-1, revenueGrowth=0, cashflow=-100, margin=5)


class Calendar(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        Path(temp.name, "mode").write_text("live")
        self.c = core.Core(temp.name)
        self.addCleanup(lambda: self.c.db.close())
        self.path = self.c.home / "live.sqlite3"
        self.db = self.c.db.connection
        now = patch("radar.base.timing.now", return_value=datetime(2025, 10, 15, 18))
        self.now = now.start()
        self.addCleanup(now.stop)

    def query(self, **args):
        p = cal.prepare(self.c, args)
        result, self.details = cal.compute(self.c.home / f"{self.c.mode}.sqlite3", p)
        self.codes = p["codes"]
        return result

    def page(self, day, **args):
        return cal.page(self.codes, self.details, dict(day=day, **args))

    def bar(self, day, code=A, **extra):
        bar = dict(date=day, open=10, high=10, low=10, close=10, volume=100, **extra)
        self.c.db.save_bars(code, [bar])

    def flow(self, day, seen=None):
        row = flowfeeds28.record("stock", A, "样本", day, [0, -10, 10], "样本资金")
        with self.db:
            history_versions.append(self.db, row, seen or day + " 16:00:00", False)

    def finance(self, kind, period, seen, notice=None, **fields):
        row = statements28._record(kind, A, "样本", period, notice, "样本财报", seen, fields)
        with self.db:
            history_versions.append(self.db, row, seen, False)

    def test_preclose_holidays_and_empty_scope(self):
        self.now.return_value = datetime(2025, 10, 9, 14, 59, 59)
        opts = cal.options(self.c)
        self.assertEqual(opts["defaults"]["month"], "2025-09")
        r = self.query(month="2025-10", window=60)
        self.assertFalse(r["estimated"])
        self.assertEqual((r["sessionCount"], r["summary"]["total"], r["summary"]["pct"]), (0, 0, None))
        self.assertIn("国庆节", r["days"][0]["label"])
        self.assertEqual(r["days"][8]["label"], "未收盘")
        self.assertEqual(r["days"][9]["label"], "尚未到期")
        self.assertNotIn("complete", r["days"][8])
        self.assertEqual(len(r["trend"]), 60)
        self.assertEqual(r["trend"][-1]["date"], "2025-09-30")
        self.assertTrue(all(d["pct"] is None for d in r["trend"]))
        self.now.return_value = datetime(2025, 10, 9, 15)
        r = self.query()
        self.assertEqual(r["sessionCount"], 1)
        self.assertIsNone(r["days"][8]["pct"])
        self.assertEqual(self.page(DAYS[0])["rows"], [])
        self.c.db.watch(A, "自选")
        r = self.query()
        self.assertEqual((r["summary"]["total"], r["summary"]["pct"]), (1, 0))
        self.assertTrue(self.query(month="2023-12")["estimated"])
        early = self.query(month="1990-01", window=120)
        self.assertEqual(early["sessionCount"], len(early["trend"]))

    def test_membership_and_request_validation(self):
        for code, name in ((A, "自选"), (B, "重点关注"), ("600519", "黑名单"), ("sh000300", "自选")):
            self.c.db.watch(code, name)
        for code in (B, C, "600519"):
            self.c.db.position(code, 1, 100)
        self.assertEqual(cal.options(self.c)["counts"], dict(all=3, watch=2, positions=2))
        self.assertEqual(cal.prepare(self.c, {})["codes"], [A, B, C])
        self.assertEqual(cal.prepare(self.c, dict(scope="positions"))["codes"], [B, C])
        self.assertEqual(cal.prepare(self.c, dict(scope="watch"))["codes"], [A, B])
        self.assertEqual(self.query(scope="single", code=" 601318 ")["code"], "601318")
        for x in (
            dict(scope="local"),
            dict(scope=[]),
            dict(scope="single"),
            dict(scope="single", code="600519"),
            dict(scope="single", code="sh000300"),
            dict(month="2025-1"),
            dict(month="2025-11"),
            dict(month="2024-13"),
            dict(month=[]),
            dict(window=True),
            dict(window=200),
        ):
            with self.subTest(x=x), self.assertRaises(ValueError):
                cal.prepare(self.c, x)

    def test_versions_delays_revisions_and_field_gaps(self):
        self.c.db.watch(A, "自选")
        self.c.db.position(B, 2, 100)
        for day in DAYS:
            self.bar(day)
            self.flow(day, DAYS[3] + " 10:00:00" if day == DAYS[2] else None)
            self.finance("value", day, day + " 17:00:00", pe=0, pb=-1, industry="银行")
        # 只有公告日，次日才可读。后续对同一报告期的修订缺指标时，不得回退到旧版。
        self.finance("report", "2025-09-30", DAYS[0] + " 17:30:00", DAYS[0], **REPORT)
        self.finance("report", "2025-09-30", DAYS[3] + " 17:30:00", DAYS[0], **dict(REPORT, roe=None))
        self.finance("value", DAYS[1], DAYS[3] + " 18:00:00", pb=8)
        self.finance("value", DAYS[4], DAYS[4] + " 17:30:00", pe=0)
        r = self.query()
        self.assertEqual(
            r["summary"],
            dict(total=10, complete=1, missing=9, pct=10, bars=5, stock=4, value=4, report=2),
        )
        self.assertEqual([d["pct"] for d in r["trend"][-5:]], [0, 50, 0, 0, 0])
        self.assertEqual(self.page(DAYS[1])["rows"][0]["code"], B)
        self.assertEqual(self.page(DAYS[1], filter="all")["rows"][0]["missing"], [])
        self.assertIn("资金", self.page(DAYS[2])["rows"][0]["missing"][0])
        self.assertIn("ROE", self.page(DAYS[3])["rows"][0]["missing"][0])
        missing = self.page(DAYS[4])["rows"][0]["missing"]
        self.assertIn("PB", missing[0])
        self.assertIn("行业", missing[0])
        self.assertEqual(len(missing), 2)
        self.assertNotIn("signal", json.dumps(r))

    def test_clock_frozen_and_no_future_data_visible(self):
        day = DAYS[-1]
        self.c.db.watch(A, "自选")
        self.bar(day)
        self.flow(day)
        self.finance("report", "2025-06-30", day + " 16:00:00", None, **REPORT)
        self.finance("report", "2025-09-30", day + " 18:01:00", day + " 17:15:00", **REPORT)
        self.finance("value", day, day + " 18:00:01", pe=12, pb=1, industry="银行")
        params = cal.prepare(self.c, {})
        self.now.return_value = datetime(2025, 10, 15, 18, 1)
        result, _ = cal.compute(self.path, params)
        last = result["trend"][-1]
        self.assertEqual((last["report"], last["value"], last["complete"]), (0, 0, 0))
        self.assertEqual(self.query()["trend"][-1]["pct"], 100)
        self.assertEqual(self.query(month="2025-09")["trend"][-1]["date"], "2025-09-30")

    def test_bar_confirmation_and_consistency_with_backtest(self):
        self.c.db.watch(A, "自选")
        for day, flags in zip(
            DAYS, [{}, dict(suspended=True), dict(adjusted=True), dict(finalized=False), {}]
        ):
            self.bar(day, **flags)
        with self.db:
            self.db.execute("UPDATE bars SET close=1 WHERE date=?", (DAYS[-1],))
        r = self.query()
        self.assertEqual(r["summary"]["bars"], 1)
        self.assertEqual(self.page(DAYS[3])["rows"][0]["missing"][0], "日线未确认")
        self.assertEqual(self.page(DAYS[4])["rows"][0]["missing"][0], "日线无效")
        for kwargs in (
            dict(day="2025-10-01"),
            dict(day=DAYS[0], page=True),
            dict(day=DAYS[0], filter=[]),
        ):
            with self.assertRaises(ValueError):
                self.page(**kwargs)

    def test_demo_and_real_library_isolation(self):
        self.c.switch("demo")
        before = self.c.db.connection.total_changes
        demo_stats = self.query(window=120)
        self.assertEqual(self.c.db.connection.total_changes, before)
        self.assertEqual(demo_stats["checked"], demo.AS_OF)
        self.assertEqual(demo_stats["summary"]["pct"], 100)
        self.assertEqual(demo_stats["summary"]["total"], 104)
        self.assertEqual(len(demo_stats["trend"]), 120)
        self.assertEqual(self.page(demo_stats["latest"])["total"], 0)
        self.c.switch("live")
        r = self.query(scope="single", code="600519")
        self.assertFalse(r["demo"])
        self.assertEqual(r["summary"]["pct"], 0)

    def test_full_pool_pagination_and_large_month(self):
        with self.db:
            self.db.executemany(
                "INSERT INTO watch VALUES(?, '自选', '')", [(f"{i:06}",) for i in range(1001)]
            )
        r = self.query(month="2025-07")
        self.assertEqual((r["sessionCount"], len(r["trend"])), (23, 20))
        self.assertEqual(r["summary"]["missing"], 23023)
        page = self.page("2025-07-01", page=999)
        self.assertEqual((page["pages"], page["page"], page["total"]), (51, 51, 1001))
        self.assertEqual(page["rows"][0]["code"], "001000")
        self.assertEqual(len(self.page("2025-07-31")["rows"]), 20)

    def test_cancellation_and_concurrent_change(self):
        self.c.db.watch(A, "自选")
        params = cal.prepare(self.c, {})
        stop = threading.Event()
        with self.assertRaises(InterruptedError):
            cal.compute(self.path, params, stop, lambda msg: stop.set())
        with self.assertRaisesRegex(ValueError, "行情库有更新"):
            cal.compute(self.path, params, progress=lambda msg: self.bar(DAYS[0]))

    def test_desk_cache_paging_and_stale_events(self):
        self.c.db.watch(A, "自选")
        b = SimpleNamespace(core=self.c, jobs={}, hub=Mock(), send=Mock(), services=Mock())
        desk = service27.Desk(b)
        self.assertIn(cal.JOB, service27.JOBS)
        self.assertLessEqual(cal.OPERATIONS, service27.OPERATIONS)
        for action in ("done", "stop", "error", "switch"):
            desk.request("runCalendar31", {})
            name, work = b.hub.run.call_args.args
            token = b.jobs[name] = threading.Event()
            with self.assertRaises(ValueError):
                desk.request("runCalendar31", {})
            result = work(token, lambda kind, msg: desk.receive(name, kind, msg, token))
            desk.receive(name, "done", result, threading.Event())
            self.assertTrue(desk.request("calendar31", {})["busy"])
            self.assertIn("核对", b.send.call_args.kwargs["calendarProgress31"])
            if action == "stop":
                desk.request("stopCalendar31", {})
            if action == "switch":
                self.c.switch("demo")
            if action == "error":
                desk.receive(name, "error", "测试异常", token)
            else:
                desk.receive(name, "done", result, token)
            self.assertFalse(b.jobs)
            reply = b.send.call_args.kwargs
            self.assertTrue(reply["calendarReady31"])
            if action == "done":
                saved = desk.request("calendar31", {})["result"]
                self.assertEqual(saved, reply["calendarResult31"])
                query = dict(day=DAYS[-1], id=saved["id"])
                self.assertEqual(desk.request("pageCalendar31", query)["total"], 1)
                self.c.db.watch(B, "自选")
                self.assertIsNone(desk.request("calendar31", {})["result"])
            else:
                self.assertIn("calendarError31", reply)
                self.assertNotIn("calendarResult31", reply)
            with self.assertRaises(ValueError):
                desk.request("pageCalendar31", query)


if __name__ == "__main__":
    unittest.main()
