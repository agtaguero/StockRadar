"""A real browser loopback, standard signed test identity and isolated, synthetic HTTPS streams."""

import hashlib
import json
import pickle
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from radar.ai import (
    chatgpt_account,
    chatgpt_proxy,
    chatgpt_session,
    chatgpt_signin,
    decision_protocol,
    historical_trials,
    providers,
    transport,
)
from radar.ai import chatgpt_responses as wire
from radar.base.data_access import LibraryAccess
from tests.support.planfixture662 import (
    ACCESS,
    CATALOG,
    CLIENT,
    MODEL,
    REFRESH,
    Issuer,
    Routes,
    callback,
    connected,
    event,
    http,
    stream,
    tokens,
)


class DeskCase(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        providers.setup(self.db)
        self.b = SimpleNamespace(
            core=SimpleNamespace(home=self.home, mode="live", db=LibraryAccess(self.db)),
            jobs={},
            send=Mock(),
            hub=SimpleNamespace(run=self.submit),
        )
        self.desk = providers.Desk(self.b)
        self.call = self.desk.request
        self.cancel = threading.Event()
        self.routes = Routes()
        mock = self.routes.stub()
        mock.start()
        self.addCleanup(mock.stop)
        self.addCleanup(self.desk.detach)
        self.work = {}

    def submit(self, name, work):
        self.assertNotIn(name, self.b.jobs)
        self.b.jobs[name] = threading.Event()
        self.work[name] = work
        return dict(jobs=list(self.b.jobs))

    def finish(self, name):
        token = self.b.jobs[name]
        try:
            value = self.work[name](token, Mock())
        except Exception as exc:
            self.desk.receive(name, "error", str(exc), token)
        else:
            self.desk.receive(name, "done", value, token)

    def action(self, action, **x):
        return self.call("account662", dict(action=action, **x))

    def options(self, **fields):
        return dict(
            dict(
                provider="chatgpt",
                model=MODEL,
                session=self.desk.access.plan.id,
                enabled=True,
                cloud=True,
                consent=True,
            ),
            **fields,
        )

    def connect(self):
        plan = self.desk.access.plan = connected()
        self.call("saveModel29", self.options())
        return plan


class Login(DeskCase):
    @classmethod
    def setUpClass(cls):
        cls.issuer = Issuer()

    def start(self, **fields):
        with patch.object(chatgpt_account, "_open") as browser:
            self.action("login", confirm=True, **fields)
            url = browser.call_args[0][0]
        self.assertTrue(url.startswith(wire.AUTHORIZE + "?"))
        self.assertNotIn("url", self.action("state"))
        return url, {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}

    def exchange(self, *, settings=None, token_changes=None, claims=None, reply=None):
        url, params = self.start(**(settings or {}))
        data = tokens(
            id_token=self.issuer.sign(params["nonce"], **(claims or {})), **(token_changes or {})
        )
        self.routes.replies.extend([http(data), http(self.issuer.keys)])
        if "chatgpt.tokens.use.direct" in data["scope"]:
            self.routes.replies.append(http(CATALOG) if reply is None else reply)
        with ThreadPoolExecutor() as pool:
            response = pool.submit(callback, url)
            self.finish(chatgpt_account.LOGIN)
            self.assertNotIn(b"fixture-grant", response.result())
        return params

    def test_network_check_is_opt_in_public_and_has_no_login_side_effects(self):
        with (
            patch.object(chatgpt_proxy, "getproxies", side_effect=AssertionError),
            patch.object(chatgpt_account, "_open") as browser,
        ):
            with self.assertRaises(ValueError):
                self.action("check")
            self.routes.replies.append(http(self.issuer.keys))
            self.action("check", confirm=True)
            self.assertEqual(self.action("state")["busy"], chatgpt_account.CHECK)
            self.finish(chatgpt_account.CHECK)
            state = self.action("state")
            self.assertIn("直连可读取", state["note"])
            self.assertEqual(state["accounts"], [])
            self.assertFalse((self.home / chatgpt_signin.FILE).exists())
            self.assertIsNone(self.desk.access.plan)
            self.assertEqual(len(self.routes.sent), 1)
            host, headers, body = self.routes.packet(0)
            self.assertEqual(host, "auth.openai.com")
            self.assertEqual(headers[0], "GET /.well-known/jwks.json HTTP/1.1")
            self.assertFalse(any(k.lower().startswith("authorization:") for k in headers))
            self.assertIsNone(body)
            browser.assert_not_called()

    def test_network_check_cancel_and_bad_public_replies_do_not_change_a_plan(self):
        plan = self.connect()
        self.action("check", confirm=True)
        self.action("cancel")
        self.finish(chatgpt_account.CHECK)
        self.assertIn("取消", self.action("state")["note"])
        self.assertFalse(self.routes.sent)
        for response in (
            http({"keys": [{"kid": "x", "kty": "RSA", "n": None}]}),
            http({"error": {"message": ACCESS}}, 403),
            http(b"private diagnostic", 302),
        ):
            self.routes.replies.append(response)
            self.action("check", confirm=True)
            self.finish(chatgpt_account.CHECK)
            note = self.action("state")["note"]
            self.assertIn("公钥", note)
            self.assertNotIn(ACCESS, note)
            self.assertNotIn("private", note)
        self.assertEqual(len(self.routes.sent), 3)
        self.assertIs(plan, self.desk.access.plan)
        self.assertEqual(plan.status()["usage"]["calls"], 0)

    def test_proxy_uses_only_local_config_and_rejects_unsupported_settings(self):
        with patch.object(chatgpt_account, "_open") as browser:
            for x in ("http://private.invalid", 1, {}, None):
                with self.assertRaises(ValueError):
                    self.action("login", confirm=True, systemProxy=x)
            for settings in (
                {},
                {"http": "http://private.invalid"},
                {"https": "https://private.invalid:443"},
                {"https": "socks5://private.invalid:8711"},
                {"https": "http://alice:private@local.invalid:88"},
                {"https": "host.invalid:0"},
                {"https": "http://private.invalid:65536"},
                {"https": "http://private.invalid/path"},
                {"https": "host.invalid:123?private"},
                {"https": "http://private.invalid\n:42"},
                {"https": "private.invalid", "no": ".openai.com"},
                {"https": "private.invalid", "no": "api.openai.com:443"},
            ):
                with (
                    patch.object(chatgpt_proxy, "getproxies", return_value=settings),
                    self.assertRaises(ValueError) as invalid,
                ):
                    self.action("login", confirm=True, systemProxy=True)
                self.assertNotIn("private", str(invalid.exception))
            browser.assert_not_called()
        self.assertFalse(self.routes.sent)
        self.assertFalse(self.work)

    def test_proxy_failure_does_not_send_authentication_or_retry_direct(self):
        leaked = "confidential-fixture.invalid"
        with (
            patch.object(chatgpt_proxy, "getproxies", return_value={"https": leaked + ":8080"}),
            patch.object(chatgpt_proxy, "proxy_bypass", return_value=False),
            patch.object(
                chatgpt_proxy.HTTPSConnection, "connect", side_effect=OSError(leaked)
            ) as connect,
        ):
            self.action("check", systemProxy=True, confirm=True)
            self.finish(chatgpt_account.CHECK)
            connect.assert_called_once()
            state = self.action("state")
            self.assertIn("系统代理未能", state["note"])
            self.assertNotIn(leaked, str(state) + str(self.b.send.mock_calls))
            self.assertFalse(self.routes.sent)
            self.assertIsNone(self.desk.access.plan)

    def test_proxy_selects_only_the_two_official_https_hosts(self):
        import ssl

        with patch.object(
            chatgpt_proxy, "getproxies", return_value={"https": "http://example.invalid:8182/"}
        ) as read:
            self.assertIsNone(chatgpt_proxy.select())
            read.assert_not_called()
            route = chatgpt_proxy.select(True)
            self.assertNotIn("example", repr(route))
            with self.assertRaises(TypeError):
                pickle.dumps(route)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        for address in (
            "http://auth.openai.com",
            "https://other.invalid/v1",
            "https://api.openai.com:8443",
        ):
            with self.assertRaises(transport._Failure):
                route.https(urlsplit(address), context)
        with patch.object(chatgpt_proxy, "proxy_bypass", return_value=False):
            for host in ("auth.openai.com", "api.openai.com"):
                conn = route.https(urlsplit("https://" + host), context)
                self.assertEqual((conn.host, conn.port), ("example.invalid", 8182))
                self.assertEqual((conn._tunnel_host, conn._tunnel_port), (host, 443))
                self.assertEqual(conn._tunnel_headers, {"Host": host + ":443"})
                self.assertIs(conn._context, context)
                self.assertTrue(context.check_hostname)
                self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
                conn.close()

    def test_explicit_proxy_is_bound_to_session_across_rotation_and_logout(self):
        settings = {"https": "office.invalid:8452"}
        with (
            patch.object(chatgpt_proxy, "getproxies", return_value=settings),
            patch.object(chatgpt_proxy, "proxy_bypass", return_value=False),
        ):
            self.exchange(settings={"systemProxy": True})
            plan = self.desk.access.plan
            self.assertTrue(plan.status()["systemProxy"])
            settings["https"] = "different.invalid"
            plan._grant = replace(plan._grant, renew=0)
            self.routes.replies.extend(
                [http(tokens(refresh_token="rotated-example")), http(stream()), http(b"")]
            )
            plan.generate(MODEL, [dict(content="示例"), dict(content="连接检查")], self.cancel)
            self.action("logout", session=plan.id, confirm=True)
            self.finish(chatgpt_account.LOGOUT)
            self.assertIsNone(self.desk.access.plan)
            self.assertEqual(len(self.routes.sent), 6)
            for i, target in enumerate(("auth", "auth", "api", "auth", "api", "auth")):
                host, headers, _ = self.routes.packet(i)
                self.assertEqual(host, "office.invalid")
                self.assertIn(f"Host: {target}.openai.com", headers)
            self.assertEqual(self.routes.packet(-1)[2]["token"], "rotated-example")
        text = str(self.b.send.mock_calls) + (self.home / chatgpt_signin.FILE).read_text()
        for value in ("office.invalid", "different.invalid", "rotated-example", ACCESS, REFRESH):
            self.assertNotIn(value, text)

    def test_login_full_flow_retains_only_installation_and_account_binding(self):
        self.assertEqual(self.action("state")["accounts"], [])
        self.assertFalse((self.home / chatgpt_signin.FILE).exists())
        params = self.exchange()
        self.assertEqual(params["client_id"], chatgpt_signin.DYNAMIC)
        self.assertEqual(params["agent_name_hint"], "StockRadar")
        self.assertEqual(params["resource"], wire.RESOURCE)
        self.assertEqual(params["scope"], chatgpt_signin.SCOPES)
        self.assertEqual(params["code_challenge_method"], "S256")
        self.assertTrue(params["ext_agent_host_id"].startswith("urn:uuid:"))
        self.assertRegex(params["redirect_uri"], r"^http://127\.0\.0\.1:\d+/auth/callback$")
        host, headers, exchange = self.routes.packet(0)
        self.assertEqual(host, "auth.openai.com")
        self.assertEqual(headers[0], "POST /api/accounts/oauth/token HTTP/1.1")
        self.assertEqual(exchange["client_id"], CLIENT)
        self.assertEqual(exchange["redirect_uri"], params["redirect_uri"])
        self.assertEqual(exchange["grant_type"], "authorization_code")
        self.assertEqual(exchange["code"], "fixture-grant")
        self.assertEqual(exchange["resource"], wire.RESOURCE)
        digest = hashlib.sha256(exchange["code_verifier"].encode()).digest()
        self.assertEqual(params["code_challenge"], chatgpt_signin._encode(digest))
        self.assertNotIn("client_secret", exchange)
        self.assertEqual(self.routes.packet(1)[1][0], "GET /.well-known/jwks.json HTTP/1.1")
        self.assertEqual(self.routes.packet(2)[0], "api.openai.com")
        self.assertEqual(self.routes.packet(2)[1][0], "GET /v1/models HTTP/1.1")
        self.assertIn("Authorization: Bearer " + ACCESS, self.routes.packet(2)[1])
        self.assertTrue(self.b.send.call_args.kwargs["planWelcome662"])
        state = self.action("state")
        self.assertEqual([r["id"] for r in state["models"]], [MODEL, "other-sample"])
        self.assertEqual(state["active"], state["accounts"][0]["id"])
        self.assertFalse(self.call("model29", {})["enabled"])
        self.call("saveModel29", self.options())
        plan = self.desk.access.plan
        with self.assertRaises(TypeError):
            pickle.dumps(plan)
        self.desk.detach()
        self.assertIsNone(plan._grant)
        self.assertFalse(self.desk.snapshot()["ready"])
        contents = (self.home / chatgpt_signin.FILE).read_text()
        all_text = (
            contents + str(self.b.send.mock_calls) + json.dumps(state) + "\n".join(self.db.iterdump())
        )
        for value in (
            ACCESS,
            REFRESH,
            "fixture-person",
            "@invalid.test",
            params["nonce"],
            params["state"],
            "fixture-grant",
            exchange["code_verifier"],
        ):
            self.assertNotIn(value, all_text)
        self.assertNotIn(CLIENT, str(state))
        self.assertNotIn(params["ext_agent_host_id"], str(state))
        self.assertNotIn(CLIENT, "\n".join(self.db.iterdump()))
        self.desk = providers.Desk(self.b)
        self.call = self.desk.request
        self.assertEqual(self.action("state")["accounts"], state["accounts"])
        self.assertFalse(self.desk.snapshot()["ready"])
        after = self.exchange(settings=dict(id=state["active"]))
        self.assertEqual(after["client_id"], CLIENT)
        self.assertEqual(after["ext_agent_host_id"], params["ext_agent_host_id"])
        self.assertNotEqual(after["state"], params["state"])
        self.assertNotEqual(after["nonce"], params["nonce"])
        self.assertNotIn("agent_name_hint", after)
        self.assertNotIn("prompt", after)
        self.assertFalse(self.b.send.call_args.kwargs["planWelcome662"])
        self.assertFalse(self.desk.snapshot()["ready"])

    def test_returning_sign_in_different_identity_never_replaces_active_account(self):
        self.exchange()
        before = self.desk.access.plan
        self.exchange(settings=dict(id=before.key), claims=dict(sub="another"))
        self.assertIs(self.desk.access.plan, before)
        self.assertIn("不匹配", self.action("state")["note"])
        self.assertEqual(len(self.action("state")["accounts"]), 1)

    def test_declined_plan_does_not_list_or_infer_then_request_consent(self):
        self.exchange(token_changes=dict(scope="openid profile email", refresh_token=""))
        state = self.action("state")
        self.assertFalse(state["allowed"])
        self.assertEqual(len(self.routes.sent), 2)
        self.assertIn("尚未允许", state["problem"])
        with self.assertRaisesRegex(ValueError, "尚未允许"):
            self.call("saveModel29", self.options())
        later = self.exchange(settings=dict(id=state["active"], consent=True))
        self.assertEqual(later["prompt"], "consent")
        self.assertTrue(self.b.send.call_args.kwargs["planWelcome662"])

    def test_explicit_logout_revokes_and_reuses_registration(self):
        self.exchange()
        plan = self.desk.access.plan
        self.call("saveModel29", self.options())
        self.call("saveModel29", self.options(purpose="cloud50"))
        config, paper = self.desk.prepare(), self.desk.paper.prepare()
        lab = historical_trials.Credential(self.options(), self.desk._limits, self.desk.access)
        self.routes.replies.append(http(b""))
        self.action("logout", session=plan.id, confirm=True)
        self.assertTrue(plan.closed.is_set())
        self.assertFalse(lab.current())
        self.assertFalse(self.desk.current(config))
        self.assertFalse(self.desk.paper.current(paper))
        self.assertFalse(self.desk.paper.snapshot()["ready"])
        self.finish(chatgpt_account.LOGOUT)
        self.assertIn("撤销", self.action("state")["note"])
        self.assertEqual(len(self.action("state")["accounts"]), 1)
        host, headers, revoke = self.routes.packet(-1)
        self.assertEqual(host, "auth.openai.com")
        self.assertEqual(headers[0], "POST /api/accounts/oauth/revoke HTTP/1.1")
        self.assertEqual(revoke, dict(token=REFRESH, token_type_hint="refresh_token", client_id=CLIENT))
        self.assertNotIn(REFRESH, str(self.b.send.mock_calls))

    def test_catalog_service_failure_recovery_and_remote_revoke_warning(self):
        self.exchange(reply=http({"detail": REFRESH}, 503))
        self.assertIn("503", self.action("state")["problem"])
        plan = self.desk.access.plan
        self.routes.replies.append(http(CATALOG))
        self.action("refresh", session=plan.id, confirm=True)
        self.finish(chatgpt_account.MODELS)
        self.assertFalse(self.action("state")["problem"])
        self.routes.replies.extend([http({}, 503), http({}, 502)])
        self.action("logout", session=plan.id, confirm=True)
        self.finish(chatgpt_account.LOGOUT)
        self.assertIn("未能确认", self.action("state")["note"])
        self.assertIsNone(self.desk.access.plan)
        self.assertNotIn(REFRESH, str(self.b.send.mock_calls))

    def test_direct_identity_validation_checks_signature_nonce_audience_and_time(self):
        for changes in (
            dict(nonce="other"),
            dict(aud="another"),
            dict(iss="https://example.invalid"),
            dict(aud=[CLIENT, "other"]),
            dict(azp="other"),
            dict(exp=int(time.time()) - 10),
            dict(nbf=int(time.time()) + 600),
            dict(sub=""),
            dict(exp=True),
        ):
            token = self.issuer.sign("once", **changes)
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "身份"):
                chatgpt_signin.identity(token, self.issuer.keys, CLIENT, "once")
        raw = self.issuer.sign("once")
        with self.assertRaisesRegex(ValueError, "身份"):
            chatgpt_signin.identity(raw, Issuer().keys, CLIENT, "once")
        with self.assertRaisesRegex(ValueError, "身份"):
            chatgpt_signin.identity(raw, dict(keys=[]), CLIENT, "once")
        with self.assertRaisesRegex(ValueError, "身份"):
            chatgpt_signin.identity("not-signed", self.issuer.keys, CLIENT, "once")

    def test_callback_origin_duplicates_denial_short_timeout_and_cancel(self):
        device = chatgpt_signin.Device(self.home)
        attempt = chatgpt_signin.Attempt(device)
        self.addCleanup(attempt.close)

        def parse(query, host=attempt.host):
            return attempt._callback(f"GET /auth/callback?{query} HTTP/1.1\r\nHost: {host}".encode())

        valid = f"code=x&state={attempt.state}&client_id={CLIENT}"
        self.assertEqual(parse(valid), (CLIENT, "x"))
        self.assertIsNone(parse(valid + "&state=other"))
        self.assertIsNone(parse(valid, "localhost"))
        self.assertIsNone(parse("error=access_denied&state=other"))
        self.assertIsNone(parse("code=x&client_id=abc"))
        with self.assertRaisesRegex(ValueError, "未获得"):
            parse(f"error=access_denied&state={attempt.state}")
        with self.assertRaisesRegex(ValueError, "核对"):
            parse(f"code=x&state={attempt.state}")
        attempt.deadline = time.monotonic() - 1
        with self.assertRaisesRegex(ValueError, "超时"):
            attempt.exchange(self.cancel)
        self.start()
        self.action("cancel")
        self.finish(chatgpt_account.LOGIN)
        self.assertIn("取消", self.action("state")["note"])
        self.assertFalse(self.routes.sent)

    def test_idle_browser_socket_does_not_block_callback_and_changed_client_rejected(self):
        device = chatgpt_signin.Device(self.home)
        key, _ = device.bind(CLIENT, "a" * 64, True)
        attempt = chatgpt_signin.Attempt(device, key)
        self.addCleanup(attempt.close)
        self.assertEqual(
            attempt._callback(
                f"GET /auth/callback?state={attempt.state}&code=x HTTP/1.1\r\nHost: {attempt.host}".encode()
            ),
            (CLIENT, "x"),
        )
        with (
            socket.create_connection(attempt.listener.getsockname(), timeout=3),
            ThreadPoolExecutor() as pool,
        ):
            pending = pool.submit(callback, attempt.url, client_id="other")
            with self.assertRaisesRegex(ValueError, "核对"):
                attempt.exchange(self.cancel)
            self.assertNotIn(b"other", pending.result())
        self.assertFalse(self.routes.sent)

    def test_untrusted_registration_is_refused_without_redirecting(self):
        (self.home / chatgpt_signin.FILE).write_text('{"accounts": null}')
        with self.assertRaisesRegex(ValueError, "登记"):
            self.start()
        self.assertFalse(self.routes.sent)


