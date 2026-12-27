"""Point-in-time eligibility and A-share entitlement arithmetic on isolated data."""

import copy
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

from radar.app import core
from radar.backtest import daily_portfolio, historical_universe, historical_universe_engine
from radar.market import corporate_actions, execution

CODE = "600036"
DAYS = ["2025-11-24", "2025-11-25", "2025-11-26", "2025-11-27", "2025-11-28", "2025-12-01", "2025-12-02"]
FEE = dict.fromkeys(execution.DEFAULT_COSTS, 0)
EVENT = dict(
    code=CODE,
    notice="2025-11-15",
    register=DAYS[1],
    ex=DAYS[2],
    cash=10,
    bonus=3,
    transfer=5,
    paid=DAYS[4],
    listed=DAYS[3],
    source="交易所测试资料",
)


def bar(day, price):
    return dict(date=day, open=price, high=price, low=price, close=price, volume=500000)


class Settlement(unittest.TestCase):
    def calculate(self, action, exit_day=1, count=5, signal=0, after=5, stop=3):
        days = DAYS[:count]
        series = {d: bar(d, 10 if i < 2 else after) for i, d in enumerate(days)}
        series[days[2]]["prev"] = after
        original = copy.deepcopy(series)
        data = dict(days=days, bars={CODE: series})
        book = dict(
            capital=10000, maxPositions=1, holdingDays=10, takeProfit=0, stopLoss=stop, costs=FEE
        )
        signals = {days[signal]: [dict(code=CODE, name="示例", score=80, strategy="测试")]}
        rights = corporate_actions.Settlement({CODE: {days[2]: action}})
        result = daily_portfolio.run(
            dict(data, rights=rights),
            signals,
            book,
            sell_signals={days[exit_day]: [CODE]} if exit_day else {},
        )
        self.assertEqual(series, original)
        if not signal:
            self.assertEqual(result["orders"][0]["qty"], 1000)
        return result, rights

    def test_frozen_dividend_after_close_and_nav(self):
        r, s = self.calculate(EVENT)
        self.assertEqual([d["equity"] for d in r["curve"]], [10000] * 5)
        self.assertEqual([d["cash"] for d in r["curve"]], [10000, 0, 0, 9000, 10000])
        self.assertEqual([d["receivable"] for d in r["curve"]], [0, 0, 1000, 1000, 0])
        self.assertEqual(r["curve"][2]["frozen"], 800)
        self.assertFalse(r["orders"][1]["ok"])
        self.assertEqual(r["orders"][2]["qty"], 1800)
        self.assertEqual(r["orders"][2]["price"], 5)
        self.assertEqual(r["trades"][0]["pnl"], 0)
        self.assertEqual(s.receivable, 0)
        self.assertEqual(s.events[0]["unitCost"], 5)

    def test_no_false_stop_or_mutation(self):
        r, s = self.calculate(EVENT, exit_day=None)
        self.assertEqual(len(r["orders"]), 1)
        lot = r["positions"][0]
        self.assertEqual(lot["qty"], 1800)
        self.assertEqual(lot["entryPrice"], 10)
        self.assertEqual(lot["adjustedBasis"], 5)
        self.assertEqual(lot["pnl"], 0)
        self.assertEqual(r["metrics"]["unrealizedPnl"], 0)

    def test_post_record_buyer_gets_nothing_but_uses_reference(self):
        r, s = self.calculate(EVENT, signal=1, exit_day=None)
        self.assertEqual(s.events, [])
        self.assertEqual(r["orders"][0]["price"], 5)
        self.assertEqual(r["orders"][0]["qty"], 2000)
        self.assertEqual(r["metrics"]["final"], 10000)

    def test_only_cash_and_early_end(self):
        r, s = self.calculate(dict(EVENT, bonus=0, transfer=0, listed=""), count=3, after=9)
        self.assertEqual(r["trades"][0]["exitPrice"], 9)
        self.assertEqual(s.receivable, 100000)
        self.assertEqual(r["metrics"]["final"], 10000)
        self.assertEqual(r["metrics"]["realizedPnl"], 0)

    def test_projection_never_changes_future_or_inputs(self):
        raw = {d: dict(bar=bar(d, 10 if i < 2 else 5)) for i, d in enumerate(DAYS)}
        old = copy.deepcopy(raw)
        events = {DAYS[2]: EVENT}
        self.assertEqual(corporate_actions.project(raw, events, DAYS[1]), old)
        projected = corporate_actions.project(raw, events, DAYS[3])
        self.assertNotIn(DAYS[4], projected)
        self.assertEqual([x["bar"]["close"] for x in projected.values()], [5] * 4)
        self.assertEqual(raw, old)
        self.assertEqual(corporate_actions.reference(1, EVENT, cost=True), 0.01)
        with self.assertRaises(ValueError):
            corporate_actions.reference(1, EVENT)


