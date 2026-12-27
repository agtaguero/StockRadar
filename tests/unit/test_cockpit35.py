import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

from radar.app.core import Core
from radar.portfolio import workspace as cp


class DayDesk(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.c = Core(home.name)
        self.addCleanup(lambda: self.c.db.close())

    def page(self, op="cockpit35", **params):
        return cp.request(self.c, op, params)

    def test_review_folds_are_named_persistent_and_private_to_this_library(self):
        demo = self.page("pref35", reviewSections65=["portfolio", "market"])
        self.assertEqual(demo["reviewSections65"], ["portfolio", "market"])
        for invalid in ("portfolio", ["other"], ["market", "market"], [1], [{}], None):
            with self.assertRaises(ValueError):
                self.page("pref35", reviewSections65=invalid)
        self.c.switch("live")
        self.assertNotIn("reviewSections65", cp.preferences(self.c.db.connection))
        self.page("pref35", reviewSections65=["plan"])
        self.c.switch("demo")
        self.assertEqual(
            cp.preferences(self.c.db.connection)["reviewSections65"], ["portfolio", "market"]
        )
        self.assertEqual(self.page("pref35", reviewSections65=[])["reviewSections65"], [])

    def test_fresh_layout_and_both_legacy_preferences_survive_reopen(self):
        self.assertEqual(cp.preferences(self.c.db.connection)["nav"], "daily")
        # The old default was "all" even with an empty pref35 table.
        with self.c.db.connection as db:
            db.execute("DELETE FROM pref35")
        self.c.switch("live")
        self.assertEqual(cp.preferences(self.c.db.connection)["nav"], "daily")
        saved = cp.save(self.c.db.connection, {"nav": "pinned", "compact": True, "pins": ["review20"]})
        self.c.switch("demo")
        self.assertEqual(cp.preferences(self.c.db.connection)["nav"], "all")
        with self.c.db.connection as db:
            db.execute("INSERT INTO pref35 VALUES(1, ?)", ('{"home":"cockpit35"}',))
        self.c.switch("live")
        self.assertEqual(cp.preferences(self.c.db.connection), saved)
        self.c.switch("demo")
        restored = cp.preferences(self.c.db.connection)
        self.assertEqual((restored["nav"], restored["home"]), ("all", "cockpit35"))

    def test_sessions(self):
        for hour, expected in [(9, "before"), (10, "during"), (12, "during"), (15, "after")]:
            self.assertEqual(cp.period(datetime(2026, 12, 11, hour)), expected)
        self.assertEqual(cp.period(datetime(2026, 12, 12, 10)), "after")
        self.c.switch("live")
        p = self.page()
        self.assertEqual(p["picks"], [])
        self.assertEqual(p["flags"][0]["target"], "tools")
        self.assertIsNone(p["brief"]["ratio"])

    def test_valid_statistics(self):
        p = self.page()
        self.assertEqual({r["style"] for r in p["picks"]}, {"短线", "波段"})
        self.assertEqual(p["brief"]["total"], 48)
        self.assertEqual(len(p["risk"]["positions"]), 3)
        self.assertEqual(sorted(f["level"] for f in p["flags"]), [f["level"] for f in p["flags"]])
        self.assertTrue(p["unread"])
        self.assertEqual(
            cp.market([dict(code="600036", prev=1, price=2, volume=100, quality="已过期")])["total"], 0
        )
        with patch("radar.portfolio.workspace.monitor_state.read", side_effect=ValueError):
            self.assertTrue(self.page()["picks"])

    def test_change_only_once(self):
        self.c.mutate("position", dict(code="600519", cost=19, qty=400))
        self.c.mutate("position", dict(code="600519", cost=19, qty=400))
        self.c.mutate("position", dict(code="600519", cost=19, qty=0))
        p = self.page()
        self.assertEqual([(r["old"], r["qty"]) for r in p["changes"]], [(400, 0), (100, 400)])

    def test_separate_notes_and_home(self):
        day = self.page()["day"]
        self.page("note35", day=day, body="样例")
        with self.assertRaises(ValueError):
            self.page("note35", day="2021-01-01", body="overwritten")
        with self.assertRaises(ValueError):
            self.page("pref35", pins=["<script>"])
        self.page("pref35", pins=["star", "star"], home="cockpit35")
        self.c.switch("live")
        self.assertEqual(self.page()["prefs"]["home"], "home")
        self.assertFalse(self.page()["body"])
        self.c.switch("demo")
        self.assertEqual(self.c.state()["preferences35"]["pins"], ["star"])
        self.assertEqual(self.page()["body"], "样例")
