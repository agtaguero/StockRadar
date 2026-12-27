import unittest
from collections import Counter
from copy import deepcopy
from datetime import date, timedelta

from radar.market import demo
from radar.strategy.classic import analyze, study


def trend(n=60):
    bars = []
    for i in range(n):
        close = round(10 + i * 0.02, 2)
        bars.append(
            dict(
                date=(date(2025, 1, 1) + timedelta(days=i)).isoformat(),
                open=round(close - 0.02, 2),
                high=round(close + 0.04, 2),
                low=round(close - 0.04, 2),
                close=close,
                volume=20_000_000,
            )
        )
    return bars


def quote(bars):
    b = bars[-1]
    return dict(
        code="600000",
        name="示例",
        price=b["close"],
        prev=bars[-2]["close"],
        open=b["open"],
        high=b["high"],
        low=b["low"],
        volume=b["volume"],
        amount=b["volume"] * b["close"],
        time=b["date"] + " 15:00:00",
    )


def breakout():
    bars = trend()
    bars[-1].update(open=11.16, high=11.43, low=11.14, close=11.39, volume=30_000_000)
    return bars


def pullback():
    bars = trend()
    bars[-2].update(open=11.11, high=11.20, low=10.91, close=11.04, volume=14_000_000)
    bars[-1].update(open=11.05, low=11, volume=22_000_000)
    return bars


class Signals(unittest.TestCase):
    def test_breakout_and_scores(self):
        bars = breakout()
        short, swing = analyze(quote(bars), bars)
        self.assertEqual((short["style"], swing["style"]), ("短线", "波段"))
        self.assertEqual(short["strategy"], "放量突破")
        self.assertEqual(short["status"], "条件满足")
        self.assertEqual(
            short["parts"], {"趋势": 100, "形态": 100, "量能": 90, "强度": 93, "流动性": 85}
        )
        self.assertEqual(short["score"], 95)
        self.assertEqual(short["support"], 11.20)
        self.assertEqual(short["risk"], "低")
        for signal in (short, swing):
            self.assertLess(signal["stop"], signal["support"])
            self.assertLess(signal["support"], bars[-1]["close"])
            self.assertGreater(signal["resistance"], bars[-1]["close"])
            self.assertTrue(signal["reasons"])

    def test_breakout_needs_strict_price_and_volume(self):
        bars = breakout()
        for update in ({"volume": 29_999_999}, {"price": 11.20, "high": 11.24}):
            with self.subTest(update=update):
                short = analyze({**quote(bars), **update}, bars)[0]
                self.assertEqual(short["status"], "等待确认")

    def test_swing_uses_pullback_day_for_volume(self):
        bars = pullback()
        signal = analyze(quote(bars), bars)[1]
        self.assertEqual(signal["strategy"], "MA20 回踩")
        self.assertEqual(signal["status"], "条件满足")
        self.assertEqual(signal["parts"]["量能"], 100)
        self.assertIn(bars[-2]["date"], "".join(signal["reasons"]))
        bars[-2]["volume"] = 20_000_001
        self.assertEqual(analyze(quote(bars), bars)[1]["status"], "等待确认")

    def test_swing_excludes_deep_break_and_falling_ma(self):
        bars = pullback()
        bars[-2]["low"] = 10.68
        self.assertNotEqual(analyze(quote(bars), bars)[1]["status"], "条件满足")
        bars = pullback()
        for b in bars[-25:-20]:
            b.update(open=11.40, low=11.35, high=11.45, close=11.40)
        self.assertNotEqual(analyze(quote(bars), bars)[1]["status"], "条件满足")

    def test_near_ma20_without_retracement_is_not_confirmed(self):
        bars = trend()
        self.assertNotEqual(analyze(quote(bars), bars)[1]["status"], "条件满足")

    def test_risk_beats_high_score(self):
        bars = breakout()
        for b in bars[-6:-1]:
            b["amount"] = 29_999_999
        short = analyze(quote(bars), bars)[0]
        self.assertGreaterEqual(short["score"], 75)
        self.assertEqual((short["risk"], short["status"]), ("高", "风险升高"))
        self.assertIn("流动性", "".join(short["risks"]))
        for b in bars[-6:-1]:
            b["amount"] = 30_000_000
        self.assertEqual(analyze(quote(bars), bars)[0]["risk"], "中")

    def test_filters(self):
        bars = trend()
        self.assertEqual(analyze(quote(bars), bars[1:]), [])
        self.assertEqual(analyze(quote(bars), []), [])
        for name in ("*ST示例", "sT示例", "ＳＴ示例", "示例退"):
            self.assertEqual(analyze({**quote(bars), "name": name}, bars), [])
        for update in ({"volume": 0}, {"price": 0}, {"low": float("nan")}, {"open": 200}):
            with self.subTest(update=update):
                self.assertEqual(analyze({**quote(bars), **update}, bars), [])
        self.assertEqual(analyze(quote(bars), bars[:1] + bars[:1] + bars[2:]), [])

    def test_single_price_limits(self):
        bars = trend()
        for code, prev, limit in (
            ("600000", 10.05, 11.06),
            ("000001", 10.05, 9.05),
            ("300000", 10, 12),
            ("688000", 10, 8),
            ("920001", 10, 13),
            ("830001", 10, 7),
        ):
            with self.subTest(code=code, limit=limit):
                q = {**quote(bars), "code": code, "prev": prev}
                q.update(open=limit, low=limit, high=limit, price=limit)
                self.assertEqual(analyze(q, bars), [])
                if limit > prev:
                    q["low"] -= 0.01
                else:
                    q["high"] += 0.01
                self.assertTrue(analyze(q, bars))

    def test_sync_copy_append_and_stale(self):
        bars = breakout()
        q = quote(bars)
        expected = analyze(q, bars)
        self.assertEqual(analyze(q, bars[:-1]), expected)
        self.assertEqual(analyze(quote(bars[:-1]), bars), [])
        bars[-1]["volume"] = 1
        backup = deepcopy((q, bars))
        self.assertEqual(analyze(q, bars), expected)
        self.assertEqual((q, bars), backup)

    def test_intraday_volume_uses_snapshot_without_extrapolation(self):
        bars = breakout()
        q = quote(bars)
        q.update(time=bars[-1]["date"] + " 10:30:00", volume=20_000_000)
        signal = analyze(q, bars)[0]
        self.assertEqual(signal["parts"]["量能"], 50)
        self.assertEqual(signal["status"], "等待确认")
        self.assertIn("盘中", "".join(signal["reasons"]))


