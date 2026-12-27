import json
import unittest
from collections import defaultdict
from copy import deepcopy
from datetime import date
from math import sqrt
from random import Random
from statistics import stdev
from threading import Event
from unittest.mock import patch

from radar.backtest.daily_portfolio import run
from radar.base import sessions as trading
from radar.market import execution as execution16

A, B, C, D = "600000", "000001", "300001", "600001"
INDEX = "sh000300"
FREE = dict.fromkeys(execution16.DEFAULT_COSTS, 0)
PARAMS = dict(capital=10_000, maxPositions=1, holdingDays=5, stopLoss=0, takeProfit=0, costs=FREE)


def _bar(day, opening=10, close=None, **extra):
    close = opening if close is None else close
    return (
        dict(
            date=day,
            open=opening,
            high=max(opening, close),
            low=min(opening, close),
            close=close,
            volume=1_000_000,
            finalized=True,
        )
        | extra
    )


def _data(count):
    days = []
    d = date(2025, 1, 24)
    for _ in range(count):
        days.append(d.isoformat())
        d = trading.next_session(d)
    bars = {code: {day: _bar(day) for day in days} for code in (A, B, C, D)}
    index = {day: _bar(day, 100) for day in days}
    d = date.fromisoformat(days[0])
    for _ in range(20):
        d = trading.previous_session(d)
        index[d.isoformat()] = _bar(d.isoformat(), 100)
    bars[INDEX] = index
    return dict(days=days, bars=bars, names={A: "甲", B: "乙", C: "丙", D: "丁"})


def _signal(code=A, score=90, strategy="放量突破"):
    return dict(code=code, score=score, strategy=strategy)


