"""Information available to the next decision, without re-sending free text."""

import json
import unittest
from datetime import timedelta

from radar.ai import cloud_engine, decision_inputs, order_feedback
from radar.market.snapshots import INDEX, dump, stamp
from tests.unit.test_cloud50 import FIRST, LAST, PRIVATE, SYMBOLS, accept, at, decision, packet, quote


class Feedback(unittest.TestCase):
    def setUp(self):
        self.t = at()
        self.s = cloud_engine.new({}, {}, self.t)

    def test_mixed_fills_and_next_day_exit_reconcile_to_virtual_account(self):
        t, s = self.t, self.s
        codes = SYMBOLS[:5]
        ticks = cloud_engine.mark(s, t, [quote(t, c) for c in [INDEX, *codes]])
        first = decision_inputs.decision_message(s, ticks, t, {})
        self.assertIsNone(first["previous"])
        orders = [dict(decision(c)["orders"][0], why=PRIVATE, risk=PRIVATE) for c in codes]
        orders[1]["amount"] = 5
        orders[2]["amount"] = 81_000
        s["serial"] = 1
        accept(s, t, msg=decision(orders=orders, view=PRIVATE), data=first)
        later = t + timedelta(seconds=22)
        ticks = cloud_engine.mark(s, later, [quote(later, c) for c in codes[:4]], blocked={codes[3]})
        after = t + timedelta(seconds=121)
        cloud_engine.mark(s, after, [quote(after, INDEX, price=10.21)])
        self.assertEqual(len(s["book"]["trades"]), 1)
        missing = packet(s, after, LAST)
        self.assertNotIn("benchmark", missing["account"])
        self.assertEqual(missing["account"]["missingQuotes"], [FIRST])
        self.assertFalse(missing["positions"][FIRST]["quoted"])
        self.assertFalse(missing["positions"][FIRST]["sellable"])
        self.assertNotIn(PRIVATE, dump(missing))
        self.assertNotIn("黑名单", dump(missing))
        outcomes = missing["previous"]["orders"]
        self.assertEqual(
            [r["result"] for r in outcomes],
            ["已成交", "未满足最低买入预算", "超单股预算", order_feedback.OTHER, "已失效"],
        )
        self.assertEqual(missing["account"]["todayUnfilled"], 4)
        self.assertEqual(missing["previous"]["at"], stamp(t))
        self.assertEqual(missing["account"]["pnl"], missing["account"]["floating"])
        self.assertIsNone(missing["activity"][0]["netPnl"])
        self.assertEqual(missing["activity"][0]["fees"], missing["account"]["fees"])
        self.assertNotIn(
            "account", decision_inputs.scout_message(dict(day="2026-12-14", index=0, parts=1), [])
        )
        tomorrow = at(s["dates"][1])
        cloud_engine.roll(s, tomorrow)
        s = json.loads(dump(s))
        self.assertIn("缺收盘报价", "".join(s["daily"][0]["notes"]))
        ticks = cloud_engine.mark(
            s, tomorrow, [quote(tomorrow, FIRST, price=10.39), quote(tomorrow, INDEX, price=10.36)]
        )
        p = decision_inputs.decision_message(s, ticks, tomorrow, {})
        self.assertEqual(p["previous"], missing["previous"])
        self.assertTrue(p["positions"][FIRST]["sellable"])
        self.assertEqual(p["account"]["todayUnfilled"], 0)
        self.assertEqual(
            p["account"]["benchmark"], dict(since=stamp(t), asof=stamp(tomorrow), returnPct=3.6)
        )
        s["serial"] += 1
        accept(s, tomorrow, msg=decision(FIRST, "sell", 0), data=p)
        close = tomorrow + timedelta(seconds=8)
        cloud_engine.mark(s, close, [quote(close, FIRST, price=10.38)])
        sold = packet(s, close, price=10.38)
        self.assertFalse(sold["positions"])
        self.assertEqual(
            sold["previous"]["orders"], [dict(code=FIRST, action="sell", budget=0, result="已成交")]
        )
        acct = sold["account"]
        self.assertEqual(acct["pnl"], sold["activity"][-1]["netPnl"])
        self.assertEqual(acct["pnl"], acct["realized"])
        self.assertGreater(acct["realized"], 0)
        self.assertEqual(acct["floating"], 0)
        self.assertEqual(acct["sampledMaxDrawdownPct"], s["book"]["drawdown"])
        self.assertAlmostEqual(sold["cash"], sold["initial"] + acct["pnl"])
        self.assertEqual(acct["equity"], sold["cash"])

    def test_resume_wont_repeat_or_forward_free_text_or_carry_across_rounds(self):
        t, s = self.t, self.s
        accept(s, t)
        cloud_engine.control(s, "pause", t)
        cloud_engine.control(s, "resume", t)
        self.assertFalse(s["pending"])
        self.assertEqual(packet(s, t)["previous"]["orders"][0]["result"], "已撤销")
        s["outcomes"][FIRST] = PRIVATE
        self.assertNotIn(PRIVATE, dump(packet(s, t)))
        accept(s, t, msg=decision(orders=[]))
        self.assertEqual(packet(s, t)["previous"]["orders"], [])
        self.assertIsNone(packet(cloud_engine.new({}, {}, t), t)["previous"])

    def test_frozen_positions_keep_visible_cost_but_not_a_sell_action_or_local_reason(self):
        t, s = self.t, self.s
        accept(s, t)
        later = t + timedelta(seconds=3)
        cloud_engine.mark(s, later, [quote(later)])
        tomorrow = at(s["dates"][1])
        cloud_engine.roll(s, tomorrow)
        s["frozen"][FIRST] = PRIVATE
        ticks = cloud_engine.mark(
            s, tomorrow, [quote(tomorrow, FIRST), quote(tomorrow, LAST), quote(tomorrow, INDEX)]
        )
        p = decision_inputs.decision_message(s, ticks, tomorrow, {})
        pos = p["positions"][FIRST]
        self.assertEqual(pos["opened"], stamp(later))
        self.assertTrue(pos["frozen"])
        self.assertFalse(pos["sellable"])
        self.assertEqual(p["account"]["missingQuotes"], [FIRST])
        self.assertNotIn("benchmark", p["account"])
        self.assertNotIn(PRIVATE, dump(p))
        self.assertEqual([r["code"] for r in p["rows"]], [LAST])
