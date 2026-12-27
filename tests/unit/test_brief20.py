"""Exercise the public snapshots against real demo books and the manual plan engine."""

import json
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

from radar.app import core
from radar.base import timing
from radar.market import breadth as mood
from radar.market import demo
from radar.portfolio import plans as plan19
from radar.portfolio import risk as risk19
from radar.research import daily_brief as brief20
from radar.strategy import multi_strategy as multi15
from radar.strategy import ranking as screen15

DAY = demo.AS_OF[:10]
CLOSE = datetime.fromisoformat(demo.AS_OF).replace(hour=17)
CODE = "601899"


class Brief(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.c = core.Core(tmp.name)
        self.addCleanup(lambda: self.c.db.close())
        now = patch.object(timing, "now", return_value=CLOSE)
        now.start()
        self.addCleanup(now.stop)

    def book(self):
        c = self.c
        return screen15.build(
            c.home / f"{c.mode}.sqlite3",
            list(c.q.values()),
            c.mode,
            c.config,
            set(),
            c.weights15,
            c.market_info,
            CLOSE,
        )

    def test_only_actual_picks_and_no_writes(self):
        c = self.c
        b = self.book()
        db = c.db.connection
        before = db.total_changes
        expected = b.page()["rows"]
        with patch.object(multi15, "evaluate", side_effect=AssertionError("unexpected rescore")):
            pending = brief20.build(c)
            self.assertFalse(pending["ready"])
            self.assertEqual(pending["short"] + pending["swing"], [])
            data = brief20.build(c, b)
            self.assertTrue(data["ready"])
            self.assertEqual(pending["market"], data["market"])
            for name, style in (("short", "短线"), ("swing", "波段")):
                self.assertEqual(data[name], [r for r in expected if r["style"] == style])
                self.assertEqual(len({r["code"] for r in data[name]}), 5)
                self.assertTrue(all(r["picked"] and r["reasons"] and r["trigger"] for r in data[name]))
        self.assertEqual(db.total_changes, before)
        self.assertFalse(db.in_transaction)
        self.assertEqual(data["day"], DAY)
        self.assertEqual(data["phase"], timing.DEMO)
        self.assertEqual(data["first"], data["last"])
        self.assertEqual(data["last"], demo.AS_OF)
        self.assertEqual(len(data["indices"]), 4)
        self.assertEqual(data["count"], 48)
        self.assertEqual(data["stale"], 0)
        pulse = mood.summarize(list(c.q.values()), c.bars)
        for key, value in data["market"].items():
            self.assertEqual(value, pulse[key])
        self.assertEqual(data["strong"][0]["name"], "有色金属")
        self.assertEqual(data["weak"][0]["leader"], "科大讯飞")
        self.assertTrue(all(r["count"] >= 2 and r["change"] > 0 for r in data["strong"]))
        self.assertTrue(all(r["count"] >= 2 and r["change"] < 0 for r in data["weak"]))
        json.dumps(data, allow_nan=False)

    def test_invalidate_older_book_and_keep_empty_results(self):
        c = self.c
        b = self.book()
        code = b.page()["rows"][0]["code"]
        c.db.watch(code, "黑名单")
        self.assertFalse(brief20.build(c, b)["ready"])
        c.db.watch(code, "")
        q = c.q[code]
        c.q[code] = dict(q, time=DAY + " 15:01:00")
        self.assertFalse(brief20.build(c, b)["ready"])
        c.q[code] = q
        c.config["minScore"] = 100
        self.assertFalse(brief20.build(c, b)["ready"])
        result = brief20.build(c, self.book())
        self.assertTrue(result["ready"])
        self.assertFalse(result["short"] or result["swing"])
        self.assertIn("100", result["pickNote"])

    def test_live_freshness_coverage_and_unavailable_amounts(self):
        c = self.c
        quote, index = c.q[CODE], c.q["sh000300"]
        c.switch("live")
        empty = brief20.build(c)
        self.assertEqual(empty["day"], "")
        self.assertIsNone(empty["market"]["amount"])
        self.assertIsNone(empty["market"]["limitUp"])
        c.q = {
            CODE: dict(quote, amount=0, price=11, prev=10, high=11, low=10, open=10),
            "600000": dict(quote, code="600000", price=9, prev=10, high=10, low=9, open=10, amount=55),
            "600001": dict(quote, code="600001", time="2025-12-16 15:00:00"),
            "600002": dict(quote, code="600002", time=""),
            "600003": dict(quote, code="600003", suspended=True),
            "600004": dict(quote, code="600004", time=DAY + " 18:00:00"),
            "600005": dict(quote, code="600005", source="本地 CSV"),
            "600006": dict(quote, code="600006", prev=None),
            "sh000300": dict(index, time="2025-12-16 15:00:00"),
        }
        result = brief20.build(c)
        self.assertEqual((result["total"], result["count"]), (8, 2))
        self.assertEqual(result["stale"], 3)
        self.assertEqual(sum(result["excluded"].values()), 6)
        self.assertIn("55.00 元", result["summary"])
        self.assertEqual(result["indices"], [])
        market = result["market"]
        self.assertEqual((market["up"], market["flat"], market["down"]), (1, 0, 1))
        self.assertEqual((market["limitUp"], market["limitDown"]), (1, 1))
        self.assertEqual((market["amount"], market["amountCount"]), (55, 1))
        c.q[CODE] = dict(c.q[CODE], name="*ST测试")
        c.q.pop("600000")
        result = brief20.build(c)
        self.assertIsNone(result["market"]["limitDown"])
        self.assertIsNone(result["market"]["amount"])
        self.assertEqual(result["strong"], [])
        self.assertEqual(result["weak"], [])

    def test_intraday_cutoff_and_dated_industry(self):
        c = self.c
        quotes = c.q
        bars = c.bars(CODE)
        c.switch("live")
        c.save_bars(CODE, bars)
        c.q = {
            code: dict(quotes[code], time=DAY + " 10:30:00")
            for code in (CODE, "002230", "600519", "sh000300")
        }
        c.market_info = dict(
            day=DAY,
            all=True,
            classifications={code: dict(sector="同日行业") for code in (CODE, "600519")},
        )
        with patch.object(timing, "now", return_value=datetime.fromisoformat(DAY + " 10:32:00")):
            data = brief20.build(c)
            self.assertEqual(data["phase"], timing.LIVE)
            self.assertEqual(data["strong"][0]["name"], "同日行业")
            self.assertEqual(data["strong"][0]["count"], 2)
            self.assertIn("尚未收定", " ".join(data["notes"]))
            single = brief20.stock(c, CODE)
            self.assertEqual(single["industry"], "同日行业")
            self.assertTrue(single["available"])
            self.assertIsNone(single["best"]["parts"]["市场情绪"])
            self.assertIn("不足 20 只", " ".join(single["gaps"]))
            self.assertIn("盘中", " ".join(single["risks"]))
            c.market_info["day"] = "2025-12-16"
            self.assertFalse(brief20.build(c)["strong"])
            self.assertEqual(brief20.stock(c, CODE)["industry"], "有色金属")
        with patch.object(timing, "now", return_value=datetime.fromisoformat(DAY + " 10:32:01")):
            self.assertFalse(brief20.build(c)["count"])
            self.assertEqual(brief20.stock(c, CODE)["quality"], timing.STALE)

    def test_diagnostic_matches_plan_and_has_no_side_effects(self):
        c = self.c
        account = risk19.Account(c, 0, c.db.connection)
        before = c.db.connection.total_changes
        for code in [CODE, "002230", "600519", "688981"]:
            with self.subTest(code=code):
                expected = plan19._signals(account, code, c.q[code])
                data = brief20.stock(c, code)
                self.assertTrue(data["available"])
                self.assertEqual(data["signals"], expected)
                self.assertEqual(len(data["signals"]), 12)
                self.assertEqual(data["confirmed"], sum(r["status"] == "条件满足" for r in expected))
                self.assertEqual(data["scored"], sum(r["available"] for r in expected))
                self.assertIn("竞价", " ".join(data["gaps"]))
                self.assertEqual(data["day"], DAY)
                self.assertEqual(data["industry"], account.industry(code))
                self.assertTrue(data["trend"])
                self.assertTrue(data["strengths"] or data["risks"])
                metrics = data["metrics"]
                plan = plan19._draft(account, code, "")
                self.assertEqual(plan["strategy"], data["best"]["strategy"])
                self.assertEqual(plan["stop"], metrics["stop"])
                values = c.bars(code)
                self.assertAlmostEqual(metrics["ma20"], sum(b["close"] for b in values[-20:]) / 20)
                self.assertAlmostEqual(
                    metrics["volumeRatio"],
                    values[-1]["volume"] * 5 / sum(b["volume"] for b in values[-6:-1]),
                    places=5,
                )
                json.dumps(data, allow_nan=False)
        self.assertEqual(before, c.db.connection.total_changes)

    def test_blocked_stale_missing_and_malformed(self):
        c = self.c
        for code in ("sh000300", "60001", None, "000001'"):
            with self.assertRaises(ValueError):
                brief20.stock(c, code)
        self.assertFalse(brief20.stock(c, "600099")["available"])
        c.db.watch(CODE, "黑名单")
        blocked = brief20.stock(c, CODE)
        self.assertTrue(blocked["blocked"])
        self.assertIn("黑名单", blocked["summary"])
        self.assertFalse(blocked["signals"])
        q = c.q[CODE]
        c.switch("live")
        for edits, message in [
            (dict(time="2025-12-16 15:00:00"), "过期"),
            (dict(suspended=True), "停牌"),
            (dict(price=float("nan")), "现价"),
            (dict(time="Invalid"), "交易日期"),
            ({}, "60 根"),
        ]:
            c.q[CODE] = dict(q, **edits)
            result = brief20.stock(c, CODE)
            self.assertFalse(result["available"])
            self.assertIsNone(result["best"])
            self.assertEqual(result["confirmed"], 0)
            self.assertIn(message, result["summary"])
            self.assertTrue(result["gaps"])
            json.dumps(result, allow_nan=False)
        self.assertEqual(len(result["signals"]), 12)

    def test_no_lookahead_and_missing_sessions(self):
        c = self.c
        before = brief20.stock(c, CODE)
        c.save_bars(CODE, [dict(c.bars(CODE)[-1], date="2025-12-18", close=1)])
        self.assertEqual(before, brief20.stock(c, CODE))
        db = c.db.connection
        with db:
            db.execute("UPDATE bars SET finalized=0 WHERE code=? AND date='2025-12-16'", (CODE,))
        result = brief20.stock(c, CODE)
        self.assertFalse(result["available"])
        self.assertIsNone(result["metrics"]["ma5"])
        self.assertIn("未确认", result["summary"])