class HistoricalStudy(unittest.TestCase):
    def test_demo_samples_grouped_by_status(self):
        counts = Counter()
        for q in demo.quotes():
            if not q["code"].isdigit():
                continue
            bars = demo.history(q["code"])
            for style in ("短线", "波段"):
                rows = study(q, bars, style)
                self.assertEqual(len(rows), len({r["date"] for r in rows}))
                counts.update(r["status"] for r in rows)
        self.assertEqual(counts, {"条件满足": 316, "等待确认": 1375, "风险升高": 2})

    def test_pending_bars_keep_their_slots_without_contributing_to_study(self):
        bars = trend(65)
        bars[60]["finalized"] = bars[64]["finalized"] = False
        rows = study(quote(bars), bars, "波段", 0)
        self.assertEqual([r["date"] for r in rows], [bars[59]["date"]])
        self.assertEqual(rows[0]["pending"], ["1", "5"])
        self.assertIsNone(rows[0]["returns"]["1"])
        self.assertIsNone(rows[0]["returns"]["5"])
        self.assertAlmostEqual(rows[0]["returns"]["3"], round((11.24 / 11.18 - 1) * 100, 2))

        bars[60]["finalized"] = True
        bars[64].update(close=11.25, finalized=True)
        finished = study(quote(bars), bars, "波段", 0)
        self.assertEqual(len(finished), 6)
        self.assertEqual(finished[0]["pending"], [])
        self.assertAlmostEqual(finished[0]["returns"]["5"], round((11.25 / 11.18 - 1) * 100, 2))

    def test_future_returns_missing_horizons_and_filters(self):
        bars = trend(80)
        rows = study(quote(bars), bars, "波段", 0)
        self.assertEqual(len(rows), 21)
        self.assertEqual(rows[0]["date"], bars[59]["date"])
        self.assertEqual(rows[0]["price"], bars[59]["close"])
        for n in (1, 3, 5, 10, 20):
            pct = round(100 * (bars[59 + n]["close"] / bars[59]["close"] - 1), 2)
            self.assertEqual(rows[0]["returns"][str(n)], pct)
        self.assertTrue(all(x is None for x in rows[-1]["returns"].values()))
        self.assertIsNotNone(rows[-2]["returns"]["1"])
        self.assertIsNone(rows[-2]["returns"]["3"])
        self.assertEqual(study(quote(bars), bars[:59], "短线", 0), [])
        self.assertEqual(study({"name": "ST示例"}, bars, "短线", 0), [])
        self.assertEqual(study(quote(bars), bars, "无效", 0), [])

    def test_signals_ignore_future_bars_and_quote_snapshot(self):
        bars = breakout() + trend(75)[60:]
        q = dict(quote(bars), volume=0, price=500, prev=90)
        for style in ("短线", "波段"):
            full = study(q, bars, style, 0)
            for i, row in enumerate(full, start=60):
                prefix = bars[:i]
                signal = next(s for s in analyze(quote(prefix), prefix) if s["style"] == style)
                self.assertEqual(row["score"], signal["score"])
                self.assertEqual(row["strategy"], signal["strategy"])
                self.assertEqual(row["status"], signal["status"])
                self.assertEqual(row["risk"], signal["risk"])
        self.assertEqual(len(study(q, bars[:60], "短线", 95)), 1)
        self.assertEqual(study(q, bars[:60], "短线", 96), [])

    def test_invalid_target_and_high_risk_sample(self):
        bars = breakout() + trend(63)[60:]
        bars[59]["volume"] = 80_000_000
        bars[60]["volume"] = 0
        bars[61] = None
        self.assertEqual(analyze(quote(bars[:60]), bars[:60])[0]["status"], "风险升高")
        rows = study(quote(bars[:60]), bars, "短线")
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["status"], rows[0]["risk"]), ("风险升高", "高"))
        self.assertEqual(rows[0]["pending"], [])
        self.assertIsNone(rows[0]["returns"]["1"])
        self.assertLess(rows[0]["returns"]["3"], 0)


if __name__ == "__main__":
    unittest.main()
