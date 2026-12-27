"""历史池联合重放只操作临时库。每个测试自己安排采集时间和成员变动。"""

import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from radar.app import core
from radar.backtest import historical_universe, historical_universe_engine
from radar.market import (
    bar_versions,
    capital_flows,
    demo,
    execution,
    flow_reports,
    fundamentals,
    statements,
    universe_versions,
)
from radar.strategy import formulas

A, B = "000001", "000063"
INDEX = "sh000300"
DAYS = [f"2025-04-{d:02d}" for d in (8, 9, 10, 11, 14, 15, 16, 17, 18, 21)]
ZERO = dict.fromkeys(execution.DEFAULT_COSTS, 0)


def _rule(metric="close", **kwargs):
    return dict(
        name="示例",
        buy=dict(logic="all", conditions=[dict(metric=metric, op=">", value=0, **kwargs)]),
        sell=dict(logic="all", conditions=[dict(metric="close", op=">=", value=10.5)]),
    )


def _sample(result, i, code=A):
    return next(r for r in result["rows"] if r["code"] == code and r["day"] == DAYS[i])


class Simulation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        Path(temp.name, "mode").write_text("live")
        self.c = core.Core(temp.name)
        self.addCleanup(lambda: self.c.db.close())
        self.store = self.c.db
        self.db = self.store.connection
        self.path = self.c.home / "live.sqlite3"

    def bar(self, i, close, code=A, *, opening=None, seen=None, **kwargs):
        day = DAYS[i]
        opening = opening or close
        bar = dict(
            date=day,
            open=opening,
            high=max(opening, close),
            low=min(opening, close),
            close=close,
            volume=10000,
            **kwargs,
        )
        with patch(
            "radar.base.timing.now", return_value=datetime.fromisoformat(seen or day + " 16:00:00")
        ):
            self.store.save_bars(code, [bar], source="临时行情")

    def flow(self, i, code=A, value=100, seen=None):
        day = DAYS[i]
        row = flow_reports.record("stock", code, "示例", day, [value, 0, 0], "临时资金")
        with patch(
            "radar.base.timing.now", return_value=datetime.fromisoformat(seen or day + " 16:30:00")
        ):
            capital_flows._save(self.db, [row], False)

    def save_pool(self, i, stamp="17:00:00"):
        self.assertTrue(universe_versions.capture(self.c, datetime.fromisoformat(DAYS[i] + " " + stamp)))

    def params(self, **kwargs):
        p = dict(
            start=DAYS[0],
            end=DAYS[2],
            pool="watch",
            maxPositions=1,
            capital=10000,
            costs=ZERO,
            strategy=_rule(),
            extra=[dict(metric="main", op=">", value=0)],
        )
        return historical_universe.prepare(self.c, {**p, **kwargs})

    def compute(self, **kwargs):
        return historical_universe_engine.compute(self.path, self.params(**kwargs))

    def test_demo_corrected_signal_and_same_second_index(self):
        self.c.switch("demo")
        before = list(demo.history("600519"))
        default = historical_universe.options(self.c, {})["defaults"]
        p = historical_universe.prepare(self.c, default)
        result = historical_universe_engine.compute(self.c.home / "demo.sqlite3", p)
        summary = result["summary"]
        self.assertEqual(summary["dayCount"], 120)
        self.assertEqual(summary["total"], 120 * summary["stockCount"])
        self.assertEqual(summary["matched"], result["run"]["signals"])
        self.assertGreater(summary["memberChanged"], 0)
        self.assertGreater(summary["signalChanged"], 0)
        self.assertGreater(result["run"]["metrics"]["filled"], 0)
        self.assertIsNotNone(result["run"]["metrics"]["benchmarkReturn"])
        row = next(r for r in result["rows"] if r["code"] == "600519" and r["day"] == "2025-12-10")
        self.assertEqual((row["matched"], row["corrected"], row["current"]), (False, True, True))
        self.assertEqual((row["version"], row["latestVersion"]), (1, 2))
        self.assertTrue(row["signalChanged"])
        self.assertIn("2025-12-11 16:10:00", row["details"])
        self.assertIn("ROE", row["details"])
        self.assertEqual(before, demo.history("600519"))

    def test_empty_pool_and_missing_snapshot_are_distinct(self):
        for i in range(3):
            self.bar(i, 10)
            self.flow(i)
        self.save_pool(1)
        empty = self.compute()
        self.assertEqual(empty["rows"], [])
        self.assertIsNone(empty["summary"]["coveragePct"])
        self.assertEqual(empty["summary"]["missingDays"], 2)
        self.store.watch(A, "自选")
        result = self.compute()
        self.assertIsNone(_sample(result, 0)["member"])
        self.assertIsNone(_sample(result, 0)["matched"])
        self.assertFalse(_sample(result, 0)["memberChanged"])
        self.assertFalse(_sample(result, 1)["member"])
        self.assertTrue(_sample(result, 1)["memberChanged"])
        self.assertEqual(result["summary"]["currentMatched"], 3)
        self.assertEqual(result["summary"]["matched"], 0)
        self.assertEqual(result["run"]["orders"], [])
        self.assertEqual(result["summary"]["stockCount"], 1)
        self.assertEqual(result["summary"]["snapshotDays"], 1)
        self.assertIn("没有股票池快照", _sample(result, 2)["reason"])

    def test_removed_member_can_exit_without_factors_or_snapshot(self):
        self.store.watch(A, "自选")
        self.bar(0, 10)
        self.flow(0)
        self.save_pool(0)
        self.store.watch(A, "")
        self.bar(1, 10.5, opening=10)
        self.save_pool(1)
        self.bar(2, 9.45)
        self.bar(3, 9.55)
        self.flow(3)
        self.save_pool(3)
        result = self.compute(end=DAYS[3], costs=dict(slippageBps=50))
        self.assertEqual(result["summary"]["members"], 1)
        self.assertEqual(result["summary"]["matched"], 1)
        self.assertTrue(_sample(result, 0)["memberChanged"])
        self.assertTrue(_sample(result, 0)["signalChanged"])
        self.assertFalse(_sample(result, 1)["member"])
        self.assertTrue(_sample(result, 1)["sellTechnical"])
        self.assertFalse(_sample(result, 3)["matched"])
        buy, reject, sale = result["run"]["orders"]
        self.assertEqual((buy["date"], buy["price"]), (DAYS[1], 10.05))
        self.assertIn("跌停", reject["reason"])
        self.assertEqual((sale["date"], sale["signalDate"]), (DAYS[3], DAYS[1]))
        self.assertGreater(sale["fees"], 0)
        self.assertGreater(sale["stamp"], 0)
        self.assertEqual(result["run"]["positions"], [])
        self.assertEqual(result["run"]["trades"][0]["reason"], "卖出条件")

    def test_blacklist_board_and_same_day_pool_revision(self):
        growth = "300308"
        self.store.position(growth, 11.5, 100)
        for i in range(3):
            self.bar(i, 10, growth)
            self.flow(i, growth)
        self.save_pool(0)
        self.c.config["growth"] = True
        self.save_pool(0, "18:00:00")
        self.store.watch(growth, "黑名单")
        self.save_pool(1)
        self.store.watch(growth, "")
        self.c.config["growth"] = False
        self.save_pool(2)
        for pool in ("positions", "local"):
            result = self.compute(pool=pool)
            self.assertEqual(result["summary"]["members"], 1)
            self.assertEqual(result["summary"]["matched"], 1)
            self.assertEqual(_sample(result, 0, growth)["snapshotId"], 2)
            self.assertIn("黑名单", _sample(result, 1, growth)["reason"])
            self.assertIn("创业板", _sample(result, 2, growth)["reason"])
            self.assertFalse(_sample(result, 0, growth)["currentMember"])

    def test_new_current_candidate_and_future_corrections_never_change_trades(self):
        self.store.watch(B, "自选")
        for i, close in enumerate([10, 10.5, 10.5]):
            self.bar(i, close, B, opening=10)
            self.bar(i, 4000 + i * 100, INDEX)
            self.flow(i, B)
            self.save_pool(i)
        before = self.compute()
        self.assertEqual(before["run"]["metrics"]["benchmarkReturn"], 5)
        self.assertTrue(before["run"]["trades"])
        later = DAYS[4] + " 16:10:00"
        self.bar(1, 4, B, seen=later, name="*ST示例")
        self.bar(0, 5000, INDEX, seen=later)
        self.flow(0, B, -100, seen=later)
        self.store.watch(A, "自选")
        self.store.watch(B, "黑名单")
        for i in range(3):
            self.bar(i, 10)
            self.flow(i)
        after = self.compute()
        self.assertEqual(before["run"], after["run"])
        self.assertEqual(after["days"][0]["benchmarkVersion"], 1)
        self.assertTrue(_sample(after, 1, B)["revised"])
        self.assertTrue(_sample(after, 0, B)["matched"])
        self.assertFalse(_sample(after, 0, B)["current"])
        self.assertTrue(_sample(after, 0)["current"])
        self.assertFalse(_sample(after, 0)["matched"])
        self.assertEqual(_sample(after, 1, B)["name"], B)
        self.assertEqual(_sample(after, 1, B)["close"], 10.5)

    def test_warmup_correction_cannot_change_old_technical_condition(self):
        self.store.watch(A, "自选")
        self.bar(0, 10)
        for i in (1, 2, 3):
            self.bar(i, 10.2)
            self.flow(i)
            self.save_pool(i)
        self.bar(0, 11, seen=DAYS[2] + " 00:00:00")
        result = self.compute(start=DAYS[1], end=DAYS[3], strategy=_rule("change", days=1))
        row = _sample(result, 1)
        self.assertEqual((row["matched"], row["corrected"]), (True, False))
        self.assertTrue(row["revised"])
        self.assertTrue(row["signalChanged"])
        self.assertIn(DAYS[0] + " 当时", row["details"])
        self.assertEqual((row["version"], row["latestVersion"]), (1, 1))
        self.assertFalse(_sample(result, 2)["revised"])
        other = self.compute(start=DAYS[1], end=DAYS[3], strategy=_rule("change", days=2))
        self.assertFalse(_sample(other, 2)["technical"])
        self.assertFalse(_sample(other, 2)["revised"])

    def test_late_prices_withdrawal_and_unconfirmed_prices(self):
        self.store.watch(A, "自选")
        for i in range(6):
            self.flow(i)
            self.save_pool(i)
        self.bar(0, 10, seen=DAYS[2] + " 16:10:00")
        self.bar(1, 10.1)
        self.bar(2, 10.2)
        self.bar(3, 10.2, finalized=False)
        self.bar(4, 10.2, suspended=True)
        self.bar(5, 10.5)
        with (
            patch("radar.base.timing.now", return_value=datetime.fromisoformat(DAYS[6] + " 16:10:00")),
            self.db,
        ):
            self.db.execute("DELETE FROM bars WHERE code=? AND date=?", (A, DAYS[5]))
        result = self.compute(end=DAYS[5], strategy=_rule("change", days=1))
        self.assertTrue(_sample(result, 0)["late"])
        self.assertFalse(_sample(result, 0)["revised"])
        self.assertTrue(_sample(result, 1)["late"])
        self.assertIsNone(_sample(result, 1)["matched"])
        self.assertTrue(_sample(result, 1)["corrected"])
        self.assertFalse(_sample(result, 1)["signalChanged"])
        self.assertTrue(_sample(result, 2)["matched"])
        self.assertIn("日线缺失", result["run"]["orders"][0]["reason"])
        self.assertIsNone(_sample(result, 3)["close"])
        self.assertIsNone(_sample(result, 4)["close"])
        self.assertTrue(_sample(result, 5)["revised"])
        self.assertEqual(_sample(result, 5)["close"], 10.5)
        self.assertIsNone(_sample(result, 5)["latestClose"])
        self.assertIn("删除", _sample(result, 5)["details"])
        self.assertEqual(result["summary"]["missing"], 5)

    def test_runtime_cutoff_prevents_tonight_changes_and_retroactive_execution(self):
        self.store.watch(A, "自选")
        for i in range(3):
            self.bar(i, 10)
            self.flow(i)
            self.save_pool(i)
        self.bar(1, 11, seen=DAYS[2] + " 20:00:00")
        self.bar(2, 10.5, seen=DAYS[2] + " 20:00:00")
        self.store.watch(A, "")
        self.save_pool(2, "21:00:00")
        with patch("radar.base.timing.now", return_value=datetime.fromisoformat(DAYS[2] + " 19:00:00")):
            early = self.compute()
        late = self.compute()
        self.assertTrue(_sample(early, 2)["member"])
        self.assertFalse(_sample(late, 2)["member"])
        self.assertEqual(_sample(early, 2)["version"], 1)
        self.assertEqual(_sample(late, 2)["version"], 2)
        self.assertEqual(_sample(early, 1)["latestVersion"], 1)
        self.assertEqual(_sample(late, 1)["latestVersion"], 2)
        self.assertEqual(_sample(late, 1)["version"], 1)
        self.assertEqual(early["run"]["orders"], late["run"]["orders"])

    def test_late_open_is_not_reconstructed_from_next_day_or_later_release(self):
        self.store.watch(A, "自选")
        for i in range(4):
            self.flow(i)
            self.save_pool(i)
        self.bar(0, 10, seen=DAYS[0] + " 23:59:59.999999")
        self.bar(1, 10, seen=DAYS[2] + " 00:00:00")
        self.bar(2, 10)
        self.bar(3, 11)
        result = self.compute(end=DAYS[3])
        first, last = result["run"]["orders"]
        self.assertEqual(first["date"], DAYS[1])
        self.assertIn("日线缺失", first["reason"])
        self.assertIn("涨停", last["reason"])
        self.assertEqual(result["run"]["metrics"]["filled"], 0)
        self.assertTrue(_sample(result, 1)["late"])
        self.assertIsNone(_sample(result, 1)["matched"])
        self.assertTrue(_sample(result, 1)["corrected"])

    def test_stop_loss_takes_priority_after_removal_and_missing_factors(self):
        self.store.watch(A, "自选")
        self.bar(0, 10)
        self.flow(0)
        self.save_pool(0)
        self.store.watch(A, "")
        self.bar(1, 9.5, opening=10)
        self.bar(2, 9.7)
        rule = dict(_rule(), stopLoss=5)
        rule["sell"] = rule["buy"]
        result = self.compute(strategy=rule)
        (trade,) = result["run"]["trades"]
        self.assertEqual(trade["reason"], "止损")
        self.assertEqual(trade["exitSignalDate"], DAYS[1])
        self.assertEqual(trade["exitDate"], DAYS[2])
        self.assertEqual(trade["pnl"], -300)

    def test_periods_and_recursive_indicators_match_individual_point_in_time_series(self):
        self.store.watch(A, "自选")
        bars = demo.history(A)
        days = [b["date"] for b in bars[-6:]]
        for b in bars:
            with patch(
                "radar.base.timing.now", return_value=datetime.fromisoformat(b["date"] + " 16:00:00")
            ):
                self.store.save_bars(A, [b])
        for day in days:
            universe_versions.capture(self.c, datetime.fromisoformat(day + " 17:00:00"))
        previous = bars[-10]
        with patch("radar.base.timing.now", return_value=datetime.fromisoformat(days[3] + " 16:10:00")):
            self.store.save_bars(A, [dict(previous, close=previous["low"])])
        history = bar_versions.versions(self.db, "live", A, days[-1])
        for rule in formulas.TEMPLATES[:2]:
            result = self.compute(start=days[0], end=days[-1], strategy=rule)
            for row in result["rows"]:
                values = [r["bar"] for r in bar_versions.as_of(history, row["day"]).values()]
                for side, key in (("buy", "technical"), ("sell", "sellTechnical")):
                    expected = formulas.evaluate(rule, values, row["day"], side)
                    self.assertEqual(row[key], expected["matched"] if expected["available"] else None)

    def test_latest_price_does_not_unlock_late_funds_or_disclosure(self):
        self.store.watch(A, "自选")
        for i in range(3):
            self.bar(i, 10)
            self.flow(i, seen=DAYS[3] + " 20:00:00" if i == 1 else None)
            self.save_pool(i)
        seen = DAYS[0] + " 18:30:00"
        row = statements._record(
            "report", A, "示例", "2025-03-31", DAYS[0], "临时财报", seen, dict(roe=9)
        )
        with patch("radar.base.timing.now", return_value=datetime.fromisoformat(seen)):
            fundamentals._save(self.db, [row])
        self.bar(0, 11, seen=DAYS[3] + " 19:00:00")
        result = self.compute(extra=[dict(metric=k, op=">", value=0) for k in ("main", "roe")])
        self.assertIn("财报", _sample(result, 0)["reason"])
        self.assertIn("资金", _sample(result, 1)["reason"])
        for i in (0, 1):
            for k in ("matched", "corrected", "current"):
                self.assertIsNone(_sample(result, i)[k])
        self.assertTrue(_sample(result, 2)["matched"])
        self.assertEqual(result["summary"]["coveragePct"], 33.3333)

    def test_no_silent_truncation_and_cancellation(self):
        self.store.watch(A, "自选")
        for i in range(3):
            self.bar(i, 10)
            self.save_pool(i)
        p = self.params()
        for stage in ("核对股票池", "读取日线", "核对资金", "重放历史", "模拟成交"):
            token = threading.Event()
            with self.assertRaises(InterruptedError):
                historical_universe_engine.compute(
                    self.path, p, token, lambda msg: token.set() if stage in msg else None
                )
        with (
            patch.object(historical_universe_engine, "_MAX_ROWS", 2),
            self.assertRaisesRegex(ValueError, "3 万"),
        ):
            self.compute()
        with (
            patch.object(historical_universe_engine, "_MAX_VERSIONS", 2),
            self.assertRaisesRegex(ValueError, "40 万"),
        ):
            self.compute()
        with self.db:
            self.db.executemany(
                "INSERT OR IGNORE INTO watch VALUES(?,?,?)",
                [(f"60{i:04d}", "自选", "") for i in range(201)],
            )
        with self.assertRaisesRegex(ValueError, "200 只"):
            self.compute()


if __name__ == "__main__":
    unittest.main()
