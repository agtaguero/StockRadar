"""Explicit model capabilities, request budgets, and independent experiment permissions."""

import json
import threading
import unittest
from unittest.mock import patch

from radar.ai import audit as audit50
from radar.ai import capabilities as modelprofile50
from radar.ai import decision_inputs as pilot50
from radar.ai import decision_protocol
from radar.ai import format_check as trial50
from radar.ai import market_inputs as scout50
from radar.ai import providers as model29
from radar.ai import transport as transport29
from radar.market.snapshots import dump
from tests.unit import test_cloud50 as fixtures
from tests.unit.test_cloud50 import PRIVATE, SECRET, decision


def response(answer, reason="stop"):
    return dict(
        choices=[dict(finish_reason=reason, message=dict(role="assistant", content=dump(answer)))],
        usage=dict(prompt_tokens=850, completion_tokens=150, total_tokens=1000),
    )


class Profile(unittest.TestCase):
    def test_supported_aliases_and_nonexistent_names(self):
        for name in ("gpt-6-luna", "gpt-5.4-mini-2026-03-17", "gpt-5.5", "gpt-6.2-sol", "gpt-6.3-astra"):
            info = modelprofile50.hints(dict(provider="openai", model=name))
            self.assertTrue(decision_protocol.schema(name, "scout")["strict"])
            self.assertEqual(info["decide"], "low")
            self.assertEqual(info["scout"], "low" if name.startswith("gpt-6.") else "none")
        for name in (
            "gpt-6-luna-pro",
            "gpt-6-luna-2026-12-10",
            "prefix/gpt-6-luna",
            "gpt-5.4-mini-2025-12-01",
        ):
            info = modelprofile50.hints(dict(provider="openai", model=name))
            self.assertIsNone(decision_protocol.schema(name, "decide"))
            self.assertEqual(set(info.values()), {None})
        self.assertEqual(
            modelprofile50.hints(dict(provider="openai", model="gpt-6-luna"))["rates"]["input"], 0.1
        )
        self.assertIsNone(modelprofile50.hints(dict(provider="compatible", model="gpt-6-luna"))["rates"])

    def test_output_limit_is_integer_and_explicit(self):
        self.assertEqual(pilot50.configuration({})["outputLimit"], 2048)
        self.assertEqual(
            pilot50.cost_hint(pilot50.configuration({"outputLimit": 8192}), 5200)["outputTokens"], 8192
        )
        for v in (True, 8193, 2047, 0, -1, "8192", 3000.0):
            with self.assertRaises(ValueError):
                pilot50.configuration({"outputLimit": v})
            with self.assertRaises(ValueError):
                modelprofile50.output_limit(v)

    def test_endpoint_isolation(self):
        for provider, name in (
            ("compatible", "gpt-6-luna"),
            ("openai", "sample"),
            ("openai", "gpt-6.3-astra"),
        ):
            session = model29._Session()
            session.secret = SECRET
            cfg = model29._Config(
                provider,
                name,
                "https://example.org/v1/chat/completions",
                "memory",
                session,
                model29._Limits(),
            )
            with patch.object(transport29, "chat", return_value=response(decision(orders=[]))) as f:
                reply = scout50.generate(cfg, "decide", trial50.sample(), threading.Event(), limit=4096)
                self.assertFalse(reply.error)
                self.assertEqual(reply.answer["orders"], [])
                packet = f.call_args[0][2]
                self.assertNotIn(SECRET, dump(packet))
                if provider == "compatible":
                    self.assertEqual(packet["max_tokens"], 4096)
                    self.assertNotIn("response_format", packet)
                    self.assertNotIn("reasoning_effort", packet)
                    self.assertNotIn("max_completion_tokens", packet)
                elif name == "sample":
                    self.assertEqual(packet["response_format"], dict(type="json_object"))
                    self.assertNotIn("reasoning_effort", packet)
                else:
                    self.assertEqual(packet["reasoning_effort"], "low")
                    self.assertTrue(packet["response_format"]["json_schema"]["strict"])
                    self.assertEqual(packet["max_completion_tokens"], 4096)


class Budgets(unittest.TestCase):
    setUp = fixtures.Integration.setUp
    patch = fixtures.Integration.patch
    quotes = fixtures.Integration.quotes
    configure = fixtures.Integration.configure
    start = fixtures.Integration.start
    control = fixtures.Integration.control
    turn = fixtures.Integration.turn

    def chat(self, address, key, payload, stop):
        self.assertEqual(key, SECRET)
        self.assertNotIn(SECRET, dump(payload))
        self.assertNotIn(PRIVATE, dump(payload))
        self.actions.append(payload)
        body = json.loads(payload["messages"][1]["content"])
        if body.get("sample"):
            return response(decision(orders=[], levels=[]))
        if "part" in body:
            return response(
                dict(
                    view="关注活跃样本",
                    picks=[dict(code=body["rows"][0][0], why="量价", basis=["price", "pct"])],
                )
            )
        return response(decision(body["rows"][0]["code"]), reason="length")

    def test_sample_uses_only_previewed_settings(self):
        self.profile["model"] = "gpt-6-luna"
        self.configure()
        for form in ({"outputLimit": 8193}, {"priceReview": 1}, {"model": "arbitrary"}):
            with self.assertRaises(ValueError):
                self.d.request(trial50.PREVIEW, form)
        preview = self.d.request(trial50.PREVIEW, dict(priceReview=True, outputLimit=4096))
        self.assertIn("levels", preview["schema"]["schema"]["required"])
        self.assertTrue(preview["packet"]["priceReview"])
        self.assertEqual(preview["system"], decision_protocol.prompt("decide", levels=True))
        self.assertEqual(preview["parameters"]["decide"], "low")
        self.assertEqual(preview["outputLimit"], 4096)
        preview["outputLimit"] = 8192
        self.d.request(
            trial50.JOB, dict(check=preview["check"], confirm=True, costs=True, outputLimit=8192)
        )
        self.b.drain()
        self.assertTrue(self.d.trial.state()["report"]["ok"])
        self.assertEqual(len(self.actions), 1)
        req = self.actions[0]
        self.assertEqual(req["max_completion_tokens"], 4096)
        self.assertEqual(req["response_format"]["json_schema"], preview["schema"])
        self.assertEqual(req["messages"][0]["content"], preview["system"])
        self.assertEqual(req["messages"][1]["content"], dump(preview["packet"]))
        self.assertIsNone(audit50.read(self.db))

    def test_truncation_cannot_create_a_trade_or_escalate_output_limit(self):
        self.profile["model"] = "gpt-6-luna"
        self.start({"config": {"outputLimit": 6144}})
        self.b.drain()
        for _ in range(17):
            self.turn()
        self.assertEqual(self.actions[0]["reasoning_effort"], "none")
        self.assertEqual(self.actions[-1]["reasoning_effort"], "low")
        self.assertTrue(all(p["max_completion_tokens"] == 6144 for p in self.actions))
        s = audit50.read(self.db, active=True)
        self.assertFalse(s["book"]["trades"])
        self.assertFalse(s["pending"])
        self.assertEqual(s["today"]["reports"], len(self.actions))
        self.assertEqual(s["today"]["decisions"], 0)
        if s["status"] == "running":
            self.control("pause")
        with self.assertRaises(ValueError):
            self.d.request("previewCloud50", dict(id=1, config=dict(outputLimit=8192)))
        self.assertEqual(self.d.request("previewCloud50", dict(id=1))["budget"]["outputTokens"], 6144)
