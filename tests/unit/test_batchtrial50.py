"""Batch rehearsal authorization, cancellation, data isolation, and protocol parity."""

import json
import unittest

from radar.ai import audit as audit50
from radar.ai import decision_protocol
from radar.ai import format_check as trial50
from radar.ai import sample_scan as batchtrial50
from radar.market import snapshots as market50
from radar.market.snapshots import dump
from radar.research import screen_inputs
from tests.unit import test_cloud50 as fixture
from tests.unit.test_cloud50 import PRIVATE, SECRET


class Packet(unittest.TestCase):
    def test_packet_fits_even_at_largest_and_smallest_limits(self):
        for size in (200, 600, 800):
            p = batchtrial50.sample(size)
            rows = p["rows"]
            self.assertLessEqual(len(dump(p)), 65536)
            self.assertLessEqual(len(rows), size)
            self.assertLessEqual(abs(len(rows) - batchtrial50.SIZE / p["parts"]), 1)
            self.assertEqual(len({r[0] for r in rows}), len(rows))
            self.assertEqual(sum(r["count"] for r in p["industries"].values()), batchtrial50.SIZE)
            self.assertEqual(p["columns"], screen_inputs.EXTENDED_COLUMNS)
            self.assertEqual(p["snapshot"]["valid"], batchtrial50.SIZE)
            self.assertEqual(sum(p["snapshot"][k] for k in ("up", "flat", "down")), batchtrial50.SIZE)
            self.assertTrue(all(market50.stock(r[0]) and r[1].startswith("示例") for r in rows))
            self.assertNotIn("user", p)
            self.assertNotIn("positions", p)
            self.assertTrue(p["sample"])


class Trial(unittest.TestCase):
    setUp = fixture.Integration.setUp
    patch = fixture.Integration.patch
    quotes = fixture.Integration.quotes
    configure = fixture.Integration.configure

    def chat(self, address, key, payload, stop):
        self.assertEqual(key, SECRET)
        self.assertNotIn(SECRET, dump(payload))
        self.assertNotIn(PRIVATE, dump(payload))
        self.assertEqual(payload["max_completion_tokens"], 4096)
        self.assertEqual(payload["reasoning_effort"], "none")
        self.assertEqual(
            payload["response_format"]["json_schema"], decision_protocol.schema("gpt-6-luna", "scout")
        )
        system, user = payload["messages"]
        self.assertEqual(system["content"], decision_protocol.SCOUT)
        p = json.loads(user["content"])
        self.assertEqual(dump(p), self.wanted)
        self.actions.append(p)
        code = p["rows"][-1][0]
        choice = dict(code=code, why="关注价格和行业差异", basis=["price", "industryGap"])
        reply = dict(view="仅评估样本", picks=[choice])
        if self.malformed:
            choice["code"] = "998888"
        return dict(
            choices=[dict(finish_reason="stop", message=dict(role="assistant", content=dump(reply)))],
            usage=dict(prompt_tokens=28000, completion_tokens=700, total_tokens=28700),
        )

    def prepare(self):
        self.profile["model"] = "gpt-6-luna"
        self.configure()
        pending = self.d.request(trial50.PREVIEW, dict(batch=600, outputLimit=4096))
        self.assertTrue(pending["preparing"])
        self.assertNotIn("check", pending)
        self.assertTrue(self.d.page()["trial"]["preparing"])
        self.assertIsNone(self.d.trial.ticket)
        with self.assertRaises(ValueError):
            self.d.request(trial50.JOB, dict(check=pending["handle"], confirm=True, costs=True))
        self.b.drain()
        p = self.b.batches[-1]["cloudSample50"]
        self.assertEqual(p["handle"], pending["handle"])
        self.assertNotEqual(p["handle"], p["check"])
        self.assertEqual(p["kind"], "scout")
        self.assertNotIn(PRIVATE, dump(p))
        self.assertFalse(self.d.trial.state()["running"])
        self.wanted = dump(p["packet"])
        p["packet"]["rows"].clear()
        return dict(check=p["check"], confirm=True, costs=True)

    def test_approval_matches_exact_packet_and_never_enters_ledger(self):
        request = self.prepare()
        self.assertFalse(self.actions)
        self.d.request(trial50.JOB, dict(request, outputLimit=8192, batch=200, kind="decide"))
        self.b.drain()
        d = self.d.page()
        self.assertIsNone(d["session"])
        r = d["trial"]["report"]
        self.assertTrue(r["ok"])
        self.assertEqual(r["usage"]["inputTokens"], 28000)
        self.assertEqual(r["parts"], 9)
        self.assertTrue(r["answer"]["picks"][0]["evidence"][1]["reference"])
        self.assertEqual(len(self.actions), 1)
        self.assertIsNone(audit50.read(self.db))
        self.assertFalse(self.d.active)
        with self.assertRaises(ValueError):
            self.d.request(trial50.JOB, request)

    def test_reject_unknown_symbol_even_in_demo_response(self):
        self.malformed = True
        self.d.request(trial50.JOB, self.prepare())
        self.b.drain()
        result = self.d.page()["trial"]["report"]
        self.assertFalse(result["ok"])
        self.assertIsNone(result["answer"])
        self.assertEqual(result["usage"]["reports"], 1)

    def test_preview_change_or_cancel_cannot_redeem_batch(self):
        request = self.prepare()
        self.d.request(trial50.PREVIEW, {})
        with self.assertRaises(ValueError):
            self.d.request(trial50.JOB, request)
        self.d.request(trial50.PREVIEW, dict(batch=200))
        token = self.b.jobs[trial50.JOB]
        self.d.request(trial50.STOP, {})
        self.assertTrue(token.is_set())
        self.d.receive(trial50.JOB, "done", {"rows": [PRIVATE]}, token)
        self.assertIsNone(self.d.trial.ticket)
        self.assertNotIn(PRIVATE, dump(self.b.batches))
        self.assertFalse(self.actions)
        self.assertFalse(self.b.jobs)

    def test_bad_size_or_conflicting_options_never_schedule(self):
        self.configure()
        for req in (
            dict(batch=801),
            dict(batch=False),
            dict(batch=500, priceReview=True),
            dict(batch=200.0),
            dict(batch=199),
            dict(batch=500, quotes=[]),
        ):
            with self.assertRaises(ValueError):
                self.d.request(trial50.PREVIEW, req)
            self.assertFalse(self.b.jobs)
        self.d.request(trial50.PREVIEW, dict(batch=600))
        self.b.finish(trial50.JOB, error=PRIVATE)
        p = self.b.batches[-1]["cloudSample50"]
        self.assertIn("未收到请求", p["issue"])
        self.assertNotIn(PRIVATE, dump(p))
        self.assertIsNone(self.d.trial.ticket)
