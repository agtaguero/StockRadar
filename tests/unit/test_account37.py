"""Replay real-format synthetic statements without any investor data."""

import csv
import tempfile
import unittest
from datetime import date, datetime, time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from radar.app import core
from radar.portfolio import account as a
from radar.portfolio import broker_statements as f
from radar.portfolio import cash_ledger as l
from radar.portfolio import plans as plan19

C = "600036"
T = datetime(2026, 12, 11, 16)
D = "2026-12-07"
E = "2026-12-08"
F = "2026-12-09"
G = "2026-12-10"


def row(side, date=D, qty=100, price=10, amount=None, fee=None, **kw):
    return f.normalize(
        dict(date=date, side=side, qty=qty, price=price, amount=amount, fee=fee, code=C, **kw), T
    )


class Reader(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_chinese_csv(self):
        p = self.folder / "sample.csv"
        with p.open("w", encoding="gb18030", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerows(
                [
                    ["券商交割单"],
                    [
                        "发生日期",
                        "成交时间",
                        "证券代码",
                        "操作",
                        "成交数量（股）",
                        "成交均价",
                        "佣金",
                        "印花税",
                        "过户费",
                        "发生金额",
                        "成交编号",
                    ],
                    [20261207, 93009, 1, "证券卖出", -100, 10, 5, 0.5, 0.01, "994.49", "31415"],
                ]
            )
        mapping, items = f.file_rows(p)
        self.assertEqual(mapping["date"], "发生日期")
        r = f.normalize(items[0][1], T)
        self.assertEqual((r["code"], r["time"], r["qty"], r["fee"]), ("000001", "09:30:09", 100, 551))
        self.assertEqual(items[0][0], 3)

    def test_xlsx_dates_and_formula_rejected(self):
        import openpyxl

        book = openpyxl.Workbook()
        p = self.folder / "input.xlsx"
        sheet = book.active
        sheet.append(["成交日期", "成交时间", "股票代码", "买卖方向", "股数", "成交价", "发生金额"])
        sheet.append([date.fromisoformat(D), time(9, 35, 5), 1, "买入", 200, 5, -1005.20])
        book.save(p)
        r = f.normalize(f.file_rows(p)[1][0][1], T)
        self.assertEqual(r["fee"], 520)
        self.assertEqual(r["parts"]["implied"], 520)
        self.assertEqual(r["time"], "09:35:05")
        sheet["G2"] = "=2*2"
        book.save(p)
        with self.assertRaisesRegex(ValueError, "公式"):
            f.file_rows(p)
        book.close()

    def test_xls(self):
        try:
            import xlwt
        except ImportError:
            self.skipTest("仅生成旧版工作簿时使用 xlwt")
        path = self.folder / "synthetic.xls"
        book = xlwt.Workbook()
        sheet = book.add_sheet("合成交割")
        for i, record in enumerate(a.sample()):
            for j, value in enumerate(record):
                if value != "":
                    sheet.write(i, j, value)
        book.save(str(path))
        self.assertEqual(len(f.file_rows(path)[1]), 10)

    def test_unusable_columns_and_amount(self):
        with self.assertRaisesRegex(ValueError, "多个列名"):
            f.mapped([["日期", "成交日期", "买卖方向"]])
        with self.assertRaises(ValueError):
            f.mapped([["日期", "时间"]])
        for kwargs in [
            dict(price=-3),
            dict(gross="200"),
            dict(gross=1000, amount=990, fee=3),
            dict(qty=0.5),
            dict(date="2026-12-12"),
        ]:
            with self.assertRaises(ValueError):
                row("buy", **kwargs)

    def test_sample_and_wrong_file(self):
        out = self.folder / "out.csv"
        a.template(self.folder / "profile", out)
        self.assertEqual(len(f.file_rows(out)[1]), 10)
        with self.assertRaises(ValueError):
            a.template(self.folder / "profile", out)
        fake = self.folder / "invalid.xlsx"
        fake.write_text("broken")
        with self.assertRaises(ValueError):
            f.file_rows(fake)


class Accounting(unittest.TestCase):
    def test_exact_cost_and_fees(self):
        rows = [
            row("deposit", amount=10000),
            row("buy", fee=5),
            row("buy", D, 100, 11, fee=5),
            row("sell", E, 100, 12, fee=6),
            row("sell", F, 100, 10, fee=6),
        ]
        result = l.calculate(rows, F, {C: {D: 11, E: 12}})
        state = result["summary"]
        self.assertEqual(state["realized"], 78)
        self.assertEqual(state["cash"], 10078)
        self.assertEqual(state["fees"], 22)
        self.assertEqual(result["entries"][1]["cost"], 10.55)
        self.assertEqual(state["net"], 0.78)
        self.assertEqual(result["reports"]["month"][0]["pnl"], 78)
        self.assertEqual(state["drawdown"], round((1 - 10078 / 10284) * 100, 5))

    def test_funds_and_bonus(self):
        rows = [
            row("deposit", amount=5000),
            row("opening", qty=200, price=10),
            row("bonus", E, qty=200),
            row("dividend", E, amount=100),
            row("tax", E, amount=8),
            row("withdraw", E, amount=500),
            row("sell", F, 400, 5, fee=10),
        ]
        r = l.calculate(rows, F, {C: {D: 10, E: 5}})
        self.assertEqual(r["summary"]["realized"], 82)
        self.assertEqual(r["summary"]["pnl"], 82)
        self.assertEqual(r["summary"]["cash"], 6582)
        self.assertAlmostEqual(r["curve"][1]["daily"], 100 * 92 / 7000, 5)

    def test_no_invented_zero(self):
        rows = [row("deposit", amount=2000), row("buy", fee=0), row("deposit", E, amount=1000)]
        r = l.calculate(rows, G, {C: {D: 10, F: 12, G: 13}})
        self.assertEqual(r["summary"]["gaps"], 1)
        self.assertEqual(r["summary"]["pnl"], 300)
        self.assertIsNone(r["curve"][1]["nav"])
        self.assertIsNone(r["reports"]["quarter"][0]["returnPct"])
        self.assertEqual(r["curve"][2]["nav"], 1)
        self.assertAlmostEqual(r["summary"]["net"], 3.125)

    def test_cannot_oversell_or_borrow(self):
        base = [row("deposit", amount=2000), row("buy")]
        for tx, why in [
            (row("sell"), "T\\+1"),
            (row("sell", E, 200), "超卖"),
            (row("withdraw", E, amount=1600), "现金不足"),
        ]:
            with self.assertRaisesRegex(ValueError, why):
                l.validate(base + [tx])

    def test_repeated_drained_account(self):
        rows = [
            row("deposit", amount=100),
            row("withdraw", E, amount=100),
            row("deposit", F, amount=200),
        ]
        r = l.calculate(rows, F, {})
        self.assertEqual(r["summary"]["net"], 0)
        self.assertEqual(r["summary"]["pnl"], 0)


class Posting(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.c = core.Core(temp.name)
        self.addCleanup(lambda: self.c.db.close())
        self.d = a.Desk(SimpleNamespace(core=self.c))

    def test_demo_duplicate_revoke_and_isolation(self):
        wallet = self.c.state()["positions"]
        page = self.d.request("sample37", {})
        self.assertEqual(page["errors"], [])
        with self.assertRaises(ValueError):
            self.d.request("commit37", dict(token=page["token"]))
        data = self.d.request("commit37", dict(token=page["token"], confirm=True))
        self.assertEqual(data["summary"]["equity"], 151432.32)
        self.assertEqual(data["summary"]["realized"], 591.42)
        self.assertEqual(self.c.state()["positions"], wallet)
        self.assertEqual(len(self.d.request("sample37", {})["ignored"]), 10)
        self.c.switch("live")
        self.assertEqual(a.entries(self.c.db.connection), [])
        with self.assertRaises(ValueError):
            self.d.request("sample37", {})
        self.c.switch("demo")
        self.assertEqual(a.codes(self.c.db.connection), {"002463"})
        a.undo(self.c, dict(id=1, confirm=True))
        self.assertFalse(a.entries(self.c.db.connection))
        self.assertEqual(len(self.d.request("sample37", {})["rows"]), 10)

    def test_strict_before_and_no_backward_link(self):
        self.c.switch("live")
        plan = plan19.request(self.c, "draft19", dict(code=C, strategy="自定义"))["plan"]
        plan.update(
            entry=10,
            zoneLow=9.9,
            zoneHigh=10.3,
            stop=9,
            target=12,
            days=5,
            confirm="自定义",
            risks="观察",
        )
        with patch("radar.base.timing.now", return_value=datetime(2026, 12, 7, 9)):
            plan19.request(self.c, "savePlan19", dict(plan=plan))
            p = a.summary(self.c)["plans"][0]
            with self.assertRaises(ValueError):
                a.seal(self.c, dict(id=p["id"], digest="old"))
            a.seal(self.c, p)
        db = self.c.db.connection
        records = a.locks(db)
        self.assertIsNone(a._link(row("buy"), records))
        self.assertIsNone(a._link(row("buy", time="09:00"), records))
        self.assertEqual(a._link(row("buy", time="09:01"), records)["entry"], 10)
        plan19.request(self.c, "deletePlan19", dict(id=p["id"]))
        self.assertEqual(a._link(row("buy", E), a.locks(db))["entry"], 10)

    def test_unknown_fee_duplicate_and_stale_preview(self):
        self.c.switch("live")
        items = [
            (1, dict(date=D, side="deposit", amount=5000)),
            (2, dict(date=E, side="buy", code=C, qty=100, price=10)),
        ]
        items.append((3, items[1][1]))
        page, stage = a.preview(self.c, {}, items, "CSV")
        self.assertEqual(page["unknown"], 2)
        x = dict(token=page["token"], confirm=True)
        with self.assertRaises(ValueError):
            a.commit(self.c, stage, x)
        a.commit(self.c, stage, dict(x, acceptUnknown=True))
        self.assertEqual(a.preview(self.c, {}, items, "CSV")[0]["ignored"], [1, 2, 3])
        with self.assertRaises(ValueError):
            a.commit(self.c, stage, dict(x, acceptUnknown=True))
        self.assertEqual(len(a.entries(self.c.db.connection)), 3)

    def test_conflicting_identifiers_atomic(self):
        items = [
            (2, dict(date="2025-12-08", side="deposit", amount=5000, ref="a")),
            (3, dict(date="2025-12-08", side="deposit", amount=5001, ref="a")),
        ]
        p, s = a.preview(self.c, {}, items, "CSV")
        self.assertEqual(p["errors"][0]["line"], 3)
        with self.assertRaises(ValueError):
            a.commit(self.c, s, dict(token=p["token"], confirm=True))
        self.assertFalse(a.entries(self.c.db.connection))
