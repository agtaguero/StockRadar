"""Freeze the first choice, separately reconcile the ledger and keep offline exports safe."""

import sqlite3
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from radar.ai import audit as audit50
from radar.ai import cloud_engine as paper50
from radar.ai import decision_inputs as pilot50
from radar.ai import report as report50
from radar.ai import research_chat as assistant29
from radar.ai import selection_review as score50
from radar.market.snapshots import INDEX
from tests.unit.test_cloud50 import FIRST, LAST, PRIVATE, SECRET, accept, at, decision, quote


class Choice(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        audit50.setup(self.db)
        self.t = at()
        self.end = at(hms="15:01:00")
        self.s = paper50.new(
            {},
            dict(
                providerName="云端测试",
                model="模拟模型",
                endpoint="https://intranet.invalid/hidden",
                auth=SECRET,
            ),
            self.t,
        )
        self.s["serial"] = 1
        self.s["personal"] = PRIVATE

    def propose(self, *, msg=None):
        q = {c: quote(self.t, c) for c in (FIRST, LAST)}
        packet = pilot50.decision_message(self.s, q, self.t, {})
        accept(self.s, self.t, data=packet, msg=msg)
        self.assertEqual(score50.needs(self.s), {FIRST, LAST})

    def test_same_day_and_no_hindsight_or_backfill(self):
        s = self.s
        self.propose()
        later = self.t + timedelta(seconds=5)
        paper50.mark(s, later, [quote(later)])
        self.assertEqual(len(s["book"]["trades"]), 1)
        s["serial"] = 2
        accept(s, later, msg=decision(orders=[]))
        self.assertEqual(score50.needs(s), {FIRST, LAST})
        self.assertEqual(s["sample"]["number"], 1)
        self.assertTrue(s["sample"]["rows"][FIRST]["buy"])
        paper50.mark(s, self.end, [quote(self.end, FIRST, 10.4), quote(self.end, LAST, 9.6)])
        paper50.roll(s, self.end, confirmed=True)
        self.assertFalse(score50.needs(s))
        data = s["daily"][0]["choice"]
        self.assertEqual(data["difference"], 8)
        self.assertEqual(data["buy"], dict(total=1, count=1, up=1, rate=4.0))
        self.assertEqual(data["other"], dict(total=1, count=1, up=0, rate=-4.0))
        self.assertLess(paper50.summary(s)["rate"], data["buy"]["rate"])
        audit50.save(self.db, s)
        evidence = audit50.detail(self.db, dict(id=s["id"], comparison=1))
        self.assertEqual(evidence["number"], 1)
        self.assertEqual(evidence["item"]["rows"][0]["close"], 10.4)
        self.assertEqual(evidence["item"]["rows"][1]["source"], "腾讯证券")
        with self.assertRaises(ValueError):
            audit50.detail(self.db, dict(id=s["id"], comparison=2))

    def test_rejected_is_intent_but_no_fake_fills_or_missing_prices(self):
        s = self.s
        self.propose(msg=decision(amount=90000))
        self.assertFalse(s["pending"])
        paper50.mark(s, self.end, [quote(self.end, FIRST, 10.4), quote(self.t, LAST, 9.6)])
        paper50.roll(s, self.end, confirmed=True)
        data = s["daily"][0]["choice"]
        self.assertEqual(data["buy"]["count"], 1)
        self.assertEqual(data["other"]["total"], 1)
        self.assertEqual(data["other"]["count"], 0)
        self.assertIsNone(data["other"]["rate"])
        self.assertIsNone(data["difference"])
        self.assertEqual(paper50.summary(s)["pnl"], 0)
        self.assertEqual(s["daily"][0]["rejected"], 1)
        paper50.control(s, "end", self.end)
        audit50.save(self.db, s)
        content = assistant29.markdown(report50.report(self.db, s["id"]))
        for text in (
            "单笔超过",
            "日内量价可核实",
            "留意盘中回落",
            "未执行",
            "提前结束报告",
            "意向",
            "不比较",
        ):
            self.assertIn(text, content)

    def test_wait_stale_unselected_and_held_not_graded(self):
        s = self.s
        self.propose(msg=decision(orders=[]))
        paper50.mark(s, self.end, [quote(self.end, FIRST, 10.4), quote(self.end, LAST, 10.8)])
        paper50.roll(s, self.end, confirmed=True)
        data = s["daily"][0]["choice"]
        self.assertEqual(data["buy"]["total"], 0)
        self.assertIsNone(data["difference"])
        self.assertEqual(data["other"]["rate"], 6)
        s["book"]["holdings"][FIRST] = {}
        clock = at(s["today"]["day"])
        score50.freeze(
            s,
            dict(now=str(clock), rows=[pilot50.fact(quote(clock)), pilot50.fact(quote(self.t, LAST))]),
            decision(orders=[]),
            clock,
        )
        self.assertFalse(score50.needs(s))

    def test_missing_final_index_does_not_compare_with_a_stale_intraday_sample(self):
        s = self.s
        paper50.mark(s, self.t, [quote(self.t, INDEX, 3000)])
        paper50.mark(s, self.end, [quote(self.end, INDEX, 3100)])
        paper50.roll(s, self.end, confirmed=True)
        self.assertAlmostEqual(s["daily"][0]["benchmark"], 3.3333)
        paper50.roll(s, at(s["dates"][-1], "15:06:00"))
        self.assertIsNone(s["daily"][-1]["benchmark"])
        self.assertIsNone(s["weekly"]["result"]["benchmark"])
        self.assertIsNone(s["weekly"]["result"]["excess"])
        self.assertIn("沪深 300", s["weekly"]["result"]["comparisonIssue"])
        audit50.save(self.db, s)
        self.assertIsNone(audit50.sessions(self.db)["rows"][0]["excess"])
        file = report50.report(self.db, s["id"])
        items = [row for group in file["sections"] for row in group["items"]]
        self.assertTrue(any(row["value"] == "暂不比较" for row in items))

    def test_missing_final_holding_keeps_valuation_but_never_gives_a_spurious_excess(self):
        s = self.s
        paper50.mark(s, self.t, [quote(self.t, INDEX, 3000)])
        self.propose()
        later = self.t + timedelta(seconds=5)
        paper50.mark(s, later, [quote(later)])
        for i, day in enumerate(s["dates"]):
            close = at(day, "15:01:00")
            rows = [quote(close, INDEX, 3060)]
            if i < 4:
                rows.extend([quote(close, FIRST), quote(close, LAST, 9.6)])
            paper50.mark(s, close, rows)
            paper50.roll(s, close, confirmed=True)
        r = s["weekly"]["result"]
        self.assertGreater(r["market"], 0)
        self.assertEqual(r["benchmark"], 2)
        self.assertIsNone(r["excess"])
        self.assertIn(FIRST, r["comparisonIssue"])
        details = {row["title"]: row for row in s["weekly"]["checks"]}
        self.assertIn("4 日", details["实际运行"]["detail"])
        self.assertIn("+4.00", details["选股差异"]["answer"])

    def test_early_end_and_index_after_first_trade(self):
        s = self.s
        self.propose()
        later = self.t + timedelta(seconds=5)
        paper50.mark(s, later, [quote(later)])
        later += timedelta(seconds=6)
        paper50.mark(s, later, [quote(later, INDEX, 3000)])
        paper50.mark(s, self.end, [quote(self.end, INDEX, 3200), quote(self.end, FIRST)])
        paper50.roll(s, self.end, confirmed=True)
        self.assertIn("晚于", s["daily"][0]["comparisonIssue"])
        paper50.control(s, "end", self.end)
        self.assertIn("提前", s["weekly"]["result"]["comparisonIssue"])
        self.assertIsNone(s["weekly"]["result"]["excess"])

    def test_empty_no_authority_to_export_pending_and_unsafe_settings(self):
        s = self.s
        audit50.save(self.db, s)
        for key in (None, s["id"], 99, True):
            with self.subTest(key=key), self.assertRaises(ValueError):
                report50.report(self.db, key)
        paper50.roll(s, at(s["dates"][-1], "15:06:00"))
        audit50.save(self.db, s)
        report = report50.report(self.db, s["id"])
        summary = audit50.sessions(self.db)["rows"][0]
        self.assertEqual(summary["observed"], 0)
        self.assertEqual(summary["days"], 5)
        self.assertEqual(summary["gaps"], 5)
        self.assertIsNone(summary["benchmark"])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "export.md"
            with self.assertRaises(ValueError):
                assistant29.write_file(root, path, report)
            assistant29.write_file(root / "profile", path, report)
            content = path.read_text(encoding="utf-8")
        for text in (SECRET, PRIVATE, "intranet", "hidden"):
            self.assertNotIn(text, content)
        self.assertIn("未补单", content)
        self.assertIn("本轮没有成交", content)
        self.assertNotIn("<", report50._clean("bad <a>"))
        self.assertNotIn("\u202e", report50._clean("fake\u202e"))
        self.assertNotIn("url", report50._clean("![fake](https://example.invalid/url)"))
        s["weekly"]["result"]["pnl"] = 1100
        audit50.save(self.db, s)
        with self.assertRaisesRegex(ValueError, "账本"):
            report50.report(self.db, s["id"])
