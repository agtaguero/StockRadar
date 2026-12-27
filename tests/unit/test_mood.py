import json
import unittest
from copy import deepcopy
from unittest.mock import Mock

from radar.market import demo
from radar.market.breadth import summarize


def quote(code="600000", price=10, prev=10, **overrides):
    return {
        "code": code,
        "name": "示例",
        "time": "2025-12-17 15:00:00",
        "source": "测试源",
        "prev": prev,
        "price": price,
        "open": price,
        "high": price,
        "low": price,
        "volume": 1200,
        "amount": price * 1200,
        **overrides,
    }


def bar(day, price, **overrides):
    return dict(date=day, open=price, high=price, low=price, close=price, volume=1200) | overrides


def empty(_):
    return []


class SampleTests(unittest.TestCase):
    def test_empty_does_not_impute_zero(self):
        result = summarize([], empty)
        self.assertEqual(result["count"], 0)
        self.assertIsNone(result["yesterday"]["count"])
        for key in ("amount", "score", "limitUp", "limitDown", "height", "broken", "breakRate"):
            self.assertIsNone(result[key], key)
        json.dumps(result, allow_nan=False)

    def test_single_day_tradeable_sh_sz_only_deduplicated(self):
        quotes = [
            quote(price=9, time="2025-12-17 14:59:59"),
            quote(price=10.2, amount=10_000_000),
            quote("300001", price=9.6, amount=0),
            quote("688001", price=10, amount=None),
            quote("000001", price=10, amount=float("nan")),
            quote("600001", time="2025-12-16 15:00:00"),
            quote("600002", time=""),
            quote("600003", time="2025-12-20 15:00:00"),
            quote("600004", volume=0),
            quote("600005", suspended=True),
            quote("600006", price=float("inf")),
            quote("600007", prev=0),
            quote("600008", price=10.005),
            quote("600009", quality="已过期"),
            quote("600010", time="2025-12-17 15:00:00+00:00"),
            quote("sh000001"),
            quote("920001"),
            quote("999999"),
        ]
        history = Mock(return_value=[])
        result = summarize(quotes, history)
        self.assertEqual((result["date"], result["count"], result["skipped"]), ("2025-12-17", 4, 14))
        self.assertEqual((result["up"], result["flat"], result["down"]), (1, 2, 1))
        self.assertEqual((result["amountCount"], result["amount"]), (1, 10_000_000))
        self.assertEqual(result["sources"], {"测试源": 4})
        self.assertEqual(history.call_count, 4)
        self.assertEqual(result["rows"][0]["price"], 10.2)
        json.dumps(result, allow_nan=False)

    def test_demo_history_not_modified_and_no_index_turnover(self):
        quotes = demo.quotes()
        bars = {q["code"]: demo.history(q["code"])[-40:] for q in quotes}
        backup = deepcopy((quotes, bars))
        result = summarize(quotes, bars.get)
        stocks = [q for q in quotes if q["code"].isdigit()]
        self.assertEqual(result["count"], len(stocks))
        self.assertEqual(result["amount"], sum(q["amount"] for q in stocks))
        self.assertEqual(result["yesterday"]["checked"], len(stocks))
        self.assertEqual((quotes, bars), backup)
        json.dumps(result, allow_nan=False)