class Versions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.c = core.Core(temp.name)
        self.addCleanup(lambda: self.c.db.close())
        self.c.switch("live")
        self.db = self.c.db.connection

    def save(self, stamp, op="saveRights33", **params):
        with patch("radar.base.timing.now", return_value=datetime.fromisoformat(stamp)):
            return corporate_actions.request(self.c, op, dict(EVENT, **params))

    def test_errors_never_save_and_cannot_forge_observation(self):
        for change in [
            dict(cash=-1),
            dict(listed=""),
            dict(paid=DAYS[0]),
            dict(code="123"),
            dict(register=DAYS[0]),
            dict(transfer=True),
            dict(notice=DAYS[3]),
            dict(cash="NaN"),
            dict(source=" "),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.save(DAYS[-1], **change)
        rows = self.save(DAYS[-1], seen="1999-01-01")["rows"]
        self.assertTrue(rows[0]["seen"].startswith(DAYS[-1]))
        self.assertFalse(rows[0]["eligible"])
        self.assertEqual(len(rows), 1)

    def test_revisions_void_and_cutoffs(self):
        self.save(DAYS[0])
        self.assertEqual(len(self.save(DAYS[1])["rows"]), 1)
        with self.assertRaisesRegex(ValueError, "修订"):
            self.save(DAYS[1], bonus=1)
        self.save(DAYS[2] + " 09:24:59", version=1, cash=12)
        self.save(DAYS[2] + " 09:25:01", version=2, cash=14)

        def chosen(policy, when=DAYS[-1]):
            return corporate_actions.schedule(self.db, "live", [CODE], DAYS[0], DAYS[-1], when, policy)[
                0
            ]

        self.assertEqual(chosen("known")[CODE][DAYS[2]]["cash"], 12)
        self.assertEqual(chosen("published")[CODE][DAYS[2]]["cash"], 14)
        self.assertEqual(chosen("known", DAYS[1])[CODE][DAYS[2]]["cash"], 10)
        self.save(DAYS[4], "voidRights33", version=3)
        self.assertFalse(chosen("published"))
        self.assertEqual(chosen("known")[CODE][DAYS[2]]["cash"], 12)
        with self.assertRaises(ValueError):
            self.save(DAYS[1], cash=1, version=4)

    def test_demo_and_saved_replay(self):
        self.c.switch("demo")
        p = historical_universe.prepare(
            self.c, dict(historical_universe.options(self.c, {})["defaults"], rights="known")
        )
        data = historical_universe_engine.compute(self.c.home / "demo.sqlite3", p)
        z = data["run"]["rights"]
        self.assertEqual(z["added"], 15)
        self.assertEqual(z["credited"], 150)
        self.assertEqual(z["rawMetrics"]["final"], 100974.55)
        self.assertEqual(z["rawSignals"], 189)
        key = historical_universe.save(self.c.db.connection, p, historical_universe.archive(p, data))
        self.assertEqual(historical_universe.report(self.c.db.connection, key)["run"]["rights"], z)
        self.assertFalse(self.db is self.c.db.connection)
