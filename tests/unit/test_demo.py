import unittest
from datetime import date

from radar.market import demo
from radar.strategy import classic as strategy


class DemoTests(unittest.TestCase):
    def test_snapshot(self):
        quotes = demo.quotes()
        indices, stocks = quotes[:4], quotes[4:]
        self.assertEqual([q["code"] for q in indices], ["sh000001", "sz399001", "sz399006", "sh000300"])
        self.assertEqual([q["price"] > q["prev"] for q in indices], [True, True, False, True])
        self.assertEqual(len({q["code"] for q in stocks}), 48)
        self.assertGreaterEqual(len({q["sector"] for q in stocks}), 8)
        for q in stocks:
            self.assertRegex(q["code"], r"^\d{6}$")
            self.assertRegex(q["initials"], r"^[A-Z]+$")
        for q in indices + stocks:
            self.assertEqual(q["source"], "模拟行情")
            self.assertEqual(q["time"], "2025-12-17 15:00:00")

    def test_strategy_examples_cover_multiple_sectors(self):
        sectors = {"短线": set(), "波段": set()}
        high_risk = set()
        for q in demo.quotes()[4:]:
            for signal in strategy.analyze(q, demo.history(q["code"])):
                if signal["status"] == "条件满足" and signal["score"] > 80:
                    sectors[signal["style"]].add(q["sector"])
                if signal["status"] == "风险升高":
                    high_risk.add(q["code"])
        for style in sectors:
            self.assertGreaterEqual(len(sectors[style]), 3, style)
        self.assertTrue(high_risk)

    def test_exchange_calendar(self):
        days = [bar["date"] for bar in demo.history("600519")]
        self.assertEqual(len(days), 160)
        self.assertEqual(days, sorted(set(days)))
        self.assertTrue(all(date.fromisoformat(day).weekday() < 5 for day in days))
        for before, after in [("04-30", "05-06"), ("05-30", "06-03"), ("09-30", "10-09")]:
            self.assertEqual(days[days.index("2025-" + before) + 1], "2025-" + after)

    def test_quotes_match_daily_and_minute_bars(self):
        for q in demo.quotes():
            with self.subTest(code=q["code"]):
                bars = demo.history(q["code"])
                self.assertEqual(q["prev"], bars[-2]["close"])
                self.assertEqual(q["time"][:10], bars[-1]["date"])
                self.assertEqual(q["price"], bars[-1]["close"])
                for key in ("open", "high", "low", "volume", "amount"):
                    self.assertEqual(q[key], bars[-1][key])
                for b in bars:
                    self.assertTrue(0 < b["low"] <= min(b["open"], b["close"]))
                    self.assertGreaterEqual(b["high"], max(b["open"], b["close"]))
                    self.assertGreater(b["volume"], 0)
                    self.assertGreater(b["amount"], 0)

                ticks = demo.intraday(q["code"])
                times = [m["time"] for m in ticks]
                self.assertEqual(len(times), 241)
                self.assertEqual(times, sorted(set(times)))
                self.assertEqual(
                    [times[i] for i in (0, 120, 121, 240)], ["09:30", "11:30", "13:01", "15:00"]
                )
                prices = [m["price"] for m in ticks]
                self.assertEqual(
                    (prices[0], max(prices), min(prices), prices[-1]),
                    (q["open"], q["high"], q["low"], q["price"]),
                )
                self.assertEqual(q["volume"], sum(m["volume"] for m in ticks))
                if q["code"].isdigit():
                    amount = sum(m["price"] * m["volume"] for m in ticks)
                    self.assertAlmostEqual(q["amount"], amount, places=2)

    def test_callers_cannot_mutate_the_sample(self):
        for getter, args in [
            (demo.quotes, ()),
            (demo.history, ("000001",)),
            (demo.intraday, ("sh000001",)),
        ]:
            first = getter(*args)
            expected = first[-1].copy()
            first[-1].clear()
            self.assertEqual(getter(*args)[-1], expected)
        self.assertEqual(demo.history("999999"), [])
        self.assertEqual(demo.intraday("999999"), [])
