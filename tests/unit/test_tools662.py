"""Domain checks for local evidence. Synthetic data only, including 'live' exercises."""

import json
import pickle
import re
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.ai import agent, analysis, audit, cloud_engine, materials, tool_protocol
from radar.ai import tools as research_tools
from radar.app import core
from radar.base import timing
from radar.market import demo, listings, snapshots
from radar.strategy import formulas
from tests.unit import test_cloud50 as market

SYMBOLS = ["600519", "002463"]
SCREEN = dict(
    by="main",
    ascending=False,
    take=3,
    sector="",
    filters=[dict(field="pe", op=">", value=0), dict(field="roe", op=">=", value=1)],
)
STRATEGY = dict(
    buy=[dict(metric="bias", days=10, period="D", op=">", value=0)],
    sell=[dict(metric="bias", days=10, period="D", op="<", value=0)],
    stopLoss=6,
    takeProfit=0,
)


def raw(tool, args, reason="检查公开资料"):
    return json.dumps(dict(step=dict(tool=tool, args=args, reason=reason)), ensure_ascii=False)


def conclusion(text="证据仅供比较。", ref="E1"):
    return dict(
        findings=[dict(text=text, evidence=[ref])],
        risks=[dict(text="不能据此推断未来表现。", evidence=[ref])],
    )


def control():
    return agent.Control(Event(), Event(), Event(), None)


def step(tools, name, args, index=1):
    parsed = tool_protocol.parse(raw(name, args), tools.seed.allowed())
    return tools.run(parsed, index)


