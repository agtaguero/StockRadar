"""中文解析与 AI 白名单，模拟库筛选和缺数据口径。"""

import json
import tempfile
import unittest
from unittest.mock import patch

from radar.app.core import Core
from radar.market import capital_flows as funds28
from radar.market import fundamentals as finance28
from radar.strategy import formulas as formula26
from radar.strategy import rules as rules21
from radar.strategy import strategy_drafts as language29
from radar.strategy.condition_parser import parse


class Grammar(unittest.TestCase):
    def test_comparison_and_units(self):
        draft = parse(
            "排除ST股，股价站上MA20，成交量超过前5日均量的1.5倍，近20日回撤小于10%，跌幅小于3%"
        )
        self.assertTrue(draft["canTest"], draft)
        self.assertEqual(
            [(c["metric"], c["op"], c["value"]) for c in draft["rule"]["buy"]["conditions"]],
            [
                ("bias", ">", 0),
                ("volumeRatio", ">", 1.5),
                ("drawdown", ">", -10),
                ("change", ">", -3),
                ("change", "<", 0),
            ],
        )
        self.assertEqual(
            parse("主力净流出大于5万")["extra"], [dict(metric="main", op="<", value=-50000)]
        )
        self.assertEqual(parse("帮我找出半导体行业中PE<30 PB<3 ROE>10%")["extra"][0]["value"], "半导体")

    def test_mixed_snapshot_and_cross(self):
        from radar.strategy import indicators as indicators26

        query = "涨幅大于0%，主力净流入大于0元，ROE大于0%，跌破10日均线卖出，止损6%"
        d = parse(query)
        self.assertFalse(d["issues"])
        self.assertTrue(language29.snapshot_intent(query, d))
        self.assertEqual([c["metric"] for c in d["extra"]], ["main", "roe"])
        self.assertEqual(d["rule"]["stopLoss"], 6)
        self.assertEqual(
            d["rule"]["sell"]["conditions"][0],
            dict(metric="priceCross", days=10, op="<", value=0, period="D", streak=1),
        )
        self.assertTrue(language29.snapshot_intent("ＲＯＥ 高", parse("ＲＯＥ 高")))
        self.assertFalse(language29.snapshot_intent("上穿MA10", parse("上穿MA10")))
        self.assertEqual(parse("低于10日均线")["rule"]["buy"]["conditions"][0]["metric"], "bias")
        self.assertEqual(parse("周线上穿MA5")["rule"]["buy"]["conditions"][0]["period"], "W")
        bars = [dict(close=x) for x in [8.03] * 10 + [8.02, 8.01, 8.12, 8.15]]
        self.assertEqual(indicators26.values("priceCross", 10, bars), [None] * 10 + [-1, 0, 1, 0])
        prices = [dict(close=x) for x in [1, 3, 3, 2, 2, 2, 3]]
        self.assertEqual(indicators26.values("priceCross", 2, prices), [None, None, 0, -1, 0, 0, 1])

    def test_technical(self):
        draft = parse(
            "帮我找出近5日涨幅在2%至8%之间且成交额不低于5000万，站上20日均线，量比超过1.2倍，跌破5日均线卖出，止盈12%，止损6%"
        )
        self.assertTrue(draft["canTest"], draft)
        rule = draft["rule"]
        self.assertEqual(rule, formula26.normalize(rule))
        self.assertEqual(
            [(c["metric"], c["op"], c["value"], c["days"]) for c in rule["buy"]["conditions"]],
            [
                ("change", ">=", 2, 5),
                ("change", "<=", 8, 5),
                ("amount", ">=", 0.5, 0),
                ("bias", ">", 0, 20),
                ("volumeRatio", ">", 1.2, 5),
            ],
        )
        self.assertEqual(rule["sell"]["conditions"][0]["op"], "<")
        self.assertEqual((rule["stopLoss"], rule["takeProfit"]), (6, 12))
        self.assertEqual(formula26.import_json(formula26.export_json(rule)), rule)

    def test_streak_period_or(self):
        draft = parse("连续2日上涨或者周线MACD金叉，卖出条件：月线RSI(14)>70或KDJ的J值大于90")
        self.assertTrue(draft["canTest"], draft)
        buy = draft["rule"]["buy"]
        sell = draft["rule"]["sell"]
        self.assertEqual((buy["logic"], sell["logic"]), ("any", "any"))
        self.assertEqual(buy["conditions"][0]["streak"], 2)
        self.assertEqual(buy["conditions"][1]["period"], "W")
        self.assertEqual(sell["conditions"][0]["period"], "M")
        self.assertEqual(sell["conditions"][1]["metric"], "kdjJ")

    def test_patterns(self):
        for text, keys in [
            ("缩量回踩20日均线", ["volumeRatio", "bias", "bias"]),
            ("放量突破20日新高", ["volumeRatio", "breakout"]),
            ("股价在10日均线上方，均线多头排列，RSI14<70", ["bias", "maBull", "rsi"]),
            ("站上布林带上轨，价跌量增", ["bollPercent", "divergence"]),
            ("非ST，收盘价20元以下，5日均线大于10元", ["close", "ma"]),
        ]:
            draft = parse(text)
            self.assertTrue(draft["canTest"], draft)
            self.assertEqual([c["metric"] for c in draft["rule"]["buy"]["conditions"]], keys)

    def test_unrecognized_and_negations_stop_screen(self):
        for text in (
            "涨幅>0，不要放量",
            "量比>1.2，不含银行",
            "排除MACD死叉",
            "涨幅>0且换手率大于5%",
            "涨幅>0且量比>1或放量",
            "量比>3%",
            "连续21日上涨",
            "涨幅>0，止损101%",
            "涨幅>0，止盈5%，止盈10%",
            "止盈5%",
            "MACD金叉或",
            "涨幅>0，主力净流入或银行",
            "银行，MACD死叉卖出",
        ):
            with self.subTest(text=text):
                d = parse(text)
                self.assertTrue(d["issues"], d)
                self.assertFalse(d["canTest"])
        for s in (None, True, "", [], "涨" * 601):
            with self.assertRaises(ValueError):
                parse(s)

    def test_snapshot_units(self):
        d = parse("半导体行业，PE不高于30，PB小于3，ROE大于10%，主力净流入超过0.5亿，连续3天主力净流入")
        self.assertFalse(d["issues"], d)
        self.assertFalse(d["canTest"])
        self.assertEqual([x["value"] for x in d["extra"]], ["半导体", 30, 3, 10, 50000000, 3])

    def test_model_json(self):
        r = parse("涨幅>0，止损5%")["rule"]
        raw = json.dumps(r, ensure_ascii=False)
        self.assertEqual(language29.model_draft(raw, "涨幅>0，止损5%")["rule"], r)
        self.assertTrue(language29.model_draft(raw, "PE<20")["issues"])
        self.assertTrue(
            language29.model_draft(json.dumps(dict(r, unsupported=["主力"])), "涨幅>0")["issues"]
        )
        for malformed in (
            "[]",
            "null",
            "x" * 65537,
            "[" * 1200 + "]" * 1200,
            "\x00",
            f"```json\n{raw}\n```",
            raw.replace('"buy":', '"buy":null,"buy":'),
            raw.replace('"value": 0.0', '"value": true'),
            raw.replace('"value": 0.0', '"value": NaN'),
            raw.replace('"value": 0.0', '"value": 1e309'),
            raw.replace('"change"', '"__import__"'),
            json.dumps(dict(r, id=1)),
            json.dumps(dict(r, code="print(1)")),
            json.dumps(dict(r, unsupported="未支持")),
        ):
            with self.subTest(sample=malformed[:30]), self.assertRaises(ValueError):
                language29.model_draft(malformed, "涨幅>0")
        self.assertIn("macdGold", language29.instructions())


