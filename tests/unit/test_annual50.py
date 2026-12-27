"""Frozen closing screens, score attribution and same-quarter evidence."""

import copy
import unittest
from datetime import timedelta
from threading import Event
from unittest.mock import patch

from radar.market import fundamentals as finance28
from radar.market import inputs as research50
from radar.market import quarter_comparison as annual50
from radar.market import quotes as feeds
from radar.market.snapshots import stamp
from radar.research import close_review as daily50
from radar.research import selection as recommend50
from tests.unit import test_daily50 as daily
from tests.unit.test_daily50 import DATE, D, P, S, quote, report, series


def year(y=2025, **kw):
    return report(**dict(dict(period=f"{y}-09-30", notice=f"{y}-10-25"), **kw))


class Screens(unittest.TestCase):
    def test_points_and_saturation(self):
        q = quote()
        candidates = [
            recommend50.short(q),
            recommend50.swing(q, research50.chart_data(series(), DATE)),
        ]
        for growth in (0, 1, 15, 60, 100, 200, 2447):
            candidates.append(recommend50.long(q, dict(report=report(profitGrowth=growth))))
        for c in candidates:
            parts = c["breakdown"]
            self.assertEqual(sum(x["weight"] for x in parts), 100)
            self.assertAlmostEqual(sum(x["earned"] for x in parts), c["grade"])
            for x in parts:
                self.assertTrue(x["label"] and x["basis"] and 0 <= x["earned"] <= x["weight"])
        scores = [p["grade"] for p in candidates[2:]]
        self.assertEqual(sorted(set(scores)), scores)
        self.assertIn("100%", candidates[-1]["risk"])
        # With every indicator at its half-point, the aggregate must be exactly 50.
        pick = recommend50.long(
            quote(peHint=30, pbHint=6),
            dict(report=report(roe=4.5, profitGrowth=15, revenueGrowth=10)),
        )
        self.assertEqual(pick["grade"], 50)

    def test_source_context_and_future_disclosures(self):
        for diff in (
            dict(period="2024-12-30"),
            dict(notice=None),
            dict(notice="2025-09-15"),
            dict(notice="2026-12-15"),
            dict(noticeAt="2025-10-26 11:25:31"),
            dict(observed="2025-10-24 13:02:35"),
            dict(observed="2025-10-25 10:01:02", noticeAt="2025-10-25 12:30:00"),
            dict(observed=stamp(D + timedelta(seconds=1))),
            dict(observed=stamp(D) + "+08:00"),
            dict(source=" "),
            dict(code="bad"),
            {k: None for k in annual50.KEYS},
        ):
            self.assertIsNone(annual50._cut(year(**diff), DATE, D), diff)
        sample = annual50._cut(year(profitGrowth=float("nan"), cashflow=True), DATE, D)
        self.assertNotIn("profitGrowth", sample)
        self.assertNotIn("cashflow", sample)
        self.assertNotIn("name", sample)

    def test_period_queries_check_limits_before_any_network(self):
        with patch.object(feeds, "get_text") as http:
            for codes, period in (
                ([S], "2025-09-30')"),
                ([S], "2025-08-29"),
                ([S + '"'], "2025-09-30"),
                ([S] * 41, "2025-09-30"),
            ):
                with self.assertRaises(ValueError):
                    research50.period_reports(codes, period)
            http.assert_not_called()
        with patch.object(feeds, "get_text", side_effect=feeds.FeedError("HTTP 429")) as http:
            rows = research50.enrich([S, P], D, Event(), group=1)
            self.assertTrue(rows.limited)
            self.assertEqual(http.call_count, 1)


