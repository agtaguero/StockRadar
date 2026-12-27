"""No live listener, credentials, DNS or model required."""

import io
import json
import os
import pickle
import sqlite3
import ssl
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.client import HTTPConnection, HTTPSConnection
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.ai import market_inputs as scout50
from radar.ai import providers as model29
from radar.ai import transport as transport29
from radar.base import timing
from radar.base.data_access import LibraryAccess

SECRET = "mock-only-credential"
CLOUD = dict(provider="deepseek", enabled=True, cloud=True, model="deepseek-chat", key=SECRET)
LOCAL = dict(provider="ollama", enabled=True, model="qwen3:8b")
SYSTEM, USER = "按证据回答。", "仅使用本次资料。"
MESSAGE = dict(role="assistant", content="已核对资料。")
ANSWER = dict(choices=[dict(message=MESSAGE, finish_reason="stop")])


def response(obj):
    if isinstance(obj, bytes):
        return obj
    body = json.dumps(obj).encode()
    return f"HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body


class Models(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        model29.setup(self.db)
        self.b = SimpleNamespace(
            core=SimpleNamespace(db=LibraryAccess(self.db)),
            jobs={},
            hub=Mock(),
            send=Mock(),
        )
        self.desk = model29.Desk(self.b)
        self.call = self.desk.request
        self.cancel = threading.Event()
        self.results = []
        self.sent = []

        def connect(conn):
            conn.sock = Mock()
            buf = bytearray()
            self.sent.append((conn, buf))
            conn.sock.sendall.side_effect = buf.extend
            conn.sock.makefile.return_value = io.BytesIO(response(self.results.pop(0)))

        for cls in (HTTPConnection, HTTPSConnection):
            hook = patch.object(cls, "connect", connect)
            hook.start()
            self.addCleanup(hook.stop)

    def save(self, **options):
        return self.call("saveModel29", dict(CLOUD, **options))

    def ask(self, user=USER):
        return model29.generate(self.desk.prepare(), SYSTEM, user, self.cancel)

    def test_defaults_and_saved_settings_are_offline_and_never_store_keys(self):
        initial = self.call("model29", {})
        self.assertEqual(initial["provider"], "ollama")
        self.assertEqual(
            [row["id"] for row in initial["providers"]],
            ["ollama", "chatgpt", "deepseek", "qwen", "openai", "compatible"],
        )
        self.assertFalse(initial["cloud"] or initial["enabled"] or initial["ready"])
        with self.assertRaises(ValueError):
            self.desk.prepare()
        for flag in (None, 0, 1, "true", False):
            with self.assertRaises(ValueError):
                self.save(cloud=flag)
        settings = self.save()
        self.assertTrue(settings["ready"])
        config = self.desk.prepare()
        self.assertTrue(self.desk.current(config))
        with self.assertRaises(TypeError):
            pickle.dumps(config)
        self.assertNotIn(SECRET, repr(config))
        self.assertNotIn(SECRET, repr(config.__getstate__()))
        self.assertNotIn(SECRET, json.dumps(settings))
        self.assertNotIn(SECRET, " ".join(self.db.iterdump()))
        restored = model29.Desk(self.b).snapshot()
        self.assertFalse(restored["enabled"] or restored["hasKey"])
        self.assertEqual(restored["provider"], "deepseek")
        after = self.call("clearModelKey29", {})
        self.assertEqual(config.session.secret, "")
        self.assertFalse(after["enabled"] or after["hasKey"] or self.desk.current(config))
        with self.assertRaises(InterruptedError):
            model29.generate(config, SYSTEM, USER, self.cancel)
        self.assertFalse(self.sent)

    def test_local_checks_weights_and_sends_only_preview(self):
        self.call("saveModel29", LOCAL)
        self.assertTrue(model29.Desk(self.b).snapshot()["ready"])
        entry = dict(name=LOCAL["model"], details=dict(format="gguf"))
        tags = dict(models=[entry])
        metadata = dict(entry, model_info=dict(architecture="qwen"), capabilities=["completion"])
        self.results = [tags, metadata, dict(done=True, message=MESSAGE)]
        self.assertEqual(self.ask(), MESSAGE["content"])
        self.assertEqual([(c.host, c.port) for c, _ in self.sent], [("127.0.0.1", 11434)] * 3)
        self.assertTrue(all(b"Authorization" not in raw for c, raw in self.sent))
        request = json.loads(self.sent[-1][1].split(b"\r\n\r\n")[1])
        self.assertEqual(
            request["messages"], [dict(role="system", content=SYSTEM), dict(role="user", content=USER)]
        )
        for flag in (dict(remote_model="alias"), dict(model_info={}), dict(capabilities=["embedding"])):
            self.results = [tags, dict(metadata, **flag)]
            with self.assertRaises(ValueError):
                self.ask()
            self.assertNotIn(USER.encode(), self.sent[-1][1])

    def test_credentials_bound_to_provider_and_endpoint(self):
        self.save()
        for update in (
            dict(provider="openai", key=""),
            dict(provider="deepseek", endpoint="https://example.invalid/v1"),
            dict(provider="qwen", auth="none", key=""),
            dict(provider="ollama", model="test-cloud", auth="none", key=""),
            dict(
                provider="ollama", model="qwen3:8b", endpoint="http://example.invalid/api/chat", key=""
            ),
            dict(model=SECRET),
            dict(key="key\nvalue"),
            dict(provider="compatible", endpoint="https://example.invalid/" + SECRET),
        ):
            with self.subTest(options=list(update)), self.assertRaises(ValueError):
                self.save(**update)
        self.save(provider="compatible", endpoint="https://example.invalid/v1")
        with self.assertRaises(ValueError):
            self.save(provider="compatible", endpoint="https://other.invalid/v1", key="")
        self.assertNotIn(SECRET, " ".join(self.db.iterdump()))
        self.assertFalse(self.sent)

    def test_url_rules_and_literal_loopback(self):
        for raw in (
            "http://example.invalid/v1",
            "http://127.0.0.1.evil.invalid/",
            "http://[::ffff:127.0.0.1]/",
            "http://127.1/",
            "http://localhost./",
            "file:///api",
            "https://name:key@example.invalid/api",
            "https://example.invalid:99999",
            "https://example.invalid:0/",
            "https://example.invalid/?key=test",
            "https://example.invalid/#key",
            "https://example.invalid/../path",
            "https://example.invalid/%0d%0a",
            "https://example.invalid/path\n",
            "https://example.invalid\\@example.invalid/",
            "https://[::1",
            "https:///",
            "https://?",
            "https://example.invalid/sk-fakekey123456789",
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                transport29.endpoint(raw)
        config = self.save(
            provider="compatible", endpoint="http://localhost:9999/v1/", auth="none", key=""
        )
        self.assertEqual(config["endpoint"], "http://127.0.0.1:9999/v1/chat/completions")
        self.results = [ANSWER]
        self.ask()
        conn, raw = self.sent[0]
        self.assertEqual((conn.host, conn.port), ("127.0.0.1", 9999))
        self.assertNotIn(b"Authorization", raw)
        self.assertEqual(
            transport29.endpoint("http://[::1]:8000"), ("http://[::1]:8000/v1/chat/completions", True)
        )

    def test_single_use_preview_and_generation(self):
        self.save()
        for invalid in (dict(confirm=1), dict(confirm=False), dict(confirm=True, ticket="other")):
            preview = self.call("previewModelTest29", {})
            with self.assertRaises(ValueError):
                self.call("testModel29", dict({"ticket": preview["ticket"]}, **invalid))
        preview = self.call("previewModelTest29", {})
        self.save(model="changed")
        with self.assertRaises(ValueError):
            self.call("testModel29", dict(ticket=preview["ticket"], confirm=True))
        with patch("radar.ai.providers.time.monotonic", return_value=0):
            preview = self.call("previewModelTest29", {})
        with patch("radar.ai.providers.time.monotonic", return_value=121), self.assertRaises(ValueError):
            self.call("testModel29", dict(ticket=preview["ticket"], confirm=True))
        preview = self.call("previewModelTest29", {})
        self.assertNotIn(SECRET, json.dumps(preview))
        self.b.hub.run.assert_not_called()
        self.assertFalse(self.sent)
        request = dict(ticket=preview["ticket"], confirm=True, user="禁止由前端覆盖正文")
        self.call("testModel29", request)
        with self.assertRaises(ValueError):
            self.call("testModel29", request)
        self.b.hub.run.assert_called_once()
        job, work = self.b.hub.run.call_args.args
        self.results = [ANSWER]
        self.b.jobs[job] = self.cancel
        self.desk.receive(job, "done", work(self.cancel, None), self.cancel)
        self.assertFalse(self.b.jobs)
        self.assertNotIn(SECRET, repr(self.b.send.call_args))
        self.assertNotIn(MESSAGE["content"], repr(self.b.send.call_args))
        body = json.loads(self.sent[0][1].split(b"\r\n\r\n")[1])
        self.assertEqual([m["content"] for m in body["messages"]], [preview["system"], preview["user"]])

    def test_environment_provider_and_authenticated_tls(self):
        with patch.dict(
            os.environ,
            OPENAI_API_KEY=SECRET,
            DASHSCOPE_API_KEY=SECRET,
            DEEPSEEK_API_KEY=SECRET,
            STOCKRADAR_COMPAT_API_KEY=SECRET,
            HTTPS_PROXY="http://bad.invalid",
            SSLKEYLOGFILE="/unused",
        ):
            for provider, host in (
                ("deepseek", "api.deepseek.com"),
                ("qwen", "dashscope.aliyuncs.com"),
                ("openai", "api.openai.com"),
                ("compatible", "example.invalid"),
            ):
                custom = dict(endpoint="https://example.invalid/v1") if provider == "compatible" else {}
                state = self.save(provider=provider, auth="env", key="", **custom)
                self.assertTrue(state["ready"])
                self.results = [ANSWER]
                self.assertEqual(self.ask(), MESSAGE["content"])
                conn, raw = self.sent[-1]
                self.assertEqual(conn.host, host)
                self.assertTrue(conn._context.check_hostname)
                self.assertEqual(conn._context.verify_mode, ssl.CERT_REQUIRED)
                self.assertIsNone(conn._context.keylog_filename)
                headers, body = raw.split(b"\r\n\r\n")
                self.assertIn(b"Authorization: Bearer " + SECRET.encode(), headers)
                self.assertNotIn(SECRET.encode(), body)
                self.assertEqual(
                    json.loads(body)["messages"],
                    [dict(role="system", content=SYSTEM), dict(role="user", content=USER)],
                )
                self.assertFalse(json.loads(body)["stream"])
            config = self.desk.prepare()
            os.environ["STOCKRADAR_COMPAT_API_KEY"] = ""
            self.assertFalse(self.desk.current(config))
            self.assertFalse(self.desk.snapshot()["ready"])

    def test_no_echo_retries_redirects_or_invalid_responses(self):
        self.save()
        for item in (
            b"HTTP/1.1 302 Found\r\nLocation: https://bad.invalid\r\n\r\n",
            b"HTTP/1.1 401 " + SECRET.encode() + b"\r\n\r\n",
            b"HTTP/1.1 200 OK\r\nContent-Length: 99\r\n\r\n{}",
            dict(error=SECRET),
            dict(choices=[dict(message=dict(MESSAGE, content=SECRET), finish_reason="stop")]),
            dict(choices=[dict(message=MESSAGE, finish_reason="length")]),
        ):
            self.results = [item]
            with self.assertRaises(RuntimeError) as error:
                self.ask()
            self.assertNotIn(SECRET, str(error.exception))
        with self.assertRaisesRegex(ValueError, "每分钟"):
            self.ask()
        self.assertEqual(len(self.sent), 6)

    def test_revocation_during_connect_prevents_late_send(self):
        entered, ready, closed = threading.Event(), threading.Event(), threading.Event()
        sock = Mock()
        sock.close.side_effect = closed.set

        def late_connection(conn):
            entered.set()
            ready.wait(3)
            conn.sock = sock

        self.save()
        with (
            patch.object(HTTPSConnection, "connect", late_connection),
            ThreadPoolExecutor(max_workers=1) as worker,
        ):
            pending = worker.submit(self.ask)
            self.assertTrue(entered.wait(2))
            with self.assertRaisesRegex(ValueError, "进行中"):
                self.ask()
            self.call("clearModelKey29", {})
            with self.assertRaises(InterruptedError):
                pending.result(timeout=2)
            ready.set()
            self.assertTrue(closed.wait(2))
            sock.sendall.assert_not_called()

    def test_paper_request_must_still_be_on_time_after_connecting(self):
        self.save()
        context = self.desk.prepare()
        stamp = datetime(2026, 12, 14, 11, 29, 57)
        token = scout50.Dispatch(self.cancel, stamp)
        sock = Mock()
        with patch.object(timing, "now", return_value=stamp) as now:
            self.assertTrue(token.can_send())

            def connect(conn):
                conn.sock = sock
                now.return_value = stamp + timedelta(seconds=3)

            with (
                patch.object(HTTPSConnection, "connect", connect),
                self.assertRaisesRegex(RuntimeError, "未发送请求"),
            ):
                model29.generate(context, SYSTEM, USER, token)
            sock.sendall.assert_not_called()
            sock.close.assert_called_once()
            self.assertFalse(token.can_send())
            self.assertFalse(token.is_set())
            now.return_value = stamp.replace(hour=13)
            self.assertFalse(token.can_send())
            now.return_value = stamp - timedelta(minutes=1)
            self.assertFalse(token.can_send())

    def test_cancelled_tests_and_sensitive_errors_are_not_forwarded(self):
        self.save()
        self.b.jobs[model29.JOB] = self.cancel
        self.desk.receive(model29.JOB, "error", SECRET, threading.Event())
        self.b.send.assert_not_called()
        self.desk.receive(model29.JOB, "error", SECRET, self.cancel)
        self.assertNotIn(SECRET, repr(self.b.send.call_args))
        self.b.jobs[model29.JOB] = self.cancel
        self.call("stopModelTest29", {})
        self.assertTrue(self.cancel.is_set())
        self.desk.receive(model29.JOB, "done", SECRET, self.cancel)
        self.assertNotIn(SECRET, repr(self.b.send.call_args))

    def test_size_bad_certificate_cancel_and_timeout(self):
        self.save()
        with self.assertRaises(ValueError):
            self.ask(user=SECRET)
        self.assertFalse(self.sent)
        self.results = [ANSWER]
        with patch.object(transport29, "_MAX_BYTES", 5), self.assertRaisesRegex(RuntimeError, "过大"):
            self.ask()
        with (
            patch.object(HTTPSConnection, "connect", side_effect=ssl.SSLError(SECRET)),
            self.assertRaisesRegex(RuntimeError, "TLS"),
        ):
            self.ask()

        def blocked(conn):
            conn.sock = Mock()
            conn.sock.makefile.side_effect = lambda *_a, **_kw: (entered.set(), interrupt.wait(3))
            conn.sock.shutdown.side_effect = lambda how: interrupt.set()

        for cancelled in (False, True):
            entered, interrupt = threading.Event(), threading.Event()
            with (
                patch.object(HTTPSConnection, "connect", blocked),
                patch.object(transport29, "_TIMEOUT", 2 if cancelled else 0.3),
                ThreadPoolExecutor(max_workers=1) as worker,
            ):
                task = worker.submit(self.ask)
                self.assertTrue(entered.wait(1))
                if cancelled:
                    self.cancel.set()
                with self.assertRaises(InterruptedError if cancelled else RuntimeError):
                    task.result(timeout=2)
                self.assertTrue(interrupt.is_set())
        with self.assertRaises(InterruptedError):
            self.ask()


if __name__ == "__main__":
    unittest.main()
