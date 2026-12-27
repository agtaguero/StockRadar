"""Like-for-like paper outcomes from lightweight records, without reading order bodies."""

import json
import sqlite3
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from radar.ai import audit as audit50
from radar.ai import cloud_engine as paper50
from radar.ai import example as example50
from radar.ai import session_comparison as repeat50

MODEL = dict(
    provider="compatible",
    providerName="教学服务",
    model="course-01",
    endpoint="https://paper.invalid/v1/chat/completions",
)


def simulate(start="2026-03-02", *, model=MODEL, config=None, wait=False, early=False):
    """Generate an actual local ledger, then vary the coverage metadata under test."""
    t0 = datetime.fromisoformat(start + " 09:30:00")
    s = paper50.new(config or {}, model, t0)
    if early:
        paper50.control(s, "end", t0 + timedelta(minutes=4))
        return s
    prices = example50._INITIAL
    for day, points, case in zip(s["dates"], example50._PATH, example50._CASES):
        start = datetime.fromisoformat(day + " 09:30:00")
        ticks = {}
        s["today"].update(scans=1, maxSeen=5123)
        for t, values in example50._steps(start, points, prices):
            example50._sample(s, t, ticks, prices, values)
            if t == start + timedelta(minutes=28):
                example50._choice(s, t, ticks, ("", "", "保持现金", "可能错过机会") if wait else case)
        paper50.roll(s, t, confirmed=True)
        prices = points[-1]
    return s


class Comparison(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        audit50.setup(self.db)

    def add(self, s):
        return audit50.save(self.db, s)["id"]

    def test_disjoint_quiet_and_losing_weeks_with_overlaps(self):
        key = self.add(simulate())
        other = self.add(simulate("2026-03-05", wait=True))
        cash = self.add(simulate("2026-03-09", wait=True))
        stopped = self.add(simulate("2026-03-16", early=True))
        data = audit50.same_plan(self.db, key)
        self.assertEqual(data["searched"], 4)
        self.assertEqual([r["id"] for r in data["rows"]], [stopped, cash, other, key])
        self.assertIn("日期重叠", data["rows"][2]["issues"])
        self.assertIn("提前结束", data["rows"][0]["issues"])
        totals = data["totals"]
        self.assertEqual(totals["included"], 2)
        self.assertEqual(totals["idle"], 1)
        self.assertEqual(totals["profitable"], 0)
        self.assertEqual(totals["ahead"], 0)
        self.assertEqual(totals["rate"], -0.3792)
        self.assertEqual(totals["excess"], -1.3792)
        self.assertEqual(totals["worst"], 1.3158)
        self.assertEqual(totals["comparedDays"], 2)
        self.assertEqual(totals["pickedBetter"], 1)
        self.assertEqual(audit50.same_plan(self.db, cash)["totals"], totals)

    def test_requirements_and_errors_are_visible_without_silent_exclusions(self):
        for k, v, issue in [
            ("first", "2026-03-02 09:40:00", "采样不足"),
            ("gaps", 1, "采样不足"),
            ("comparisonIssue", "缺收盘", "收盘不可比"),
            ("decisions", 0, "缺判断"),
            ("scans", 0, "缺初选"),
            ("maxSeen", 4998, "未达门槛"),
        ]:
            s = simulate(config={"strictCoverage": 1})
            s["daily"][0][k] = v
            key = self.add(s)
            data = audit50.same_plan(self.db, key)
            self.assertIn(issue, data["rows"][0]["issues"][0])
            self.assertIsNone(data["totals"]["rate"])
            self.assertIsNone(data["totals"]["excess"])
            self.assertIsNone(data["totals"]["worst"])
        valid = simulate(config={"strictCoverage": 1})
        valid["daily"][2].update(errors=2, maxSeen=5000)
        data = audit50.same_plan(self.db, self.add(valid))
        self.assertEqual(data["totals"]["included"], 1)
        self.assertEqual(data["rows"][0]["minimum"], 5000)
        self.assertEqual(data["rows"][0]["errors"], 2)
        self.assertEqual(data["rows"][0]["issues"], [])

    def test_exact_configuration_and_provider_identity_never_echo_secrets(self):
        s = simulate()
        key = self.add(s)
        for model in (
            dict(MODEL, provider="a"),
            dict(MODEL, endpoint="https://other.invalid/v1/chat/completions"),
            dict(MODEL, model="b"),
        ):
            self.add(simulate(model=model))
        self.add(simulate(config={"slots": 7}))
        self.add(simulate(config={"requestGap": 45}))
        self.add(simulate(config={"liveFlow": 1}))
        self.add(simulate(config={"priceReview": 1}, early=True))
        self.add(simulate(config={"rebalance": 1}, early=True))
        cfg = s["config"]
        self.assertNotEqual(
            s["terms"], repeat50.signature(MODEL, dict(cfg, costs=dict(cfg["costs"], slippageBps=77)))
        )
        self.assertEqual(s["terms"], repeat50.signature(dict(MODEL, key="sample"), cfg))
        with patch.object(repeat50, "RULES", 900):
            self.add(simulate())
        old = simulate()
        old.pop("terms")
        old_key = self.add(old)
        self.assertIn("没有可核对", audit50.same_plan(self.db, old_key)["issue"])
        data = audit50.same_plan(self.db, key)
        self.assertEqual(data["legacy"], 1)
        self.assertEqual(len(data["rows"]), 1)
        text = json.dumps([data, audit50.sessions(self.db)])
        self.assertNotIn("https://", text)
        self.assertNotIn(s["terms"], text)
        self.assertNotIn("terms", audit50.view(s))
        with patch.object(repeat50, "RULES", 101):
            self.assertIn("规则变化", repeat50.compact(s, paper50.summary(s))["issues"])

    def test_archive_limit_old_anchor_and_lightweight_read(self):
        old = self.add(simulate())
        paused = paper50.new({}, MODEL, datetime(2026, 3, 16, 9, 30))
        active = self.add(paused)
        for invalid in (0, -1, 1.0, None, False, active, 99123):
            with self.assertRaises(ValueError):
                audit50.same_plan(self.db, invalid)
        for _ in range(repeat50.LIMIT + 1):
            self.add(simulate(early=True))
        self.db.set_authorizer(
            lambda op, table, field, *args: (
                sqlite3.SQLITE_DENY
                if op == sqlite3.SQLITE_READ and (table == "evidence50" or field == "body")
                else sqlite3.SQLITE_OK
            )
        )
        self.addCleanup(self.db.set_authorizer, None)
        latest = audit50.same_plan(self.db, active + 2)
        self.assertFalse(latest["extra"])
        self.assertEqual(latest["searched"], repeat50.LIMIT)
        result = audit50.same_plan(self.db, old)
        self.assertTrue(result["extra"])
        self.assertEqual(result["searched"], repeat50.LIMIT + 1)
        self.assertEqual(result["totals"]["included"], 1)
        self.assertEqual(result["rows"][-1]["id"], old)
