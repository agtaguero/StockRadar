"""Cross-component tests, using synthetic data and temporary files only."""

import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from radar.app.core import Core
from radar.base.timing import fresh
from radar.market.daily_csv import read_csv
from radar.strategy.classic import candidates


class Workflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.core = Core(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.core.db.close()
        cls.tmp.cleanup()

    def tearDown(self):
        self.core.switch("demo")

    def test_isolated_reopen(self):
        state = self.core.state(True)
        self.assertEqual(len(state["indices"]), 4)
        self.assertEqual(len(state["picks"]), 10)
        self.assertTrue(any(r["returns"]["20"] is not None for r in state["records"]))
        self.core.switch("live")
        self.assertFalse(self.core.state()["positions"])
        self.core.switch("demo")
        self.assertEqual(state["records"], self.core.state(True)["records"])

    def test_freshness_boundary(self):
        t = datetime(2026, 12, 11, 10, 0)

        def test(t, offset):
            return fresh(dict(time=str(t - timedelta(seconds=offset))), t)

        self.assertTrue(test(t, 120))
        self.assertFalse(test(t, 121))
        self.assertFalse(test(t, -30))
        self.assertFalse(test(t + timedelta(hours=2), 5))
        self.assertFalse(test(t + timedelta(days=1), 5))
        self.assertFalse(fresh(dict(time=""), t))

    def test_screen(self):
        signals = self.core.state()["signals"]
        self.assertFalse(candidates(signals, dict(minScore=101)))
        self.assertNotIn("风险升高", {s["status"] for s in candidates(signals, dict(minScore=50))})
        first = self.core.state()["picks"][0]
        watch = next(
            (w for w in self.core.state()["watch"] if w["code"] == first["code"]),
            dict(code=first["code"], group=""),
        )
        self.core.mutate("watch", dict(code=first["code"], group="黑名单"))
        self.assertNotIn(first["code"], [s["code"] for s in self.core.state()["signals"]])
        self.core.mutate("watch", watch)

    def test_quote_cooldown_and_late_data(self):
        q = self.core.q["600519"].copy()
        self.core.switch("live")
        q.update(source="测试", time="2026-12-11 09:57:00")
        self.core.db.rule(q["code"], "above", 1)
        with patch("radar.app.core.now", return_value=datetime(2026, 12, 11, 10)):
            self.assertEqual(self.core.accept([q]), [])
            tick = {**q, "time": "2026-12-11 09:59:59"}
            self.assertEqual(len(self.core.accept([tick])), 1)
            self.assertEqual(self.core.accept([{**tick, "price": 1}, q]), [])
            self.assertEqual(self.core.q["600519"]["price"], q["price"])
            self.assertEqual(self.core.q["600519"]["time"], tick["time"])

    def test_csv(self):
        self.core.switch("live")
        p = Path(self.tmp.name) / "share.csv"
        valid = "code,name,date,open,high,low,close,volume\n000001,平安银行,2025-06-16,9,11,9,10,100\n000001,平安银行,2025-06-17,10,13,10,12,1000\n"
        p.write_text(valid)
        self.core.import_daily(p)
        self.assertEqual(len(self.core.bars("000001")), 2)
        self.assertEqual(self.core.q["000001"]["prev"], 10)
        self.assertEqual(self.core.q["000001"]["initials"], "payh")
        p.write_text(valid.replace("12,1000", "14,1000"))
        with self.assertRaises(ValueError):
            read_csv(p)
        self.assertEqual(self.core.q["000001"]["price"], 12)
