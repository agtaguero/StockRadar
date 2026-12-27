import unittest
from collections import Counter
from copy import deepcopy
from datetime import date
from time import perf_counter

from radar.base import sessions as trading
from radar.market import demo
from radar.strategy.swing import evaluate

STRATEGIES = ["MA20 回踩", "多头排列", "平台突破", "趋势反转", "周线趋势", "相对强度"]
VOLUME = 10_000_000


def candle(close, volume=VOLUME):
    return dict(
        open=close,
        close=close,
        high=round(close + 0.04, 2),
        low=round(close - 0.04, 2),
        volume=volume,
        amount=close * volume,
    )


def trend(end="2025-12-17", count=60):
    day = date.fromisoformat(end)
    rows = []
    for i in reversed(range(count)):
        rows.append(dict(date=day.isoformat(), **candle(round(10 + 0.02 * i, 2))))
        day = trading.previous_session(day)
    return rows[::-1]


def quote(bars, clock="15:00:00"):
    return dict(time=bars[-1]["date"] + " " + clock, prev=bars[-2]["close"], price=bars[-1]["close"])


def signals(bars, benchmark=0, clock="15:00:00"):
    return evaluate(quote(bars, clock), bars, {"benchmark20": benchmark})


class DailyRules(unittest.TestCase):
    def test_pullback_uses_the_deepest_days_own_average_and_volume(self):
        bars = trend()
        bars[-2].update(candle(11.04, 8_000_000), low=10.91)
        bars[-1].update(candle(11.18, 20_000_000), low=11)
        row = signals(bars)[0]
        self.assertTrue(row["matched"])
        self.assertIn(bars[-2]["date"], "".join(row["reasons"]))
        self.assertEqual(row["volumeScore"], 100)
        self.assertEqual(row["stop"], 10.69)
        bars[-2]["volume"] = VOLUME
        self.assertTrue(signals(bars)[0]["matched"])
        bars[-2]["volume"] += 1
        self.assertFalse(signals(bars)[0]["matched"])
        bars[-2]["volume"] = VOLUME
        bars[-3]["low"] = 10.50
        self.assertFalse(signals(bars)[0]["matched"])

    def test_alignment_is_strict_and_compares_disjoint_volume_windows(self):
        bars = trend()
        for b in bars[-5:]:
            b["volume"] = 8_000_000
        row = signals(bars)[1]
        self.assertTrue(row["matched"])
        self.assertEqual((row["anchor"], row["volumeScore"]), (11.09, 60))
        bars[-1]["volume"] -= 1
        self.assertFalse(signals(bars)[1]["matched"])
        for b in bars[-10:]:
            b.update(candle(11.10))
        self.assertFalse(signals(bars)[1]["matched"])
        self.assertLess(signals(bars)[1]["technical"], row["technical"])

    def test_platform_excludes_current_high_and_current_volume(self):
        bars = trend()
        for b in bars[-21:-1]:
            b.update(candle(10.50), high=11, low=10)
        bars[-1].update(candle(11.01, 15_000_000), high=11.05, low=10.97)
        row = signals(bars)[2]
        self.assertTrue(row["matched"])
        self.assertEqual((row["anchor"], row["stop"], row["volumeScore"]), (11, 10.67, 100))
        for change in ({"volume": 14_999_999}, {"close": 11, "low": 10.90}, {"high": 11.06}):
            with self.subTest(change=change):
                self.assertFalse(signals(bars[:-1] + [{**bars[-1], **change}])[2]["matched"])
        bars[-21]["low"] = 9.99
        self.assertFalse(signals(bars)[2]["matched"])

    def test_reversal_requires_a_fresh_cross_from_weakness_and_expanding_volume(self):
        bars = trend()
        for b in bars[-25:-10]:
            b.update(candle(12))
        for b in bars[-10:-1]:
            b.update(candle(10))
        bars[-1].update(candle(11.20, 11_000_000))
        row = signals(bars)[3]
        self.assertTrue(row["matched"])
        self.assertEqual((row["technical"], row["volumeScore"]), (100, 80))
        self.assertIn("尚未上行", "".join(row["risks"]))
        bars[-1]["volume"] -= 1
        self.assertFalse(signals(bars)[3]["matched"])
        bars[-1]["volume"] += 1
        bars[-2].update(candle(11.40))
        self.assertFalse(signals(bars)[3]["matched"])
        for b in bars[-25:-1]:
            b.update(candle(10))
        self.assertFalse(signals(bars)[3]["matched"])

    def test_falling_average_alone_cannot_trigger_reversal(self):
        bars = trend()
        for b in bars[-25:-10]:
            b.update(candle(12))
        bars[-21].update(candle(15))
        for b in bars[-10:-2]:
            b.update(candle(10))
        # MA20 falls from 11.31 to 11.1175, crossing the price while the stock itself falls.
        bars[-2].update(candle(11.20))
        bars[-1].update(candle(11.15, 12_000_000))
        self.assertFalse(signals(bars)[3]["matched"])

    def test_relative_strength_is_excess_in_percentage_points(self):
        bars = trend()
        bars[-21].update(candle(10))
        bars[-1].update(candle(11))
        row = signals(bars, 7)[5]
        self.assertTrue(row["matched"])
        self.assertIn("+3.00 个百分点", "".join(row["reasons"]))
        self.assertFalse(signals(bars, 7.0001)[5]["matched"])
        self.assertTrue(signals(bars, 0)[5]["matched"])
        bars[-21].update(candle(11.10))
        self.assertFalse(signals(bars, -8)[5]["matched"])

    def test_missing_benchmark_and_misaligned_dates_are_not_zero(self):
        bars = trend()
        for missing in (None, float("nan"), float("inf"), False):
            row = signals(bars, missing)[5]
            self.assertFalse(row["available"] or row["matched"])
            self.assertIn("沪深300", row["missing"])
            for field in ("technical", "volumeScore", "anchor", "stop"):
                self.assertIsNone(row[field])
        bars = trend(count=61)
        del bars[-7]
        row = signals(bars)[5]
        self.assertFalse(row["available"])
        self.assertIn("未对齐", row["missing"])