class Comparison(unittest.TestCase):
    setUp = daily.App.setUp
    launch = daily.App.launch
    finish = daily.App.finish
    seed = daily.App.seed
    calculate = daily.App.calculate

    def read(self, base=None, online=True, token=None, limited=False):
        f = {S: dict(report=base or report())}
        groups = recommend50.select({S: quote()}, {}, f, {})
        pick = groups["long"]["picks"][0]
        before = dict(pick)
        rows = annual50.compare(
            self.path,
            groups,
            f,
            D,
            DATE,
            False,
            online,
            token or Event(),
            lambda _: None,
            limited=limited,
        )
        summary = pick.pop("annual")
        self.assertEqual(before, pick)
        self.assertNotIn("annual", groups["short"]["picks"][0])
        return summary, rows

    def test_online_revision_matching_and_missing_data(self):
        def fetch(codes, period):
            self.assertEqual(codes, [S])
            if period == "2024-09-30":
                raise OSError("offline")
            self.assertEqual(period, "2025-09-30")
            return [
                year(profitGrowth=0),
                year(notice="2026-03-05", profitGrowth=-89, roe=1.3, margin=None, cashflow=0),
                year(notice="2025-12-25", profitGrowth=1),
                year(notice="2026-10-25", source="本地合成"),
                year(notice="2026-12-15"),
                year(2024),
                year(code=P),
            ]

        with patch.object(research50, "period_reports", side_effect=fetch) as http:
            out, saved = self.read()
            self.assertEqual(http.call_count, 2)
        self.assertEqual(len(saved), 1)
        self.assertEqual(out["rows"][1]["profitGrowth"], -89)
        self.assertEqual(out["rows"][2], dict(period="2024-09-30"))
        self.assertEqual(out["n"], 2)
        self.assertEqual(out["profit"], dict(n=2, positive=1))
        self.assertEqual(out["cash"], dict(n=2, positive=1))
        self.assertEqual(out["delta"], dict(roe=15, debt=0))

    def test_limits_and_cancel_keep_existing_evidence(self):
        self.now = D + timedelta(seconds=10)
        with patch.object(research50, "period_reports", side_effect=feeds.FeedError("HTTP 403")) as http:
            self.assertEqual(self.read(base=report(observed=stamp(self.now)), limited=True)[0]["n"], 1)
            http.assert_not_called()
            self.assertEqual(self.read()[0]["n"], 1)
            self.assertEqual(http.call_count, 1)
            stop = Event()
            stop.set()
            with self.assertRaises(InterruptedError):
                self.read(token=stop)
            self.assertEqual(http.call_count, 1)
        with patch.object(research50, "period_reports", return_value=[]) as http:
            list(
                annual50._public(
                    [(S, f"{y}-09-30") for y in range(2020, 2026)], DATE, Event(), lambda _: None
                )
            )
            self.assertEqual(http.call_count, annual50.MAX_QUERIES)

    def test_private_cache_reused_no_overwrite_or_future_rows(self):
        self.now = D + timedelta(minutes=2)
        imported = year(source="CSV · 企业", cashflow=-100)
        with self.db:
            finance28._save(self.db, [imported, year(2024, observed=stamp(D + timedelta(minutes=1)))])
            self.assertEqual(finance28._save(self.db, [year()]), 0)
        with patch.object(research50, "period_reports", return_value=[]) as http:
            out, saved = self.read(online=False)
            http.assert_not_called()
            self.assertEqual(saved, [])
            self.assertEqual(out["rows"][1]["source"], "CSV · 企业")
            self.assertEqual(out["rows"][2], dict(period="2024-09-30"))
            self.assertEqual(self.read()[0], out)
            http.assert_called_once_with([S], "2024-09-30")

    def test_reopening_legacy_and_current_reports_preserves_rules_and_scores(self):
        self.seed()
        this, quotes, _ = self.calculate()
        old = copy.deepcopy(this)
        old.pop("rules")
        old["method"] = 1
        top = old["groups"]["long"]["picks"][0]
        top["grade"] = 99.9
        top.pop("breakdown")
        top.pop("annual")
        daily50.record(self.db, old, quotes)
        daily50.record(self.db, this, quotes)
        self.assertEqual(daily50.record(self.db, self.calculate()[0], quotes)[0]["revision"], 2)
        original = daily50.page(self.db, dict(day=DATE, revision=1))
        self.assertEqual(original["methods"], recommend50.ORIGINAL)
        self.assertEqual(original["report"]["groups"]["long"]["picks"][0]["grade"], 99.9)
        with patch.object(recommend50, "METHODS", {}):
            current = daily50.page(self.db)
        self.assertEqual(current["methods"], this["rules"])
        self.assertEqual(current["report"]["groups"]["long"]["picks"][0]["annual"]["n"], 1)
