import unittest
from copy import deepcopy
from datetime import date

from radar.base.sessions import previous_session
from radar.strategy.short_term import evaluate


def candle(day, close=10, volume=1_000_000, **changes):
    bar = dict(
        date=day.isoformat(),
        open=close,
        high=round(close + 0.10, 2),
        low=round(close - 0.10, 2),
        close=close,
        volume=volume,
        amount=volume * close,
    )
    return {**bar, **changes}


def history():
    day = date(2025, 12, 17)
    rows = [candle(day, 10.40, 1_500_000, open=10.30, low=10.10)]
    for _ in range(59):
        day = previous_session(day)
        rows.append(candle(day))
    return rows[::-1]


def signal_rows(bars, ctx=None, **changes):
    today = bars[-1]
    quote = dict(
        code="600000",
        name="测试股",
        time=today["date"] + " 15:00:00",
        price=today["close"],
        prev=bars[-2]["close"],
        volume=today["volume"],
        open=today["open"],
        high=today["high"],
        low=today["low"],
    )
    return evaluate({**quote, **changes}, bars, ctx or {})


class ShortSignals(unittest.TestCase):
    def setUp(self):
        self.bars = history()
        self.auction = dict(date=self.bars[-1]["date"], price=10.30, volume=20_000)
        self.ctx = dict(
            sector="电子元件", sectorCount=4, sectorRank=1, sectorChange=1.5, auction=self.auction
        )

    def test_contract_order_purity_and_cutoff(self):
        initial = deepcopy((self.bars, self.ctx))
        rows = signal_rows(self.bars, self.ctx)
        self.assertEqual((self.bars, self.ctx), initial)
        self.assertEqual(
            [r["strategy"] for r in rows],
            ["放量突破", "首板突破", "强势股回调", "缩量洗盘", "板块龙头", "竞价异动"],
        )
        for r in rows:
            self.assertTrue(r["available"] and r["trigger"] and r["reasons"])
            self.assertEqual(r["missing"], "")
            self.assertIsInstance(r["matched"], bool)
            self.assertIsInstance(r["risks"], list)
            self.assertLess(0, r["stop"])
            self.assertLess(r["stop"], r["anchor"])
            for key in ("technical", "volumeScore"):
                self.assertIs(type(r[key]), int)
                self.assertIn(r[key], range(101))
        future = candle(date(2025, 12, 18), 11)
        quote = dict(code="600000", name="测试股", time="2025-12-17 15:00:00", price=10.4, prev=10)
        self.assertEqual(rows, evaluate(quote, self.bars + [future], self.ctx))
        self.assertTrue(all(not r["available"] for r in evaluate(quote, self.bars[1:], self.ctx)))

    def test_breakout_strict_price_inclusive_volume_and_range_midpoint(self):
        today = self.bars[-1]
        today.update(high=10.70)
        row = signal_rows(self.bars)[0]
        self.assertTrue(row["matched"])
        self.assertEqual((row["volumeScore"], row["anchor"], row["stop"]), (90, 10.11, 9.81))
        today["volume"] -= 1
        self.assertFalse(signal_rows(self.bars)[0]["matched"])
        today.update(volume=1_500_000, high=10.71)
        self.assertFalse(signal_rows(self.bars)[0]["matched"])
        today.update(close=10.10, open=10.00, low=9.95, high=10.15)
        self.assertFalse(signal_rows(self.bars)[0]["matched"])

    def test_first_board_half_up_board_rates_and_broken_limit(self):
        self.bars[-2]["close"] = 10.05
        for code, limit in (("600000", 11.06), ("000001", 11.06), ("300001", 12.06), ("688001", 12.06)):
            with self.subTest(code=code):
                self.bars[-1].update(high=limit, close=limit)
                board = signal_rows(self.bars, code=code)[1]
                self.assertTrue(board["matched"])
                self.assertEqual(board["anchor"], limit)
                self.assertIn("成交", "".join(board["risks"]))
                self.bars[-1]["close"] = round(limit - 0.01, 2)
                broken = signal_rows(self.bars, code=code)[1]
                self.assertTrue(broken["available"])
                self.assertFalse(broken["matched"])
                self.assertIn("回落", "".join(broken["risks"]))

    def test_first_board_requires_new_high_and_verifiable_prior_close(self):
        self.bars[-1].update(close=11, high=11)
        self.bars[-10]["high"] = 11
        self.assertFalse(signal_rows(self.bars)[1]["matched"])
        self.bars[-10]["high"] = 10.10
        self.assertTrue(signal_rows(self.bars)[1]["matched"])
        for update in (dict(prev=9.99), dict(finalized=False), dict(name="XD测试"), dict(high=11.01)):
            with self.subTest(update=update):
                bars = deepcopy(self.bars)
                bars[-2].update(update)
                self.assertFalse(signal_rows(bars)[1]["available"])
        self.bars[-2].update(close=11, high=11)
        self.bars[-1].update(close=12.10, high=12.10)
        board = signal_rows(self.bars)[1]
        self.assertFalse(board["matched"])
        self.assertIn("连板", "".join(board["risks"]))
        self.bars.pop(-3)
        self.bars.insert(0, candle(previous_session(date.fromisoformat(self.bars[0]["date"]))))
        self.assertIn("相邻", signal_rows(self.bars)[1]["missing"])

    def test_bad_reference_or_exception_does_not_create_signals(self):
        for override in (
            dict(prev=None),
            dict(prev=9.99),
            dict(prev=float("nan")),
            dict(code="920001"),
            dict(name="ＤＲ测试"),
            dict(name="*ST测试"),
            dict(name="N测试"),
            dict(name="测试退"),
        ):
            with self.subTest(override=override):
                rows = signal_rows(self.bars, self.ctx, **override)
                self.assertTrue(all(not r["available"] and r["missing"] for r in rows))
        for price in (9, 11, 11.01):
            self.bars[-1].update(open=price, high=price, low=price, close=price)
            self.assertTrue(all(not r["matched"] and not r["available"] for r in signal_rows(self.bars)))

    def test_rebound_after_prior_strength_and_pullback(self):
        for i, value in enumerate((10.20, 10.40, 10.60, 10.80, 10.60, 10.50, 10.61), -7):
            self.bars[i] = candle(date.fromisoformat(self.bars[i]["date"]), value)
        self.bars[-1]["volume"] = 1_300_000
        rows = signal_rows(self.bars)
        self.assertTrue(rows[2]["matched"])
        self.assertFalse(rows[3]["matched"])
        self.assertIn(self.bars[-4]["date"], "".join(rows[2]["reasons"]))
        self.bars[-1]["volume"] += 1
        self.assertFalse(signal_rows(self.bars)[2]["matched"])
        self.bars[-1]["volume"] = 1_000_000
        self.bars[-14].update(close=10.30, high=10.40)
        self.assertFalse(signal_rows(self.bars)[2]["matched"])

    def test_contraction_requires_uptrend_mild_decline_and_low_volume(self):
        for i in range(-14, -1):
            self.bars[i] = candle(
                date.fromisoformat(self.bars[i]["date"]), round(10 + (i + 14) * 0.10, 2)
            )
        self.bars[-1].update(open=11.20, high=11.30, low=10.70, close=11, volume=750_000)
        rows = signal_rows(self.bars, time="2025-12-17 10:35:00")
        self.assertTrue(rows[3]["matched"])
        self.assertFalse(rows[2]["matched"])
        self.assertIn("盘中累计量", "".join(rows[3]["risks"]))
        self.bars[-1]["volume"] += 1
        self.assertFalse(signal_rows(self.bars)[3]["matched"])
        self.bars[-1].update(volume=600_000, close=10.80)
        self.assertFalse(signal_rows(self.bars)[3]["matched"])
        self.bars[-1]["close"] = 11.20
        self.assertFalse(signal_rows(self.bars)[3]["matched"])

    def test_leader_requires_actual_rank_and_supporting_peers(self):
        leader = signal_rows(self.bars, self.ctx)[4]
        self.assertTrue(leader["matched"])
        self.assertIn("1/4", "".join(leader["reasons"]))
        for patch in (dict(sectorRank=2), dict(sectorChange=0.49), dict(sectorChange=3.01)):
            row = signal_rows(self.bars, {**self.ctx, **patch})[4]
            self.assertTrue(row["available"])
            self.assertFalse(row["matched"])
        for patch in (
            dict(sector=""),
            dict(sectorCount=2),
            dict(sectorRank=0),
            dict(sectorRank=5),
            dict(sectorChange=None),
            dict(sectorChange=float("inf")),
        ):
            row = signal_rows(self.bars, {**self.ctx, **patch})[4]
            self.assertFalse(row["available"])
            self.assertTrue(row["missing"])
            self.assertIsNone(row["technical"])
            self.assertIsNone(row["anchor"])

    def test_verified_auction_does_not_depend_on_later_price_or_total_volume(self):
        row = signal_rows(self.bars, self.ctx)[5]
        self.assertTrue(row["matched"])
        self.assertEqual(row["anchor"], 10.30)
        self.bars[-1].update(close=9.80, low=9.75, high=10.90, volume=10_000_000)
        self.assertEqual(row, signal_rows(self.bars, self.ctx)[5])
        self.auction["volume"] -= 1
        self.assertFalse(signal_rows(self.bars, self.ctx)[5]["matched"])
        self.auction["volume"] += 1
        for price, matched in ((10.19, False), (10.20, True), (10.70, True), (10.71, False)):
            self.auction["price"] = self.bars[-1]["open"] = price
            self.assertEqual(signal_rows(self.bars, self.ctx)[5]["matched"], matched)

    def test_missing_or_contradictory_auction_never_imputed(self):
        too_early = signal_rows(self.bars, self.ctx, time="2025-12-17 09:24:59")
        self.assertFalse(too_early[5]["available"])
        for entry in (
            None,
            {},
            dict(self.auction, date="2025-12-16"),
            dict(self.auction, price=10.31),
            dict(self.auction, volume=0),
            dict(self.auction, volume=1_500_001),
            dict(self.auction, volume=float("nan")),
            dict(self.auction, volume=20_000.1),
        ):
            rows = signal_rows(self.bars, {"auction": entry})
            self.assertTrue(rows[0]["matched"])
            self.assertFalse(rows[5]["available"])
            self.assertFalse(rows[5]["matched"])
            self.assertTrue(rows[5]["missing"])
            self.assertIsNone(rows[5]["volumeScore"])


if __name__ == "__main__":
    unittest.main()
