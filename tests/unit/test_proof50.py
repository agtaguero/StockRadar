"""Verify only explicit assertions for the right security and comparable observations."""

import json
import unittest
from copy import deepcopy
from threading import Event
from unittest.mock import patch

from radar.ai import cloud_engine as paper50
from radar.ai import decision_inputs as pilot50
from radar.ai import decision_protocol
from radar.ai import market_inputs as scout50
from radar.ai import providers as model29
from radar.ai import report as report50
from radar.market.snapshots import dump, stamp
from tests.unit.test_cloud50 import FIRST, LAST, at, decision, quote


class Assertions(unittest.TestCase):
    def setUp(self):
        self.t = at()
        self.s = paper50.new({}, {}, self.t)
        self.stock = quote(self.t, price=10.25, amount=123_450_000, turnoverPct=3.15)
        self.data = pilot50.decision_message(
            self.s, {FIRST: self.stock, LAST: quote(self.t, LAST, 10.42)}, self.t, {}
        )
        self.o = decision()["orders"][0]

    def parse(self, sentence, fields=("price", "pct"), risk="可能回撤"):
        o = dict(self.o, why=sentence, basis=list(fields), risk=risk)
        return decision_protocol.parse(dump(decision(orders=[o])), "decide", self.data)["orders"][0]

    def test_explicit_prices_percentages_and_lot_size_do_not_use_other_symbols(self):
        for claim in (
            "现价10.42元",
            "最新价约10元",
            "现价10.24",
            "现价10.25%",
            "涨幅4.2%",
            "涨幅25％",
            "涨跌幅－２.５０％",
            "较昨收下跌2.5%",
            "跌幅2.5%",
            "振幅为8.2%",
            "日内位置为负",
            "换手率3.15元",
            "换手率31.5%",
            "总市值241亿",
            "成交额1.2345万元",
            "成交额12,354万元",
            "PE 21.4倍",
            "现价10.25元，涨幅写明，换手3.1亿",
            "price=10.26",
            "pct=5",
        ):
            with self.subTest(claim=claim), self.assertRaisesRegex(ValueError, FIRST + ".*证据"):
                self.parse(claim)
        for claim in (
            "现价 10.25 元，涨幅为 2.50%",
            "成交额约1.23亿",
            "换手3.2％",
            "成交额12,345万元",
            "成交额123450000元",
            "总市值240亿元",
            "ＰＥ ２１.６倍",
            "现价10.25",
            "股价10.25元",
            "若股价10.21元会重新查看",
            "沪深300涨幅2%仅作示例",
            "未提供主力净流入数据",
            "量价有支撑",
            "日内位置为正，振幅约2.5%",
            "价格活跃，主力净流入情况待核实",
            "依据较昨收+2.50%，现价10.25元，成交额1.2345亿元",
        ):
            with self.subTest(claim=claim):
                item = self.parse(claim, risk="如果下跌5%或主力净流出将有风险")
                self.assertEqual(item["why"], claim)
                self.assertEqual(item["evidence"][0]["value"], 10.25)

    def test_no_assumed_reports_flow_notices_or_made_up_comparison_period(self):
        for claim in (
            "ROE为12.5%",
            "主力净流入",
            "主力资金净流出200万元",
            "主力净额为正",
            "净利润同比增长5%",
            "公告显示业绩大增",
            "新闻证实进入名单",
            "龙虎榜确认机构买入",
            "北向资金净流入500万元",
            "５日涨幅５％",
            "20日均线10.1元",
            "20日涨幅5%",
            "ROE为正",
            "归母净利润同比下降10%",
            "量比1.3倍",
            "pe(ttm)21.6",
        ):
            with self.subTest(claim=claim), self.assertRaisesRegex(ValueError, "证据"):
                self.parse(claim)
        r = self.data["rows"][0]
        r.update(
            flowWan=-2500,
            flowDay="2026-12-11",
            roe=12.5,
            profitGrowth=-5.3,
            reportDay="2026-09-30",
            pct5=-5,
            seriesDay="2026-12-11",
            pe=24.3,
            valuationDay="2026-12-11",
        )
        for claim in (
            "主力资金净流出0.25亿",
            "主力资金净流出约0.3亿",
            "主力净流出",
            "主力净流入-2,500万元",
            "ROE为正",
            "ROE为12.50%",
            "5日跌幅5%",
            "净利润同比下降5.3%",
            "滚动市盈率24.3",
        ):
            self.parse(claim)
        for claim in (
            "主力净流入",
            "主力资金净流出0.30亿",
            "主力资金净流出0.2亿",
            "今日主力资金净流出0.25亿元",
            "主力净额2500万元",
            "ROE为负",
            "5日涨幅5%",
            "滚动市盈率21.6",
            "归母利润同比5.3%",
        ):
            with self.subTest(claim=claim), self.assertRaisesRegex(ValueError, "证据"):
                self.parse(claim)
        self.parse("市盈率21.6", ("price", "peHint"))
        with self.assertRaisesRegex(ValueError, "证据"):
            self.parse("市盈率21.6", ("price", "pe"))

    def test_any_bad_order_or_review_price_instruction_invalidates_the_whole_answer(self):
        good, bad = self.o, dict(self.o, code=LAST, why="现价10.25元")
        msg = decision(orders=[good, bad])
        with self.assertRaisesRegex(ValueError, LAST):
            decision_protocol.parse(dump(msg), "decide", self.data)
        watch = dict(
            code=FIRST, direction="above", price=10.5, why="当前价10.5元", basis=["price", "pct"]
        )
        with self.assertRaisesRegex(ValueError, FIRST):
            decision_protocol.parse(dump(decision(levels=[watch])), "decide", dict(self.data, priceReview=True))
        self.assertFalse(self.s["pending"])
        self.assertFalse(self.s["book"]["trades"])

    def test_wire_response_preserves_usage_when_a_numeric_claim_is_rejected(self):
        bad = decision(orders=[dict(self.o, why="现价10.88元，未核实的私密字样")])

        def answer(*args, usage, **kw):
            usage.update(inputTokens=11, outputTokens=22, reports=1)
            return dump(bad)

        auth = unittest.mock.Mock(provider="openai", model="gpt-4o-mini")
        with patch.object(model29, "generate", side_effect=answer) as generate:
            reply = scout50.generate(auth, "decide", self.data, Event())
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(reply.size, len(dump(bad)))
        self.assertIsNone(reply.answer)
        self.assertNotIn("私密字样", reply.error)
        self.assertIn("证据", reply.error)
        self.assertEqual(reply.usage["outputTokens"], 22)

    def test_initial_scans_compare_the_same_batch_only_without_sorting_or_rounding_quotes(self):
        rows = [
            pilot50.fact(quote(self.t, code=f"{i + 1:06d}", price=p))
            for i, p in enumerate([10.25, 10, 10.25, 10.3, 9.8, 10.9, 10.1, 10.2, 10.6])
        ]
        parts = pilot50.chunks(rows, 5)
        index, part = next((i, g) for i, g in enumerate(parts) if FIRST in [p[0] for p in g])
        message = pilot50.scout_message(
            dict(day=str(self.t.date()), index=index, parts=len(parts)), part
        )
        original = deepcopy(message)

        def result(why):
            return decision_protocol.parse(
                dump(dict(view="同批观察", picks=[dict(code=FIRST, basis=["price", "pct"], why=why)])),
                "scout",
                message,
            )

        with self.assertRaisesRegex(ValueError, "证据"):
            result("涨幅20%")
        pick = result("涨幅2.5%")["picks"][0]
        self.assertEqual(message, original)
        price, pct = pick["evidence"]
        self.assertEqual(price["asof"], stamp(self.t))
        self.assertNotIn("comparison", price)
        self.assertEqual(pct["comparison"]["count"], len(part) - 1)
        self.assertEqual(pct["comparison"]["below"], sum(x[4] < 2.5 for x in part))
        self.assertEqual(pct["comparison"]["group"], "初选同批")
        self.assertIn("初选同批另", report50._proof(pick))

    def test_match_reporting_period_not_latest_aggregate_or_only_observed_values(self):
        current = "2026-09-30"
        data = self.data["rows"]
        data[:] = [
            dict(
                code=f"{i + 1:06d}",
                name="样本",
                at=stamp(self.t),
                price=10.25,
                pct=2.5,
                roe=v,
                reportDay=current if i < 5 else "2025-12-31",
                reportPublished="2026-10-24",
            )
            for i, v in enumerate([11.5, 12, 10, 11.5, 16, 1])
        ]
        before = json.loads(dump(self.data))
        candidate = self.parse("ROE11.5%", ("roe", "pct"))
        self.assertEqual(self.data, before)
        roe, pct = candidate["evidence"]
        self.assertEqual(roe["asof"], current)
        self.assertEqual(roe["published"], "2026-10-24")
        self.assertEqual(
            roe["comparison"], dict(group="判断名单", below=1, equal=1, count=4, median=11.75)
        )
        self.assertEqual(pct["comparison"]["equal"], 5)
        data[2]["roe"] = None
        data[3]["roe"] = False
        self.assertNotIn("comparison", self.parse("ROE数据可查", ("roe", "pct"))["evidence"][0])
        self.assertEqual(report50._proof({"evidence": [dict(label="旧版", value=0)]}), "旧版 0")
