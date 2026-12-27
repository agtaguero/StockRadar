import json
import tempfile
import unittest
from datetime import datetime
from statistics import correlation
from unittest.mock import patch

from radar.app import core
from radar.backtest import daily_account as paper16
from radar.base import timing
from radar.market import demo
from radar.portfolio import stress as stress24

A, B, C = "000001", "600036", "002463"
START, DAY, MISSING = "2025-12-11", "2025-12-12", "2025-12-15"


class StressTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.core = core.Core(temp.name)
        self.addCleanup(lambda: self.core.db.close())
        self.db = self.core.db.connection

    def call(self, **x):
        changes = self.db.total_changes
        data = stress24.request(self.core, "stress24", x)
        self.assertEqual(changes, self.db.total_changes)
        json.dumps(data, allow_nan=False)
        return data

    def paper(self, op, **args):
        return paper16.request(self.db, "demo", op, args, today="2025-12-17")

    def open(self):
        self.paper("openPaper16", name="模拟", start=START, capital=100000)

    def buy(self, code):
        self.paper("orderPaper16", account=1, code=code, side="buy", qty=100)

    def holdings(self, *codes, equity=10000):
        with self.db:
            self.db.execute("DELETE FROM positions")
            self.db.execute(
                "INSERT OR REPLACE INTO risk19 VALUES(0,?)", (json.dumps(dict(equity=equity)),)
            )
        for code in codes:
            self.core.db.position(code, 12, 100)
            self.core.q[code].update(price=10)

    def test_read_only_demo_and_outer_transaction(self):
        self.db.execute("BEGIN")
        self.db.execute("INSERT OR REPLACE INTO peaks19 VALUES(?,1)", (B,))
        self.db.execute("PRAGMA query_only=1")
        r = self.call()
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(
            self.db.execute("SELECT price FROM peaks19 WHERE code=?", (B,)).fetchone()[0], 1
        )
        self.db.rollback()
        self.assertEqual((r["cash"], r["marketValue"], r["equity"]), (266435, 233565, 500000))
        self.assertEqual(
            (r["pnl"], r["afterEquity"], r["afterValue"]), (-11678.25, 488321.75, 221886.75)
        )
        self.assertEqual(r["afterPct"], round(221886.75 / 488321.75 * 100, 6))
        self.assertEqual(r["correlation"]["valid"], 3)
        self.assertAlmostEqual(sum(p["contributionPct"] for p in r["positions"]), r["returnPct"])

    def test_precedence_mixed_gains_and_gross_loss(self):
        self.holdings(A, B, C)
        r = self.call(marketPct=-5, sectorShocks={"银行": -20}, stockShocks={A: 12.5})
        pos = {p["code"]: p for p in r["positions"]}
        self.assertEqual([pos[k]["source"] for k in (A, B, C)], ["个股", "行业", "市场"])
        self.assertEqual([pos[k]["pnl"] for k in (A, B, C)], [125, -200, -50])
        self.assertEqual([pos[k]["lossSharePct"] for k in (A, B, C)], [0, 80, 20])
        self.assertEqual((r["grossLoss"], r["pnl"], r["returnPct"]), (250, -125, -1.25))
        self.assertEqual((r["cash"], r["afterEquity"], r["afterValue"]), (7000, 9875, 2875))
        self.assertEqual(pos[B]["afterWeightPct"], round(80000 / 9875, 6))
        isolated = self.call(marketPct=0, sectorShocks={"银行": -10}, stockShocks={A: 0})
        self.assertEqual(isolated["pnl"], -100)

    def test_money_rounding_no_losses_and_zero_equity(self):
        self.holdings(A, equity=1000)
        self.core.db.position(A, 1, 1)
        self.core.q[A]["price"] = 10.01
        self.assertEqual(self.call(marketPct=-50)["pnl"], -5.01)
        up = self.call(marketPct=50)
        self.assertEqual(up["pnl"], 5.01)
        self.assertIsNone(up["positions"][0]["lossSharePct"])
        self.holdings(A, equity=1000)
        wiped = self.call(marketPct=-100)
        self.assertEqual((wiped["afterEquity"], wiped["returnPct"]), (0, -100))
        self.assertIsNone(wiped["afterPct"])
        self.assertIsNone(wiped["positions"][0]["afterWeightPct"])

    def test_no_fabricated_cash_or_partial_aggregates(self):
        for equity in (None, 500):
            self.holdings(A, B, equity=equity)
            data = self.call()
            self.assertIsNone(data["cash"])
            self.assertIsNone(data["afterPct"])
            self.assertIsNone(data["returnPct"])
            self.assertEqual(data["pnl"], -100)
            self.assertTrue(data["notes"])
        self.holdings(A, B)
        original = self.core.q[A]
        for changes in (
            dict(suspended=True),
            dict(adjusted=True),
            dict(time="2025-12-17"),
            dict(time=START + " 15:00:00"),
            dict(volume=0),
            dict(price=10.123),
            dict(code=B),
        ):
            self.core.q[A] = dict(original, **changes)
            data = self.call()
            for key in (
                "cash",
                "equity",
                "totalPct",
                "afterValue",
                "grossLoss",
                "pnl",
                "returnPct",
                "marketValue",
            ):
                self.assertIsNone(data[key], key)
            self.assertTrue(data["notes"])
            self.assertEqual(data["positions"][0]["pnl"], -50)
            self.assertIsNone(data["positions"][0]["lossSharePct"])

    def test_empty_and_missing_industry(self):
        self.holdings()
        self.assertEqual(self.call()["cash"], 10000)
        self.holdings(A)
        self.core.q[A]["sector"] = "未分类"
        r = self.call()
        self.assertEqual(r["pnl"], -50)
        self.assertIn("未分类", "".join(r["notes"]))
        with self.assertRaises(ValueError):
            self.call(sectorShocks={"未分类": -5})

    def test_inputs_and_mode_isolation(self):
        self.open()
        for args in (
            dict(account=True),
            dict(account=-1),
            dict(account=2),
            dict(account=0.0),
            dict(window=60.0),
            dict(window=0),
            dict(window=21),
            dict(stockShocks=[]),
            dict(marketPct=True),
            dict(marketPct=float("nan")),
            dict(marketPct=float("inf")),
            dict(marketPct="0"),
            dict(marketPct=0.001),
            dict(marketPct=-100.01),
            dict(stockShocks={B: 101}),
            dict(stockShocks={A: 0}),
            dict(sectorShocks={"不存在": 0}),
            dict(sectorShocks={"银行": None}),
            dict(day=DAY),
            dict(equity=5),
            dict(positions=[]),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.call(**args)
        self.core.switch("live")
        self.db = self.core.db.connection
        with self.assertRaises(ValueError):
            self.call(account=1)
        self.assertEqual(len(self.call()["accounts"]), 1)

    def test_paper_ledger_only_no_future_quote_or_pending_positions(self):
        self.open()
        self.buy(A)
        self.buy(B)
        empty = self.call(account=1)
        self.assertEqual((empty["positions"], empty["equity"], empty["cash"]), ([], 100000, 100000))
        result = self.paper("stepPaper16", account=1, days=1)
        self.buy(C)
        r = self.call(account=1)
        self.assertEqual((r["day"], r["correlation"]["end"]), (DAY, DAY))
        self.assertEqual(r["cash"], result["summary"]["cash"])
        self.assertEqual(r["equity"], result["summary"]["equity"])
        self.assertEqual({p["code"] for p in r["positions"]}, {A, B})
        self.assertEqual({p["sector"] for p in r["positions"]}, {"银行"})
        with self.db:
            self.db.execute("DELETE FROM bars WHERE date>?", (DAY,))
        self.core.q = {}
        self.core.market_info = dict(day=DAY, all=True, classifications={A: dict(sector="未来")})
        self.assertEqual(r, self.call(account=1))
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM paper16_orders WHERE status='pending'").fetchone()[0],
            1,
        )

    def test_stale_paper_price_stays_unavailable_after_data_repair(self):
        self.open()
        self.buy(A)
        self.paper("stepPaper16", account=1, days=1)
        with self.db:
            self.db.execute("DELETE FROM bars WHERE date=? AND code=?", (MISSING, A))
        self.paper("stepPaper16", account=1, days=1)
        self.paper("stepPaper16", account=1, days=1, skipMissing=MISSING)
        self.core.db.save_bars(A, demo.history(A))
        r = self.call(account=1)
        self.assertIsNone(r["positions"][0]["price"])
        self.assertIsNone(r["pnl"])
        self.assertIsNone(r["afterEquity"])
        self.assertIn("旧价", "".join(r["notes"]))

    def test_matrix_aligns_by_session_and_skips_unknown_gaps(self):
        self.holdings(A, B)
        a, b = (demo.history(c)[-61:] for c in (A, B))
        with self.db:
            self.db.execute("DELETE FROM bars WHERE code=? AND date=?", (A, a[8]["date"]))
            self.db.execute("UPDATE bars SET finalized=0 WHERE code=? AND date=?", (B, b[19]["date"]))
        self.core.db.save_bars(
            B,
            [
                dict(b[30], adjusted=True),
                dict(b[36], exRight=True),
                dict(b[42], suspended=True),
                dict(b[50], prev=99),
            ],
        )
        indices = sorted(set(range(1, 61)) - {8, 9, 19, 20, 30, 31, 36, 37, 42, 43, 50})

        def returns(series):
            return [series[n]["close"] / series[n - 1]["close"] - 1 for n in indices]

        pair = self.call()["correlation"]["matrix"][0][1]
        self.assertEqual(pair["n"], 49)
        self.assertAlmostEqual(pair["corr"], correlation(returns(a), returns(b)), places=6)
        short = self.call(window=20)["correlation"]
        self.assertEqual(short["valid"], 0)
        self.assertIsNone(short["matrix"][0][1]["corr"])
        self.assertEqual(short["matrix"][0][1]["reason"], "样本不足")

    def test_perfect_correlation_and_constant_series(self):
        self.holdings(A, B, C)
        self.core.db.save_bars(B, demo.history(A))
        m = self.call(window=120)["correlation"]
        self.assertEqual(m["matrix"][1][0], m["matrix"][0][1])
        self.assertEqual(m["high"][0]["corr"], 1)
        self.assertEqual(m["high"][0]["n"], 120)
        self.core.db.save_bars(C, [dict(v, open=25, low=25, high=25, close=25) for v in demo.history(A)])
        m = self.call()["correlation"]
        self.assertEqual(m["valid"], 1)
        i = m["codes"].index(C)
        self.assertEqual(m["matrix"][i][m["codes"].index(A)]["reason"], "收益无波动")
        self.assertIsNone(m["matrix"][i][i]["corr"])

    def test_live_intraday_keeps_current_price_out_of_history(self):
        self.holdings(A, B)
        self.core.mode = "live"
        for code in (A, B):
            self.core.q[code]["time"] = "2025-12-17 10:00:00"
        with patch.object(timing, "now", return_value=datetime(2025, 12, 17, 10, 1)):
            r = self.call()
            self.assertEqual((r["day"], r["correlation"]["end"]), ("2025-12-17", "2025-12-16"))
            self.assertEqual(r["pnl"], -100)
        with patch.object(timing, "now", return_value=datetime(2025, 12, 17, 10, 3)):
            self.assertIsNone(self.call()["pnl"])

    def test_anticorrelation_is_not_a_positive_alert(self):
        self.holdings(A, B)
        dates = [bar["date"] for bar in demo.history(A)[-21:]]
        for code, first, second in ((A, 10, 10.1), (B, 10.1, 10)):
            self.core.db.save_bars(
                code,
                [
                    dict(date=day, open=v, high=v, low=v, close=v, volume=1000)
                    for day, v in zip(dates, [first, second] * 11)
                ],
            )
        matrix = self.call(window=20)["correlation"]
        self.assertEqual(matrix["valid"], 1)
        self.assertEqual(matrix["matrix"][0][1]["corr"], -1)
        self.assertFalse(matrix["high"])

    def test_matrix_cap_does_not_drop_smaller_exposures(self):
        self.holdings(equity=100000)
        for i in range(51):
            code = str(600000 + i)
            self.core.q[code] = dict(self.core.q[A], code=code, price=10)
            self.core.db.position(code, 10, 100)
        r = self.call()
        self.assertEqual(r["pnl"], -2550)
        self.assertEqual(len(r["positions"]), 51)
        self.assertEqual(len(r["correlation"]["codes"]), 50)
        self.assertIn("50 只", "".join(r["notes"]))
