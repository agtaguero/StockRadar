"""Exercise credential separation, restoration and model-test dispatch without a live endpoint."""

import json
import os
import sqlite3
import unittest
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.ai import providers
from radar.base.data_access import LibraryAccess

RESEARCH = "fixture-test-research-only"
PAPER = "fixture-test-trading-only"
CLOUD = dict(provider="openai", enabled=True, model="gpt-6-luna", cloud=True)
SCOPE = {"purpose": "cloud50"}


class ModelScopes(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        providers.setup(self.db)
        self.b = SimpleNamespace(
            core=SimpleNamespace(mode="live", db=LibraryAccess(self.db)),
            jobs={},
            hub=Mock(),
            send=Mock(),
        )
        self.models = providers.Desk(self.b)
        self.call = self.models.request
        self.p = self.models.paper

    def save(self):
        return (
            self.call("saveModel29", dict(CLOUD, key=RESEARCH)),
            self.call("saveModel29", dict(CLOUD, **SCOPE, key=PAPER)),
        )

    def test_first_open_and_preexisting_research_config_never_enable_cloud(self):
        self.call("saveModel29", dict(provider="ollama", enabled=True, model="sample:8b"))
        restored = providers.Desk(self.b)
        self.assertTrue(restored.snapshot()["ready"])
        self.assertEqual(restored.snapshot()["provider"], "ollama")
        paper = restored.request("model29", SCOPE)
        self.assertFalse(paper["enabled"] or paper["hasKey"] or paper["ready"])
        self.assertEqual(paper["provider"], "openai")
        self.assertEqual(
            [row["id"] for row in paper["providers"]],
            ["openai", "chatgpt", "deepseek", "qwen", "compatible"],
        )
        with self.assertRaises(ValueError):
            restored.paper.prepare()
        self.assertEqual(self.db.execute("SELECT count(*) FROM paper_model50").fetchone()[0], 0)
        self.assertFalse(self.b.hub.run.called)

    def test_same_endpoint_has_separate_revocable_memory_keys(self):
        self.call("saveModel29", dict(CLOUD, key=RESEARCH))
        with self.assertRaisesRegex(ValueError, "密钥"):
            self.call("saveModel29", dict(CLOUD, **SCOPE))
        info = self.save()
        r, p = self.models.prepare(), self.p.prepare()
        self.assertFalse(self.models.current(p) or self.p.current(r))
        self.assertEqual(r.session.secret, RESEARCH)
        self.assertEqual(p.session.secret, PAPER)
        self.assertIs(p.limits, r.limits)
        self.call("saveModel29", dict(provider="ollama", model="demo:8b", enabled=True))
        self.assertEqual(r.session.secret, "")
        self.assertTrue(self.p.current(p))
        local = self.models.prepare()
        self.call("clearModelKey29", SCOPE)
        self.assertTrue(self.models.current(local))
        self.assertFalse(self.p.current(p))
        self.assertEqual(p.session.secret, "")
        for secret in (RESEARCH, PAPER):
            self.assertNotIn(secret, json.dumps(info))
            self.assertNotIn(secret, "\n".join(self.db.iterdump()))
        restored = providers.Desk(self.b)
        self.assertTrue(restored.snapshot()["ready"])
        self.assertFalse(restored.paper.snapshot()["ready"])

    def test_no_authorization_in_demo_or_unsupported_targets(self):
        self.b.core.mode = "demo"
        with self.assertRaisesRegex(ValueError, "联网"):
            self.call("saveModel29", dict(CLOUD, **SCOPE, key=PAPER))
        self.b.core.mode = "live"
        for purpose in ("paper", "", "cloud", None, True):
            with self.subTest(purpose=purpose), self.assertRaisesRegex(ValueError, "用途"):
                self.call("saveModel29", dict(CLOUD, purpose=purpose, key=PAPER))
        for endpoint in (
            "http://127.0.0.1:11434/v1",
            "https://localhost",
            "https://[::1]:8443",
            "https://127.0.0.2",
            "https://10.0.0.8",
            "https://model.local",
            "https://router",
        ):
            with self.subTest(address=endpoint), self.assertRaises(ValueError):
                self.call(
                    "saveModel29",
                    dict(CLOUD, **SCOPE, provider="compatible", endpoint=endpoint, key=PAPER),
                )
        with self.assertRaisesRegex(ValueError, "云端"):
            self.call("saveModel29", dict(SCOPE, provider="ollama", model="demo:8b", enabled=True))
        with self.assertRaises(ValueError):
            self.call(
                "saveModel29",
                dict(CLOUD, **SCOPE, provider="compatible", auth="none", endpoint="http://localhost"),
            )
        self.assertFalse(self.p.snapshot()["ready"] or self.models.snapshot()["ready"])
        self.assertFalse(self.b.hub.run.called)

    def test_saved_cloud_endpoint_and_environment_require_explicit_reenable(self):
        cfg = dict(CLOUD, **SCOPE, provider="compatible", auth="env", endpoint="https://api.example.org")
        with patch.dict(os.environ, {"STOCKRADAR_COMPAT_API_KEY": PAPER}):
            self.call("saveModel29", cfg)
            self.assertTrue(self.p.snapshot()["ready"])
            self.assertEqual(self.p.prepare().session.secret, PAPER)
            restored = providers.Desk(self.b)
            status = restored.paper.snapshot()
            self.assertEqual(status["auth"], "env")
            self.assertEqual(status["endpoint"], "https://api.example.org/v1/chat/completions")
            self.assertFalse(status["ready"] or status["enabled"])
            with self.assertRaises(ValueError):
                restored.paper.prepare()
            self.assertNotIn(PAPER, "\n".join(self.db.iterdump()))
        self.assertFalse(self.p.snapshot()["ready"])

    def test_ticket_result_stop_and_lock_do_not_cross(self):
        self.save()
        r, p = self.models.prepare(), self.p.prepare()
        preview = self.call("previewModelTest29", SCOPE)
        ticket = dict(ticket=preview["ticket"], confirm=True)
        with self.assertRaisesRegex(ValueError, "失效"):
            self.call("testModel29", ticket)
        self.call("testModel29", dict(SCOPE, **ticket))
        self.assertEqual(self.b.hub.run.call_args.args[0], providers.PAPER_JOB)
        a, b = Event(), Event()
        self.b.jobs = {providers.JOB: a, providers.PAPER_JOB: b}
        self.call("stopModelTest29", {})
        self.assertTrue(a.is_set())
        self.assertFalse(b.is_set())
        self.models.receive(providers.PAPER_JOB, "done", 0.35, a)
        self.assertFalse(self.b.send.called)
        self.models.receive(providers.PAPER_JOB, "done", 0.35, b)
        self.assertIn("paperModelTestResult50", self.b.send.call_args.kwargs)
        self.assertNotIn("modelTestResult29", self.b.send.call_args.kwargs)
        self.models.receive(providers.JOB, "done", 0.55, a)
        self.assertIn("已停止", self.b.send.call_args.kwargs["modelTestResult29"]["note"])
        self.models.detach()
        self.assertEqual((r.session.secret, p.session.secret), ("", ""))
        self.assertFalse(self.p.snapshot()["ready"] or self.models.snapshot()["ready"])
        self.assertTrue(r.session.revoked.is_set() and p.session.revoked.is_set())
