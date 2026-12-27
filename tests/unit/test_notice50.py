"""Validate cached references, timeliness, data minimization and prefetch coverage."""

import sqlite3
import unittest
from datetime import timedelta
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from radar.ai import cloud_engine, decision_inputs, market_inputs
from radar.base import timing
from radar.base.data_access import ReadAccess
from radar.market import announcements, snapshots
from radar.market import quotes as feeds
from radar.market.snapshots import dump, stamp
from radar.research import company_profile
from tests.unit.test_cloud50 import FIRST, PRIVATE, SECRET, at, quote

REF = "AN202612111832628858"


def item(t, ref=REF, **kw):
    return dict(
        dict(
            code=FIRST,
            title=PRIVATE + "风险提示",
            kind=SECRET,
            date=str(t.date()),
            at=stamp(t),
            source="东方财富 · " + ref,
        ),
        **kw,
    )


class News(unittest.TestCase):
    def setUp(self):
        self.t = at()
        self.news = dict(code=FIRST, rows=[item(self.t)], time=stamp(self.t))
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        snapshots.setup(self.db)
        self.core = SimpleNamespace(
            mode="live", db=SimpleNamespace(connection=self.db, read=ReadAccess(self.db).read)
        )
        now = patch.object(timing, "now", return_value=self.t)
        now.start()
        self.addCleanup(now.stop)

    def test_only_public_matched_known_references_have_links(self):
        t = self.t
        self.assertEqual(announcements.display(self.news, FIRST, t)["rows"][0]["ref"], REF)
        for c in (
            item(t + timedelta(seconds=1)),
            item(t, code="600555"),
            item(t, source="file:///input"),
            item(t, ref=REF + "?q=0"),
            item(t, title=None),
            None,
        ):
            self.assertEqual(announcements.reference(FIRST, c, t), "")
        with self.assertRaises(ValueError):
            announcements.link(self.core, FIRST, REF, "pdf")
        company_profile.save(self.core, FIRST, "news", self.news)
        self.assertEqual(
            announcements.link(self.core, FIRST, REF, "pdf"),
            "https://pdf.dfcfw.com/pdf/H2_" + REF + "_1.pdf",
        )
        self.assertEqual(
            announcements.link(self.core, FIRST, REF, "detail"),
            f"https://data.eastmoney.com/notices/detail/{FIRST}/{REF}.html",
        )
        for c, ref, doc in [
            (FIRST, REF, "file"),
            ("600519", REF, "pdf"),
            (FIRST, REF + "0", "pdf"),
            (FIRST, REF + "/../xxx", "pdf"),
            (FIRST, ["bad"], "detail"),
        ]:
            with self.assertRaises(ValueError):
                announcements.link(self.core, c, ref, doc)
        self.core.mode = "demo"
        with self.assertRaises(ValueError):
            announcements.link(self.core, FIRST, REF, "pdf")

    def test_measures_recent_unique_titles_without_sending_raw_text(self):
        t = self.t
        self.news["rows"].extend(
            [
                item(t),
                item(t - timedelta(days=6), ref=REF + "1", title="业绩预告"),
                item(t - timedelta(days=7), ref=REF + "2", title="行政处罚"),
                item(t + timedelta(seconds=1), ref=REF + "3"),
                item(t, ref=REF + "4", code="600519"),
            ]
        )
        tally = announcements.summarize(self.news, FIRST, t)
        self.assertEqual(tally, dict(noticeAt=stamp(t), notices7=2, caution7=1, earnings7=1))
        self.assertFalse(announcements.summarize(self.news, FIRST, t + timedelta(hours=5)))
        self.assertFalse(announcements.summarize(self.news, FIRST, t - timedelta(minutes=1)))
        self.assertFalse(announcements.summarize(dict(self.news, rows=[]), FIRST, t))
        s = cloud_engine.new({}, {}, t)

        def message(extra):
            return decision_inputs.decision_message(s, {FIRST: quote(t)}, t, {FIRST: extra})

        full = message(dict(tally, title=PRIVATE, kind=SECRET, news=self.news))
        self.assertIn("notices7", full["rows"][0])
        for term in (PRIVATE, SECRET, REF):
            self.assertNotIn(term, dump(full))
        for bad in [
            dict(tally, noticeAt=PRIVATE),
            dict(tally, noticeAt=stamp(t + timedelta(seconds=2))),
            dict(tally, caution7=True),
            dict(tally, notices7=-1),
            dict(tally, earnings7=3),
            dict(tally, noticeAt=stamp(t - timedelta(seconds=14401))),
        ]:
            self.assertNotIn("caution7", message(bad)["rows"][0])

    def test_background_outputs_and_partial_failures(self):
        events = []

        def post(k, v):
            events.append((k, v))

        with patch.object(company_profile, "announcements", return_value=self.news):
            self.assertTrue(market_inputs.notices([FIRST], Event(), post))
        self.assertEqual([k for k, v in events], ["feature", "notice"])
        self.assertNotIn(PRIVATE, dump(events[0]))
        self.assertEqual(events[1][1][1], self.news)
        with patch.object(
            company_profile, "announcements", side_effect=feeds.FeedError("network")
        ) as fn:
            token = SimpleNamespace(is_set=lambda: False, wait=lambda seconds: False)
            self.assertFalse(market_inputs.notices([FIRST] * 5, token, post))
            self.assertEqual(fn.call_count, 3)
        self.assertEqual(len(events), 2)
        token = Event()
        token.set()
        with patch.object(company_profile, "announcements") as fn:
            market_inputs.notices([FIRST], token, post)
            fn.assert_not_called()

    def test_history_atomic_merge_newer_notice_and_no_mix_after_disagreement(self):
        row = dict(
            seriesDay="2026-12-11",
            seriesClose=10.0,
            depth=61,
            pct5=2.0,
            pct20=2.0,
            roe=12,
            noticeAt=stamp(self.t),
            notices7=2,
            caution7=1,
            earnings7=0,
        )
        market_inputs.merge_features(
            row,
            dict(
                seriesDay="2026-12-11",
                seriesClose=10.0,
                depth=3,
                title=PRIVATE,
                noticeAt=stamp(self.t - timedelta(seconds=4)),
                notices7=7,
            ),
        )
        self.assertEqual(row["depth"], 61)
        self.assertEqual(row["notices7"], 2)
        self.assertNotIn(PRIVATE, str(row))
        market_inputs.merge_features(
            row, dict(seriesDay="2026-12-11", seriesClose=9.8, depth=60, pct20=4)
        )
        self.assertNotIn("pct20", row)
        self.assertNotIn("seriesClose", row)
        market_inputs.merge_features(
            row, dict(seriesDay="2026-12-11", seriesClose=10.0, depth=61, pct20=5)
        )
        self.assertNotIn("pct20", row)
        market_inputs.merge_features(row, dict(seriesDay="2026-12-14", seriesClose=10.2, depth=4))
        self.assertEqual(row["seriesClose"], 10.2)
        self.assertNotIn("pct5", row)
        self.assertEqual(row["roe"], 12)

    def test_slow_section_cannot_replace_newer_public_notice(self):
        company_profile.save(self.core, FIRST, "news", self.news)
        old = dict(
            self.news, time=stamp(self.t - timedelta(hours=2)), rows=[item(self.t, ref=REF + "0")]
        )
        company_profile.save(self.core, FIRST, "news", old)
        saved = snapshots.stored(self.db, "news:" + FIRST)
        self.assertEqual(saved, self.news)
