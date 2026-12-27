"""Single-request sample permissions cannot be used to run a five-session experiment."""

import json
import unittest
from datetime import timedelta

from radar.ai import audit as audit50
from radar.ai import decision_protocol
from radar.ai import format_check as trial50
from radar.ai import providers as model29
from radar.market.snapshots import dump
from tests.unit import test_cloud50 as fixture
from tests.unit.test_cloud50 import PRIVATE, SECRET, decision


class Trial(unittest.TestCase):
    setUp = fixture.Integration.setUp
    patch = fixture.Integration.patch
    quotes = fixture.Integration.quotes
    configure = fixture.Integration.configure

    def chat(self, address, key, payload, stop):
        self.assertEqual(key, SECRET)
        self.assertNotIn(SECRET, dump(payload))
        self.assertNotIn(PRIVATE, dump(payload))
        self.assertEqual(
            payload["response_format"]["json_schema"], decision_protocol.schema("gpt-4o-mini", "decide")
        )
        prompt, body = payload["messages"]
        self.assertEqual(prompt["content"], decision_protocol.DECIDE)
        packet = json.loads(body["content"])
        self.assertEqual(packet, trial50.sample())
        self.actions.append(packet)
        if self.malformed:
            raise RuntimeError("HTTP 429 " + PRIVATE + SECRET)
        reply = decision(packet["rows"][0]["code"]) if not self.wait else decision(orders=[])
        return dict(
            choices=[dict(finish_reason="stop", message=dict(role="assistant", content=dump(reply)))],
            usage=dict(prompt_tokens=850, completion_tokens=150, total_tokens=1000),
        )

    def authorize(self):
        self.configure()
        p = self.d.request(trial50.PREVIEW, {})
        self.assertEqual(len(p["packet"]["rows"]), 2)
        self.assertEqual(p["packet"]["positions"], {})
        self.assertNotIn(PRIVATE, dump(p))
        self.assertNotIn(SECRET, dump(p))
        self.assertNotIn(trial50.JOB, self.b.jobs)
        p["packet"]["positions"][PRIVATE] = PRIVATE
        return dict(check=p["check"], confirm=True, costs=True)

    def test_only_the_previewed_sample_one_call_no_db(self):
        with self.assertRaises(ValueError):
            self.d.request(trial50.PREVIEW, {})
        x = self.authorize()
        self.assertTrue(self.d.request(trial50.JOB, dict(x, payload=PRIVATE))["running"])
        for op in (trial50.PREVIEW, trial50.JOB, "previewCloud50"):
            with self.assertRaises(ValueError):
                self.d.request(op, x)
        self.b.drain()
        self.assertEqual(len(self.actions), 1)
        detail = self.d.page()["trial"]
        self.assertFalse(detail["running"])
        result = detail["report"]
        self.assertTrue(result["ok"])
        self.assertEqual(result["answer"]["orders"][0]["evidence"][0]["value"], 10.1)
        self.assertEqual(result["usage"]["inputTokens"], 850)
        for op in (trial50.JOB, "authorizeCloud50"):
            with self.assertRaises(ValueError):
                self.d.request(op, x)
        self.assertFalse(self.d.active)
        self.d.poll(self.now + timedelta(minutes=15))
        self.assertIsNone(audit50.read(self.db))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM evidence50").fetchone()[0], 0)
        self.assertFalse(self.b.jobs)
        self.wait = True
        self.d.request(trial50.JOB, self.authorize())
        self.b.drain()
        self.assertTrue(self.d.page()["trial"]["report"]["ok"])
        self.assertFalse(self.d.page()["trial"]["report"]["answer"]["orders"])

    def test_late_or_modified_permission_ignored(self):
        for override in (dict(costs=False), dict(confirm=1), dict(check="invalid")):
            x = self.authorize()
            with self.assertRaises(ValueError):
                self.d.request(trial50.JOB, {**x, **override})
            with self.assertRaises(ValueError):
                self.d.request(trial50.JOB, x)
        x = self.authorize()
        self.now += timedelta(minutes=6)
        with self.assertRaises(ValueError):
            self.d.request(trial50.JOB, x)
        x = self.authorize()
        self.d.models.request("clearModelKey29", {})
        with self.assertRaises(ValueError):
            self.d.request(trial50.JOB, x)
        x = self.authorize()
        self.d.request("previewCloud50", {})
        with self.assertRaises(ValueError):
            self.d.request(trial50.JOB, x)
        x = self.authorize()
        self.b.sensitive = True
        with self.assertRaises(ValueError):
            self.d.request(trial50.JOB, x)
        self.b.sensitive = False
        with self.assertRaises(ValueError):
            self.d.request(trial50.JOB, x)
        self.assertFalse(self.actions)
        self.assertFalse(self.b.jobs)

    def test_switch_stop_and_lock_discard_result(self):
        self.d.request(trial50.JOB, self.authorize())
        first = self.b.jobs[trial50.JOB]
        self.d.request(trial50.STOP, {})
        self.assertTrue(first.is_set())
        self.d.request(trial50.JOB, self.authorize())
        second = self.b.jobs[trial50.JOB]
        self.d.receive(trial50.JOB, "done", dict(issue=PRIVATE), first)
        self.assertIs(second, self.b.jobs[trial50.JOB])
        self.b.sensitive = True
        self.d.receive(trial50.JOB, "done", dict(issue=PRIVATE), second)
        self.assertNotIn(PRIVATE, dump(self.d.page()["trial"]))
        self.b.sensitive = False
        self.d.request(trial50.JOB, self.authorize())
        self.b.plus.desks[model29].request("clearModelKey29", {"purpose": "cloud50"})
        self.d.invalidated()
        self.assertFalse(self.b.jobs)
        self.d.request(trial50.JOB, self.authorize())
        self.d.detach()
        self.assertFalse(self.b.jobs)
        self.assertFalse(self.actions)
        self.d.attach()
        self.assertTrue(self.b.batches[-1]["cloudReset50"])
        self.assertNotIn(SECRET, dump(self.b.batches))
        self.assertEqual(self.d.page()["trial"], dict(running=False, report=None))

    def test_error_body_not_returned_and_active_experiment_blocks_test(self):
        self.malformed = True
        self.d.request(trial50.JOB, self.authorize())
        self.b.drain()
        result = self.d.page()["trial"]["report"]
        self.assertFalse(result["ok"])
        self.assertIn("429", result["issue"])
        self.assertNotIn(PRIVATE, dump(result))
        self.assertNotIn(SECRET, dump(result))
        plan = self.d.request("previewCloud50", {})
        self.d.request("authorizeCloud50", dict(confirm=True, costs=True, check=plan["check"]))
        self.assertIsNone(self.d.page()["trial"]["report"])
        with self.assertRaises(ValueError):
            self.d.request(trial50.PREVIEW, {})
        self.assertNotIn(trial50.JOB, self.b.jobs)
