"""自定义策略交易、隔离验证、网格与本地快照。全部在临时行情库中进行。"""

import tempfile
import threading
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.app import core
from radar.backtest import strategy_engine, strategy_grid
from radar.market import demo, execution
from radar.strategy import formulas

CODES = ["000001", "000063"]
DAYS = [b["date"] for b in demo.history(CODES[0])][-40:]
ZERO = dict.fromkeys(execution.DEFAULT_COSTS, 0)
BUY = dict(logic="all", conditions=[dict(metric="close", op="=", value=10)])
SELL = dict(logic="any", conditions=[dict(metric="close", op=">=", value=10.5)])
STRATEGY = dict(name="收盘触发", buy=BUY, sell=SELL, takeProfit=0, stopLoss=0)
GRID = [
    dict(key="buy.0.value", values=[10, 10.2, 20]),
    dict(key="sell.0.value", values=[10.3, 10.7]),
]


class Tester(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.c = core.Core(temp.name)
        self.addCleanup(lambda: self.c.db.close())
        self.db = self.c.db.connection
        self.path = self.c.home / "demo.sqlite3"
        self.cancel = threading.Event()
        self.progress = []

    def prices(self, values, code=CODES[0], offset=0):
        rows = []
        for day, pair in zip(DAYS[offset:], values):
            op, close = pair if isinstance(pair, tuple) else (pair, pair)
            rows.append(
                dict(
                    date=day,
                    open=op,
                    high=max(op, close),
                    low=min(op, close),
                    close=close,
                    amount=1000000,
                    volume=100000,
                )
            )
        self.c.db.save_bars(code, rows)

    def params(self, **kwargs):
        values = dict(
            strategy=STRATEGY,
            start=DAYS[0],
            end=DAYS[2],
            pool="custom",
            codes=CODES[0],
            capital=10000,
            maxPositions=1,
            costs=ZERO,
            trainPct=60,
        )
        return strategy_grid.prepare(self.c, {**values, **kwargs})

    def compute(self, p):
        return strategy_engine.compute(self.path, p, self.cancel, self.progress.append)

    def test_custom_sell_is_decided_at_close_and_filled_next_open(self):
        self.prices([10, (10, 10.5), (10.4, 10.1)])
        run = self.compute(self.params())["run"]
        self.assertEqual([r["equity"] for r in run["curve"]], [10000, 10500, 10400])
        self.assertEqual(run["metrics"]["totalReturn"], 4)
        self.assertAlmostEqual(run["metrics"]["maxDrawdown"], 100 * 100 / 10500, places=5)
        (trade,) = run["trades"]
        self.assertEqual((trade["signalDate"], trade["entryDate"]), tuple(DAYS[:2]))
        self.assertEqual((trade["exitSignalDate"], trade["exitDate"]), tuple(DAYS[1:3]))
        self.assertEqual((trade["qty"], trade["reason"], trade["pnl"]), (1000, "卖出条件", 400))
        with_costs = self.compute(self.params(costs=dict(slippageBps=50)))["run"]
        self.assertGreater(with_costs["metrics"]["fees"], 0)
        self.assertEqual(with_costs["trades"][0]["entryPrice"], 10.05)
        self.assertLess(with_costs["metrics"]["totalReturn"], 4)

    def test_stop_exit_pending_retries_and_unrealized(self):
        for close, cause in [(10.5, "止盈"), (9.5, "止损")]:
            with self.subTest(cause=cause):
                self.prices([10, (10, close), round(close * 0.9, 2), close * 0.96])
                rule = dict(STRATEGY, takeProfit=5, stopLoss=5)
                run = self.compute(self.params(strategy=rule))["run"]
                self.assertEqual(run["trades"], [])
                self.assertEqual(run["positions"][0]["pendingReason"], cause)
                self.assertIn("跌停", run["orders"][1]["reason"])
                run = self.compute(self.params(strategy=rule, end=DAYS[3]))["run"]
                (trade,) = run["trades"]
                self.assertEqual(trade["reason"], cause)
                self.assertEqual((trade["exitSignalDate"], trade["exitDate"]), (DAYS[1], DAYS[3]))

    def test_two_assets_share_budget_no_fixed_holding_deadline_or_gap_fill(self):
        for code in CODES:
            self.prices([10] * 9, code)
        args = dict(end=DAYS[8], codes=CODES, maxPositions=2, strategy=dict(STRATEGY, sell=None))
        result = self.compute(self.params(**args))
        self.assertEqual([p["qty"] for p in result["run"]["positions"]], [500, 500])
        self.assertFalse(result["run"]["trades"])
        with self.db:
            self.db.execute("UPDATE bars SET finalized=0 WHERE code=? AND date=?", (CODES[0], DAYS[1]))
        run = self.compute(self.params(**args))
        self.assertEqual(run["info"]["missingBars"], 1)
        first = [o for o in run["run"]["orders"] if o["code"] == CODES[0]]
        self.assertFalse(first[0]["ok"])
        self.assertEqual(first[1]["signalDate"], DAYS[2])

    def test_holdout_cannot_affect_ranking_and_sensitivity(self):
        self.prices([10, 10.2, 10.5, 10.6, 10.8, 11, 10, 10.2, 10.5, 10.6])
        p = self.params(grid=GRID, end=DAYS[9], objective="return")
        original = formulas.prepare_series
        seen = []

        def observe(bars):
            seen.append(bars[-1]["date"])
            return original(bars)

        with patch.object(formulas, "prepare_series", side_effect=observe):
            result = self.compute(p)
        self.assertEqual(seen, [DAYS[5], DAYS[9]])
        self.assertEqual(result["training"]["end"], DAYS[5])
        self.assertEqual(result["run"]["start"], DAYS[6])
        self.assertEqual(result["run"]["curve"][0]["positions"], 0)
        self.assertEqual(len(result["rows"]), 6)
        self.assertFalse(result["rows"][-1]["filled"])
        self.assertEqual(result["rows"][0]["values"], [10, 10.7])
        for item in result["sensitivity"][0]["series"]:
            sample = [r["totalReturn"] for r in result["rows"] if r["values"][0] == item["value"]]
            self.assertAlmostEqual(item["meanReturn"], sum(sample) / len(sample), places=5)
        self.prices([10, 10.2, 9.8, 9.5], offset=6)
        changed = self.compute(p)
        for key in ("training", "rows", "selected", "sensitivity"):
            self.assertEqual(result[key], changed[key])
        self.assertNotEqual(
            result["run"]["metrics"]["totalReturn"], changed["run"]["metrics"]["totalReturn"]
        )
        self.assertIn("过拟合", "".join(changed["info"]["warnings"]))

    def test_validation_nested_fields_and_input_isolation(self):
        strategy = formulas.TEMPLATES[0]
        original = deepcopy(strategy)
        grid = [dict(key="buy.2.1.days", values=[5, 7]), dict(key="sell.0.streak", values=[1, 2])]
        self.assertEqual(strategy_engine.validate_grid(strategy, grid), 4)
        copy = strategy_engine.variant(strategy, grid, [5, 2])
        self.assertEqual(copy["sell"]["conditions"][0]["streak"], 2)
        self.assertEqual(strategy, original)
        for params in (
            dict(capital=0),
            dict(maxPositions=True),
            dict(end=DAYS[0]),
            dict(trainPct=100),
            dict(costs={"slippageBps": -1}),
            dict(objective="future"),
            dict(codes="XYZ"),
            dict(grid=GRID),
            dict(grid=GRID * 2),
            dict(grid=[GRID[0], GRID[0]]),
            *[
                dict(grid=[dict(key=k, values=v)])
                for k, v in [
                    ("stopLoss", [0, 101]),
                    ("takeProfit", [0, 0]),
                    ("buy.0.days", [1, 2]),
                    ("x", [1, 2]),
                    ("buy.0.streak", [1, 1.1]),
                    ("buy.0.value", [True, 2]),
                    ("sell.0.value", [float("nan"), 3]),
                ]
            ],
        ):
            with self.subTest(params=params), self.assertRaises(ValueError):
                self.params(**params)

    def test_report_survives_revisions_and_cancel_discards_partial_work(self):
        x = strategy_grid.options(self.c)["defaults"]
        p = strategy_grid.prepare(self.c, dict(x, grid=[dict(key="takeProfit", values=[3, 7])]))
        self.assertFalse(strategy_grid.recent(self.db))
        for phase in ("核对收盘", "训练段选参", "已锁定"):
            self.cancel.clear()
            with self.assertRaises(InterruptedError):
                strategy_engine.compute(
                    self.path, p, self.cancel, lambda msg: self.cancel.set() if phase in msg else None
                )
        self.cancel.clear()
        r = self.compute(p)
        for incomplete in (
            dict(r, rows=[]),
            dict(r, run={}),
            dict(r, training={}),
            dict(r, sensitivity=[]),
        ):
            with self.assertRaises(ValueError):
                strategy_grid.save(self.db, p, incomplete)
        self.assertFalse(strategy_grid.recent(self.db))
        key = strategy_grid.save(self.db, p, r)
        snapshot = strategy_grid.report(self.db, key)
        self.prices([1, 1, 1])
        self.assertEqual(strategy_grid.report(self.db, key), snapshot)
        self.assertEqual(strategy_grid.recent(self.db)[0]["count"], 2)
        self.c.switch("live")
        self.assertFalse(strategy_grid.recent(self.c.db.connection))
        with self.assertRaises(ValueError):
            strategy_grid.report(self.c.db.connection, key)

    def test_desk_honors_token_and_does_not_save_after_cancel(self):
        b = SimpleNamespace(core=self.c, jobs={}, hub=Mock(), services=Mock(), send=Mock())
        b.services.scanner_active.return_value = False
        desk = strategy_grid.Desk(b)
        p = self.params()
        desk.request("runTester26", p)
        name, worker = b.hub.run.call_args.args
        token = b.jobs[name] = threading.Event()
        result = worker(token, Mock())
        desk.receive(name, "done", result, threading.Event())
        self.assertIs(b.jobs[name], token)
        desk.request("stopTester26", {})
        desk.receive(name, "done", result, token)
        self.assertFalse(b.jobs)
        self.assertFalse(strategy_grid.recent(self.db))


if __name__ == "__main__":
    unittest.main()
