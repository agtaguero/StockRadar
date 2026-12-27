import json
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

from radar.app import core
from radar.backtest import daily_account as paper16
from radar.market import demo
from radar.market import execution as execution16
from radar.portfolio import plans as plan19
from radar.portfolio import risk as risk19
from radar.strategy import ranking as screen15

A, B = "000001", "600036"
DAYS = ("2025-12-11", "2025-12-12", "2025-12-15", "2025-12-16", "2025-12-17")


def bar(day, price):
    return dict(
        date=day,
        open=price,
        high=price,
        low=price,
        close=price,
        volume=10_000_000,
        amount=price * 10_000_000,
    )


class Plans(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.core = core.Core(temp.name)
        self.addCleanup(lambda: self.core.db.close())
        self.db = self.core.db.connection
        plan19.setup(self.db)

    def call(self, op="plan19", **kw):
        data = plan19.request(self.core, op, kw)
        json.dumps(data, allow_nan=False)
        return data

    def manual(self, **kw):
        return dict(
            dict(
                code=A,
                strategy="自定义",
                stop=9,
                zoneLow=9.9,
                entry=10,
                zoneHigh=10.1,
                target=12,
                days=10,
                confirm="收盘确认",
                risks="跳空",
                note="",
                status="观察中",
            ),
            **kw,
        )

    def empty(self):
        with self.db:
            self.db.execute("DELETE FROM positions")

    def paper(self, op="openPaper16", **x):
        return paper16.request(self.db, self.core.mode, op, x, today=DAYS[-1])

    def test_recover_plan_and_watch_from_checked_backup(self):
        from radar.market import maintenance
        from radar.strategy import subscriptions as watch18

        self.core.db.position(A, 9, 100)
        watch18.save(self.core, dict(code=A, strategy="放量突破", closeOnly=True))
        self.call("saveRisk19", settings=dict(equity=300000))
        before = self.call("savePlan19", plan=self.manual())
        snapshot = maintenance.create_backup(self.core.home, "demo")
        self.call("deletePlan19", id=before["savedId"])
        self.core.db.position(A, 9, 0)
        self.core.db.close()
        maintenance.restore_backup(self.core.home, "demo", snapshot.name)
        self.core.switch("demo")
        restored = self.call()
        self.assertEqual(restored["plans"], before["plans"])
        self.assertEqual(restored["settings"], before["settings"])
        self.assertEqual(restored["risk"]["positions"], before["risk"]["positions"])
        self.assertEqual(watch18.listing(self.core)[0]["code"], A)
        self.assertTrue(watch18.listing(self.core)[0]["closeOnly"])

    def test_signal_matches_multistrategy(self):
        c = self.core
        book = screen15.build(
            c.home / "demo.sqlite3",
            list(c.q.values()),
            c.mode,
            c.config,
            set(),
            c.weights15,
            c.market_info,
            datetime.now(),
        )
        signals = book.page()["rows"]
        self.assertTrue(signals)
        for row in signals:
            p = self.call("draft19", code=row["code"], strategy=row["strategy"])["plan"]
            self.assertEqual(p["confirm"], row["trigger"])
            self.assertEqual(p["signalStatus"], row["status"])
            self.assertEqual(p["score"], row["score"])
            self.assertEqual(p["stop"], row["stop"])
            self.assertEqual(p["days"], 5 if row["style"] == "短线" else 20)
            self.assertGreater(p["rr"], 0)
            self.assertTrue(p["stop"] < p["zoneLow"] <= p["entry"] <= p["zoneHigh"] < p["target"])
            self.assertTrue(p["risks"])
        self.assertFalse(self.call()["plans"])
        with self.assertRaises(ValueError):
            self.call("draft19", code=A, strategy="竞价异动")
        with self.assertRaises(ValueError):
            self.call("draft19", code="sh000300")
        self.assertEqual(self.call("draft19", code="600009", strategy="自定义")["plan"]["time"], "")

    def test_draft_edit_restart_mode_delete(self):
        plan = self.call("draft19", code=A)["plan"]
        origin = plan.copy()
        self.core.q[A] = dict(self.core.q[A], time="2025-12-17 15:01:00", price=12)
        plan.update(note="记录日期\n次日核对", status="已确认", score=1, price=1000)
        out = self.call("savePlan19", plan=plan)
        self.assertEqual(out["savedId"], 1)
        first = out["plans"][0]
        self.assertEqual(first["score"], origin["score"])
        self.assertEqual(first["price"], origin["price"])
        self.assertEqual(first["note"], plan["note"])
        edited = self.call(
            "savePlan19",
            plan=dict(first, status="持有中", target=round(first["target"] + 5, 2), days=12),
        )
        self.assertEqual(len(edited["plans"]), 1)
        self.assertEqual(edited["plans"][0]["days"], 12)
        self.assertGreater(edited["plans"][0]["rr"], first["rr"])
        self.core.switch("live")
        plan19.setup(self.core.db.connection)
        self.assertEqual(self.call()["plans"], [])
        self.assertIsNone(self.call()["risk"]["equity"])
        self.core.switch("demo")
        plan19.setup(self.core.db.connection)
        self.assertEqual(self.call()["plans"], edited["plans"])
        self.assertEqual(self.call("deletePlan19", id=first["id"])["plans"], [])
        with self.assertRaises(ValueError):
            self.call("deletePlan19", id=first["id"])

    def test_validation_and_outer_transaction(self):
        for kw in (
            dict(id=True),
            dict(code="123"),
            dict(days=True),
            dict(days=251),
            dict(confirmation="x", confirm=" "),
            dict(target=10.1),
            dict(entry=9),
            dict(stop=0.001),
            dict(note="x" * 1001),
            dict(stop=float("inf")),
            dict(status="自动交易"),
        ):
            with self.subTest(**kw), self.assertRaises(ValueError):
                self.call("savePlan19", plan=self.manual(**kw))
        for kw in (
            dict(maxTotalPct=101),
            dict(maxLosses=1.1),
            dict(maxLosses=True),
            dict(corrPct=0),
            dict(equity=-1),
            dict(enabled=1),
            dict(equity=float("nan")),
            dict(other=1),
        ):
            with self.subTest(**kw), self.assertRaises(ValueError):
                self.call("saveRisk19", settings=kw)
        self.db.execute("BEGIN")
        self.call("savePlan19", plan=self.manual())
        self.db.rollback()
        self.assertFalse(self.call()["plans"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM paper16_orders").fetchone()[0], 0)

    def test_size_accounts_for_fees_slippage_lots_and_small_budget(self):
        self.empty()
        self.call("saveRisk19", settings=dict(equity=100000, riskPct=1))
        args = dict(code=A, entry=10, stop=9, target=12)
        r = self.call("size19", **args)
        self.assertEqual((r["qty"], r["minimum"], r["step"]), (900, 100, 100))
        self.assertEqual(r["amount"], 9014.09)
        self.assertEqual(r["fees"], 14.22)
        self.assertEqual(r["slippage"], 9)
        self.assertEqual(r["loss"], 923.22)
        self.assertLessEqual(r["loss"], r["budget"])
        self.assertEqual(r["rr"], round(r["profit"] / r["loss"], 2))
        tiny = self.call("size19", **args, equity=1000)
        self.assertEqual((tiny["qty"], tiny["amount"], tiny["rr"]), (0, 0, None))
        k = self.call("size19", **dict(args, code="688981"))
        self.assertGreaterEqual(k["qty"], 200)
        self.assertEqual(k["step"], 1)
        self.assertNotEqual(k["qty"] % 100, 0)
        self.assertEqual(self.call()["risk"]["equity"], 100000)
        self.assertEqual(self.call()["risk"]["positions"], [])

    def test_limits_existing_sector_holdings_and_exposure(self):
        self.empty()
        self.core.q[A] = dict(self.core.q[A], price=10)
        self.core.db.position(A, 9.5, 1000)
        self.call(
            "saveRisk19", settings=dict(equity=100000, maxStockPct=11, maxSectorPct=12, maxTotalPct=20)
        )
        self.assertEqual(self.call("size19", code=B, entry=10, stop=9, target=11)["qty"], 100)
        self.assertEqual(self.call("size19", code=A, entry=10, stop=9, target=11)["qty"], 0)
        r = self.call("savePlan19", plan=self.manual(status="持有中"))["risk"]
        self.assertEqual(r["exposure"], 1009.59)
        self.assertEqual(r["remaining"], round(3000 - r["exposure"], 2))
        self.call("saveRisk19", settings=dict(maxDailyLossPct=1))
        self.assertEqual(self.call()["risk"]["remaining"], 0)
        self.assertEqual(self.call("size19", code="002463", entry=10, stop=9, target=11)["qty"], 0)

    def test_peaks_reset_and_alert_dedup(self):
        self.empty()
        self.core.db.position(A, 8, 100)
        self.core.q[A] = dict(self.core.q[A], price=12)
        out = self.call("saveRisk19", settings=dict(enabled=True, trailPct=5))
        self.assertEqual(out["risk"]["positions"][0]["trail"], 11.4)
        self.core.q[A]["price"] = 10
        self.call("savePlan19", plan=self.manual())
        self.assertEqual(plan19.follow_codes(self.core), [A])
        n = self.db.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]
        messages = plan19.alerts(self.core)
        self.assertEqual(len(messages), 2)
        self.assertTrue(any("移动止盈" in m for m in messages))
        self.assertTrue(any("关注区间" in m for m in messages))
        self.assertEqual(plan19.alerts(self.core), [])
        self.assertEqual(self.call()["notices"], messages[::-1])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM alerts").fetchone()[0], n + 2)
        self.core.db.position(A, 9, 100)
        self.assertEqual(self.call()["risk"]["positions"][0]["peak"], 10)
        self.core.db.position(A, 9, 0)
        self.assertFalse(self.db.execute("SELECT * FROM peaks19").fetchall())
        self.call("saveRisk19", settings=dict(enabled=False))
        self.assertFalse(plan19.follow_codes(self.core))
        self.assertFalse(plan19.alerts(self.core))

    def test_correlation_market_and_missing_prices(self):
        self.empty()
        for c in (A, B):
            self.core.db.position(c, 10, 100)
            self.core.save_bars(c, demo.history(A))
        index = self.core.q["sh000300"]
        self.core.q["sh000300"] = dict(index, price=index["prev"] * 0.98)
        r = self.call()["risk"]
        self.assertEqual((r["pairs"][0]["corrPct"], r["pairs"][0]["n"]), (100, 60))
        self.assertEqual(r["marketPct"], -2)
        self.assertEqual(sum("正相关" in w or "沪深300" in w for w in r["warnings"]), 2)
        self.core.q[B] = dict(self.core.q[B], suspended=True)
        with self.db:
            self.db.execute("UPDATE bars SET finalized=0 WHERE code=?", (B,))
        r = self.call()["risk"]
        self.assertIsNone(r["marketValue"])
        self.assertIsNone(r["totalPct"])
        self.assertEqual(r["pairs"], [])
        self.assertIsNone(r["losses"])
        with self.assertRaises(ValueError):
            self.call("size19", code=A, entry=10, stop=9, target=12)

    def test_paper_date_ownership_frozen_and_no_lookahead(self):
        self.paper(name="日期", capital=10000)
        self.paper(name="隔离", capital=10000)
        self.call(
            "saveRisk19", account=1, settings=dict(maxTotalPct=100, maxStockPct=100, maxSectorPct=100)
        )
        first = self.call("draft19", account=1, code=A)["plan"]
        self.assertTrue(first["time"].startswith("2025-10-22"))
        self.core.q[A] = dict(self.core.q[A], price=1024)
        self.assertEqual(self.call("draft19", account=1, code=A)["plan"], first)
        out = self.call("savePlan19", account=1, plan=first)
        self.assertFalse(self.call(account=2)["plans"])
        self.assertFalse(self.call()["plans"])
        with self.assertRaises(ValueError):
            self.call("deletePlan19", account=2, id=out["savedId"])
        self.paper("orderPaper16", account=1, code=A, side="buy", qty=100)
        size = self.call("size19", account=1, entry=10, stop=9, target=12, code=B, equity=500000)
        self.assertEqual(size["equity"], 10000)
        self.assertLess(size["cash"], 10000)
        self.assertLessEqual(size["amount"], size["cash"])
        self.assertEqual(self.call(account=2)["risk"]["cash"], 10000)

    def test_drawdown_daily_and_consecutive_losses(self):
        self.core.save_bars(A, [bar(d, p) for d, p in zip(DAYS, (10, 10, 9.5, 9, 8.9))])
        self.paper(
            name="回撤", capital=10000, start=DAYS[0], costs=dict.fromkeys(execution16.DEFAULT_COSTS, 0)
        )
        self.call(
            "saveRisk19",
            account=1,
            settings=dict(maxDrawdownPct=1, maxDailyLossPct=0.5, maxLosses=2, enabled=True),
        )
        for side, qty in (("buy", 200), ("sell", 100), ("sell", 100)):
            self.paper("orderPaper16", account=1, side=side, qty=qty, code=A)
            self.paper("stepPaper16", account=1, days=1)
        r = self.call(account=1)["risk"]
        self.assertEqual(r["losses"], 2)
        self.assertEqual(r["equity"], 9850)
        self.assertEqual(r["dailyLossPct"], round(50 / 9900 * 100, 6))
        self.assertEqual(r["drawdownPct"], 1.5)
        self.assertEqual(r["maxDrawdownPct"], 1.5)
        self.assertEqual(r["remaining"], 0)
        self.assertEqual(r["positions"], [])
        alerts = "".join(plan19.alerts(self.core))
        for label in ("连续亏损", "单日亏损", "回撤"):
            self.assertIn(label, alerts)
        self.assertFalse(plan19.alerts(self.core))

    def test_expired_quotes_ignored(self):
        self.core.mode = "live"
        with patch.object(risk19.timing, "now", return_value=datetime(2026, 1, 6, 10)):
            self.call("saveRisk19", settings=dict(enabled=True, equity=100000))
            self.assertFalse(plan19.alerts(self.core))
            self.assertIsNone(self.call()["risk"]["marketPct"])
            with self.assertRaises(ValueError):
                self.call("draft19", code=A)

    def test_missing_simulated_close_is_not_a_current_valuation(self):
        self.core.save_bars(A, [bar(d, 10) for d in DAYS])
        with self.db:
            self.db.execute("DELETE FROM bars WHERE code=? AND date=?", (A, DAYS[2]))
        self.paper(name="缺失", capital=10000, start=DAYS[0])
        self.paper("orderPaper16", account=1, side="buy", qty=100, code=A)
        self.paper("stepPaper16", account=1, days=1)
        self.assertTrue(self.paper("stepPaper16", account=1, days=1)["blocked"])
        self.paper("stepPaper16", account=1, days=1, skipMissing=DAYS[2])
        missing = self.call(account=1)["risk"]
        for field in (
            "dailyLossPct",
            "equity",
            "totalPct",
            "marketValue",
            "drawdownPct",
            "maxDrawdownPct",
            "remaining",
        ):
            self.assertIsNone(missing[field], field)
        self.assertIsNone(missing["positions"][0]["price"])
        with self.assertRaises(ValueError):
            self.call("size19", account=1, entry=10, stop=9, target=12, code=B)
        self.paper("stepPaper16", account=1, days=1)
        later = self.call(account=1)["risk"]
        self.assertIsNotNone(later["equity"])
        self.assertIsNone(later["dailyLossPct"])
        self.assertIsNone(later["maxDrawdownPct"])

    def test_repurchase_starts_a_new_simulated_peak(self):
        self.core.save_bars(A, [bar(d, p) for d, p in zip(DAYS, (10, 10, 9.3, 9.1, 9))])
        self.paper(name="重开", capital=10000, start=DAYS[0])
        self.paper("orderPaper16", account=1, side="buy", qty=100, code=A)
        self.paper("stepPaper16", account=1, days=1)
        self.assertEqual(self.call(account=1)["risk"]["positions"][0]["peak"], 10)
        for side in ("sell", "buy"):
            self.paper("orderPaper16", account=1, side=side, qty=100, code=A)
        self.paper("stepPaper16", account=1, days=1)
        position = self.call(account=1)["risk"]["positions"][0]
        self.assertEqual(position["peak"], 9.3)
        self.assertIsNone(position["trail"])

    def test_stable_threshold_and_plan_alerts_on_reopen(self):
        self.empty()
        self.core.db.position(A, 8, 100)
        self.core.db.position(B, 8, 100)
        self.core.q[A] = dict(self.core.q[A], price=9)
        self.core.q[B] = dict(self.core.q[B], price=11)
        self.core.save_bars(B, demo.history(A))
        cfg = dict(equity=10000, maxTotalPct=20, maxSectorPct=20, maxStockPct=11, enabled=True)
        self.call("saveRisk19", settings=cfg)
        self.call("savePlan19", plan=self.manual())
        first = "".join(plan19.alerts(self.core))
        for label in ("单股仓位", "行业仓位", "总仓位", "正相关", "失效价"):
            self.assertIn(label, first)
        self.core.q[A]["price"] = 12
        later = "".join(plan19.alerts(self.core))
        self.assertIn("目标价", later)
        self.assertNotIn("正相关", later)
        self.core.switch("demo")
        plan19.setup(self.core.db.connection)
        self.assertTrue(self.call()["notices"])
        self.assertNotIn("正相关", "".join(plan19.alerts(self.core)))