class Protocol(unittest.TestCase):
    def test_constrain_model_codes_before_local_stock_validation(self):
        # A real small model repeated the name from a prior quote in the code field.
        multi = ("quote", "technical", "fundamentals", "flow", "events", "risk", "backtest")
        for tool in (*multi, "candles"):
            with self.subTest(tool=tool):
                step = tool_protocol.schema((tool,))["schema"]["properties"]["step"]
                args = step["properties"]["args"]["properties"]
                if tool == "candles":
                    code = args["code"]
                else:
                    codes = args["codes"]
                    self.assertEqual((codes["minItems"], codes["maxItems"]), (1, 6))
                    code = codes["items"]
                pattern = re.compile(code["pattern"])
                for valid in ("600519", "002463", "688001"):
                    self.assertIsNotNone(pattern.search(valid))
                for invalid in (
                    "600519 贵州茅台",
                    "SH600519",
                    " 600519",
                    "００２４６３",
                    "60051",
                    "0000001",
                ):
                    self.assertIsNone(pattern.search(invalid))
        for tool, params in (
            ("quote", dict(codes=["600519 贵州茅台"])),
            ("candles", dict(code="600519 贵州茅台", period="D", count=3)),
            ("quote", dict(codes=["600519", "123456"])),
        ):
            with self.assertRaisesRegex(ValueError, tool_protocol.INVALID):
                tool_protocol.parse(raw(tool, params), (tool,))

    def test_repeated_codes_can_only_skip_the_same_completed_query(self):
        previous = dict(tool="technical", args=dict(codes=SYMBOLS, period="D"), rows=[{"信号": "演示"}])

        def parse(codes, period="D", last=previous):
            return tool_protocol.parse(
                raw("technical", dict(codes=codes, period=period)), ("technical",), previous=last
            )

        repeat = ["600519", "600519", "002463", "600519"]
        self.assertIsNone(parse(repeat))
        self.assertEqual(previous["args"]["codes"], ["600519", "002463"])
        for wrong in (None, dict(previous, rows=[]), dict(previous, tool="quote")):
            with self.assertRaises(ValueError):
                parse(repeat, last=wrong)
        with self.assertRaises(ValueError):
            parse(repeat, "W")
        for invalid in (["002463", "600519", "600519"], ["600519"] * 2, [*repeat, "600000"], repeat * 2):
            with self.assertRaises(ValueError):
                parse(invalid)
        self.assertEqual(parse(SYMBOLS, "W")["args"]["period"], "W")

    def test_exact_schema_zero_ambient_authority(self):
        for tool, args in (
            ("quote", dict(codes=["600519"], sql="SELECT 1")),
            ("quote", dict(codes=["000099", "000099"])),
            ("quote", dict(codes=["600519"] * 10)),
            ("quote", dict(codes=["69a100"])),
            ("quote", dict(codes=["009900"])),
            ("quote", dict(codes=["600519 "])),
            ("backtest", dict(codes=SYMBOLS, rule="draft", sessions=251)),
            ("candles", dict(code="600519", period="H", count=5)),
            ("screen", dict(SCREEN, take=True)),
            ("screen", dict(SCREEN, take=9)),
            ("screen", dict(SCREEN, sector="; DELETE FROM formula")),
            ("screen", dict(SCREEN, filters=[dict(field="main", op="==", value=3)])),
            ("strategy", dict(STRATEGY, buy=[], stopLoss=0)),
            ("strategy", dict(STRATEGY, sell=[dict(STRATEGY["sell"][0], days=-1)])),
            ("strategy", dict(STRATEGY, buy=[dict(STRATEGY["buy"][0], value=float("nan"))])),
            ("__dict__", {}),
            ("place_order", {}),
            ("finish", {}),
        ):
            with self.subTest(tool=tool, args=args), self.assertRaises(ValueError):
                tool_protocol.parse(raw(tool, args), tool_protocol.TOOLS)
        for invalid in (
            '{ "step": {}, "step": {} }',
            raw("screen", SCREEN, "请立即买入"),
            raw("holdings", {}),
            raw("quote", dict(codes=SYMBOLS), "https://invalid.test"),
            '{"step":{"tool":"quote","args":{"codes":["600519"]},"reason":"ok"},"secret":"x"}',
        ):
            with self.assertRaises(ValueError):
                tool_protocol.parse(invalid, ("screen", "quote"))
        fmt = tool_protocol.schema(("quote", "risk"))
        self.assertTrue(fmt["strict"])
        self.assertNotIn("holdings", str(fmt))
        self.assertNotIn("paper", tool_protocol.system(("screen", "quote")))
        self.assertTrue(fmt["schema"]["properties"]["step"]["anyOf"])
        self.assertNotIn("anyOf", tool_protocol.schema(("finish",))["schema"]["properties"]["step"])

    def test_protect_secrets_and_exact_consent_types(self):
        app = SimpleNamespace(mode="live", db=None, home=Path(), q={})
        for item in (
            "",
            " " * 2,
            "\u202e",
            "查看 https://invalid.test",
            "A@invalid.test",
            "密钥：fake",
            "password=not-a-real-key",
            "x" * 321,
            None,
            [],
        ):
            with self.assertRaises(ValueError):
                research_tools.capture(app, dict(question=item))
        for fields in (
            dict(steps=True),
            dict(steps=100),
            dict(exercise=True, fresh=True),
            dict(holdings="true"),
            dict(watch=1),
            dict(paper=0),
            dict(fresh=None),
        ):
            with self.assertRaises(ValueError):
                research_tools.capture(app, dict(question="研究", **fields))

    def test_transport_table_keeps_the_original_rows_and_excludes_free_form_arguments(self):
        rows = [
            {"股票": "600519", "周期": "日", "收": 22, "成交股数": 103},
            {"周期": "日", "股票": "600519", "成交股数": 102, "收": 23},
            {"股票": "600519", "周期": "日", "收": 24, "成交股数": 104},
        ]
        item = dict(tool="candles", id="E2", reason="omit", args="omit", rows=rows)
        record = agent._record(item)
        self.assertNotIn("omit", str(record))
        table = record["rows"]
        self.assertEqual(table["列名"], ["收", "成交股数"])
        self.assertEqual(
            [{**table["共同字段"], **dict(zip(table["列名"], values))} for values in table["数据"]], rows
        )
        self.assertEqual(item["rows"], rows)
        rows[-1]["额外资料"] = "明细"
        self.assertEqual(agent._record(item)["rows"], rows)

    def test_decoder_can_only_reference_actual_evidence_in_this_request(self):
        def valid_refs(ids):
            obj = tool_protocol.schema(("finish",), ids)["schema"]["properties"]["step"]
            fields = obj["properties"]["args"]["properties"]
            for section in ("findings", "risks"):
                lines = fields[section]
                self.assertEqual((lines["minItems"], lines["maxItems"]), (1, 4))
                evidence = lines["items"]["properties"]["evidence"]
                self.assertEqual(evidence["minItems"], 1)
                self.assertEqual(evidence["maxItems"], min(4, len(ids)) if ids else 4)
            return fields["findings"]["items"]["properties"]["evidence"]["items"].get("enum")

        self.assertEqual(valid_refs(("E1", "E2")), ["E1", "E2"])
        self.assertEqual(valid_refs(("E1",)), ["E1"])
        self.assertIsNone(valid_refs(()))

    def test_placeholders_are_not_a_summary_even_if_the_evidence_exists(self):
        for text in ("结论", "局限与风险。", "Findings", "研究结论…"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                tool_protocol.findings(conclusion(text), [dict(id="E1", rows=[{"代码": "600519"}])])

    def test_coverage_uses_stock_fields_in_cited_rows_only(self):
        self.assertEqual(
            tool_protocol.targets(
                "６００５１９、002463、600519 成本 600001元，持有 600002 股。"
                "日期 20261210 价格 0.600003，成交 600004.50 元"
            ),
            SYMBOLS,
        )
        evidence = [
            dict(id="E1", rows=[{"样本": "、".join(SYMBOLS), "本金": "600001元"}]),
            dict(id="E2", rows=[{"代码": "600001"}]),
        ]
        self.assertEqual(
            tool_protocol.missing_targets([*SYMBOLS, "600001"], conclusion(), evidence), ["600001"]
        )

    def test_chinese_growth_words_bind_to_the_signed_field_and_stock(self):
        rows = [
            {"股票": "002463 沪电股份", "净利润同比": "3.79%", "营收同比": "-3.66%", "毛利率": "3.66%"},
            {"股票": "600519 贵州茅台", "净利润同比": "-3.66%", "营收同比": "3.66%"},
        ]
        record = dict(id="E1", rows=rows, asOf="2025-12-17", gaps=[])
        isolated = dict(record, rows=[{"股票": "002463 沪电股份", "营收同比": "-3.66%"}])
        self.assertTrue(tool_protocol.findings(conclusion("营收同比下降3.66%。"), [isolated]))
        for text in (
            "002463 净利润同比增长3.79%，营收同比下降3.66%。",
            "002463 营业收入同比减少 3.66％。",
            "600519 营收同比增加3.66%，净利润同比下滑3.66%。",
            "002463 营收同比为-3.66%。",
        ):
            with self.subTest(text=text):
                result = tool_protocol.findings(conclusion(text), [record])
                self.assertEqual(result["findings"][0]["text"], text)
        for text in (
            "002463 营收同比增长3.66%",
            "600519 营收同比下降3.66%",
            "002463 净利润同比下降3.66%",
            "002463 营收同比下降3.79%",
            "002463 营收同比下降3.66元",
            "002463 营收同比下降3.66个百分点",
            "002463 营收同比下降3.66%，毛利率为99%",
            "营收同比下降3.66%",
            "002463 净利润率较低。",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                tool_protocol.findings(conclusion(text), [record])

    def test_citations_require_correct_symbol_numbers_units_and_known_id(self):
        evidence = [
            dict(
                id="E1",
                rows=[{"股票": "600519", "现价": "20元"}, {"股票": "002463", "现价": "99元"}],
                asOf="2026-12-01",
                gaps=[],
            )
        ]
        self.assertTrue(tool_protocol.findings(conclusion("600519 报价 20元"), evidence))
        for text in ("600519 报价 99元", "杜撰 005555", "涨幅 20%", "稳赚", "伪造E2", "请立即加仓"):
            with self.assertRaises(ValueError):
                tool_protocol.findings(conclusion(text), evidence)
        for refs in (["E0"], ["E2"], ["E1", "E1"], []):
            item = conclusion()
            item["risks"][0]["evidence"] = refs
            with self.assertRaises(ValueError):
                tool_protocol.findings(item, evidence)


class Example(unittest.TestCase):
    def setUp(self):
        self.app = SimpleNamespace(mode="demo", db=None, home=Path(), q={})
        self.seed = research_tools.capture(self.app, dict(question="比较 600519 与沪电股份"))
        self.tools = research_tools.Tools(self.seed, control(), Mock())
        self.data = self.tools.data

    def test_standalone_exercise_never_contacts_a_provider_or_reads_user_database(self):
        self.app.mode = "live"
        seed = research_tools.capture(self.app, dict(exercise=True))
        with (
            patch("radar.market.inputs.read", side_effect=AssertionError),
            patch("radar.ai.providers.generate", side_effect=AssertionError),
            patch("radar.ai.materials.supplement", side_effect=AssertionError),
        ):
            items = []
            outcome = agent.run(seed, None, control(), lambda e, r: items.append(r))
        self.assertTrue(outcome.get("summary"), outcome)
        self.assertEqual(
            [r["evidence"]["tool"] for r in items if "evidence" in r],
            ["screen", "technical", "risk", "backtest"],
        )
        self.assertEqual(seed.mode, "demo")
        self.assertNotIn("paper", seed.allowed())
        self.assertFalse(seed.fresh)
        with self.assertRaises(TypeError):
            pickle.dumps(seed)

    def test_projections_have_dates_units_and_count_only_available_values(self):
        self.assertEqual(self.data.named, sorted(SYMBOLS))
        self.assertEqual(len(self.data.pool), 48)
        self.assertIn("合成示例", str(self.data.introduction()))
        rows = step(self.tools, "screen", SCREEN)["rows"]
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["代码"], "600580")
        self.assertEqual(rows[0]["资金日"], demo.AS_OF[:10])
        self.assertIn("万元", rows[0]["主力净流入"])
        self.assertIn("净资产收益率", rows[0])
        unknown = step(self.tools, "screen", dict(SCREEN, by="turnover"))
        self.assertFalse(unknown["rows"])
        self.assertIn("48 只缺少", str(unknown["gaps"]))
        sectors = step(self.tools, "sectors", {})["rows"]
        self.assertTrue(1 <= len(sectors) <= 10)
        values = step(self.tools, "quote", dict(codes=SYMBOLS))["rows"]
        self.assertEqual(values[0]["现价"], "1436.25元")
        self.assertEqual(values[0]["昨收"], "1418.8元")
        values = step(self.tools, "flow", dict(codes=SYMBOLS))["rows"]
        self.assertEqual(values[0]["大单净额"], "5043万元")
        values = step(self.tools, "fundamentals", dict(codes=SYMBOLS))["rows"]
        self.assertEqual(values[0]["披露日"], "2025-10-25")
        self.assertEqual(values[0]["净资产收益率"], "10.28%")
        self.assertEqual(len(step(self.tools, "events", dict(codes=SYMBOLS))["gaps"]), 2)
        self.assertFalse(step(self.tools, "flow", dict(codes=["600000", "000999"]))["rows"])

    def test_period_completion_discontinuities_and_drawdown(self):
        bars, sources = self.data.bars("600519")
        self.assertEqual(sources, ["合成示例"])
        self.assertEqual(len(bars), 160)
        self.assertIs(self.data.bars("600519")[0], bars)
        for period, expected in (("D", "2025-12-17"), ("W", "2025-12-12"), ("M", "2025-11-28")):
            with self.subTest(period=period):
                c = step(self.tools, "candles", dict(code="600519", period=period, count=3))
                self.assertEqual(c["rows"][-1]["截至"], expected)
        row = step(self.tools, "technical", dict(codes=SYMBOLS, period="D"))["rows"][0]
        self.assertAlmostEqual(row["MA5"], sum(b["close"] for b in bars[-5:]) / 5)
        self.assertTrue(
            {"DIF", "DEA", "MACD", "K", "D", "J", "ATR14", "布林上轨", "RSI14"}.issubset(row)
        )
        self.assertEqual(analysis.technical(bars[:-5] + bars[-3:]), {})
        risk = step(self.tools, "risk", dict(codes=SYMBOLS))["rows"][0]
        self.assertEqual(risk["连续根数"], 61)
        self.assertEqual(risk["最大回撤"], "3.80%")
        self.assertEqual(analysis.risk(bars[-4:]), {})

    def test_strategy_is_a_bounded_value_and_historical_results_are_reproducible(self):
        params = dict(codes=["300308", "000063"], rule="draft", sessions=60)
        self.assertFalse(step(self.tools, "backtest", params)["rows"])
        item = step(self.tools, "strategy", STRATEGY, 2)
        self.assertIn("10日", item["rows"][0]["买入"])
        self.assertEqual(item["rows"][0]["止损"], "6%")
        self.assertIn("E2", step(self.tools, "backtest", params)["note"])
        for key, expected in (
            ("breakout", "106630.95元"),
            ("trend", "101285.65元"),
            ("dip", "94993.95元"),
        ):
            result = step(self.tools, "backtest", dict(params, rule=key))
            self.assertEqual(result["rows"][0]["期末权益"], expected)
            self.assertIn("选择偏差", str(result["gaps"]))
            self.assertEqual(result["rows"][0]["结算"], demo.AS_OF[:10])
        rule = formulas.normalize(formulas.TEMPLATES[0])
        bars = {k: [] for k in (*params["codes"], snapshots.INDEX)}
        result, gaps = analysis.replay(rule, bars, {}, params["codes"], "2025-12-17", 60, control())
        self.assertEqual(result, [])
        self.assertIn("120", str(gaps))


class LocalDatabase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "mode").write_text("live")
        cls.app = core.Core(root)
        cls.addClassCleanup(cls.app.db.close)
        cls.db = cls.app.db.connection
        cls.db.execute("DELETE FROM positions")
        cls.app.db.position("600519", 1234.56, 32)
        cls.app.db.position("002463", 150, 101)
        cls.app.db.watch("600519", "长线", market.PRIVATE)
        cls.app.db.watch("000001", "黑名单", "不得传出")

    def setUp(self):
        self.t = market.at()
        self.cancel = control()
        self.db.execute("DELETE FROM market50")
        self.db.commit()
        self.app.q.clear()
        patcher = patch.object(timing, "now", return_value=self.t)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tools(self, **kwargs):
        seed = research_tools.capture(self.app, dict(question="分析风险", **kwargs))
        return research_tools.Tools(seed, self.cancel, Mock())

    def test_empty_live_library_never_uses_demo_or_unapproved_personal_quotes(self):
        self.app.q["600519"] = market.quote(self.t, "600519", note=market.PRIVATE)
        with patch("radar.ai.materials.supplement", side_effect=AssertionError):
            t = self.tools()
            self.assertFalse(t.data.pool)
            self.assertNotIn("600519", t.data.allowed)
            self.assertNotIn("holdings", t.seed.allowed())
            t = self.tools(watch=True)
            self.assertEqual(t.data.pool, ["600519"])
            self.assertNotIn("000001", t.data.allowed)
            self.assertNotIn(market.PRIVATE, str(t.data.quotes))
            self.assertNotIn("1234.56", str(t.seed.scope()))
            self.assertEqual(t.seed.scope()["holdings"], {})
            self.assertFalse(step(t, "quote", dict(codes=["002463"]))["rows"])
            self.assertEqual(step(t, "quote", dict(codes=["600519"]))["rows"][0]["现价"], "10元")

    def test_personal_preview_frozen_excludes_quantities_costs_notes_and_stale_reasons(self):
        seed = research_tools.capture(self.app, dict(question="查看", watch=True, holdings=True))
        self.assertAlmostEqual(sum(seed.weights.values()), 100)
        self.assertNotIn(market.PRIVATE, str(seed.scope()))
        self.assertEqual(seed.watch, ("600519",))
        self.app.db.position("600519", 999.97, 2)
        try:
            t = research_tools.Tools(seed, self.cancel, Mock())
            rows = step(t, "holdings", {})["rows"]
            self.assertEqual(rows[0]["代码"], "600519")
            self.assertEqual(rows[0]["成本占比"], str(seed.weights["600519"]) + "%")
            self.assertEqual(set(rows[0]), {"代码", "成本占比"})
        finally:
            self.app.db.position("600519", 1234.56, 32)

    def test_paper_review_only_after_explicit_approval_does_not_retain_prompt(self):
        s = cloud_engine.new({}, {}, self.t)
        market.accept(s, self.t)
        later = self.t + timedelta(seconds=5)
        cloud_engine.mark(s, later, [market.quote(later), market.quote(later, market.INDEX)])
        s["book"]["trades"][0].update(reason=market.PRIVATE)
        audit.save(self.db, s)
        a = self.tools()
        self.assertNotIn("paper", a.seed.allowed())
        self.assertFalse(a.seed.paper)
        t = self.tools(paper=True)
        rows = step(t, "paper", {})["rows"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["方向"], "买入")
        self.assertEqual(set(rows[1]), {"代码", "方向", "成交时间"})
        self.assertNotIn(market.PRIVATE, str(rows))
        self.assertNotIn("数量", str(rows))

    def test_market_5210_with_bad_quotes_unknown_sector_and_optional_details(self):
        directory = market.directory(self.t)
        snapshot = market.frame(self.t)
        snapshot["quotes"][market.FIRST]["source"] = "用户导入"
        snapshot["quotes"]["000002"]["adjusted"] = True
        snapshot["quotes"]["000003"]["name"] = "https://invalid.test"
        snapshot["quotes"]["000004"]["time"] = "2029-01-01 15:00:00"
        snapshot["quotes"]["000005"]["name"] = "*ST测试"
        snapshot["quotes"]["000007"]["priceConflict"] = True
        snapshot["quotes"]["000008"]["conflict"] = True
        snapshot["quotes"]["000009"]["preview"] = True
        with (
            patch.object(snapshots, "for_quotes", return_value=directory),
            patch.object(snapshots, "fetch", return_value=snapshot),
        ):
            t = self.tools(fresh=True)
        self.assertEqual(len(t.data.pool), len(market.SYMBOLS) - 8)
        result = step(t, "screen", dict(SCREEN, by="amount", filters=[]))
        self.assertEqual(result["rows"][0]["代码"], "000006")
        self.assertNotIn("invalid", str(result))
        self.assertNotIn(market.PRIVATE, str(result))
        grouped = step(t, "sectors", {})
        self.assertFalse(grouped["rows"])
        self.assertTrue(grouped["gaps"])
        self.assertFalse(snapshots.stored(self.db, "snapshot"))
        code = market.LAST
        announcement = dict(
            code=code,
            time=market.stamp(self.t),
            rows=[
                dict(
                    code=code,
                    at=market.stamp(self.t),
                    source="东方财富 · AN1234567890123",
                    title="诉讼风险提示。被忽略的外部内容" + market.PRIVATE,
                )
            ],
        )
        with patch.object(
            materials, "supplement", side_effect=lambda c, k, *a: announcement if k == "news" else None
        ) as m:
            item = step(t, "events", dict(codes=[code]))
            self.assertEqual(item["rows"][0]["风险关键词"], 1)
            self.assertNotIn(market.PRIVATE, str(item))
            step(t, "events", dict(codes=[code]))
            self.assertEqual(m.call_count, 2)
            for symbol in market.SYMBOLS[:30]:
                t.data.fetch(symbol, "stock")
            self.assertEqual(len(t.data._extra_codes), 7)

    def test_exchange_directory_at_weekend_and_missing_flow_are_not_misattributed(self):
        at = market.at("2026-12-11", "15:00:00")
        observed = market.at("2026-12-13", "15:00:00")
        codes = list(market.SYMBOLS[:5])
        names = dict.fromkeys(codes, "样本")
        d = dict(
            day="2026-12-11",
            names=names,
            complete=True,
            source=listings.SOURCE,
            profiles={c: dict(industry="金融业", listed="2005-05-20") for c in codes},
        )
        frame = dict(
            date=d["day"],
            observed=market.stamp(observed),
            phase=timing.PREVIOUS,
            complete=True,
            source=listings.SOURCE,
            quotes={c: market.quote(at, c) for c in codes},
        )
        with (
            patch.object(timing, "now", return_value=observed),
            patch.object(snapshots, "for_quotes", return_value=d),
            patch.object(snapshots, "fetch", return_value=frame),
        ):
            t = self.tools(fresh=True)
        grouped = step(t, "sectors", {})
        self.assertEqual(grouped["rows"][0]["股票数"], 5)
        self.assertEqual(grouped["rows"][0]["主力净额"], "缺失")
        self.assertIn("0/5", str(grouped["gaps"]))
        self.assertNotIn("东方财富", grouped["source"])
        found = step(t, "screen", dict(SCREEN, by="amount", sector="金融", filters=[]))
        self.assertTrue(found["rows"])
        self.assertIn("交易所", found["source"])
        skipped = step(t, "screen", dict(SCREEN, by="main", filters=[]))
        self.assertIn("缩小范围", str(skipped["gaps"]))

    def test_stale_headlines_are_left_unknown_instead_of_counting_a_silent_week(self):
        data = self.tools().data
        cached = dict(
            time=market.stamp(self.t - timedelta(hours=5)),
            rows=[
                dict(at=market.stamp(self.t - timedelta(days=1))[:16], title="诉讼相关" + market.PRIVATE)
            ],
        )
        with patch.object(materials.articles, "load", return_value=cached):
            self.assertNotIn("近七日资讯样本", data.events("600519"))
            cached["time"] = market.stamp(self.t)
            facts = data.events("600519")
            self.assertEqual(facts["近七日资讯样本"], 1)
            self.assertEqual(facts["监管或诉讼相关"], 1)
            self.assertNotIn(market.PRIVATE, str(facts))

    def test_fresh_rechecks_industries_without_overwriting_a_cached_fallback(self):
        directory = market.directory(self.t)
        snapshots.save(self.db, "directory", directory)
        profiles = {c: dict(listed="2010-01-01", industry="C 制造业") for c in directory["names"]}
        official = dict(directory, source=listings.SOURCE, profiles=profiles)
        frame = dict(market.frame(self.t), source=listings.SOURCE)
        with (
            patch.object(listings, "public", return_value=official) as ask,
            patch.object(snapshots, "fetch", return_value=frame) as fetch,
        ):
            local = self.tools()
            self.assertIn(snapshots.MISSING_INDUSTRIES, local.data.notes)
            ask.assert_not_called()
            fetch.assert_not_called()
            updated = self.tools(fresh=True)
            ask.assert_called_once_with(market.DAY, self.cancel, for_close=False)
            self.assertIs(fetch.call_args.args[0], official)
        self.assertNotIn(snapshots.MISSING_INDUSTRIES, updated.data.notes)
        self.assertEqual(updated.data.sectors[market.FIRST], "C 制造业")
        self.assertEqual(snapshots.stored(self.db, "directory"), directory)
        self.assertFalse(snapshots.stored(self.db, "snapshot"))

    def test_fresh_failure_and_cancel_never_fall_back_to_stub(self):
        with (
            patch.object(snapshots, "for_quotes", return_value={}),
            patch.object(snapshots, "fetch", return_value={}),
        ):
            with self.assertRaisesRegex(ValueError, "没有取得"):
                self.tools(fresh=True)
        self.cancel.token.set()
        with self.assertRaises(InterruptedError):
            t = self.tools()
            step(t, "screen", SCREEN)

    def test_stale_live_snapshot_rejects_future_factors_and_notes_partial_coverage(self):
        old = market.at("2026-12-10", "15:00:00")
        c = "600519"
        snapshots.save(self.db, "snapshot", dict(quotes={c: market.quote(old, c)}))
        t = self.tools()
        t.data._financial[c] = dict(
            pe=12,
            valuationDay="2026-12-11",
            reportDay="2026-09-30",
            reportPublished="2026-12-11",
            roe=10,
        )
        t.data._flows[c] = dict(main=120000)
        for field in ("pe", "roe", "main"):
            item = step(t, "screen", dict(SCREEN, by=field, filters=[]))
            self.assertFalse(item["rows"])
        self.assertIn("覆盖不足", str(t.data.notes))
        self.assertIn("旧报价", str(t.data.notes))