class Inference(DeskCase):
    def test_one_shot_stream_protocol_schema_usage_and_no_billable_fallback(self):
        plan = self.connect()
        self.routes.replies.append(http(stream('{"ok":true}')))
        schema = decision_protocol.schema(MODEL, "scout")
        config, counts = self.desk.prepare(), {}
        with patch.object(transport, "chat", side_effect=AssertionError("unexpected API")):
            answer = providers.generate(
                config,
                "只回答 JSON",
                "测试",
                self.cancel,
                json_object=True,
                schema=schema,
                usage=counts,
                stage="scout",
                limit=2048,
            )
        self.assertEqual(answer, '{"ok":true}')
        host, headers, data = self.routes.packet(0)
        self.assertEqual(host, "api.openai.com")
        self.assertEqual(headers[0], "POST /v1/responses HTTP/1.1")
        self.assertIn("Accept: text/event-stream", headers)
        self.assertIn("Authorization: Bearer " + ACCESS, headers)
        self.assertEqual(
            data,
            dict(
                model=MODEL,
                instructions="只回答 JSON",
                input=[dict(role="user", content="测试")],
                store=False,
                stream=True,
                text=dict(format={"type": "json_schema", **schema}),
            ),
        )
        self.assertEqual(
            counts, dict(reports=1, inputTokens=14, outputTokens=5, cachedTokens=7, cacheReports=1)
        )
        self.assertEqual(plan.status()["usage"], dict(calls=1, **counts))
        self.assertNotIn(ACCESS, str(plan.status()))
        self.assertNotIn(REFRESH, str(plan.status()))

    def test_stream_requires_terminal_completed_never_executes_tools_or_echoes_credentials(self):
        variants = [
            b'data: {"type":"response.created"}\n\n',
            b"data: [DONE]\r\n\r\n",
            b'data: {"type":"error","type":"response.completed"}\n\n',
            event("response.incomplete", {}),
            event("response.failed", {"error": {"message": REFRESH}}),
            b'data: {"type":"error","message":"untrusted"}\n\n',
            stream(output=[dict(type="function_call")]),
            stream(output=[dict(type="message", role="assistant", content=[dict(type="refusal")])]),
            stream(status="in_progress"),
            stream(text=ACCESS),
            stream(text=REFRESH),
            stream(text=" "),
            stream(text="a" * 16385),
            b"data: " + b"x" * (2 * 1024 * 1024) + b"\n\n",
            {},
            ["invalid"],
        ]
        for value in variants:
            with self.subTest(n=len(value)):
                self.desk = providers.Desk(self.b)
                self.call = self.desk.request
                self.connect()
                self.routes.replies.append(http(value))
                with self.assertRaises((ValueError, RuntimeError)) as cm:
                    providers.generate(self.desk.prepare(), "短答", "测试", self.cancel)
                self.assertNotIn(REFRESH, str(cm.exception))
                self.assertNotIn(ACCESS, str(cm.exception))
                self.assertNotIn("untrusted", str(cm.exception))

    def test_admission_before_stream_and_disconnection(self):
        plan = self.connect()
        for status in (302, 503, 403):
            self.routes.replies.append(http({"detail": ACCESS}, status, headers="Retry-After: 10\r\n"))
            with self.assertRaises(wire.PlanError) as cm:
                providers.generate(self.desk.prepare(), "试", "好", self.cancel)
            self.assertEqual(cm.exception.status, status)
            self.assertNotIn(ACCESS, str(cm.exception))
            self.assertEqual(cm.exception.delay, 10 if status == 503 else 0)
            self.assertIsNotNone(plan._grant)
        self.assertFalse(self.desk.snapshot()["ready"])
        self.assertEqual(len(self.routes.sent), 3)

    def test_usage_failure_after_deltas_blocks_every_purpose_until_explicit_refresh(self):
        plan = self.connect()
        self.call("saveModel29", self.options(purpose="cloud50"))
        lab = historical_trials.Credential(self.options(), self.desk._limits, self.desk.access)
        config = self.desk.prepare()
        self.routes.replies.append(
            http(
                b'data: {"type":"response.output_text.delta","delta":"sell"}\n\n'
                + event("response.failed", dict(error=dict(code=wire.LIMIT, message=REFRESH))),
                headers="x-request-id: req_0123456789abcdef\r\n",
            )
        )
        with patch.object(transport, "chat", side_effect=AssertionError("API fallback")):
            with self.assertRaisesRegex(wire.PlanError, "用量限制") as cm:
                providers.generate(config, "试", "好", self.cancel)
            self.assertEqual(cm.exception.code, wire.LIMIT)
            self.assertEqual(cm.exception.status, 200)
            self.assertFalse(self.desk.current(config))
            self.assertFalse(lab.current())
            self.assertFalse(self.desk.paper.snapshot()["ready"])
            self.assertIn("req_0123456789abcdef", plan.status()["diagnostic"])
            with self.assertRaisesRegex(ValueError, "用量限制"):
                providers.generate(config, "试", "好", self.cancel)
        self.assertEqual(len(self.routes.sent), 1)
        self.routes.replies.append(http(CATALOG))
        self.action("refresh", session=plan.id, confirm=True)
        self.finish(chatgpt_account.MODELS)
        self.assertTrue(self.desk.snapshot()["ready"])

    def test_bad_settings_and_cloud_purposes_do_not_cross(self):
        self.connect()
        self.assertFalse(self.desk.paper.snapshot()["ready"])
        for options in (
            dict(model="hidden"),
            dict(endpoint="https://example.invalid/v1/responses"),
            dict(auth="env"),
            dict(auth="none"),
            dict(key="unwanted"),
            dict(session="stale"),
            dict(cloud=False),
        ):
            with self.subTest(params=options), self.assertRaises(ValueError):
                self.call("saveModel29", self.options(**options))
        for options in (dict(auth="env"), dict(key="bad"), dict(model="hidden"), dict(consent=False)):
            with self.assertRaises(ValueError):
                historical_trials.Credential(
                    self.options(**options), self.desk._limits, self.desk.access
                )
        self.assertTrue(self.desk.snapshot()["ready"])
        config = self.desk.prepare()
        with self.assertRaises(ValueError):
            providers.generate(
                replace(config, endpoint="https://example.invalid/"), "问", "问题", self.cancel
            )
        with self.assertRaisesRegex(ValueError, "凭据"):
            providers.generate(config, "问题", REFRESH, self.cancel)
        self.assertFalse(self.routes.sent)

    def test_single_refresh_for_concurrent_consumers_and_atomic_rotation(self):
        session = self.connect()
        session._grant = replace(session._grant, renew=0)
        self.routes.replies.extend(
            [
                http(tokens(access_token="changed-access", refresh_token="next-refresh")),
                http(CATALOG),
                http(CATALOG),
            ]
        )
        with ThreadPoolExecutor() as pool:
            list(pool.map(session.catalog, (self.cancel, self.cancel)))
        self.assertEqual(len(self.routes.sent), 3)
        host, headers, body = self.routes.packet(0)
        self.assertEqual(host, "auth.openai.com")
        self.assertEqual(headers[0], "POST /api/accounts/oauth/token HTTP/1.1")
        self.assertEqual(
            body,
            dict(
                grant_type="refresh_token",
                refresh_token=REFRESH,
                client_id=CLIENT,
                resource=wire.RESOURCE,
            ),
        )
        for n in (1, 2):
            self.assertIn("Authorization: Bearer changed-access", self.routes.packet(n)[1])
        self.assertEqual(session.close(), (CLIENT, "next-refresh"))

    def test_service_earliest_refresh_is_respected_before_and_after_expiry(self):
        start = int(time.time())
        earliest = start + 3700
        for field in (
            earliest,
            str(earliest * 1000),
            datetime.fromtimestamp(earliest, timezone.utc).isoformat(),
        ):
            with self.subTest(field=field):
                plan = chatgpt_session.Session(CLIENT, "f" * 64, tokens(earliest_refresh_at=field))
                clock = SimpleNamespace(monotonic=time.monotonic, time=lambda: start + 3650)
                with (
                    patch("radar.ai.chatgpt_session.time", clock),
                    self.assertRaisesRegex(ValueError, "到期"),
                ):
                    plan.catalog(self.cancel)
                self.assertFalse(self.routes.sent)

    def test_linux_suspend_refreshes_before_using_an_expired_access_token(self):
        plan = self.connect()
        self.routes.replies.extend(
            [http(tokens(access_token="resumed-access", refresh_token="resumed-refresh")), http(CATALOG)]
        )
        # CLOCK_MONOTONIC can stand still while the laptop is asleep.
        resumed = SimpleNamespace(monotonic=time.monotonic, time=lambda: time.time() + 7200)
        with patch("radar.ai.chatgpt_session.time", resumed):
            plan.catalog(self.cancel)
        self.assertEqual(len(self.routes.sent), 2)
        self.assertEqual(self.routes.packet(0)[2]["refresh_token"], REFRESH)
        self.assertIn("Authorization: Bearer resumed-access", self.routes.packet(1)[1])
        self.assertEqual(plan.close(), (CLIENT, "resumed-refresh"))

    def test_temporary_renewal_error_preserves_session_terminal_error_clears_it(self):
        plan = self.connect()
        plan._grant = replace(plan._grant, renew=0)
        self.routes.replies.extend(
            [
                http({"detail": REFRESH}, 503),
                http({"error": "invalid_grant", "error_description": REFRESH}, 400),
            ]
        )
        with self.assertRaisesRegex(wire.PlanError, "503"):
            plan.catalog(self.cancel)
        self.assertTrue(plan.granted)
        self.assertEqual(plan._refresh, REFRESH)
        with self.assertRaisesRegex(wire.PlanError, "重新登录"):
            plan.catalog(self.cancel)
        self.assertFalse(plan.granted)
        self.assertFalse(plan._refresh)
        self.assertFalse(self.desk.snapshot()["ready"])
        self.assertNotIn(REFRESH, str(plan.status()))

    def test_cancel_before_send_expired_window_and_late_connection_never_use_authority(self):
        plan = self.connect()
        self.cancel.set()
        with self.assertRaises(InterruptedError):
            providers.generate(self.desk.prepare(), "问", "题", self.cancel)
        self.assertFalse(self.routes.sent)
        self.cancel.clear()
        self.cancel.can_send = lambda: False
        with self.assertRaisesRegex(RuntimeError, "交易时段"):
            providers.generate(self.desk.prepare(), "问", "题", self.cancel)
        self.assertEqual(self.routes.sent[0][1], b"")
        self.cancel.can_send = lambda: True
        buf = bytearray()

        def late(conn):
            conn.sock = Mock()
            conn.sock.sendall.side_effect = buf.extend
            plan.close()

        with (
            patch.object(transport.HTTPSConnection, "connect", late),
            self.assertRaises(InterruptedError),
        ):
            providers.generate(self.desk.prepare(), "问", "题", self.cancel)
        self.assertEqual(buf, b"")

    def test_wrong_usage_ignored_and_unlisted_model_removed_after_refresh(self):
        plan = self.connect()
        counts = {}
        self.routes.replies.extend(
            [
                http(stream(usage=dict(input_tokens=3, output_tokens=4, total_tokens=6))),
                http({"models": [CATALOG["models"][2]]}),
            ]
        )
        config = self.desk.prepare()
        providers.generate(config, "问", "题", self.cancel, usage=counts)
        self.assertEqual(counts, {})
        plan.catalog(self.cancel)
        self.assertFalse(self.desk.current(config))
        with self.assertRaisesRegex(ValueError, "所选模型"):
            providers.generate(config, "问", "题", self.cancel)
        self.assertEqual(len(self.routes.sent), 2)

    def test_locked_settings_and_old_tickets_do_not_reactivate(self):
        self.connect()
        value = self.call("previewModelTest29", {})
        config = self.desk.prepare()
        self.desk.detach()
        with self.assertRaises(ValueError):
            self.call("testModel29", dict(ticket=value["ticket"], confirm=True))
        self.assertFalse(self.desk.current(config))
        self.assertIsNone(self.desk.access.plan)
        with self.assertRaises(InterruptedError):
            providers.generate(config, "问", "题", self.cancel)
        self.assertFalse(self.routes.sent)
