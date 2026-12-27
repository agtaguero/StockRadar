import csv
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from radar.app import core
from radar.backtest import daily_account as paper16
from radar.portfolio import journal as diary20
from radar.portfolio import plans as plan19
from tests.support.file_permissions45 import assert_private

CODE = "000001"
DAYS = ("2025-11-26", "2025-11-27", "2025-11-28", "2025-12-01", "2025-12-02", "2025-12-03")


class Diary(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.core = core.Core(tmp.name)
        self.addCleanup(lambda: self.core.db.close())
        self.db = self.core.db.connection
        diary20.setup(self.db)
        clock = patch.object(diary20.timing, "now", return_value=datetime(2025, 12, 6, 10, 0))
        clock.start()
        self.addCleanup(clock.stop)

    def call(self, op="diary20", **x):
        data = diary20.request(self.core, op, x)
        json.dumps(data, allow_nan=False)
        return data

    def manual(self, **change):
        entry = dict(
            code=CODE,
            name="平安银行",
            qty=100,
            buyPrice=10,
            sellPrice=11,
            buyDate=DAYS[0],
            sellDate=DAYS[1],
            strategy="放量突破",
            buyFees=5,
            sellFees=5.50,
        )
        entry.update(change)
        return self.call("saveDiary20", entry=entry)

    def plan(self, account=0, **change):
        p = dict(
            code=CODE,
            strategy="自定义",
            stop=9,
            zoneLow=9.9,
            entry=10,
            zoneHigh=10.1,
            target=12,
            days=5,
            confirm="成交放大",
            risks="回调",
            status="已结束",
        )
        p.update(change)
        return plan19.request(self.core, "savePlan19", dict(account=account, plan=p))["savedId"]

    def paper(self, op, **x):
        return paper16.request(self.db, self.core.mode, op, x, today=DAYS[-1])

    def create(self, name="小账户"):
        bars = [
            dict(date=day, open=p, high=p, low=p, close=p, volume=100000)
            for day, p in zip(DAYS, (10, 10.01, 10.07, 10.34, 9.91, 9.8))
        ]
        self.core.save_bars(CODE, bars)
        return self.paper("openPaper16", name=name, start=DAYS[0], capital=100_000)

    def order(self, side, qty=100, strategy=""):
        return self.paper("orderPaper16", account=1, code=CODE, side=side, qty=qty, strategy=strategy)

    def step(self):
        return self.paper("stepPaper16", account=1, days=1)

    def frozen(self):
        return [
            self.db.execute("SELECT * FROM " + table).fetchall()
            for table in (
                "positions",
                "paper16_accounts",
                "paper16_orders",
                "paper16_trades",
                "paper16_daily",
                "plans19",
            )
        ]

    def test_empty_manual_crud_and_outer_transaction(self):
        first = self.call()
        self.assertEqual((first["day"], first["prevDay"]), ("2025-12-05", "2025-12-04"))
        self.assertEqual(first["summary"]["count"], 0)
        for k in ("ratio", "winRate", "returnPct", "avgWin", "avgLoss"):
            self.assertIsNone(first["summary"][k])
        self.assertFalse(any(first["groups"].values()))
        before = self.frozen()
        self.db.execute("BEGIN")
        self.manual()
        self.db.rollback()
        self.assertFalse(self.call()["entries"])
        result = self.manual(tags=["回调", " 回调 ", "确认"], note="隔夜\n查看")
        r = result["entries"][0]
        self.assertEqual((r["cost"], r["proceeds"], r["pnl"], r["fees"]), (1005, 1094.5, 89.5, 10.5))
        self.assertEqual(r["returnPct"], round(89.5 / 1005 * 100, 4))
        self.assertEqual(r["tags"], ["回调", "确认"])
        self.assertEqual(result["summary"], diary20.summary(self.core))
        self.assertIsNone(result["summary"]["ratio"])
        key = result["savedId"]
        updated = self.manual(id=key, sellPrice=9.85)
        self.assertEqual(updated["entries"][0]["pnl"], -25.5)
        self.assertEqual(updated["entries"][0]["note"], "隔夜\n查看")
        self.assertEqual(len(updated["entries"]), 1)
        self.assertFalse(self.call("deleteDiary20", id=key)["entries"])
        with self.assertRaises(ValueError):
            self.manual(id=key)
        with self.assertRaises(ValueError):
            self.call("deleteDiary20", id=key)
        self.assertEqual(before, self.frozen())

    def test_groups_error_ranking_and_profit_ratio(self):
        # 先录入最后一笔，验证连亏按成交日期排序。
        for day, p, dev, label in (
            (DAYS[5], 9, "追涨", "A"),
            (DAYS[1], 12, "按计划执行", "A"),
            (DAYS[2], 9, "止损不及时", "B"),
            (DAYS[3], 8, "追涨", "A"),
            (DAYS[4], 10, "", "B"),
        ):
            self.manual(
                sellDate=day,
                sellPrice=p,
                buyFees=0,
                sellFees=0,
                deviation=dev,
                strategy=label,
                tags=["短线", label],
                note="Trend",
            )
        data = self.call()
        s = data["summary"]
        self.assertEqual((s["count"], s["wins"], s["losses"], s["flat"], s["winRate"]), (5, 1, 3, 1, 20))
        self.assertEqual((s["avgWin"], s["avgLoss"], s["ratio"]), (200, -133.33, 1.5))
        self.assertEqual((s["pnl"], s["returnPct"], s["maxLosses"], s["streak"]), (-200, -4, 2, 1))
        self.assertEqual(s["topMistakes"][0], dict(label="追涨", count=2, pnl=-300))
        self.assertEqual(len(s["topMistakes"]), 2)
        self.assertEqual(s, diary20.summary(self.core))
        for key, expected in (
            ("month", {"2025-11": 100, "2025-12": -300}),
            ("holding", {"1天": 200, "2–5天": -300, "6–20天": -100}),
            ("strategy", {"A": -100, "B": -100}),
            ("tags", {"短线": -200, "A": -100, "B": -100}),
        ):
            self.assertEqual({r["label"]: r["pnl"] for r in data["groups"][key]}, expected)
        q = dict(
            month="2025-12", holding="2–5天", tag="短线", deviation="追涨", strategy="A", query="trend"
        )
        filtered = self.call(filters=q)
        self.assertEqual(filtered["summary"]["count"], 1)
        self.assertEqual(filtered["summary"]["pnl"], -200)
        self.assertFalse(self.call(filters=dict(q, query="不存在"))["entries"])

    def test_readonly_paper_partial_cost_allocation_fees_and_same_open(self):
        self.create()
        self.order("buy", 200, "A")
        self.assertFalse(self.call(account=1)["entries"])
        self.step()
        buy = self.call(account=1)
        self.assertIsNone(buy["entries"][0]["pnl"])
        self.assertEqual(buy["summary"]["count"], 0)
        self.assertEqual(buy["summary"]["fees"], 0)
        self.assertGreater(buy["summary"]["paidFees"], 0)
        self.order("buy", 100, "B")
        second = self.step()
        self.order("sell")
        partial = self.step()
        result = self.call(account=1)
        sale = result["entries"][0]
        self.assertEqual((sale["strategy"], sale["days"], sale["buyDate"]), ("多策略", 4, DAYS[1]))
        self.assertEqual(sale["cost"], round((100_000 - second["summary"]["cash"]) / 3, 2))
        self.assertEqual(sale["proceeds"], partial["trades"][0]["cashFlow"])
        self.assertEqual(sale["pnl"], partial["summary"]["realized"])
        self.assertEqual(result["summary"]["paidFees"], partial["summary"]["fees"])
        self.assertLess(result["summary"]["fees"], partial["summary"]["fees"])
        monthly = self.call(account=1, filters=dict(month="2025-12"))
        self.assertEqual(monthly["entries"], [sale])
        self.assertEqual(monthly["summary"]["paidFees"], sale["sellFees"])
        # 下单先买后卖，撮合先卖后买。清仓尾差必须结清，重开持有期重新开始。
        self.order("buy", 100, "C")
        self.order("sell", 200, "D")
        self.step()
        self.order("sell")
        last = self.step()
        before = self.frozen()
        full = self.call(account=1)
        sold = [r for r in full["entries"] if r["side"] == "sell"]
        self.assertEqual([r["strategy"] for r in sold], ["C", "D", "多策略"])
        self.assertEqual(sold[0]["buyDate"], DAYS[4])
        self.assertEqual(sold[1]["buyDate"], DAYS[1])
        self.assertEqual(full["summary"]["pnl"], last["summary"]["realized"])
        self.assertEqual(full["summary"]["fees"], last["summary"]["fees"])
        self.assertEqual(full["summary"]["paidFees"], last["summary"]["fees"])
        self.assertEqual(full["summary"], diary20.summary(self.core, 1))
        for sale in sold:
            trade = next(t for t in last["trades"] if t["id"] == sale["id"])
            self.assertEqual(sale["pnl"], trade["realized"])
            for k in ("commission", "stamp", "transfer", "slippage"):
                self.assertEqual(sale[k], trade[k])
        self.assertEqual(self.frozen(), before)

    def test_paper_annotations_ownership_and_mode(self):
        self.create()
        self.create("另一个账户")
        self.order("buy")
        with self.assertRaises(ValueError):
            self.call("saveDiary20", account=1, entry=dict(id=1, note="未成交"))
        self.step()
        ref = self.plan(1)
        other = self.plan(2)
        before = self.frozen()
        notes = dict(id=1, note="回看", tags=["隔夜"], planId=ref)
        out = self.call("saveDiary20", account=1, entry=notes)
        self.assertEqual(out["entries"][0]["planId"], ref)
        self.assertEqual(self.call(account=1)["entries"][0]["note"], "回看")
        self.assertFalse(self.call(account=2)["entries"])
        self.assertFalse(self.call()["entries"])
        for account, entry in (
            (2, notes),
            (1, dict(notes, planId=other)),
            (1, dict(notes, qty=1)),
            (1, dict(notes, cost=0)),
            (1, dict(notes, plan={"target": 1})),
        ):
            with self.subTest(account=account, entry=entry), self.assertRaises(ValueError):
                self.call("saveDiary20", account=account, entry=entry)
        with self.assertRaises(ValueError):
            self.call("deleteDiary20", account=1, id=1)
        self.assertEqual(before, self.frozen())
        self.manual(note="仅演示")
        self.core.switch("live")
        diary20.setup(self.core.db.connection)
        self.assertFalse(self.call()["entries"])
        with self.assertRaises(ValueError):
            self.call(account=1)
        self.core.switch("demo")
        self.assertEqual(self.call()["entries"][0]["note"], "仅演示")
        self.assertEqual(self.call(account=1)["entries"], out["entries"])

    def test_snapshot_kept_on_plan_change_deletion_and_note_edit(self):
        ref = self.plan()
        snapshot = self.manual(planId=ref)["entries"][0]["plan"]
        self.assertEqual(snapshot["linkType"], "事后关联")
        self.assertGreater(snapshot["linkedAt"], DAYS[1])
        self.plan(id=ref, target=14)
        self.assertEqual(self.manual(id=1, note="一", planId=ref)["entries"][0]["plan"], snapshot)
        plan19.request(self.core, "deletePlan19", dict(id=ref))
        self.manual(id=1, note="二")
        seen = self.call(filters=dict(planId=ref))
        self.assertFalse(seen["plans"])
        self.assertEqual(seen["entries"][0]["plan"], snapshot)
        with self.assertRaises(ValueError):
            self.manual(planId=ref)
        with self.assertRaises(ValueError):
            self.manual(id=1, code="600036", planId=ref)
        self.assertIsNone(self.manual(id=1, planId=None)["entries"][0]["plan"])

    def test_summary_is_aggregate_only_and_stale_mode_cannot_edit(self):
        self.manual(qty=1, sellPrice=10.01, buyFees=0, sellFees=0, note="隐私", tags=["隐私"])
        self.manual(qty=1, sellPrice=10.02, buyFees=0, sellFees=0, strategy="隐私")
        self.manual(qty=1, sellPrice=9.99, buyFees=0, sellFees=0, name="隐私")
        self.manual(qty=1, sellPrice=9.98, buyFees=0, sellFees=0)
        before = diary20.summary(self.core)
        self.assertEqual((before["avgWin"], before["avgLoss"], before["ratio"]), (0.02, -0.02, 1))
        self.assertEqual(before["streak"], 2)
        self.assertNotIn("隐私", json.dumps(before, ensure_ascii=False))
        with self.assertRaises(ValueError):
            self.call("deleteDiary20", id=1, mode="live")
        with self.assertRaises(ValueError):
            diary20.export_csv(self.core, dict(mode="live"), self.home / "冲突.csv")
        self.assertEqual(diary20.summary(self.core), before)

    def test_reconcile_before_filtering_and_rollback_when_ledger_incomplete(self):
        self.create()
        self.order("buy")
        self.step()
        with self.db:
            self.db.execute("UPDATE paper16_daily SET fees=fees+1 WHERE day=?", (DAYS[1],))
        with self.assertRaisesRegex(ValueError, "累计费用"):
            self.call(
                "saveDiary20",
                account=1,
                entry=dict(id=1, note="不应保存"),
                filters=dict(month="2025-12"),
            )
        self.assertFalse(self.db.execute("SELECT * FROM diary20_notes").fetchall())
        with self.assertRaisesRegex(ValueError, "累计费用"):
            diary20.summary(self.core, 1)

    def test_local_backup_restores_manual_snapshot_and_paper_annotations(self):
        from radar.market import maintenance

        self.create()
        self.order("buy")
        self.step()
        paper = self.call("saveDiary20", account=1, entry=dict(id=1, note="买入复盘"))
        manual = self.manual(planId=self.plan())
        backup = maintenance.create_backup(self.home, "demo")
        self.call("deleteDiary20", id=manual["savedId"])
        self.call("saveDiary20", account=1, entry=dict(id=1, note="修改"))
        self.core.db.close()
        maintenance.restore_backup(self.home, "demo", backup.name)
        self.core.switch("demo")
        self.assertEqual(self.call()["entries"], manual["entries"])
        self.assertEqual(self.call(account=1)["entries"], paper["entries"])

    def test_bad_input_does_not_write(self):
        self.plan(code="600036")
        for change in (
            dict(code="0000０1"),
            dict(code="sh000300"),
            dict(qty=True),
            dict(qty=1.5),
            dict(qty=0),
            dict(buyPrice=1.001),
            dict(sellPrice=0),
            dict(buyPrice=float("inf")),
            dict(buyFees=-1),
            dict(buyFees=0.011),
            dict(buyFees=True),
            dict(sellFees=1100),
            dict(sellFees=float("nan")),
            dict(buyDate="2025-11-30"),
            dict(sellDate="2025-12-08"),
            dict(buyDate=DAYS[1]),
            dict(sellDate="2025-11-25"),
            dict(sellDate="2025-10-01"),
            dict(tags=[""]),
            dict(tags=["a"] * 11),
            dict(tags=[None]),
            dict(tags="标签"),
            dict(note="\x00"),
            dict(note="x" * 2001),
            dict(name="x" * 33),
            dict(strategy="x" * 31),
            dict(deviation="未知"),
            dict(planId=True),
            dict(planId=1),
            dict(id=0),
            dict(pnl=123),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.manual(**change)
        for x in (
            dict(month="2025-11"),
            dict(account=True),
            dict(account=2**70),
            dict(account=-1),
            dict(filters=[]),
            dict(filters={"unknown": 1}),
            dict(filters=dict(month="2025-13")),
            dict(filters=dict(tag=[])),
            dict(filters=dict(planId=False)),
        ):
            with self.subTest(x=x), self.assertRaises(ValueError):
                self.call(**x)
        self.assertFalse(self.call()["entries"])

    def test_csv_private_filtered_atomic_and_formula_safe(self):
        path = self.home / "日志.csv"
        self.manual(name="=1+1", note="@示例,\n新行", tags=["＋测试"], strategy="A", sellPrice=9)
        self.manual(strategy="B", note="不导出")
        n = diary20.export_csv(self.core, dict(filters=dict(strategy="A")), path)
        self.assertEqual(n, 1)
        assert_private(self, path)
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["股票代码"], CODE)
        self.assertEqual(r["股票名称"], "'=1+1")
        self.assertEqual(r["复盘笔记"], "'@示例,\n新行")
        self.assertEqual(r["标签"], "'＋测试")
        self.assertEqual(float(r["已实现净盈亏"]), -110.5)
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            diary20.export_csv(self.core, dict(filters=dict(strategy="C")), path)
        with self.assertRaises(ValueError):
            diary20.export_csv(self.core, {}, self.home / "demo.sqlite3")
        with patch.object(diary20, "_cell", side_effect=OSError), self.assertRaises(OSError):
            diary20.export_csv(self.core, {}, path)
        self.assertEqual(path.read_bytes(), before)
