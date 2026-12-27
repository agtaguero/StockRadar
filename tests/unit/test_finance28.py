"""Financial records, comparison universes, stale/cancelled replies and missing data."""

import json
import sqlite3
from datetime import datetime
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from radar.market import fundamentals as f
from radar.market import quotes as feeds
from radar.market import statements as src


class Finance28(TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        self.core = SimpleNamespace(mode="live", db=SimpleNamespace(connection=db), q={})
        f.setup(db)
        f.setup(self.core.db)
        fixed = patch("radar.base.timing.now", return_value=datetime(2025, 12, 17, 16, 0))
        fixed.start()
        self.addCleanup(fixed.stop)

    def put(self, kind, *lines):
        text = "\n".join([",".join(src.header(kind)), *lines])
        return f.request(self.core, "financeImport28", dict(csv=text, kind=kind))

    def view(self):
        return f.request(self.core, "finance28", dict(code="600519"))

    def test_read_only_and_mode(self):
        self.core.db.connection.execute("PRAGMA query_only=1")
        with patch("radar.market.quotes.urlopen", side_effect=AssertionError("network")):
            self.assertEqual(f.evidence(self.core, "sh000001"), {})
            self.assertIsNone(f.evidence(self.core, "600519")["PE(TTM)"])
            self.assertEqual(self.view()["checked"], 0)
            self.core.mode = "demo"
            v = self.view()
            self.assertEqual(v["peers"]["pe"]["n"], 3)
            self.assertEqual(v["metrics"]["marginChange"], -3.3)
            self.assertEqual(f.evidence(self.core, "600519")["来源"], "本地合成")
            m = f.metrics(self.core, ["600519", "000001", "000858", "920001"])
            self.assertEqual(len(m), 3)
            self.assertEqual(m["600519"], v["metrics"])
            with self.assertRaises(ValueError):
                f.Desk(SimpleNamespace(core=self.core, jobs={})).request(
                    "financeRefresh28", {"code": "600519"}
                )
            with self.assertRaises(ValueError):
                self.put("report", "")
            json.dumps(v, allow_nan=False)

    def test_exact_comparisons_and_risk(self):
        base = "600519,样例,"
        self.put(
            "report",
            base + "2025-09-30,2025-10-26,三季报,-1,-10,-20,70,-500000000,25",
            base + "2025-06-30,2025-08-25,中报,3,4,14,70,0,36",
        )
        self.assertIsNone(self.view()["metrics"]["marginChange"])
        self.put("report", base + "2024-09-30,2024-10-25,三季报,0,0,0,66,12,28")
        self.put(
            "holders", base + "2025-09-30,2025-10-25,三季报,110", base + "2025-06-30,2025-08-25,中报,100"
        )
        self.put("institution", base + "2025-09-30,,公开汇总,0", base + "2025-06-30,,公开汇总,1.1")
        self.put("forecast", base + '2025-09-30,2025-09-22,公告,"预计,净利润下降"')
        v = self.view()
        self.assertEqual(v["checked"], 6)
        self.assertEqual(len(v["alerts"]), 6)
        self.assertEqual(v["metrics"]["marginChange"], -3)
        self.assertEqual(v["metrics"]["holderChange"], 10)
        self.assertEqual(v["metrics"]["institutionChange"], -1.1)
        self.assertTrue(v["historical"])
        data = f.evidence(self.core, "600519")
        self.assertIsNone(data["机构公告日"])
        self.assertEqual(data["经营现金流"], "-5.00亿元")
        self.assertTrue(data["业绩预告"].startswith("历史预告"))
        self.put("forecast", base + "2025-12-31,2025-12-11,公告,预计扭亏")
        self.assertFalse(self.view()["historical"])
        self.put("report", base + "2025-09-30,2025-10-25,旧公告,8,,,,,")
        self.assertEqual(self.view()["metrics"]["roe"], -1)

    def test_peers_are_positive_and_same_day_same_source(self):
        self.put(
            "value",
            "600519,甲,2025-12-17,样例,11,2,银行",
            "000001,乙,2025-12-17,样例,10,0,银行",
            "600036,丙,2025-12-17,样例,20,4,银行",
            "601398,丁,2025-12-17,样例,-10,,银行",
            "600000,戊,2025-12-16,样例,20,4,银行",
            "601166,己,2025-12-17,其他,22,3,银行",
            "000858,庚,2025-12-17,样例,30,3,食品",
        )
        peers = self.view()["peers"]
        self.assertEqual(peers["count"], 3)
        self.assertEqual(peers["pe"], dict(median=15, n=2))
        self.assertEqual(peers["pb"], dict(median=4, n=1))

    def test_atomic_input_validation(self):
        row = "600519,公司,2025-09-30,2025-10-12,样例,9"
        for bad in (
            row,
            row.replace("600519", "sh000001"),
            row.replace("10-12", "07-01"),
            row.replace("10-12", "12-31"),
            row.replace("10-12", "02-31"),
            row[:-1] + "0",
            row[:-1] + "1.1",
            row[:-1] + "nan",
            row[:-1] + "inf",
            row[:-1] + "-1",
        ):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "第 3 行"):
                self.put("holders", row.replace("600519", "000858") if bad != row else row, bad)
        self.assertEqual(self.view()["groups"]["holders"], [])
        with self.assertRaises(ValueError):
            self.put("institution", row[:-1] + "100.1")
        with self.assertRaises(ValueError):
            self.put("value", "600519,公司,2025-12-14,样例,1,2,银行")

    def test_fetch_matches_code_and_announcement(self):
        stock = dict(SECURITY_CODE="600519", SECURITY_NAME_ABBR="公司", REPORT_DATE="2025-09-30")
        report = dict(stock, CURRENCY="CNY", NOTICE_DATE="2025-10-22", NETCASH_OPERATE_PK=0, ROEJQ=11)
        v = dict(stock, BOARD_NAME="行业", BOARD_CODE="123", TRADE_DATE="2025-12-17", PE_TTM=5)
        other = dict(v, SECURITY_CODE="000858")

        def answer(rows):
            return json.dumps(dict(success=True, result=dict(data=rows)))

        payloads = [
            answer(
                [
                    report,
                    dict(report, NOTICE_DATE="2025-12-22", ROEJQ=0),
                    dict(report, SECURITY_CODE="000858"),
                ]
            ),
            answer([v]),
            "bad json",
            answer(
                [
                    dict(stock, ORG_TYPE="00", FREESHARES_RATIO=5),
                    dict(stock, ORG_TYPE="01", FREESHARES_RATIO=9),
                ]
            ),
            answer([]),
            answer([v, other, dict(other, SECURITY_CODE="000568", BOARD_NAME="错行业")]),
        ]
        token = Mock()
        token.wait.return_value = token.is_set.return_value = False
        with patch("radar.market.quotes.get_text", side_effect=payloads):
            result = src.fetch("600519", token, Mock())
        self.assertEqual(len(result["partial"]), 2)
        self.assertEqual(f._save(self.core.db.connection, result["rows"]), 4)
        v = self.view()
        self.assertEqual(v["metrics"]["institution"], 5)
        self.assertEqual(v["metrics"]["roe"], 11)
        self.assertEqual(v["metrics"]["cashflow"], 0)
        self.assertEqual(v["peers"]["count"], 1)
        with (
            patch("radar.market.quotes.get_text", side_effect=feeds.FeedError("HTTP 429")) as get,
            self.assertRaises(feeds.FeedError),
        ):
            src.fetch("600519", token, Mock())
        get.assert_called_once()
        self.assertEqual(self.view()["metrics"], v["metrics"])

    def test_cancel_and_mode_race(self):
        b = SimpleNamespace(core=self.core, jobs={}, hub=Mock(), send=Mock())
        desk = f.Desk(b)
        row = "600519,公司,2025-09-30,2025-10-12,样例,9"
        result = dict(
            rows=src.parse_csv("holders", ",".join(src.header("holders")) + "\n" + row), partial=[]
        )
        for action in ("cancel", "mode", "complete"):
            desk.request("financeRefresh28", dict(code="600519"))
            token = b.jobs[f.JOB] = Event()
            desk.receive(f.JOB, "done", result, Event())
            self.assertIn(f.JOB, b.jobs)
            if action == "cancel":
                desk.request("financeStop28", {})
            elif action == "mode":
                desk.owner = None
            desk.receive(f.JOB, "done", result, token)
            self.assertNotIn(f.JOB, b.jobs)
            self.assertEqual(self.view()["metrics"]["holders"], 9 if action == "complete" else None)
