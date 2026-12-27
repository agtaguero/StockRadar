"""Live and cloud users see the same, unit-checked cumulative snapshot average."""

import unittest
from datetime import timedelta

from radar.ai import cloud_engine as paper50
from radar.ai import decision_inputs as pilot50
from radar.ai import decision_protocol
from radar.ai import fact_checks as proof50
from radar.backtest import five_sessions as session47
from radar.market import quote_decoders
from radar.market import snapshots as market50
from radar.market import volume_units as volume50
from tests.unit.test_cloud50 import FIRST, accept, at, decision, quote
from tests.unit.test_tradeunits50 import tencent


class QuoteMeans(unittest.TestCase):
    def setUp(self):
        self.t = at()
        self.q = quote(self.t, price=10.20, amount=15_000_000.05)
        self.s = paper50.new({}, {}, self.t)

    def packet(self, **changes):
        return pilot50.decision_message(self.s, {FIRST: dict(self.q, **changes)}, self.t, {})

    def order(self, why, basis=("vwap", "vwapGapPct")):
        order = dict(decision()["orders"][0], basis=list(basis), why=why)
        return decision_protocol.parse(market50.dump(decision(orders=[order])), "decide", self.packet())["orders"][
            0
        ]

    def test_input_model_and_dated_evidence_agree(self):
        fields = volume50.average(self.q)
        self.assertEqual(fields, dict(vwap=10.0, vwapGapPct=2.0))
        packet = self.packet()
        actual = packet["rows"][0]
        self.assertEqual({k: actual[k] for k in fields}, fields)
        self.assertEqual(actual["volumeShares"], self.q["volume"])
        self.assertEqual(round(actual["amountYi"] * 1e8, 2), self.q["amount"])
        answer = self.order("当日成交均价10.00元，现价较均价上涨2%")
        self.assertEqual(len(answer["evidence"]), 2)
        for proof in answer["evidence"]:
            self.assertEqual(proof["asof"], self.q["time"])
            self.assertIn("15,000,000.05 元 ÷ 成交量 1,500,000 股", proof["reference"])
        for text in (
            "累计成交量1.5万手",
            "当日成交量150万股",
            "当日成交量150万",
            "今日成交股数1,500,000股",
        ):
            self.order(text, ["volumeShares", "pct"])
        for text in (
            "现价较均价下跌2%",
            "当日成交均价11元",
            "当日成交均价10%",
            "累计成交量150万手",
            "累计成交量150万元",
            "累计成交量15万股",
        ):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "数据证据"):
                self.order(text)
        self.assertNotIn("volumeShares", decision_protocol.SCOUT_UNITS)
        self.assertIn("volumeShares", decision_protocol.DECISION_UNITS)

    def test_partial_older_row_does_not_infer_or_require_a_reference(self):
        row = self.packet()["rows"][0]
        for missing in ("price", "amountYi", "vwap", "volumeShares"):
            partial = {k: v for k, v in row.items() if k != missing}
            fact = proof50.describe(
                "vwapGapPct", "偏离", partial, {FIRST: partial}, "decide", self.t.date().isoformat()
            )
            self.assertNotIn("reference", fact)
            self.assertEqual(fact["value"], row["vwapGapPct"])

    def test_no_average_for_invalid_tiny_or_rounded_inputs(self):
        for changes in (
            dict(code=market50.INDEX),
            dict(price=None),
            dict(volume=0),
            dict(amount=None),
            dict(volume=99, price=120, amount=11880, high=130),
            dict(volume=500, amount=5050),
            dict(volume=1_500_000.5),
            dict(amount=1),
            dict(amount=20_000_000),
            dict(amount=float("inf")),
            dict(priceConflict=True),
            dict(suspended=True),
            dict(adjusted=True),
            dict(source="本地 CSV"),
            dict(roundedAmount=True),
            dict(vwap=10, priceConflict=True),
        ):
            with self.subTest(changes=changes):
                self.assertFalse(volume50.average(dict(self.q, **changes)))
        self.assertEqual(
            volume50.average(dict(self.q, low=10, high=10, price=10, amount=15_000_001))["vwap"], 10
        )
        packet = self.packet(roundedAmount=True)
        self.assertFalse({"vwap", "vwapGapPct", "volumeShares"} & packet["rows"][0].keys())
        raw = tencent("sh688001", self.t).replace("10/20135/201350", "")
        result = quote_decoders.parse_quotes(raw, ["sh688001"], 0)["sh688001"]
        self.assertTrue(result["roundedAmount"])
        self.assertFalse(volume50.average(result))

    def test_both_possible_factor_errors_exclude_quotes_and_can_never_fill(self):
        for volume in (15000, 150_000_000):
            q = dict(self.q, volume=volume)
            self.assertTrue(volume50.unit_conflict(q))
            self.assertIn("单位冲突", session47._check(q, self.t, False, "live"))
        self.assertFalse(volume50.unit_conflict(self.q))
        self.s["serial"] = 1
        accept(self.s, self.t, data=self.packet())
        later = self.t + timedelta(seconds=5)
        bad = dict(self.q, volume=150_000_000, time=market50.stamp(later))
        paper50.mark(self.s, later, [bad])
        self.assertFalse(self.s["pending"] or self.s["book"]["trades"])
        self.assertEqual(self.s["today"]["rejected"], 1)

    def test_max_packet_removes_numerator_and_derived_values_as_a_unit(self):
        codes = [str(i) for i in range(600000, 600082)]
        rows = {c: dict(self.q, code=c, name="测试参数" * 3) for c in codes}
        extras = {
            c: {k: 123456789123.321 for k in pilot50.EXTRA}
            | dict(
                seriesDay=market50.asof(self.t),
                seriesClose=10,
                reportDay="2026-09-30",
                reportPublished="2026-11-01",
                valuationDay="2026-12-11",
            )
            for c in codes
        }
        msg = pilot50.decision_message(self.s, rows, self.t, extras)
        self.assertLessEqual(len(market50.dump(msg)), 65536)
        self.assertEqual([r["code"] for r in msg["rows"]], codes)
        keys = {"volumeShares", "vwap", "vwapGapPct"}
        self.assertEqual(keys.intersection(msg.get("omitted", [])), keys)
        self.assertTrue(all(not keys.intersection(r) for r in msg["rows"]))