class Portfolio(unittest.TestCase):
    def test_round_trip_counts_each_charge_once_including_minimum_and_half_cent_tax(self):
        data = _data(3)
        d0, d1, d2 = data["days"]  # 1 月 24 日、27 日、春节后 2 月 5 日。
        data["bars"][A][d1] = _bar(d1, 10, 10.20)
        data["bars"][A][d2] = _bar(d2, 10.50)
        params = dict(PARAMS, capital=10100, holdingDays=1, costs=None)
        signals = {d0: [_signal()]}
        saved = deepcopy((data, signals, params))
        result = run(data, signals, params)
        self.assertEqual(saved, (data, signals, params))
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        buy, sell = result["orders"]
        self.assertEqual(
            (buy["signalDate"], buy["date"], sell["signalDate"], sell["date"]), (d0, d1, d1, d2)
        )
        self.assertEqual(
            (buy["qty"], buy["price"], buy["fees"], buy["cashFlow"]), (1000, 10.01, 5.1, -10015.1)
        )
        self.assertEqual((sell["price"], sell["fees"], sell["cashFlow"]), (10.49, 10.35, 10479.65))
        self.assertEqual([r["equity"] for r in result["curve"]], [10100, 10284.90, 10564.55])
        (t,) = result["trades"]
        self.assertEqual((t["name"], t["reason"], t["holdingDays"]), ("甲", "持有期满", 1))
        self.assertEqual(t["pnl"], 464.55)
        self.assertAlmostEqual(t["returnPct"], 464.55 / 10015.10 * 100, places=5)
        m = result["metrics"]
        self.assertEqual((m["final"], m["realizedPnl"], m["unrealizedPnl"]), (10564.55, 464.55, 0))
        for row in (t, m):
            self.assertEqual((row["commission"], row["stamp"], row["transfer"]), (10, 5.25, 0.20))
            self.assertEqual((row["fees"], row["slippage"]), (15.45, 20))
        self.assertIsNone(m["profitFactor"])

    def test_ranking_deduplication_rejected_buy_and_no_automatic_retry(self):
        data = _data(3)
        d0, d1, d2 = data["days"]
        data["bars"][A][d1] = _bar(d1, 11, 10.2)  # 涨停开盘，随后开板。
        signals = {
            d0: [_signal(D, 80), _signal(C, 80), _signal(B, 90, "平台突破"), _signal(B), _signal(A, 98)],
            d1: [_signal(B), _signal(D)],
            d2: [_signal(C)],
        }
        result = run(data, signals, dict(PARAMS, maxPositions=2))
        orders = result["orders"]
        self.assertEqual([o["code"] for o in orders], [A, B, C])
        self.assertIn("涨停", orders[0]["reason"])
        self.assertEqual(orders[1]["strategy"], "放量突破")
        self.assertEqual([o["qty"] for o in orders], [0, 500, 500])
        self.assertEqual(result["skipped"], {"重复信号": 1, "已满仓": 2, "已持仓": 1, "期末信号": 1})
        self.assertEqual(result["metrics"]["rejected"], 1)
        self.assertEqual(result["metrics"]["skipped"], 5)
        self.assertEqual([p["holdingDays"] for p in result["positions"]], [2, 2])

    def test_sell_then_buy_uses_previous_close_equity_capped_by_post_sale_cash(self):
        data = _data(3)
        d0, d1, d2 = data["days"]
        data["bars"][A][d1] = _bar(d1, 10, 10.50)
        data["bars"][B][d2] = _bar(d2, 10, 9.2)
        signals = {d0: [_signal()], d1: [_signal(A, 98), _signal(B)]}
        for opening, qty, cash in ((11.50, 2100, 2000), (9.50, 1900, 0)):
            with self.subTest(opening=opening):
                data["bars"][A][d2] = _bar(d2, opening)
                result = run(data, signals, dict(PARAMS, capital=20_000, holdingDays=1))
                orders = result["orders"]
                self.assertEqual(
                    [(o["side"], o["code"]) for o in orders], [("buy", A), ("sell", A), ("buy", B)]
                )
                self.assertEqual(result["curve"][1]["equity"], 21_000)
                self.assertEqual(result["skipped"], {"同开盘已卖出": 1})
                self.assertEqual(orders[-1]["qty"], qty)
                self.assertEqual(result["curve"][-1]["cash"], cash)

    def test_close_threshold_precedes_timeout_and_fills_at_next_open(self):
        data = _data(4)
        d0, d1, d2, d3 = data["days"]
        data["bars"][A][d1] = _bar(d1, 10, 10, high=10.8, low=9.2)
        for close, opening, cause in ((9.50, 9.00, "止损"), (10.50, 10.00, "止盈")):
            with self.subTest(cause=cause):
                data["bars"][A][d2] = _bar(d2, 10, close)
                data["bars"][A][d3] = _bar(d3, opening)
                params = dict(PARAMS, stopLoss=5, takeProfit=5, holdingDays=2)
                (t,) = run(data, {d0: [_signal()]}, params)["trades"]
                self.assertEqual((t["entryDate"], t["exitSignalDate"], t["exitDate"]), (d1, d2, d3))
                self.assertEqual((t["reason"], t["exitPrice"]), (cause, opening))
                self.assertEqual(t["pnl"], (opening - 10) * 1000)

    def test_pending_sale_survives_locked_open_gap_and_price_recovery(self):
        data = _data(6)
        d0, d1, d2, d3, d4, d5 = data["days"]
        series = data["bars"][A]
        series[d1] = _bar(d1, 10, 9.50)
        series[d2] = _bar(d2, 8.55, 9.20)
        del series[d3]
        series[d5] = _bar(d5, 9.90)
        result = run(data, {d0: [_signal()]}, dict(PARAMS, stopLoss=5))
        sales = result["orders"][1:]
        self.assertEqual([r["ok"] for r in sales], [False, False, False, True])
        self.assertIn("跌停", sales[0]["reason"])
        self.assertIn("缺失", sales[1]["reason"])
        self.assertIn("上一交易日", sales[2]["reason"])
        self.assertTrue(all(r["signalDate"] == d1 and r["trigger"] == "止损" for r in sales))
        self.assertEqual([r["equity"] for r in result["curve"]], [10000, 9500, 9200, 9200, 10000, 9900])
        self.assertTrue(any(A in text and "估值" in text for text in result["warnings"]))
        (t,) = result["trades"]
        self.assertEqual((t["reason"], t["holdingDays"], t["exitDate"]), ("止损", 4, d5))
        self.assertFalse(result["positions"])

    def test_unpriced_holding_stays_open_without_fictitious_exit_cost(self):
        data = _data(5)
        d0, d1, d2, d3, d4 = data["days"]
        series = data["bars"][A]
        series[d1] = _bar(d1, 10, 10.2)
        series[d2] = _bar(d2, 9, finalized=False)
        series[d3] = _bar(d3, 11, suspended=True)
        series[d4]["close"] = float("nan")
        result = run(
            data, {d0: [_signal()]}, dict(PARAMS, capital=10100, holdingDays=2, costs=None, stopLoss=5)
        )
        json.dumps(result, allow_nan=False)
        (p,) = result["positions"]
        self.assertEqual((p["priceDate"], p["price"], p["holdingDays"]), (d1, 10.2, 4))
        self.assertEqual((p["cost"], p["marketValue"], p["pnl"]), (10015.10, 10200, 184.90))
        self.assertEqual((p["pendingReason"], p["pendingDate"]), ("持有期满", d2))
        self.assertFalse(result["trades"])
        metrics = result["metrics"]
        self.assertIsNone(metrics["winRate"])
        self.assertEqual((metrics["filled"], metrics["rejected"]), (1, 2))
        self.assertEqual((metrics["fees"], metrics["slippage"]), (5.10, 10))
        self.assertEqual((metrics["realizedPnl"], metrics["unrealizedPnl"]), (0, 184.90))
        self.assertTrue(any("期末" in w for w in result["warnings"]))

    def test_mark_to_market_returns_drawdown_sharpe_and_closed_trade_denominators(self):
        data = _data(3)
        d0, d1, d2 = data["days"]
        signals = {d0: [_signal(c) for c in (A, B, C, D)]}
        for code, sale in zip((A, B, C, D), (10.5, 10.3, 9.6, 10)):
            data["bars"][code][d1] = _bar(d1, 10, 10.5)
            data["bars"][code][d2] = _bar(d2, sale)
        data["bars"][INDEX][d1] = _bar(d1, 101)
        data["bars"][INDEX][d2] = _bar(d2, 102)
        params = dict(PARAMS, maxPositions=4, capital=40000, holdingDays=1)
        result = run(data, signals, params)
        self.assertEqual([r["equity"] for r in result["curve"]], [40000, 42000, 40400])
        self.assertEqual([r["benchmarkPct"] for r in result["curve"]], [0, 1, 2])
        m = result["metrics"]
        self.assertEqual((m["totalReturn"], m["benchmarkReturn"], m["excessReturn"]), (1, 2, -1))
        self.assertAlmostEqual(m["maxDrawdown"], 100 * 1600 / 42000, places=5)
        self.assertEqual(result["curve"][-1]["drawdown"], m["maxDrawdown"])
        self.assertAlmostEqual(m["annualized"], 100 * (1.01**125 - 1), places=5)
        changes = [0.05, -1600 / 42000]
        self.assertAlmostEqual(m["sharpe"], sqrt(250) * sum(changes) / 2 / stdev(changes), places=5)
        self.assertEqual((m["profitFactor"], m["payoffRatio"]), (2, 1))
        self.assertEqual((m["wins"], m["flat"], m["losses"], m["trades"]), (2, 1, 1, 4))
        self.assertEqual((m["winRate"], m["avgReturn"]), (50, 1))
        group = next(r for r in result["regimes"] if r["label"] == "震荡")
        self.assertEqual(
            (group["trades"], group["avgReturn"], group["winRate"], group["pnl"]), (4, 1, 50, 400)
        )

    def test_regimes_use_signal_close_and_twenty_consecutive_prior_sessions(self):
        for price, expected in ((105, "上涨"), (104.99, "震荡"), (95, "下跌"), (95.01, "震荡")):
            with self.subTest(price=price):
                data = _data(3)
                d0, d1, _ = data["days"]
                index = data["bars"][INDEX]
                index[d0] = _bar(d0, price)
                index[d1] = _bar(d1, 200 - price)  # 开仓日指数跨过阈值，不能影响分组。
                params = dict(PARAMS, holdingDays=1)
                good = run(data, {d0: [_signal()]}, params)
                self.assertEqual(good["trades"][0]["regime"], expected)
                del index[sorted(index)[7]]  # 保留首尾，中途漏一天。
                short = run(data, {d0: [_signal()]}, params)
                self.assertEqual(short["trades"][0]["regime"], "样本不足")
                self.assertTrue(any("样本不足" in w for w in short["warnings"]))
                self.assertEqual(good["metrics"]["benchmarkReturn"], short["metrics"]["benchmarkReturn"])

    def test_benchmark_gaps_are_not_backfilled_or_rebased(self):
        for i, points in ((0, [None, None, None]), (1, [0, None, 3]), (2, [0, 1, None])):
            with self.subTest(missing=i):
                data = _data(3)
                index = data["bars"][INDEX]
                for day, level in zip(data["days"], (100, 101, 103)):
                    index[day] = _bar(day, level)
                index[data["days"][i]]["finalized"] = False
                result = run(data, {}, PARAMS)
                self.assertEqual([r["benchmarkPct"] for r in result["curve"]], points)
                m = result["metrics"]
                self.assertEqual(m["benchmarkReturn"], points[-1])
                self.assertEqual(m["excessReturn"], -3 if i == 1 else None)
                self.assertTrue(result["warnings"])

    def test_first_and_last_day_do_not_create_orders_and_empty_rates_stay_missing(self):
        data = _data(1)
        (d0,) = data["days"]
        signals = {d0: [_signal()], "2025-01-23": [_signal()]}
        result = run(data, signals, PARAMS)
        self.assertEqual(result["skipped"], {"期末信号": 1})
        self.assertFalse(result["orders"])
        self.assertEqual(result["curve"][0]["equity"], 10000)
        for key in ("annualized", "sharpe", "profitFactor", "winRate", "payoffRatio", "avgReturn"):
            self.assertIsNone(result["metrics"][key])
        longer = run(_data(3), {}, PARAMS)
        self.assertIsNone(longer["metrics"]["sharpe"])
        self.assertEqual(longer["metrics"]["annualized"], 0)

    def test_future_prices_and_signals_cannot_change_an_earlier_prefix(self):
        data = _data(6)
        days = data["days"]
        signals = {d: [_signal(c)] for d, c in zip(days, (A, B, C, D, A, B))}
        params = dict(PARAMS, maxPositions=2, holdingDays=2)
        full = run(data, signals, params)
        for n in range(1, len(days)):
            with self.subTest(cutoff=days[n - 1]):
                partial = deepcopy(data)
                partial["days"] = days[:n]
                for series in partial["bars"].values():
                    for future in days[n:]:
                        del series[future]
                result = run(partial, {d: signals[d] for d in days[:n]}, params)
                self.assertEqual(result["curve"], full["curve"][:n])
                for key, stamp in (("orders", "date"), ("trades", "exitDate")):
                    prefix = [r for r in full[key] if r[stamp] <= days[n - 1]]
                    self.assertEqual(result[key], prefix)
        # 同一天开盘后的行情变化可以影响收盘估值，不能改变当天开盘买入。
        data["bars"][A][days[1]] = _bar(days[1], 10, 9.20, high=10.70)
        changed = run(data, signals, params)
        self.assertEqual(changed["orders"][0], full["orders"][0])
        self.assertNotEqual(changed["curve"][1], full["curve"][1])

    def test_invalid_dates_parameters_and_cancellation(self):
        data = _data(3)
        d0, d1, d2 = data["days"]
        for invalid in ([], [d1, d0], [d0, d2], [d1, d1], ["2025-01-29"]):
            with self.assertRaises(ValueError):
                run(dict(data, days=invalid), {}, PARAMS)
        for invalid in (
            dict(capital=0),
            dict(capital=10.011),
            dict(maxPositions=0),
            dict(holdingDays=True),
            dict(stopLoss=-1),
            dict(takeProfit=float("nan")),
            dict(costs={"stampBps": -1}),
        ):
            with self.assertRaises(ValueError):
                run(data, {}, PARAMS | invalid)
        with self.assertRaisesRegex(ValueError, "信号"):
            run(data, {d0: [dict(_signal(), date=d2)]}, PARAMS)
        event = Event()
        match = execution16.match

        def cancel_after_order(*args, **kwargs):
            event.set()
            return match(*args, **kwargs)

        with patch.object(execution16, "match", side_effect=cancel_after_order) as called:
            with self.assertRaises(InterruptedError):
                run(data, {d1: [_signal()]}, PARAMS, cancel=event)
            with self.assertRaises(InterruptedError):
                run(data, {d0: [_signal()]}, PARAMS, cancel=event)
            self.assertEqual(called.call_count, 1)

    def test_daily_ledger_reconciles_across_missing_sessions_and_position_limits(self):
        data = _data(40)
        rng = Random(231)
        codes = [A, B, C, D, "688012"]
        for code in codes:
            series = data["bars"][code] = {}
            last = 1000
            for day in data["days"]:
                if rng.random() < 0.05:
                    continue
                opening = round(last * rng.uniform(0.97, 1.03))
                last = round(last * rng.uniform(0.94, 1.06))
                series[day] = _bar(day, opening / 100, last / 100)
        signals = {
            d: [_signal(c, rng.randint(75, 100)) for c in rng.choices(codes, k=6)] for d in data["days"]
        }
        for limit in (1, 3, 5):
            result = run(data, signals, dict(capital=100000.12, maxPositions=limit, holdingDays=3))
            metrics = result["metrics"]
            orders = defaultdict(list)
            for row in result["orders"]:
                orders[row["date"]].append(row)
            buys = sum(row["side"] == "buy" for row in result["orders"])
            self.assertEqual(metrics["skipped"] + buys, sum(map(len, signals.values())))
            cash, held, prices = 10000012, {}, {}
            for point in result["curve"]:
                day = point["date"]
                for order in orders[day]:
                    if not order["ok"]:
                        continue
                    code = order["code"]
                    if order["side"] == "buy":
                        self.assertNotIn(code, held)
                        held[code] = order["qty"], day
                        self.assertLessEqual(len(held), limit)
                    else:
                        qty, start = held.pop(code)
                        self.assertLess(start, day)
                        self.assertEqual(qty, order["qty"])
                    cash += round(order["cashFlow"] * 100)
                    self.assertGreaterEqual(cash, 0)
                for code in held:
                    if bar := data["bars"][code].get(day):
                        prices[code] = round(bar["close"] * 100)
                value = sum(prices[c] * qty for c, (qty, _) in held.items())
                self.assertEqual((point["cash"], point["positions"]), (cash / 100, len(held)))
                self.assertEqual(point["equity"], (cash + value) / 100)
            rows = result["positions"] + result["trades"]
            self.assertAlmostEqual(metrics["final"] - metrics["initial"], sum(r["pnl"] for r in rows))
            self.assertAlmostEqual(metrics["realizedPnl"], sum(r["pnl"] for r in result["regimes"]))
            for key in ("commission", "stamp", "fees", "transfer", "slippage"):
                self.assertAlmostEqual(metrics[key], sum(r[key] for r in rows))


if __name__ == "__main__":
    unittest.main()
