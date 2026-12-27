import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

from radar.app import core
from radar.backtest import daily_account as paper16
from radar.base import timing
from radar.base.data_access import ReadAccess
from radar.market import capital_flows as funds28
from radar.market import fundamentals as finance28
from radar.portfolio import journal as diary20
from radar.research import reports as reports29

CODES = ["600519", "000001"]
DAYS = ("2025-12-15", "2025-12-16", "2025-12-17", "2025-12-18")


def candle(day, price, **extras):
    return dict(date=day, close=price, low=price, high=price, open=price, volume=100, **extras)


class Reports(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.core = core.Core(tmp.name)
        self.addCleanup(lambda: self.core.db.close())
        clock = patch.object(timing, "now", return_value=datetime(2025, 12, 17, 15, 1))
        self.clock = clock.start()
        self.addCleanup(clock.stop)

    def build(self, kind, **kwargs):
        result = reports29.build(self.core, dict(kind=kind, **kwargs))
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["kind"], kind)
        self.assertTrue(result["sections"])
        ids = [f["id"] for f in result["facts"]]
        self.assertEqual(ids, [f"E{i + 1}" for i in range(len(ids))])
        for f in result["facts"]:
            self.assertTrue(all(isinstance(v, str) and v for v in f.values()))
        for section in result["sections"]:
            for row in section["items"]:
                self.assertIn(row["ref"], ids)
        return result

    def live(self):
        self.core.switch("live")
        for mod in (finance28, funds28):
            mod.setup(self.core.db.connection)

    def test_demo_worker_read_only_and_comparison(self):
        self.clock.return_value = datetime(2025, 12, 20)
        dbpath = (self.core.home / "demo.sqlite3").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(dbpath, uri=True)) as db:
            db.row_factory = sqlite3.Row
            worker = SimpleNamespace(mode="demo", db=ReadAccess(db), q=self.core.q)
            for kind in ("before", "after", "risk", "stock", "diary", "compare"):
                report = reports29.build(worker, dict(kind=kind, code=CODES[0], codes=CODES))
                self.assertIn("演示", report["subtitle"])
                self.assertTrue(0 < len(report["facts"]) <= 80)
                self.assertEqual(db.total_changes, 0)
            table = report["comparison"]
            self.assertEqual(len(table["columns"]), 3)
            self.assertTrue(all(len(row) == 3 for row in table["rows"]))
            labels = {row[0] for row in table["rows"]}
            self.assertTrue({"20日涨跌", "20日最大回撤", "主力净流入", "PE(TTM)", "ROE"} <= labels)
        facts = {f["label"]: f for f in self.build("stock", code=CODES[0])["facts"]}
        self.assertEqual(facts["财务质量"]["day"], "2025-10-25")
        self.assertEqual(facts["业绩预告"]["day"], "2025-12-10")
        self.assertEqual(facts["收盘价"]["value"], "1,436.25 元")
        self.assertEqual(facts["单日涨跌"]["value"], "+1.23%")

    def test_premarket_intraday_unconfirmed_and_future(self):
        self.live()
        self.core.save_bars(CODES[0], [candle(d, p) for d, p in zip(DAYS, (10, 11, 12, 99))])
        self.core.save_bars(CODES[1], [candle(DAYS[2], 8888, finalized=False)])
        self.core.q[CODES[0]] = dict(name="未来简称", price=9999, time=DAYS[2] + " 15:00:00")
        before = self.build("before")
        self.assertEqual(before["day"], DAYS[1])
        self.assertNotIn("未来简称", str(before))
        self.assertIn("1 / 1 只", str(before))
        self.assertNotIn("8888", str(before))
        self.assertEqual(self.build("after")["day"], DAYS[2])
        self.clock.return_value = datetime(2025, 12, 17, 14, 59)
        self.assertEqual(self.build("after")["day"], DAYS[1])
        self.assertEqual(self.build("stock", code=CODES[0])["day"], DAYS[1])
        self.assertFalse(self.build("stock", code=CODES[1])["day"])

    def test_nonadjacent_stocks_and_late_financials(self):
        self.live()
        self.core.save_bars(CODES[0], [candle(DAYS[0], 10), candle(DAYS[2], 12)])
        self.core.save_bars(CODES[1], [candle(DAYS[1], 11)])
        late = {
            "公告日": DAYS[3],
            "报告期": "2025-09-30",
            "ROE": "9999%",
            "股东公告日": DAYS[1],
            "股东人数": "700户",
        }
        with patch.object(finance28, "evidence", return_value=late):
            data = self.build("compare", codes=CODES)
        self.assertNotIn("9999", str(data))
        self.assertIn("700户", str(data))
        rows = {b[0]: b[1:] for b in data["comparison"]["rows"]}
        self.assertEqual(rows["收盘价"], ["12.00 元", "—"])
        self.assertNotIn("单日涨跌", rows)
        self.assertNotIn("涨跌分布", str(self.build("after")))

    def test_risk_no_partial_totals(self):
        data = self.build("risk")
        self.assertIn("233,565.00 元", str(data))
        self.assertIn("61.49%", str(data))
        self.assertIn("11,678.25 元", str(data))
        self.core.db.position("600123", 12, 100)
        data = self.build("risk")
        self.assertIn("600123", str(data["warnings"]))
        self.assertNotIn("持仓市值", [f["label"] for f in data["facts"]])

    def test_diary_manual_privacy_and_evidence(self):
        private = "隐私标记"
        for p, dev in ((11, ""), (9, "追涨")):
            entry = dict(
                code=CODES[0],
                name=private,
                qty=100,
                strategy=private,
                note=private,
                tags=[private],
                buyDate=DAYS[0],
                sellDate=DAYS[1],
                buyPrice=10,
                sellPrice=p,
                buyFees=5,
                sellFees=6,
                deviation=dev,
            )
            diary20.request(self.core, "saveDiary20", dict(entry=entry))
        data = self.build("diary")
        self.assertNotIn(private, str(data))
        self.assertIn("-22.00 元", str(data))
        self.assertIn("-111.00 元", str(data))
        self.assertIn("1 / 2 笔已标注", str(data))
        self.assertIn("追涨", str(data))
        self.assertNotIn("无计划交易", str(data))
        self.live()
        self.assertNotIn("追涨", str(self.build("diary")))

    def test_diary_only_realized_partial_sale_and_book_check(self):
        db = self.core.db.connection

        def paper(op, **x):
            return paper16.request(db, "demo", op, x, today=DAYS[2])

        self.core.save_bars(CODES[1], [candle(d, p) for d, p in zip(DAYS, (10, 10.1, 10.2))])
        paper("openPaper16", name="私有账户", start=DAYS[0], capital=100000)
        paper("orderPaper16", account=1, code=CODES[1], qty=200, side="buy")
        paper("stepPaper16", account=1, days=1)
        self.assertFalse(self.build("diary")["day"])
        paper("orderPaper16", account=1, code=CODES[1], qty=100, side="sell")
        sale = paper("stepPaper16", account=1, days=1)
        diary20.request(
            self.core,
            "saveDiary20",
            dict(account=1, entry=dict(id=2, note="私有笔记", deviation="过早卖出")),
        )
        data = self.build("diary")
        self.assertEqual(data["day"], DAYS[2])
        self.assertIn(f"{sale['summary']['realized']:.2f} 元", str(data))
        self.assertIn("过早卖出", str(data))
        self.assertNotIn("私有", str(data))
        db.execute("UPDATE paper16_daily SET fees=fees+1 WHERE day=?", (DAYS[2],))
        self.assertFalse(self.build("diary")["day"])
        self.assertTrue(db.in_transaction)

    def test_invalid_arguments_and_empty(self):
        self.live()
        for kind in ("before", "after", "risk", "diary", "stock", "compare"):
            self.assertFalse(self.build(kind, code=CODES[0], codes=CODES)["day"])
        for codes in ([], ["000001"], ["000001"] * 2, CODES * 3, ["600519", "00000０"], "600519", None):
            with self.assertRaises(ValueError):
                self.build("compare", codes=codes)
        with self.assertRaises(ValueError):
            self.build("stock", code="sh000001")
        with self.assertRaises(ValueError):
            self.build("other")
