"""The teaching case uses the actual ledger but no operational experiment state."""

import json
import unittest
from datetime import datetime
from unittest.mock import patch

from radar.ai import audit as audit50
from radar.ai import cloud_engine as paper50
from radar.ai import example as example50
from radar.ai import session_controller as cloud50
from radar.ai import transport as transport29
from radar.market import demo
from radar.market import quotes as feeds


class Example(unittest.TestCase):
    def test_standalone_and_no_real_identifiers(self):
        # Request with no desk, no installed provider, no core and no database.
        with (
            patch.object(feeds, "get_text", side_effect=AssertionError("network")),
            patch.object(transport29, "chat", side_effect=AssertionError("cloud")),
            patch.object(audit50, "save", side_effect=AssertionError("save")),
            patch.object(audit50, "read", side_effect=AssertionError("read")),
        ):
            first = cloud50.Desk.request(None, "exampleReport50", {})
            with self.assertRaisesRegex(ValueError, "教学示例"):
                cloud50.Desk.request(None, "exampleReport50", {"id": 1})
        text = json.dumps(first, ensure_ascii=False)
        for item in (example50.A, example50.B, "腾讯证券", "新浪财经", "https://"):
            self.assertNotIn(item, text)
        self.assertTrue(first["example"])
        self.assertFalse({"id", "model", "config", "secret", "authorization", "endpoint"} & first.keys())
        first["daily"][0]["choice"]["view"] = "local scratch"
        self.assertNotIn("local scratch", repr(example50.show()))

    def test_different_signs_for_sale_and_daily_impact(self):
        example = example50.show()
        days = example["daily"]
        self.assertEqual(len(days), 5)
        first, profit, wait, second, loss = days
        self.assertEqual(profit["rows"][0]["pnl"], 52175)
        self.assertEqual(profit["delta"], -34310)
        self.assertEqual(loss["rows"][0]["pnl"], -128017)
        self.assertEqual(loss["delta"], 25517)
        self.assertEqual(wait["rows"], [])
        self.assertEqual(wait["change"], 0)
        self.assertEqual(len(wait["choice"]["info"]), 2)
        self.assertGreater(first["floating"], 0)
        self.assertLess(second["floating"], 0)
        balance = example["principal"] * 100
        for i, d in enumerate(days, 1):
            self.assertEqual(d["delta"], d["equity"] - d["stay"])
            balance += d["change"]
            self.assertEqual(balance, d["equity"])
            self.assertEqual(d["floating"] + d["realized"], balance - 10000000)
            for row in d["rows"]:
                self.assertEqual(row["decision"], i)
                self.assertEqual(row["sample"], d["choice"]["time"])
                self.assertLess(row["sample"], row["decided"])
                self.assertLess(row["decided"], row["time"])
                self.assertEqual(row["source"], demo.SOURCE)
                refs = {f["field"]: f["value"] for f in d["choice"]["evidence"]}
                self.assertEqual(round(refs["price"] * 100), row["proposal"])
        result = example["result"]
        self.assertEqual(result["pnl"], -75842)
        self.assertEqual(result["equity"], balance)
        self.assertEqual(result["cash"], balance)
        self.assertEqual(result["fees"], 3842)
        self.assertEqual(result["winRate"], 50.0)
        trace = example["trace"]
        self.assertEqual(trace["worst"]["rate"], result["drawdown"])
        self.assertEqual(trace["points"][-1][2], balance)
        self.assertEqual({f["decision"] for fs in trace["links"].values() for f in fs}, {1, 2, 4, 5})

    def test_demo_prices_cannot_enter_the_live_account(self):
        t = datetime(2026, 3, 9, 9, 30)
        live = paper50.new({}, {}, t)
        dummy = paper50.new({}, {}, t)
        ticks = {}
        example50._sample(dummy, t, ticks, example50._INITIAL, example50._INITIAL)
        self.assertTrue(dummy["index"])
        self.assertEqual(paper50.mark(live, t, ticks.values()), {})
        self.assertFalse(live["index"])
        self.assertEqual(live["today"]["frames"], 0)
        self.assertEqual(live["book"]["cash"], 10000000)
