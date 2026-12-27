"""Offline checks of dated, instrument-bound cash flows and disclosed balances."""

import tempfile
import unittest
from datetime import datetime
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.app.core import Core
from radar.market import capital_flows as funds
from radar.market import flow_reports as source
from radar.market import quotes as feeds


class Funds(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.c = Core(home.name)
        self.addCleanup(lambda: self.c.db.close())
        self.c.switch("live")

    def get(self, kind="stock", **kwargs):
        return funds.request(self.c, "funds28", dict(kind=kind, **kwargs))

    def load(self, kind, *lines):
        return funds.request(
            self.c, "importFunds28", dict(kind=kind, text="\n".join([self.get(kind)["header"], *lines]))
        )

    def test_demo_and_evidence_are_offline(self):
        with patch.object(source, "_read", side_effect=AssertionError("network")):
            self.c.switch("demo")
            for kind in source.FIELDS:
                self.assertEqual(self.get(kind)["rows"][0]["source"], funds.SAMPLE)
            self.assertEqual(funds.evidence(self.c, "600519")["连续流入"], "4个交易日")
            self.assertEqual(len(self.get("sector")["boards"]), 6)
            self.assertEqual(funds.batch(self.c, ["600519", "000001"])["600519"]["streak"], 4)
            with self.assertRaises(ValueError):
                self.load("stock", "2025-12-16,600519,测试,10,6,4,测试来源")
            self.c.switch("live")
            self.assertIsNone(funds.evidence(self.c, "600519")["连续流入"])
            self.assertFalse(self.get()["rows"])

    def test_streak_break_and_precedence(self):
        self.load(
            "stock",
            "2025-12-11,600519,甲,100,50,50,原始表",
            "2025-12-15,600519,甲,3,2,1,原始表",
            "2025-12-16,600519,甲,4,1,3,原始表",
            "2025-12-17,600519,甲,-2,-1,-1,原始表",
        )
        self.assertEqual(self.get()["rows"][0]["streak"], 0)
        row = self.get(day="2025-12-16")["rows"][0]
        self.assertEqual(row["streak"], 2)
        self.assertTrue(row["floor"])
        self.assertIsNone(row["net5"])
        data = source.record("stock", "600519", "甲", "2025-12-17", [5, 1, 4], "网络")
        self.assertEqual(funds._save(self.c.db.connection, [data], False), 0)
        self.c.switch("live")
        self.assertEqual(funds.batch(self.c, ["600519"])["600519"]["main"], -2)
        self.assertEqual(funds.evidence(self.c, "600519")["主力净流入"], "-2元")

    def test_atomic_input(self):
        line = "2025-12-16,600519,甲,1,1,0,导入"
        for invalid in [
            line,
            line.replace(",1,", ",NaN,"),
            line.replace("2025", "2099"),
            line.replace("-16", "-13"),
            line.replace("600519", "510300"),
            line + ",",
            line[:-2],
        ]:
            with self.assertRaisesRegex(ValueError, "第 3 行"):
                self.load("stock", line, invalid)
            self.assertEqual(self.get()["rows"], [])
        with self.assertRaises(ValueError):
            self.load("margin", "2025-12-16,600519,甲,-1,2,来源")

    def test_turnover_requires_real_amount_and_full_window(self):
        self.load(
            "amount",
            *[f"2025-12-{d},600519,甲,100,已成交" for d in ("09", "10", "11", "12", "15")],
            "2025-12-16,600519,甲,150,已成交",
        )
        a, b, *_ = self.get("amount")["rows"]
        self.assertEqual((a["mean"], a["ratio"], a["signal"]), (100, 1.5, "放量"))
        self.assertIsNone(b["mean"])
        self.assertIsNone(funds.evidence(self.c, "600519")["主力净流入"])
        self.c.save_bars(
            "600519",
            [
                dict(
                    date="2025-12-17",
                    open=4,
                    high=5,
                    low=4,
                    close=5,
                    volume=300,
                    amount=400,
                    finalized=False,
                )
            ],
        )
        self.assertEqual(self.get("amount")["rows"][0]["day"], "2025-12-16")

    def test_distinct_events_margin_and_sector(self):
        self.load(
            "dragon",
            "2025-12-16,600519,甲,300,250,日榜,样本",
            "2025-12-16,600519,甲,200,300,三日榜,样本",
        )
        self.assertEqual({r["net"] for r in self.get("dragon")["rows"]}, {50, -100})
        self.assertIsNone(funds.evidence(self.c, "600519")["龙虎榜净买入"])
        self.load("margin", "2025-12-12,600519,甲,200,80,样本", "2025-12-15,600519,甲,180,90,样本")
        m = self.get("margin")["rows"][0]
        self.assertEqual((m["df"], m["ds"]), (-20, 10))
        self.load(
            "sector",
            "2025-12-11,BK0420,甲,-500,样本",
            "2025-12-15,BK0420,甲,-300,样本",
            "2025-12-12,BK0428,乙,-50,样本",
            "2025-12-15,BK0428,乙,-15,样本",
        )
        a, b = self.get("sector")["boards"]
        self.assertEqual(a["change"], 35)
        self.assertIsNone(b["change"])

    def test_shares_separate_from_trading(self):
        self.load(
            "shares", "2025-12-12,510300,基金,50000,2.00,样本", "2025-12-15,510300,基金,48000,2.03,样本"
        )
        self.assertEqual(self.get("shares")["rows"][0]["estimate"], -4060)
        self.assertFalse(self.get("etf")["rows"])

    def test_cancel_and_old_owner(self):
        bridge = SimpleNamespace(core=self.c, jobs={}, send=Mock(), hub=Mock())
        desk = funds.Desk(bridge)
        for switch in (True, False):
            desk.request("refreshFunds28", {})
            token = Event()
            bridge.jobs[funds.JOB] = token
            if switch:
                self.c.switch("live")
            else:
                desk.request("stopFunds28", {})
            data = [source.record("stock", "600519", "甲", "2025-12-12", [50, 20, 30], "来源")]
            desk.receive(funds.JOB, "done", (data, ""), token)
            self.assertFalse(self.get()["rows"])


class Sources(unittest.TestCase):
    def test_market_and_mapping(self):
        data = dict(
            code="600519",
            market=1,
            name="甲",
            klines=["2025-12-12,30,-4,-26,20,10", "2025-12-15,-8,1,7,2,-10"],
        )
        with patch.object(source, "_read", return_value=dict(rc=0, data=data)):
            rows, msg = source.fetch("stock", "600519", "2025-12-12", Event(), Mock())
            self.assertEqual(msg, "")
            self.assertEqual(len(rows), 1)
            self.assertEqual((rows[0]["main"], rows[0]["big"], rows[0]["super"]), (30, 20, 10))
            self.assertFalse(source.fetch("stock", "000001", "2025-12-15", Event(), Mock())[0])
        with patch.object(source, "_read", side_effect=feeds.FeedError("HTTP 429")) as fetch:
            self.assertFalse(source.fetch("sector", "BK0420", "2025-12-12", Event(), Mock())[0])
            fetch.assert_called_once()

    def test_one_dated_close_supplements_unavailable_turnover(self):
        q = dict(
            name="甲",
            code="600519",
            time="2025-12-12 15:00:01",
            volume=1200,
            amount=34500,
            source="腾讯证券",
        )
        with (
            patch.object(source, "_read", side_effect=feeds.FeedError("HTTP 503")),
            patch.object(feeds, "quote_page", return_value={"sh600519": q}),
        ):
            rows, note = source.fetch("amount", "600519", "2025-12-12", Event(), Mock())
            self.assertEqual(rows[0]["amount"], 34500)
            self.assertIn("503", note)
            q["time"] = "2025-12-12 14:58:00"
            self.assertFalse(source.fetch("amount", "600519", "2025-12-12", Event(), Mock())[0])

    def test_matching_units(self):
        payload = dict(ErrCode=0, Data=dict(LSJZList=[dict(FSRQ="2025-12-15", DWJZ="3.10")]))
        sample = dict(SEC_CODE="510300", SEC_NAME="300ETF", STAT_DATE="2025-12-15", TOT_VOL="12.34")
        token = Mock()
        token.wait.return_value = token.is_set.return_value = False
        with patch.object(source, "_read", side_effect=[payload, dict(result=[sample])]):
            rows, msg = source.fetch("shares", "510300", "2025-12-15", token, Mock())
            self.assertEqual(msg, "")
            self.assertEqual(rows[0]["shares"], 123400)
        with patch.object(source.timing, "now", return_value=datetime(2025, 12, 15, 14)):
            self.assertEqual(source.closed(), "2025-12-12")
