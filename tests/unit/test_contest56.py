"""Evidence for shared inputs, uncontaminated cash and complete accounting of failures."""

import json
import tempfile
import unittest
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from radar.ai import anonymous_protocol as blind55
from radar.ai import historical_trials as lab
from radar.ai import model_comparison as ar
from radar.ai import providers as model29
from radar.strategy import versions as strategy54
from tests.unit.test_experiment55 import PROFILE, SECRET, fake_response, live, no
from tests.unit.test_sim32 import DAYS
from tests.unit.test_strategy54 import price_spec


class Match(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.c = live(t.name, size=100, n=7)
        self.addCleanup(self.c.db.close)
        self.db = self.c.db.connection
        self.path = self.c.home / "live.sqlite3"
        spec = price_spec(pool="market")
        strategy54.save(self.db, spec)
        self.profiles = {
            "A": lab.Credential(PROFILE, model29._Limits()),
            "B": lab.Credential(
                dict(PROFILE, provider="deepseek", model="deepseek-chat", key="fixture-second56"),
                model29._Limits(),
            ),
        }
        self.x = dict(
            start=DAYS[4],
            end=DAYS[6],
            rounds=2,
            costs=spec["costs"],
            fixed=["saved-1"],
            selection="short",
            slots=["A", "B"],
            rates={k: dict(input=1, output=i) for i, k in enumerate(("A", "B"), 2)},
            calls=5,
            tokens=100000,
        )
        self.b = SimpleNamespace(
            core=self.c,
            services=SimpleNamespace(scanner_active=lambda: False),
            jobs={},
            send=lambda **x: None,
            plus=SimpleNamespace(desks={lab: SimpleNamespace(profiles=self.profiles)}),
        )
        self.d = ar.Desk(self.b)

    def prepare(self, **args):
        self.p = ar.configure(self.c, self.profiles, dict(self.x, **args))
        self.worlds, self.preview = ar.prepare(self.path, "live", self.p, Event(), no)
        return self.worlds, self.preview

    def execute(self, service=fake_response, stopped=False):
        participants = self.p["participants"]
        key, body = ar.reserve(self.db, self.preview, participants, self.worlds)
        d = self.d
        token = Event()
        if stopped:
            token.set()
        self.b.jobs[ar.JOB] = token
        d.owner = self.c.db
        d.active, d.key = ar.JOB, key

        def post(kind, value):
            d.receive(ar.JOB, kind, value, token)

        with patch("radar.ai.transport.chat", side_effect=service):
            ar.run(self.worlds, participants, body, token, post, Event())
        post("done", None)
        return ar.report(self.db, key)

    def test_failed_comparison_reservation_rolls_back_all_experiments(self):
        worlds, preview = self.prepare()
        db = self.db

        def ids():
            return [
                db.execute(f"SELECT id FROM {table} ORDER BY id").fetchall()
                for table in ("contests56", "experiments55")
            ]

        before = ids()
        reserve = lab.reserve

        def stop_after_first(db, record):
            if ids()[1] != before[1]:
                raise ValueError("interrupted")
            return reserve(db, record)

        with patch.object(lab, "reserve", side_effect=stop_after_first):
            with self.assertRaisesRegex(ValueError, "interrupted"):
                ar.reserve(db, preview, self.p["participants"], worlds)
        self.assertEqual(ids(), before)
        self.assertFalse(db.in_transaction)

    def test_identical_inputs_separate_calls_no_cross_account_data(self):
        worlds, preview = self.prepare()
        self.assertEqual(preview["cap"], 4)
        self.assertEqual([r["start"] for r in preview["rounds"]], [DAYS[1], DAYS[4]])
        self.assertNotEqual(worlds[0].ids.map, worlds[1].ids.map)
        seen = []

        def chat(address, key, payload, token):
            expected = SECRET if "openai" in address else "fixture-second56"
            self.assertEqual(key, expected)
            seen.append(payload["messages"][1]["content"])
            self.assertNotIn(SECRET, seen[-1])
            self.assertNotIn("user1", seen[-1])
            return fake_response(address, key, payload, token)

        r = self.execute(chat)
        self.assertEqual(len(seen), 8)
        self.assertEqual(seen[0], seen[2])
        self.assertEqual(seen[4], seen[6])
        self.assertEqual(r["paired"], 2)
        for group in r["results"]:
            self.assertFalse(group["issues"])
            self.assertIsNotNone(group["index"])
            self.assertIsNotNone(group["equal"]["returnPct"])
            self.assertEqual(len({x["fingerprint"] for x in group["items"]}), 1)
            self.assertEqual(group["items"][1]["metrics"], group["items"][2]["metrics"])
            for a in group["items"]:
                record = lab.archived(self.db, a["id"])
                self.assertEqual(record["ledger"]["curve"][0]["equity"], 100000)
                self.assertEqual(record["ledger"]["curve"][0]["positions"], 0)
        self.assertEqual(len(lab.recent(self.db)), 6)
        self.assertEqual(r["stats"][1]["calls"], 4)
        self.assertEqual(r["stats"][1]["failed"], 0)
        self.assertIsNotNone(r["stats"][1]["stability"])
        self.assertNotEqual(r["stats"][1]["cost"], r["stats"][2]["cost"])

    def test_mixed_subscription_and_api_comparison_only_prices_the_api_account(self):
        from tests.support.planfixture662 import MODEL, Routes, connected, historical

        desk = model29.Desk(self.b)
        plan = desk.access.plan = connected()
        self.profiles["A"] = lab.Credential(
            dict(consent=True, provider="chatgpt", model=MODEL, session=plan.id),
            desk._limits,
            desk.access,
        )
        _, preview = self.prepare(rates={"B": self.x["rates"]["B"]})
        self.assertIsNone(preview["actors"][1]["estimate"])
        self.assertGreater(preview["actors"][2]["estimate"], 0)
        with self.assertRaises(ValueError):
            self.prepare(rates={})
        routes = Routes()
        routes.hook = historical
        with routes.stub():
            report = self.execute()
        self.assertEqual(report["paired"], 2)
        self.assertEqual(len(routes.sent), 4)
        self.assertEqual(report["stats"][1]["reported"], 4)
        self.assertIsNone(report["stats"][1]["cost"])
        self.assertGreater(report["stats"][2]["cost"], 0)
        self.assertNotIn(plan.id, str(report))

    def test_one_model_failure_never_disappears_or_corrupts_another(self):
        self.prepare()

        def bad(address, *args):
            if "openai" in address:
                raise RuntimeError("private error " + SECRET)
            return fake_response(address, *args)

        r = self.execute(bad)
        self.assertEqual(r["paired"], 0)
        self.assertEqual([x["failed"] for x in r["stats"]], [0, 2, 0])
        self.assertEqual(r["stats"][1]["calls"], 1)
        self.assertEqual(r["stats"][2]["calls"], 4)
        self.assertNotIn(SECRET, str(r))
        self.assertTrue(all(x["avg"] is None for x in r["stats"]))
        self.assertEqual(len(r["results"][1]["items"]), 3)
        self.assertTrue(all(item["vsBase"] is None for row in r["results"] for item in row["items"]))

    def test_no_budget_reset_and_stopped_rounds_counted(self):
        self.prepare(tokens=1000)
        r = self.execute()
        self.assertEqual(r["paired"], 1)
        self.assertEqual([x["calls"] for x in r["stats"]], [0, 2, 2])
        self.assertIsNone(r["stats"][0]["stability"])
        self.assertEqual(r["results"][1]["items"][2]["state"], "budget")
        r = self.execute(stopped=True)
        self.assertEqual(r["paired"], 0)
        self.assertEqual(sum(x["failed"] for x in r["stats"]), 6)
        self.assertEqual(len(ar.recent(self.db)), 2)

    def test_no_partial_comparison_or_double_count(self):
        self.prepare()
        r = self.execute()
        body = json.loads(self.db.execute("SELECT body FROM contests56").fetchone()[0])
        items = lab.recent(self.db)
        self.assertEqual(ar.compare(body, items)["paired"], 2)
        self.assertEqual(ar.compare(body, items[1:])["paired"], 1)
        for key, val in (
            ("capital", 1000),
            ("selection", "all"),
            ("mode", "demo"),
            ("constraints", "altered"),
            ("fingerprint", "changed"),
        ):
            alternate = [dict(items[0], **{key: val}), *items[1:]]
            self.assertEqual(ar.compare(body, alternate)["paired"], 1)
        body["rounds"][1]["start"] = body["rounds"][0]["end"]
        self.assertIn("重复或交叉区间", ar.compare(body, items)["results"][1]["issues"])
        self.assertEqual(r["paired"], 2)

    def test_disallowed_profiles_budget_and_configuration(self):
        for x in (
            dict(fixed=[]),
            dict(rounds=6),
            dict(fixed=["saved-1", "saved-1"]),
            dict(sample=True),
            dict(calls=0),
            dict(slots=["A", "A"]),
            dict(slots=["F"]),
            dict(slots=[]),
            dict(capital=200000),
        ):
            with self.assertRaises(ValueError):
                ar.configure(self.c, self.profiles, dict(self.x, **x))
        _, v = self.prepare(selection="all", calls=4)
        self.assertGreater(v["cap"], 4)
        self.assertFalse(v["allowed"])
        with self.assertRaises(ValueError):
            ar.configure(self.c, dict(self.profiles, B=self.profiles["A"]), self.x)

    def test_common_shortlist_before_holdings_and_missing_reference(self):
        worlds, _ = self.prepare()
        w = worlds[0]
        day = w.days[0]
        keys = blind55.bins(w.bins[day], "short", {})
        held = {keys[0]: 10}
        self.assertEqual(blind55.bins(w.bins[day], "short", held), keys[1:])
        w.rows[w.days[1]][w.ids.map[keys[0]]].bar = {}
        ref = ar.weighted(w, "short")
        self.assertGreater(ref["missing"], 0)
        self.assertIsNone(ref["returnPct"])

    def test_private_formula_never_writes_public_features(self):
        spec = price_spec(pool="market", custom=[dict(key="user1", title="私有", expr="price + 1")])
        spec["factors"][0]["key"] = "user1"
        strategy54.save(self.db, spec)
        worlds, _ = self.prepare(fixed=["saved-1", "saved-2"])
        before = worlds[0]
        actor = self.p["participants"][1][2]
        copy = ar.private_view(before, actor)
        sample = next(iter(before.rows[DAYS[1]].values()))
        self.assertNotIn("user1", sample.features)
        self.assertIn("user1", copy.rows[sample.day][sample.code].features)
        self.assertNotIn("私有", str(copy.bins))
