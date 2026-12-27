"""Offline, blind selection from the exact first decision of a settled trading day."""

import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from radar.ai import audit as audit50
from radar.ai import example as example50
from radar.ai import providers as model29
from radar.ai import selection_exercise as picklesson50
from radar.ai import transport as transport29
from radar.market import quotes as feeds
from radar.market.store import Store
from tests.unit.test_cloud50 import PRIVATE, Controlled


def tape(db, *, mutate=None):
    s, _ = example50._build()
    if mutate:
        mutate(s)
    audit50.save(db, s)
    return s["id"]


def event(s, kind, number=1):
    return next(x for x in s["_events"] if x["kind"] == kind and x.get("number") == number)


class PickLesson(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        audit50.setup(self.db)
        self.lesson = picklesson50.Lesson()
        for module, name in [(feeds, "get_text"), (transport29, "chat")]:
            p = patch.object(module, name, side_effect=AssertionError("unexpected external request"))
            self.addCleanup(p.stop)
            self.addCleanup(p.start().assert_not_called)

    def go(self, **kwargs):
        return self.lesson.request(self.db, kwargs)

    def check_blind(self, q):
        self.assertEqual(set(q), {"ticket", "example", "step", "total", "skipped", "limit", "rows"})
        self.assertEqual(q["limit"], 5)
        for row in q["rows"]:
            self.assertTrue(set(row) <= set(picklesson50.FIELDS) | {"time"})
            self.assertRegex(row["time"], r"^\d\d:\d\d:\d\d$")
            self.assertTrue(all(type(x) in (int, float) for k, x in row.items() if k != "time"))
        for name in [PRIVATE, example50.A, example50.B, "教学甲", "教学乙", "2026-03", "买入", "意向"]:
            self.assertNotIn(name, str(q["rows"]))

    def test_question_reveal_archive_and_dates_after_reveal_only(self):
        s = tape(self.db)
        changes = self.db.total_changes
        q = self.go(id=s)
        for i in range(5):
            self.check_blind(q)
            self.assertEqual(q["step"], i + 1)
            self.assertEqual(q["total"], 5)
            self.assertNotIn("scores", q)
            # A lower price selects 甲 at the first decision.
            choice = min(range(len(q["rows"])), key=lambda j: q["rows"][j]["price"])
            a = self.go(ticket=q["ticket"], selected=[choice], skip=False)
            self.assertEqual(a["day"], f"2026-03-{9 + i:02d}")
            self.assertEqual(len(a["scores"]), i + 1)
            self.assertEqual([r["given"] for r in a["rows"]], q["rows"])
            self.assertEqual([j for j, r in enumerate(a["rows"]) if r["chosen"]], [choice])
            score = a["scores"][-1]
            if not i:
                self.assertEqual(a["rows"][choice]["code"], example50.A)
                self.assertEqual(score["mine"]["mean"], 1.9608)
                self.assertEqual((score["common"], score["delta"]), (1, 0))
                self.assertIn("昨收", a["rows"][choice]["why"])
                facts = a["rows"][choice]["facts"]
                self.assertEqual([r["value"] for r in facts], [10.2, 2])
                self.assertTrue(all(row["asof"] == a["now"] for row in facts))
                self.assertIn("上方", a["view"])
                self.assertIn("买入当天", a["risk"])
            if i in (1, 4):
                self.assertEqual(len(q["rows"]), 1)  # No held sale included as a new candidate.
                self.assertIsNone(score["model"]["mean"])
                self.assertIsNone(score["delta"])
            if i < 4:
                old = q
                q = self.go(ticket=q["ticket"], next=True)
                self.assertNotEqual(q["ticket"], old["ticket"])
                with self.assertRaises(ValueError):
                    self.go(ticket=old["ticket"], next=True)
        self.assertEqual(a["comparable"], 2)
        self.assertEqual(a["mean"], round(sum(r["delta"] or 0 for r in a["scores"]) / 2, 4))
        with self.assertRaises(ValueError):
            self.go(ticket=q["ticket"], next=True)
        self.assertEqual(self.go(ticket=q["ticket"], close=True), {})
        self.assertEqual(self.db.total_changes, changes)

    def test_example_never_reads_or_writes_and_strips_identifiers(self):
        with patch.object(audit50, "read", side_effect=AssertionError("DB access")):
            q = self.lesson.request(None, {"example": True})
            self.check_blind(q)
            self.assertTrue(q["example"])
            a = self.lesson.request(None, dict(ticket=q["ticket"], selected=[], skip=True))
            self.assertTrue(all(not row["code"] for row in a["rows"]))
            self.assertNotIn(example50.A, str(a))
            self.assertNotIn(example50.B, str(a))
            self.assertIsNone(a["scores"][0]["mine"]["mean"])
            self.assertEqual(a["comparable"], 0)
            self.assertIsNone(a["mean"])

    def test_precise_sample_and_comparison_not_trading_account(self):
        def extra(s):
            data = event(s, "decision")["request"]
            for r in data["rows"]:
                r.update(pct5=-2, location=0, profitGrowth=PRIVATE, marketNote=PRIVATE)

        q = self.go(id=tape(self.db, mutate=extra))
        self.check_blind(q)
        self.assertTrue(all(r["location"] == 0 and r["pct5"] == -2 for r in q["rows"]))
        a = self.go(ticket=q["ticket"], selected=[0, 1], skip=False)
        self.assertEqual(a["scores"][0]["mine"]["mean"], 1.738)
        self.assertEqual(a["scores"][0]["delta"], -0.2228)
        self.assertEqual(a["mean"], -0.2228)

    def test_missing_close_is_neither_zero_nor_partial_estimate(self):
        def gap(s):
            k = event(s, "compare")
            selected = next(row for row in k["rows"] if row["buy"])
            selected.update(close=None, priceTime="", source="", rate=None)
            k["choice"]["buy"].update(count=0, up=0, rate=None)
            k["choice"]["difference"] = None
            s["daily"][0]["choice"] = k["choice"]

        q = self.go(id=tape(self.db, mutate=gap))
        self.assertEqual(len(q["rows"]), 2)
        a = self.go(ticket=q["ticket"], selected=[0, 1], skip=False)
        result = a["scores"][0]
        self.assertEqual(result["mine"], dict(total=2, priced=1, mean=None))
        self.assertEqual(result["model"]["priced"], 0)
        self.assertIsNone(result["model"]["mean"])
        self.assertIsNone(result["delta"])

    def test_invalid_submission_leaves_question_intact_then_once_only(self):
        q = self.go(example=True)
        t = q["ticket"]
        for selected, skip in [
            ([0, 0], False),
            ([0], True),
            ([], False),
            ([], 1),
            ([False], False),
            ([-1], False),
            ([2], False),
            (["0"], False),
            ("0", False),
        ]:
            with self.subTest(selected=selected, skip=skip), self.assertRaises(ValueError):
                self.go(ticket=t, selected=selected, skip=skip)
        for invalid in [
            dict(next=True),
            dict(selected=[0], skip=False, notes=PRIVATE),
            dict(selected=[0], skip=False, close=True),
        ]:
            with self.assertRaises(ValueError):
                self.go(ticket=t, **invalid)
        self.assertFalse(self.lesson.results)
        self.go(ticket=t, selected=[1], skip=False)
        with self.assertRaises(ValueError):
            self.go(ticket=t, selected=[0], skip=False)
        self.go(example=True)
        with self.assertRaises(ValueError):
            self.go(ticket=t, close=True)

    def test_skip_unverifiable_never_swap_days_or_borrow_prices(self):
        def broken(s):
            event(s, "decision")["request"]["rows"][0]["price"] = 185
            event(s, "compare", 2)["rows"][0]["priceTime"] = "2026-03-10 14:59:00"
            event(s, "compare", 3)["rows"][1]["rate"] = 999
            event(s, "compare", 4)["rows"][1]["code"] = event(s, "compare", 4)["rows"][0]["code"]

        q = self.go(id=tape(self.db, mutate=broken))
        self.assertEqual((q["total"], q["skipped"]), (1, 4))
        value = self.go(ticket=q["ticket"], selected=[], skip=True)
        self.assertEqual(value["day"], "2026-03-13")
        self.db.execute("delete from evidence50 where number=5 and kind='decision'")
        tape(self.db)
        with self.assertRaisesRegex(ValueError, "没有可核对"):
            self.go(id=1)

    def test_wrong_selector_active_and_paused_excluded(self):
        for kwargs in [
            dict(example=1),
            dict(example=False),
            dict(id=True),
            dict(id=None),
            dict(id=1, example=True),
            dict(id=0),
            dict(id="1"),
        ]:
            with self.assertRaises(ValueError):
                self.go(**kwargs)
        key = tape(self.db)
        for status in ("running", "paused", "ended"):
            record = audit50.read(self.db, key)
            record["status"] = status
            self.db.execute("update experiments50 set status=?,body=?", (status, json.dumps(record)))
            if status == "ended":
                self.check_blind(self.go(id=key))
            else:
                with self.assertRaisesRegex(ValueError, "结束"):
                    self.go(id=key)

    def test_archived_basis_and_status_are_checked_before_showing_a_question(self):
        def bad(s):
            first = event(s, "decision")
            first["answer"]["orders"][0]["evidence"][1]["value"] = 102.5
            s["daily"][1]["closes"] = []
            event(s, "decision", 3)["request"]["now"] = "2026-03-11 09:21:00"
            event(s, "decision", 4)["answer"]["orders"][0]["basis"] = ["price", "price"]

        key = tape(self.db, mutate=bad)
        q = self.go(id=key)
        self.assertEqual((q["total"], q["skipped"]), (1, 4))
        a = self.go(ticket=q["ticket"], selected=[], skip=True)
        self.assertEqual(a["day"], "2026-03-13")
        self.db.execute("UPDATE experiments50 SET status='running'")
        with self.assertRaisesRegex(ValueError, "结束"):
            self.go(id=key)
        for bad in (None, "text", [], {"ticket": None}):
            with self.assertRaises(ValueError):
                self.lesson.request(self.db, bad)

    def test_desk_detach_and_lock_remove_hidden_material(self):
        store = Store(":memory:", demo=True)
        self.addCleanup(store.close)
        audit50.setup(store.connection)
        model29.setup(store.connection)
        fake = SimpleNamespace(db=store, mode="demo", config={})
        b = Controlled(fake)
        b.d.auth = object()
        a = b.d.request(picklesson50.OP, dict(example=True))
        self.assertTrue(b.d.auth)
        b.sensitive = True
        with self.assertRaisesRegex(ValueError, "解锁"):
            b.d.request(picklesson50.OP, dict(ticket=a["ticket"], skip=True, selected=[]))
        self.assertFalse(b.d.lesson.rounds)
        b.sensitive = False
        q = b.d.request(picklesson50.OP, dict(example=True))
        b.d.detach()
        self.assertFalse(b.d.lesson.rounds)
        self.assertFalse(b.d.lesson.ticket)
        b.d.attach()
        self.assertTrue(b.batches[-1]["cloudReset50"])
        with self.assertRaises(ValueError):
            b.d.request(picklesson50.OP, dict(ticket=q["ticket"], skip=True, selected=[]))