class CompleteWeeks(unittest.TestCase):
    def test_friday_waits_for_confirmed_close_and_ignores_incomplete_week(self):
        bars = trend("2025-12-12")
        before = signals(bars, clock="14:59:59")[4]
        self.assertIn("2025-12-05", before["reasons"][0])
        self.assertTrue(before["matched"])
        after = signals(bars)[4]
        self.assertIn("2025-12-12", after["reasons"][0])
        self.assertTrue(after["matched"])
        for b in bars[-5:]:
            b.update(candle(8, 2_000_000))
        self.assertEqual(signals(bars, clock="14:59:59")[4], before)
        self.assertFalse(signals(bars)[4]["matched"])
        bars[-1]["finalized"] = False
        self.assertEqual(signals(bars)[4], before)

    def test_two_session_holiday_week_uses_daily_mean_volume(self):
        bars = trend("2025-09-30")
        for b in bars[-2:]:
            b["volume"] = 8_000_000
        row = signals(bars)[4]
        self.assertTrue(row["matched"])
        self.assertIn("2025-09-30", row["reasons"][0])
        self.assertIn("2 个交易日", row["reasons"][-1])
        self.assertEqual(row["volumeScore"], 60)
        self.assertIn("2025-09-26", signals(bars, clock="14:59:59")[4]["reasons"][0])
        bars[-1]["volume"] -= 1
        self.assertFalse(signals(bars)[4]["matched"])

    def test_cross_year_and_whole_week_closures(self):
        for end, expected in (
            ("2025-12-31", "2025-12-31"),
            ("2026-01-05", "2025-12-31"),
            ("2026-02-24", "2026-02-13"),
        ):
            with self.subTest(end=end):
                row = signals(trend(end))[4]
                self.assertTrue(row["available"])
                self.assertIn(expected, row["reasons"][0])

    def test_absent_or_unconfirmed_session_does_not_shift_week_boundaries(self):
        for mode in ("gap", "pending"):
            bars = trend(count=61)
            day = bars[-30]["date"]
            if mode == "gap":
                del bars[-30]
            else:
                bars[-30]["finalized"] = False
            rows = signals(bars)
            self.assertFalse(rows[4]["available"])
            self.assertIn(day, rows[4]["missing"])
            self.assertTrue(rows[5]["available"])


class Evaluation(unittest.TestCase):
    def test_no_future_data_mutation_or_missing_row_omission(self):
        bars = trend(count=68)
        q = quote(bars[:60])
        context = {"benchmark20": 0}
        first = evaluate(q, bars[:60], context)
        for b in bars[60:]:
            b.update(candle(1000, 1))
        backup = deepcopy((q, bars, context))
        self.assertEqual(evaluate(q, bars, context), first)
        self.assertEqual((q, bars, context), backup)
        missing = evaluate(q, bars[1:], context)
        self.assertEqual([row["strategy"] for row in missing], STRATEGIES)
        self.assertTrue(all(not r["available"] and r["missing"] for r in missing))

    def test_offline_quotes_cover_all_strategies_with_distinct_scores(self):
        index = demo.history("sh000300")
        benchmark = (index[-1]["close"] / index[-21]["close"] - 1) * 100
        matches, distinct = Counter(), {name: set() for name in STRATEGIES}
        for q in demo.quotes():
            if not q["code"].isdigit():
                continue
            rows = evaluate(q, demo.history(q["code"])[-60:], {"benchmark20": benchmark})
            self.assertEqual([row["strategy"] for row in rows], STRATEGIES)
            for row in rows:
                name = row["strategy"]
                distinct[name].add(row["technical"])
                matches[name] += int(row["matched"])
                self.assertTrue(row["available"])
                self.assertEqual(row["missing"], "")
                self.assertIn("量", row["trigger"])
                self.assertGreaterEqual(len(row["reasons"]), 3)
                self.assertIsInstance(row["risks"], list)
                self.assertTrue(0 < row["stop"] < row["anchor"])
                for field in ("technical", "volumeScore"):
                    self.assertIs(type(row[field]), int)
                    self.assertTrue(0 <= row[field] <= 100)
        self.assertEqual([matches[name] for name in STRATEGIES], [8, 12, 5, 1, 22, 21])
        self.assertTrue(all(len(scores) >= 8 for scores in distinct.values()))

    def test_batch_evaluation_time(self):
        bars = trend()
        q, context = quote(bars), {"benchmark20": 1.5}
        started = perf_counter()
        for _ in range(1000):
            evaluate(q, bars, context)
        self.assertLess(perf_counter() - started, 3)


if __name__ == "__main__":
    unittest.main()