class LimitTests(unittest.TestCase):
    def test_fen_half_up_on_final_price_and_minimum_tick(self):
        for code, prev, upper, lower in [
            ("600001", 10.05, 11.06, 9.05),
            ("000001", 2.15, 2.37, 1.94),
            ("003001", 0.04, 0.05, 0.03),
            ("300001", 10, 12, 8),
            ("301001", 2.54, 3.05, 2.03),
            ("688001", 10, 12, 8),
        ]:
            with self.subTest(code=code):
                for price in (upper, lower):
                    result = summarize([quote(code, price, prev)], empty)
                    row = result["rows"][0]
                    self.assertEqual((row["upper"], row["lower"]), (upper, lower))
                    self.assertEqual(result["limitUp"], int(price == upper))
                    self.assertEqual(result["limitDown"], int(price == lower))
        near = summarize([quote(price=11.05, prev=10.05)], empty)
        self.assertEqual((near["limitUp"], near["broken"], near["height"]), (0, 0, 0))
        self.assertIsNone(near["breakRate"])

    def test_exception_names_conflicts_and_bad_ranges_excluded_only_from_limits(self):
        names = [
            "*ST样例",
            " s t 甲",
            "＊ＳＴ甲",
            "退市样例",
            "Ｎ示例",
            "C示例",
            "XD样例",
            "DR样例",
            "XR样例",
        ]
        quotes = [quote(f"60000{i}", 11, name=name) for i, name in enumerate(names)]
        quotes.extend(
            [
                quote("600010", 11, high=11.01),
                quote("600011", 11, low=0),
                quote("600012", 11, high=None),
                quote("600013", 11),
                quote("600014", 11, source="本地 CSV"),
            ]
        )
        result = summarize(quotes, lambda c: [bar("2025-12-16", 9)] if c == "600013" else [])
        self.assertEqual(result["up"], len(quotes))
        self.assertEqual(result["limitCount"], 0)
        self.assertIsNone(result["limitUp"])
        self.assertIsNone(result["height"])
        for row in result["rows"]:
            self.assertTrue(row["exclude"])
            self.assertIsNone(row["yesterday"])

    def test_touch_failures_resealed_and_limit_down_after_touch(self):
        quotes = [
            quote(price=11, low=9.8),
            quote("000001", 10.99, high=11),
            quote("600001", 9, high=11),
            quote("300001", 11, high=11.6),
            quote("600002", 10.99),
        ]
        result = summarize(quotes, empty)
        self.assertEqual((result["limitUp"], result["limitDown"]), (1, 1))
        self.assertEqual((result["broken"], result["touched"]), (2, 3))
        self.assertAlmostEqual(result["breakRate"], 200 / 3)
        row = next(r for r in result["rows"] if r["code"] == "600001")
        self.assertTrue(row["broken"] and row["limitDown"])
        self.assertEqual(result["height"], 1)
        self.assertTrue(result["heightFloor"])

    def test_intraday_quote_wins_no_lookahead_and_yesterday_mean(self):
        quotes = [
            quote("600000", 13.31, 12.1, time="2025-12-17 10:30:00"),
            quote("600001", 10.45, 11),
            quote("600002", 11, 11),
        ]
        bars = {
            "600000": [
                bar("2025-12-11", 10),
                bar("2025-12-12", 10),
                bar("2025-12-15", 11),
                bar("2025-12-16", 12.1),
                bar("2025-12-17", 11.5, finalized=False),
                bar("2025-12-18", 12.65),
            ],
            "600001": [bar("2025-12-15", 10), bar("2025-12-16", 11)],
            "600002": [bar("2025-12-15", 11), bar("2025-12-16", 11)],
        }
        result = summarize(quotes, bars.get)
        self.assertEqual(result["height"], 3)
        self.assertFalse(result["heightFloor"])
        self.assertEqual(result["breakRate"], 0)
        self.assertEqual(
            result["yesterday"], dict(date="2025-12-16", checked=3, count=2, average=2.5, up=1)
        )
        self.assertEqual([r["streak"] for r in result["rows"]], [3, 0, 0])

    def test_holiday_is_not_a_gap(self):
        q = quote(price=12.1, prev=11, time="2025-10-09 10:00:00")
        bars = [bar("2025-09-29", 10), bar("2025-09-30", 11)]
        result = summarize([q], lambda _: bars)
        self.assertEqual(result["yesterday"]["date"], "2025-09-30")
        self.assertEqual(result["height"], 2)
        self.assertTrue(result["heightFloor"])
        self.assertTrue(result["calendarVerified"])

    def test_do_not_stitch_across_uncertain_closes(self):
        q = quote(price=12.1, prev=11)
        for bars in (
            [],
            [None, {"date": None}, bar("2025-12-16", 11)],
            [bar("2025-12-12", 10), bar("2025-12-16", 11)],
            [bar("2025-12-12", 10), bar("2025-12-15", 11)],
            [bar("2025-12-15", 10), bar("2025-12-16", 11, volume=0)],
            [bar("2025-12-15", 10), bar("2025-12-16", 11, finalized=False)],
            [bar("2025-12-15", 10, finalized=False), bar("2025-12-16", 11)],
            [bar("2025-12-15", 10), bar("2025-12-16", 11, high=11.01)],
            [bar("2025-12-15", 10), bar("2025-12-16", 11, prev=10.1)],
            [bar("2025-12-15", 10), bar("2025-12-16", 11, name="C样例")],
            [bar("2025-12-15", 10), bar("2025-12-16", 11), bar("2025-12-16", 11)],
        ):
            with self.subTest(bars=bars):
                result = summarize([q], lambda _: bars)
                self.assertEqual(result["height"], 1)
                self.assertTrue(result["heightFloor"])
                self.assertEqual(result["yesterday"]["checked"], 0)
                self.assertIsNone(result["yesterday"]["count"])
                self.assertIsNone(result["yesterday"]["average"])

    def test_known_absence_vs_missing_history(self):
        bars = [bar("2025-12-15", 10), bar("2025-12-16", 10)]
        result = summarize([quote(price=11)], lambda _: bars)
        self.assertEqual((result["height"], result["heightFloor"]), (1, False))
        self.assertEqual(result["yesterday"]["count"], 0)
        self.assertIsNone(result["yesterday"]["average"])


class ScoreTests(unittest.TestCase):
    def test_rescale_only_available_factors(self):
        for price, score in ((9, 0), (9.5, 0), (10, 50), (10.5, 100), (11, 100)):
            with self.subTest(price=price):
                result = summarize([quote(price=price)], empty)
                self.assertEqual(result["score"], score)
        result = summarize([quote(price=10.2), quote("000001")], empty)
        parts = [part["value"] for part in result["parts"]]
        self.assertEqual(parts, [75, 60, None, None, None])
        self.assertEqual(result["score"], 69)  # (75 × 50 + 60 × 30) / 80

    def test_five_factors(self):
        quotes = [
            quote(price=12.1, prev=11),
            quote("000001", price=9.9, prev=11),
            quote("600001", price=11, prev=11, high=12.1),
        ]
        result = summarize(quotes, lambda _: [bar("2025-12-15", 10), bar("2025-12-16", 11)])
        self.assertEqual([part["value"] for part in result["parts"]], [50] * 5)
        self.assertEqual(result["score"], 50)


if __name__ == "__main__":
    unittest.main()
