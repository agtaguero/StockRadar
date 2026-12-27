import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from radar.market import demo
from radar.strategy import multi_strategy
from radar.strategy.signal_history import research


class SameStrategyHistory(unittest.TestCase):
    def setUp(self):
        self.q = next(q for q in demo.quotes() if q["code"] == "300308")
        self.bars = demo.history(self.q["code"])

    def test_scores_match_close_day_evaluation_without_future_data_or_current_factors(self):
        bars = self.bars[:63]
        current = dict(
            self.q, price=2, prev=4, volume=1, sector="今日行业", moodScore=99, sectorScore=98
        )
        weights = dict.fromkeys(multi_strategy.DEFAULT_WEIGHTS, 0)
        weights["技术形态"] = 100
        saved = deepcopy((bars, current, weights))
        with patch.object(multi_strategy, "evaluate", wraps=multi_strategy.evaluate) as evaluate:
            result = research(current, bars, "多头排列", weights=weights)
        self.assertEqual((bars, current, weights), saved)
        self.assertEqual(len(result["rows"]), 4)
        self.assertEqual(evaluate.call_count, 4)
        for i, call in enumerate(evaluate.call_args_list):
            quote, window, ctx = call.args
            row = result["rows"][i]
            self.assertEqual(window, bars[i : i + 60])
            self.assertEqual(quote["time"], window[-1]["date"] + " 15:00:00")
            self.assertEqual(quote["price"], window[-1]["close"])
            self.assertEqual(quote["prev"], window[-2]["close"])
            self.assertEqual(quote["volume"], window[-1]["volume"])
            self.assertFalse(quote.get("sector"))
            self.assertFalse(ctx["sector"])
            for key in ("moodScore", "sectorChange", "sectorScore", "auction", "benchmark20"):
                self.assertIsNone(ctx[key])
            self.assertEqual(row["score"], row["parts"]["技术形态"])
            self.assertEqual(row["coverage"], 100)
        first = result["rows"][0]
        truncated = research(self.q, bars[:60], "多头排列", weights=weights)["rows"][0]
        for key in first.keys() - {"returns", "targets", "pending"}:
            self.assertEqual(first[key], truncated[key])
        self.assertIsNone(truncated["returns"]["1"])
        self.assertIsNotNone(first["returns"]["1"])

    def test_each_state_and_period_has_separate_denominator(self):
        result = research(self.q, self.bars, "放量突破")
        json.dumps(result, allow_nan=False)
        rows = result["rows"]
        self.assertEqual(len(rows), len(self.bars) - 59)
        self.assertEqual(len({row["date"] for row in rows}), len(rows))
        self.assertEqual(rows[-1]["status"], "条件满足")
        self.assertTrue(rows[-1]["trigger"] and rows[-1]["reasons"])
        self.assertTrue(all(x is None for x in rows[-1]["returns"].values()))
        self.assertEqual(result["summary"]["全部"]["count"], len(rows))
        self.assertEqual(sum(g["count"] for k, g in result["summary"].items() if k != "全部"), len(rows))
        for state, group in result["summary"].items():
            selected = [row for row in rows if state == "全部" or row["status"] == state]
            self.assertEqual(group["count"], len(selected))
            for n in (1, 3, 5, 10, 20):
                stats = group["periods"][str(n)]
                values = [r["returns"][str(n)] for r in selected if r["returns"][str(n)] is not None]
                self.assertEqual(stats["count"], len(values))
                self.assertEqual(stats["up"], sum(v > 0 for v in values))
                self.assertEqual(stats["count"] + stats["immature"], len(selected))
                self.assertEqual(rows[0]["targets"][str(n)]["date"], self.bars[59 + n]["date"])
                self.assertEqual(
                    rows[0]["returns"][str(n)],
                    round((self.bars[59 + n]["close"] / self.bars[59]["close"] - 1) * 100, 2),
                )

    def test_flat_counts_no_mature_values_do_not_become_zero(self):
        bars = self.bars[:63]
        for bar, price in zip(bars, [100] * 60 + [102, 102, 99.96]):
            bar.update(open=price, high=price + 0.1, low=price - 0.1, close=price)
        periods = research(self.q, bars, "多头排列")["summary"]["全部"]["periods"]
        day = periods["1"]
        self.assertEqual((day["up"], day["flat"], day["down"], day["immature"]), (1, 1, 1, 1))
        self.assertEqual((day["count"], day["upRate"], day["average"]), (3, 33.3, 0))
        self.assertEqual(periods["3"]["average"], -0.04)
        self.assertEqual(periods["5"]["count"], 0)
        self.assertIsNone(periods["5"]["average"])
        self.assertIsNone(periods["5"]["upRate"])

    def test_pending_does_not_shift_targets_or_contribute_to_signal(self):
        bars = self.bars[:66]
        bars[60]["finalized"] = False
        bars[64]["close"] = float("nan")
        result = research(self.q, bars, "多头排列")
        json.dumps(result, allow_nan=False)
        self.assertEqual(len(result["rows"]), 1)
        row = result["rows"][0]
        self.assertEqual(row["pending"], ["1"])
        self.assertIsNone(row["returns"]["1"])
        self.assertIsNone(row["targets"]["1"]["price"])
        self.assertEqual(row["targets"]["3"]["price"], bars[62]["close"])
        self.assertIsNone(row["returns"]["5"])
        summary = result["summary"]["全部"]["periods"]
        self.assertEqual(summary["1"]["pending"], 1)
        self.assertEqual(summary["5"]["missing"], 1)
        self.assertEqual(summary["10"]["immature"], 1)

    def test_missing_session_has_its_own_slot_and_invalidates_the_window(self):
        bars = self.bars[:60] + self.bars[61:121]
        rows = research(self.q, bars, "周线趋势")["rows"]
        self.assertEqual([r["date"] for r in rows], [self.bars[59]["date"], self.bars[120]["date"]])
        self.assertEqual(rows[0]["targets"]["1"]["state"], "缺失")
        self.assertEqual(rows[0]["targets"]["3"]["date"], self.bars[62]["date"])

    def test_relative_strength_requires_confirmed_aligned_index_window(self):
        index = demo.history("sh000300")
        bars = self.bars[:82]
        index[60]["finalized"] = False
        with patch.object(multi_strategy, "evaluate", wraps=multi_strategy.evaluate) as evaluate:
            result = research(self.q, bars, "相对强度", benchmark=index)
        self.assertEqual([r["date"] for r in result["rows"]], [bars[59]["date"], bars[81]["date"]])
        self.assertEqual(evaluate.call_count, 2)
        for call, i in zip(evaluate.call_args_list, [59, 81]):
            expected = (index[i]["close"] / index[i - 20]["close"] - 1) * 100
            self.assertAlmostEqual(call.args[2]["benchmark20"], expected)
        self.assertIn("沪深300", research(self.q, bars, "相对强度")["message"])
        self.assertFalse(research(self.q, bars[:60], "相对强度", benchmark=index[:59])["rows"])

    def test_only_valid_date_matched_auction_records_are_used(self):
        bars = self.bars[:65]
        auctions = {
            b["date"]: dict(date=b["date"], time="09:25:15", price=b["open"], volume=10_000)
            for b in bars[59:63]
        }
        auctions[bars[59]["date"]]["time"] = "10:12:02"
        auctions[bars[60]["date"]]["price"] += 1
        auctions[bars[61]["date"]]["date"] = bars[62]["date"]
        result = research(self.q, bars, "竞价异动", auctions=auctions)
        self.assertEqual([r["date"] for r in result["rows"]], [bars[62]["date"]])
        self.assertIn("竞价", research(self.q, bars, "竞价异动")["message"])

    def test_unreconstructable_strategies_and_bad_input(self):
        result = research(self.q, self.bars, "板块龙头")
        self.assertFalse(result["rows"])
        self.assertIn("无法重建", result["message"])
        self.assertIn("档案", result["message"])
        self.assertIn("60", research(self.q, self.bars[:59], "周线趋势")["message"])
        self.assertFalse(research(dict(self.q, name="ST测试"), self.bars[:61], "放量突破")["rows"])
        with self.assertRaises(ValueError):
            research(self.q, self.bars, "未知规则")
        with self.assertRaises(ValueError):
            research(self.q, self.bars + self.bars[-1:], "放量突破")


if __name__ == "__main__":
    unittest.main()
