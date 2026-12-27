"""Workbench preferences are scoped by database and contain no private conversation."""

import json
import tempfile
import unittest

from radar.ai import research_chat as assistant29
from radar.app.core import Core
from radar.portfolio import workspace as cockpit35


class Workbench(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.c = Core(root.name)
        self.addCleanup(lambda: self.c.db.close())

    def save(self, **fields):
        return cockpit35.request(self.c, "pref35", {"workspace51": fields})

    def test_partial_edit_and_switch(self):
        self.save(order=list(reversed(cockpit35.CARDS)), hidden=["links"], tabs={"mine": "position"})
        p = self.save(auto=False, box=[111, 51, 350, 410])
        self.assertEqual(p["workspace51"]["hidden"], ["links"])
        self.assertIn("pins", p)
        self.c.switch("live")
        self.assertNotIn("workspace51", cockpit35.preferences(self.c.db.connection))
        self.c.switch("demo")
        self.assertEqual(p, cockpit35.preferences(self.c.db.connection))

    def test_independent_card_edits_and_explicit_reset(self):
        self.save(tabs={"mine": "position"})
        self.save(tabs={"activity": "ideas"})
        stored = cockpit35.preferences(self.c.db.connection)
        self.assertEqual(stored["workspace51"]["tabs"], {"mine": "position", "activity": "ideas"})
        self.save(tabs={"mine": "watch"})
        prefs = cockpit35.preferences(self.c.db.connection)
        self.assertEqual(prefs["workspace51"]["tabs"], {"mine": "watch", "activity": "ideas"})
        self.save(tabs={})
        self.assertEqual(cockpit35.preferences(self.c.db.connection)["workspace51"]["tabs"], {})

    def test_layout_rejects_corruption(self):
        for bad in (
            dict(order=["today"] * 8),
            dict(hidden=list(cockpit35.CARDS)),
            dict(tabs={"activity": "classic"}),
            dict(assistant="yes"),
            dict(box=[0, -1, 350, 410]),
            dict(transcript="private"),
            dict(layout="unknown"),
        ):
            with self.assertRaises(ValueError, msg=bad):
                self.save(**bad)
        self.assertNotIn("workspace51", cockpit35.preferences(self.c.db.connection))

    def test_prompt_is_projected_from_quote_and_question_only(self):
        reason = dict(question="请解释价格", account="private", history="private", amount=17899812)
        _, body, facts = assistant29._guide(self.c, reason)
        self.assertEqual(set(facts), {"E1"})
        self.assertNotIn("private", body)
        self.assertNotIn("17899812", body)
        _, body, facts = assistant29._guide(self.c, dict(reason, code="600519", price="fake"))
        self.assertEqual(set(facts), {"E1", "E2"})
        self.assertNotIn("fake", body)
        self.assertIn("600519", body)
        self.assertEqual(json.loads(body)["证据"], facts)
        with self.assertRaises(ValueError):
            assistant29.validate_answer("report", "[E2] 价格 17899812", body, facts)
        with self.assertRaises(ValueError):
            assistant29._guide(self.c, dict(reason, code="123"))