class Screening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.c = Core(cls.folder.name)

    @classmethod
    def tearDownClass(cls):
        cls.c.db.close()
        cls.folder.cleanup()

    def test_snapshot_mixed_matches_reference(self):
        c = self.c
        query = "涨幅大于0%，主力净流入超过1000万，成交额不低于3亿"
        draft = language29.request(c, "parseLanguage29", dict(text=query))
        formula26.request(c, "screen26", dict(rule=draft["rule"]))
        cached = c._screen26[1]
        result = language29.request(c, "pageLanguage29", dict(text=query))
        values = funds28.batch(c, [r["code"] for r in cached])
        passing = {r["code"] for r in cached if r["matched"] and values[r["code"]]["main"] > 1e7}
        self.assertGreater(len(passing), 0)
        self.assertEqual({r["code"] for r in result["rows"]}, passing)
        self.assertEqual(len(cached[0]["checks"]), 2)
        self.assertEqual(len(result["rows"][0]["checks"]), 3)
        with self.assertRaises(ValueError):
            language29.snapshot_page(c, dict(text=query, pool="watch"))

    def test_missing_not_zero(self):
        query = "主力净流入小于10万，PE小于30"
        with (
            patch.object(funds28, "batch", return_value={"000001": dict(main=1000, day="2025-12-16")}),
            patch.object(finance28, "metrics", return_value={}),
        ):
            result = language29.snapshot_page(self.c, dict(text=query, filter="missing"))
            self.assertEqual(result["missing"], result["universe"])
            self.assertEqual(result["matched"], 0)
            self.assertIn("2025-12-16", result["rows"][0]["checks"][0]["reason"])
            self.assertTrue(all(r["missing"] == 2 for r in result["rows"]))

    def test_finance_reference_and_paging(self):
        query = "行业为银行，市盈率小于30，ROE大于5%"
        c = self.c
        actual = finance28.metrics(c, rules21.universe(c))
        result = language29.snapshot_page(c, dict(text=query))
        self.assertEqual(
            {r["code"] for r in result["rows"]},
            {
                code
                for code, m in actual.items()
                if m["industry"] == "银行" and m["pe"] < 30 and m["roe"] > 5
            },
        )
        self.assertEqual(language29.snapshot_page(c, dict(text=query, filter="all", page=2))["page"], 2)
        with self.assertRaises(ValueError):
            language29.snapshot_page(c, dict(text="银行，未知指标"))
