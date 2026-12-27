"""Cross-desk boundaries. Never connect to a real model or open a personal profile."""

import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.ai import historical_trials as experiment55
from radar.ai import providers as model29
from radar.ai import research_chat as ai
from radar.ai import session_controller as cloud50
from radar.app import core
from radar.app import dispatch as service27
from radar.app import market_desk as work50


class Assistant(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        c = core.Core(self.root / "db")
        self.addCleanup(lambda: c.db.close())
        self.b = b = SimpleNamespace(core=c, jobs={}, send=Mock(), hub=Mock())
        b.hub.run.side_effect = self.capture
        b.plus = service27.Desk(b)
        self.d = b.plus.desks[ai]
        self.call = b.plus.request
        self.config = dict(provider="ollama", enabled=True, model="qwen3:8b")
        self.query = dict(purpose="report", question="请解释数据。")
        self.build()

    def test_review_mode_tracks_replaced_settings(self):
        desks = self.b.plus.desks
        for enabled, network, mode in ((False, True, "off"), (True, False, "local"), (True, True, "full")):
            desks[work50].cfg = dict(enabled=enabled, network=network)
            self.assertEqual(desks[cloud50].runtime()["review"], mode)

    def test_disconnect_releases_only_subscription_profiles(self):
        desks = self.b.plus.desks
        models = desks[model29]
        expired = Mock(config=SimpleNamespace(provider="chatgpt"))
        separate = Mock(config=SimpleNamespace(provider="openai"))
        lab = desks[experiment55]
        lab.profiles = {"first": expired, "second": separate}
        with patch.object(desks[cloud50], "invalidated") as invalidated:
            models.disconnect_plan()
            self.assertEqual(lab.profiles, {"second": separate})
            expired.revoke.assert_called_once_with()
            invalidated.assert_not_called()
            models.paper.fields = ("chatgpt", *models.paper.fields[1:])
            models.paper.enabled = True
            session = models.paper._session
            models.disconnect_plan()
            self.assertFalse(models.paper.enabled)
            self.assertTrue(session.revoked.is_set())
            invalidated.assert_called_once_with()
            separate.revoke.assert_not_called()

    def capture(self, name, func):
        self.work = func
        self.token = self.b.jobs[name] = threading.Event()

    def finish(self, name):
        result = self.work(self.token, None)
        self.d.receive(name, "done", result, self.token)
        return result

    def build(self):
        self.call("buildResearch29", dict(kind="stock", code="600519"))
        return self.finish(ai.RESEARCH)

    def preview(self):
        self.call("saveModel29", self.config)
        self.payload = self.call("previewAI29", self.query)
        return dict(ticket=self.payload["ticket"], approved=True)

    @patch.object(model29, "generate", return_value="[E1] 注意资料日期。")
    def test_send_only_after_approval_once(self, generate):
        self.assertFalse(self.call("ai29", {})["settings"]["enabled"])
        with self.assertRaises(ValueError):
            self.call("previewAI29", self.query)
        self.d.report["private_notes"] = "不应出现的备注"
        for args in ({"approved": 1}, {"approved": False}, {"ticket": "bad"}):
            with self.assertRaises(ValueError):
                self.call("confirmAI29", {**self.preview(), **args})
        args = self.preview()
        generate.assert_not_called()
        self.assertNotIn("不应出现", self.payload["user"])
        self.call("confirmAI29", dict(args, user="修改后的提示"))
        answer = self.finish(ai.MODEL)
        generate.assert_called_once()
        self.assertEqual(generate.call_args.args[1:3], (self.payload["system"], self.payload["user"]))
        self.assertEqual(answer, self.d.report["analysis"]["text"])
        with self.assertRaises(ValueError):
            self.call("confirmAI29", args)

    def test_invalidate(self):
        for reason in ("expired", "changed", "cancelled", "rebuilt"):
            with self.subTest(reason=reason):
                args = self.preview()
                if reason == "expired":
                    self.d.preview["expires"] = 0
                if reason == "changed":
                    self.call("saveModel29", dict(self.config, model="other"))
                if reason == "cancelled":
                    self.call("cancelAI29", args)
                if reason == "rebuilt":
                    self.build()
                with self.assertRaises(ValueError):
                    self.call("confirmAI29", args)
                self.assertFalse(self.b.jobs)

    def test_suspended_or_reset_clock_needs_fresh_consent(self):
        for resumed in (1300, 970):
            with patch("radar.base.timing.time.time", return_value=1000):
                args = self.preview()
            with patch("radar.base.timing.time.time", return_value=resumed), self.assertRaises(ValueError):
                self.call("confirmAI29", args)
            self.assertFalse(self.b.jobs)
            self.assertIsNone(self.d.preview)

    def test_late_answers(self):
        for operation in ("clearModelKey29", "cancelAI29"):
            args = self.preview()
            self.call("confirmAI29", args)
            self.call(operation, args)
            self.d.receive(ai.MODEL, "done", "[E1] 过期回答", self.token)
            self.assertNotIn("analysis", self.d.report)
            reply = self.b.send.call_args.kwargs["modelReply29"]
            self.assertTrue(reply["error"])
            self.assertFalse(reply["text"])
        self.call("buildResearch29", dict(kind="before"))
        self.call("stopResearch29", {})
        with self.assertRaises(InterruptedError):
            self.work(self.token, None)
        self.d.receive(ai.RESEARCH, "error", "", self.token)
        self.assertTrue(self.b.send.call_args.kwargs["researchError29"])

    def test_citations_numbers_and_units(self):
        facts = {"E1": dict(label="涨幅", value="-2.3%"), "E2": dict(label="金额", value="100万元")}

        def check(text):
            return ai.validate_answer("report", text, "100元 88元", facts)

        good = "[E1] 涨幅为-2.3%。\n[E2] 金额为100万元。"
        self.assertEqual(check(good), good)
        for text in (
            "涨幅为-2.3%",
            "[E3] 不明",
            "[E1] 收盘88元",
            "[E2] 100元",
            "[E1] 从100万元",
            "[E1] 2.3%",
            "[E1] -2.3元",
            "[E1] <img>",
            "[E1] 立即买入",
            "[E1] 保证收益",
            "[E1] 听说[E2]",
            "[E2] 参见[E100]",
            "[E1] 另有２３％",
            "[E1] 有风险\n" * 9,
        ):
            with self.subTest(text=text), self.assertRaises((ValueError, RuntimeError)):
                check(text)
        with self.assertRaises(ValueError):
            ai.validate_answer("event", "预计涨幅30%。", "成交额30万元", {})

    def test_cloud_secret_excluded(self):
        secret = "temporary-test-key"
        self.config = dict(
            provider="deepseek", enabled=True, model="deepseek-chat", cloud=True, key=secret
        )
        self.preview()
        self.assertNotIn(secret, json.dumps(self.payload))
        self.assertNotIn(secret, "\n".join(self.b.core.db.connection.iterdump()))
        self.assertFalse(model29.Desk(self.b).snapshot()["ready"])

    def test_snapshots(self):
        state = self.call("saveResearch29", {})
        args = dict(id=state["saved"])
        self.d.report["title"] = "临时替换"
        report = self.call("openResearch29", args)["report"]
        self.assertNotEqual(report["title"], "临时替换")
        path = self.root / "out.md"
        ai.write_file(self.b.core.home, path, report)
        output = path.read_text()
        for f in report["facts"]:
            self.assertIn(f["id"], output)
        self.assertIn("合成演示", output)
        for target in (self.root / "data.db", self.b.core.home / "file.md"):
            with self.assertRaises(ValueError):
                ai.write_file(self.b.core.home, target, report)
        self.assertFalse(self.call("deleteResearch29", args)["recent"])
        with self.assertRaises(ValueError):
            self.call("openResearch29", args)
