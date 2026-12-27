"""Per-fill impact relative to keeping this morning's book, with no simulated close orders."""

import sqlite3
import unittest
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from radar.ai import audit as audit50
from radar.ai import cloud_engine as paper50
from radar.ai import cloud_policy, decision_protocol
from radar.ai import report as report50
from radar.ai import research_chat as assistant29
from radar.ai import selection_review as score50
from radar.base.data_access import ReadAccess
from radar.market.snapshots import INDEX, dump
from radar.portfolio import trade_impact as impact50
from tests.unit.test_cloud50 import FIRST, at, decision, packet, quote


class HoldingStill(unittest.TestCase):
    def setUp(self):
        self.s = paper50.new({}, {}, at())
        self.db = sqlite3.connect(":memory:")
        audit50.setup(self.db)
        self.addCleanup(self.db.close)
        self.prev = 10

    def when(self, hms):
        return at(self.s["today"]["day"], hms)

    def order(self, side="buy", proposal=10, price=10.07, amount=15000, hms="09:36:10"):
        s = self.s
        t = self.when(hms)
        data = packet(s, t, price=proposal, prev=self.prev)
        msg = decision(side=side, amount=amount if side == "buy" else 0)
        answer = decision_protocol.parse(dump(msg), "decide", data)
        s["serial"] += 1
        paper50.accept(s, answer, data, t + timedelta(seconds=4), sources={FIRST: "新浪财经"})
        t += timedelta(seconds=11)
        paper50.mark(s, t, [quote(t, price=price, prev=self.prev), quote(t, INDEX)])
        return s["book"]["trades"][-1]

    def close(self, price, conflicts=()):
        s = self.s
        end = self.when("15:00:45")
        qs = [quote(end, INDEX)]
        if price is not None:
            qs.append(quote(end, price=price, prev=self.prev))
            self.prev = price
        paper50.mark(s, end, qs, conflicts=conflicts)
        before = deepcopy(s["book"])
        paper50.roll(s, end, confirmed=True)
        self.assertEqual(before, s["book"])
        if s["status"] == "running":
            self.assertFalse(impact50.needs(s))
        return s["daily"][-1]["impact"]

    def export(self):
        s = self.s
        if s["status"] == "running":
            paper50.control(s, "end", self.when("09:32:00"))
        audit50.save(self.db, s)
        return assistant29.markdown(report50.report(self.db, s["id"]))

    def test_five_days_realized_gain_but_sale_loses_to_holding_and_smaller_reentry(self):
        s = self.s
        first = self.order()
        qty = first["qty"]
        self.order("sell", hms="10:30:30")
        self.assertIn("T+1", s["message"])
        buy = self.close(10.25)
        self.assertEqual(buy["baseline"], 10_000_000)
        self.assertEqual(buy["carry"], 0)
        self.assertEqual(buy["count"], 1)
        self.assertEqual(buy["rows"][0]["sampleSource"], "新浪财经")
        self.assertEqual(buy["direction"], 25 * qty)
        self.assertEqual(buy["wait"], -7 * qty)
        self.assertEqual(buy["slip"], -first["slippage"])
        self.assertEqual(buy["expenses"], -first["fees"])
        self.assertEqual(buy["net"], qty * 1025 + first["cashFlow"])
        self.assertEqual(buy["net"], s["daily"][0]["change"])
        sale = self.order("sell", 10.50, 10.53)
        self.assertEqual(impact50.needs(s), {FIRST})
        self.assertFalse(score50.needs(s))  # Held at the first decision, not a new candidate.
        self.assertFalse(s["book"]["holdings"])
        again = self.order("buy", 10.45, 10.40, amount=11000, hms="13:01:11")
        self.assertLess(again["qty"], qty)
        both = self.close(10.62)
        self.assertEqual(both["baseline"], 10_000_000 + first["cashFlow"] + 1062 * qty)
        self.assertEqual(both["carry"], 37 * qty)
        sold, bought = both["rows"]
        self.assertGreater(sold["pnl"], 0)
        self.assertEqual(sold["pnl"], sale["cashFlow"] + first["cashFlow"])
        self.assertEqual(sold["direction"], -12 * qty)
        self.assertEqual(sold["wait"], 3 * qty)
        self.assertLess(sold["net"], 0)
        self.assertEqual(sold["net"], sale["cashFlow"] - 1062 * qty)
        self.assertEqual(bought["wait"], 5 * again["qty"])
        self.assertEqual(bought["net"], again["cashFlow"] + 1062 * again["qty"])
        self.assertEqual(both["net"], sold["net"] + bought["net"])
        no_trade = self.close(10.12)
        self.assertEqual(no_trade["carry"], -50 * again["qty"])
        self.assertEqual(no_trade["net"], 0)
        self.assertEqual(no_trade["count"], 0)
        self.close(9.92)
        self.close(9.88)
        w = s["weekly"]
        self.assertEqual((w["impact"]["count"], w["impact"]["active"], w["impact"]["valid"]), (3, 2, 5))
        self.assertEqual(w["impact"]["net"], buy["net"] + both["net"])
        self.assertEqual(
            w["impact"]["net"] + sum(d["impact"]["carry"] for d in s["daily"]), w["result"]["pnl"]
        )
        self.assertGreater(w["result"]["drawdown"], 0)
        for d in s["daily"]:
            b = d["impact"]
            self.assertEqual(d["equity"], b["baseline"] + b["net"])
            self.assertEqual(d["change"], b["carry"] + b["net"])
            self.assertEqual(b["net"], sum(b[k] for k in ("direction", "wait", "slip", "expenses")))
        report = self.export()
        for word in (
            "不交易权益",
            "卖出已实现盈亏",
            "当日操作差额",
            "决策样本",
            "成交依据",
            "收盘依据",
            "新浪财经",
            "腾讯证券",
            "10.62",
            "无成交",
        ):
            self.assertIn(word, report)

    def test_no_observations_after_sale_no_fake_zero_and_not_sent_to_model(self):
        s = self.s
        self.order()
        self.close(10.25)
        self.order("sell", 10.5, 10.53)
        missed = self.close(None)
        self.assertIn("缺当日确认收盘", missed["issue"])
        self.assertIsNone(missed["net"])
        self.assertIsNone(missed["rows"][0]["net"])
        self.assertGreater(missed["rows"][0]["pnl"], 0)
        msg = dump(packet(s, self.when("10:30:00")))
        for key in ("morning", "impact", "sampleSource", "carry"):
            self.assertNotIn(key, msg)
        report = self.export()
        self.assertIsNone(s["weekly"]["impact"]["net"])
        self.assertIn("不计当日操作差额", report)
        self.assertIn("缺当日确认收盘", report)

    def test_late_quote_conflict_and_no_fictitious_execution(self):
        self.order()
        self.close(10.25)
        sale = self.order("sell", 10.5, 10.53)
        s = self.s
        at_close = self.when("15:02:11")
        mark = quote(at_close, price=10.72, prev=self.prev)
        core = SimpleNamespace(db=ReadAccess(self.db), q={FIRST: dict(time=sale["sample"], price=10.51)})
        self.db.execute("CREATE TABLE watch (code,group_name)")
        with (
            patch.object(cloud_policy.trading_events, "trading_halts", return_value={}),
            patch.object(cloud_policy.dossier50, "price_conflict", return_value=False),
        ):
            accepted, conflicts = cloud_policy.account_quotes(core, s, [mark], at_close)
        self.assertIn(FIRST, accepted)
        self.assertIn((FIRST, sale["sample"]), conflicts)
        paper50.roll(s, at_close, confirmed=True)
        data = s["daily"][-1]["impact"]
        self.assertIn("决策或成交报价冲突", data["issue"])
        self.assertIsNone(data["net"])
        self.assertEqual(s["daily"][-1]["equity"], sale["cash"])
        self.assertEqual(s["daily"][-1]["realized"], sale["pnl"])

    def test_previous_estimate_is_flagged_and_no_aggregate_for_partial_or_idle(self):
        self.order()
        self.assertIsNone(self.close(None)["net"])
        next_day = self.close(10.05)
        self.assertTrue(next_day["estimate"])
        self.assertEqual(next_day["net"], 0)
        self.assertIsNone(impact50.summarize([dict(impact=next_day)])["net"])
        self.assertIn("期初含估值", self.export())

    def test_cash_reconciliation_failure_skips_summary_and_rows(self):
        self.order()
        self.s["morning"]["cash"] += 1
        data = self.close(10.06)
        self.assertIn("未对平", data["issue"])
        self.assertIsNone(data["rows"][0]["net"])
        self.assertIsNone(data["net"])

    def test_unreconciled_fees(self):
        trade = self.order()
        trade["fees"] += 1
        data = self.close(10.06)
        self.assertIn("分项不符", data["issue"])
        self.assertIsNone(data["net"])

    def test_old_session_without_baseline_and_later_recovery(self):
        self.s.pop("morning")
        self.order()
        self.assertIsNone(self.close(10.15))
        self.assertEqual(self.close(10.23)["net"], 0)
        self.assertIn("缺开盘账本", self.export())
        self.assertIsNone(self.s["weekly"]["impact"]["net"])
