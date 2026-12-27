"""Loopback integration test for a cloud-style chat exchange. Run with PYTHONPATH=.

Uses short-lived credentials generated in this process and no upstream service.
Does not enable loopback in the cloud desk. Only the wire client sees this URL.
"""

import ipaddress
import json
import os
import ssl
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from radar.ai import (
    cloud_engine,
    decision_inputs,
    decision_protocol,
    market_inputs,
    providers,
    transport,
)
from radar.market.snapshots import dump
from tests.unit.test_cloud50 import PRIVATE, SECRET, at, decision, frame, packet

HOST = "127.0.0.1"
PATH = "/v1/chat/completions"


def temporary_server_cert(folder, lifetime=timedelta(minutes=10)):
    """A certificate with only a loopback subject. Trust only inside this test process."""
    key = ec.generate_private_key(ec.SECP256R1())
    root = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "StockRadar ephemeral fixture")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(root)
        .issuer_name(root)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=2))
        .not_valid_after(now + lifetime)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(HOST))]), critical=False
        )
        .sign(key, hashes.SHA256())
    )
    pem = folder / "test.crt"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    tmp = folder / "test.pem"
    tmp.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(pem, tmp)
    tmp.unlink()
    return ctx, str(pem)


class Reply(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append(
            (self.path, self.headers.get("Authorization") == "Bearer " + SECRET, data)
        )
        code, reply = self.server.response
        body = reply if isinstance(reply, bytes) else dump(reply).encode()
        self.send_response(code)
        if retry := getattr(self.server, "retry", None):
            self.send_header("Retry-After", retry)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def success(answer, reason="stop"):
    return 200, dict(
        choices=[dict(message=dict(role="assistant", content=dump(answer)), finish_reason=reason)],
        usage=dict(
            prompt_tokens=12742,
            completion_tokens=160,
            total_tokens=12902,
            prompt_tokens_details=dict(cached_tokens=1024),
            unrelated=PRIVATE,
        ),
    )


class Connection(unittest.TestCase):
    def test_wait_headers_do_not_become_unbounded_delays_or_remote_strings(self):
        stamp = "Wed, 16 Dec 2026 02:10:00 GMT"
        now = datetime(2026, 12, 16, 2, 5, 59, 600000, tzinfo=timezone.utc).timestamp()
        with patch.object(transport.time, "time", return_value=now):
            self.assertEqual(transport._retry_after(stamp), 241)
            self.assertEqual(transport._retry_after("Wed, 16 Dec 2026 02:05:00 GMT"), 0)
        for raw, expected in [
            (None, 0),
            (" 0150 ", 150),
            ("0", 0),
            ("90000", 86400),
            ("1, 3", 0),
            ("1e3", 0),
            ("4.1", 0),
            ("Wed, 55 Dec 2026 10:00:00 GMT", 0),
            (SECRET, 0),
            ("1" * 65, 0),
            ("-17", 0),
            (stamp + "; other", 0),
        ]:
            self.assertEqual(transport._retry_after(raw), expected)

    def check_errors(self, server, session, url, trade):
        normal = dump(success(decision())[1])
        issues = [
            normal.replace('"choices":', '"choices":[],"choices":'),
            normal.replace('"content":', '"content":"' + PRIVATE + '","content":'),
            normal.replace('"content":', '"content":"' + PRIVATE + '","con\\u0074ent":'),
            normal.replace('"prompt_tokens":', '"prompt_tokens":1,"prompt_tokens":'),
            normal.replace('"usage":', '"other":NaN,"usage":'),
            normal.replace('"usage":', '"other":-Infinity,"usage":'),
            normal.replace('"usage":', '"other":1e999,"usage":'),
        ]
        for raw in issues:
            self.assertNotEqual(raw, normal)
            server.response = 200, raw.encode("utf-8")
            auth = providers._Config(
                "openai", "gpt-4o-mini", url, "memory", session, providers._Limits()
            )
            count = len(server.calls)
            r = market_inputs.generate(auth, "decide", trade, threading.Event())
            self.assertEqual(len(server.calls), count + 1)
            self.assertIn("模型响应格式", r.error)
            self.assertNotIn(PRIVATE, r.error)
            self.assertIsNone(r.answer)
            self.assertEqual(r.usage, {})
        for status, header, wait in (
            (429, "211", 211),
            (503, "60", 60),
            (401, "211", 0),
            (422, None, 0),
            (302, "60", 0),
            (429, SECRET, 0),
        ):
            auth = providers._Config(
                "openai", "gpt-4o-mini", url, "memory", session, providers._Limits()
            )
            server.response = status, dict(error=SECRET + PRIVATE)
            server.retry = header
            count = len(server.calls)
            r = market_inputs.generate(auth, "decide", trade, threading.Event())
            self.assertEqual(len(server.calls), count + 1)
            self.assertEqual((r.status, r.retry_after), (status, wait))
            self.assertIsNone(r.answer)
            self.assertEqual(r.usage, {})
            self.assertNotIn(SECRET, r.error)
            self.assertNotIn(PRIVATE, r.error)
        server.retry = None

    def test_loopback(self):
        with TemporaryDirectory() as tmp, HTTPServer((HOST, 0), Reply) as server:
            ctx, cert = temporary_server_cert(Path(tmp))
            server.socket = ctx.wrap_socket(server.socket, server_side=True)
            server.calls = []
            worker = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
            worker.start()
            try:
                self.check_protocol(server, cert)
            finally:
                server.shutdown()
                worker.join(5)
                self.assertFalse(worker.is_alive())

    def check_protocol(self, server, cert):
        t = at()
        rows, _ = decision_inputs.population(frame(t), t)
        for r in rows:
            r.update(industry="C", industryGap=0)
        groups = decision_inputs.chunks(rows, 600)
        scout = decision_inputs.scout_message(
            dict(day=str(t.date()), parts=len(groups), index=0), groups[0]
        )
        trade = packet(cloud_engine.new({}, {}, t), t)
        session = providers._Session()
        session.secret = SECRET
        url = f"https://{HOST}:{server.server_port}{PATH}"
        cfg = providers._Config("openai", "gpt-4o-mini", url, "memory", session, providers._Limits())

        def send(kind, data):
            return market_inputs.generate(cfg, kind, data, threading.Event())

        first_code = scout["rows"][0][0]
        server.response = success(
            dict(
                view="观察盘中振幅",
                picks=[
                    dict(code=first_code, why="当日成交与同行差值", basis=["amountYi", "industryGap"])
                ],
            )
        )
        self.assertIn("TLS", send("scout", scout).error)
        self.assertEqual(server.calls, [])
        with patch.dict(os.environ, {"SSL_CERT_FILE": cert}):
            reply = send("scout", scout)
            self.assertEqual(reply.error, "")
            self.assertEqual(reply.answer["picks"][0]["code"], first_code)
            self.assertEqual(reply.usage["cachedTokens"], 1024)
            self.assertNotIn(PRIVATE, dump(reply.usage))
            server.response = success(decision())
            reply = send("decide", trade)
            self.assertEqual(reply.error, "")
            self.assertEqual(reply.answer["orders"][0]["evidence"][0]["value"], 10)
            self.assertEqual(len(server.calls), 2)
            for (path, credential_ok, payload), kind, data in zip(
                server.calls, ("scout", "decide"), (scout, trade), strict=True
            ):
                self.assertEqual(path, PATH)
                self.assertTrue(credential_ok)
                self.assertNotIn(SECRET, dump(payload))
                self.assertNotIn(PRIVATE, dump(payload))
                self.assertEqual(
                    payload["response_format"]["json_schema"], decision_protocol.schema(cfg.model, kind)
                )
                shape = payload["response_format"]["json_schema"]["schema"]
                key = "picks" if kind == "scout" else "orders"
                fields = shape["properties"][key]["items"]["properties"]
                self.assertEqual("industryGap" in fields["basis"]["items"]["enum"], kind == "scout")
                self.assertEqual(payload["messages"][-1]["content"], dump(data))
                self.assertEqual(payload["max_completion_tokens"], 2048)
                self.assertFalse(payload["stream"])
            server.response = 429, dict(error=PRIVATE)
            reply = send("decide", trade)
            self.assertIn("HTTP 429", reply.error)
            self.assertIsNone(reply.answer)
            self.assertNotIn(PRIVATE, reply.error)
            self.assertEqual(reply.usage, {})
            server.response = success(decision(), "length")
            reply = send("decide", trade)
            self.assertIn("截断", reply.error)
            self.assertIsNone(reply.answer)
            self.assertEqual(reply.usage["inputTokens"], 12742)
            self.assertEqual(len(server.calls), 4)
            level = dict(
                code=trade["rows"][0]["code"],
                direction="above",
                price=10.21,
                why="上行后重新评估",
                basis=["price", "pct"],
            )
            server.response = success(decision(orders=[], levels=[level]))
            reply = send("decide", dict(trade, priceReview=True))
            self.assertEqual(reply.error, "")
            self.assertEqual(reply.answer["levels"][0]["evidence"][0]["value"], 10)
            payload = server.calls[4][2]
            self.assertEqual(
                payload["response_format"]["json_schema"],
                decision_protocol.schema(cfg.model, "decide", levels=True),
            )
            self.assertIn("观察价", payload["messages"][0]["content"])
            # A fresh isolated client per provider also verifies parameter separation over TLS.
            for provider, name, effort in (
                ("openai", "gpt-6-luna", "low"),
                ("openai", "gpt-6.3-astra", "low"),
                ("compatible", "gpt-6-luna", None),
            ):
                updated = providers._Config(provider, name, url, "memory", session, providers._Limits())
                reply = market_inputs.generate(
                    updated, "decide", dict(trade, priceReview=True), threading.Event(), limit=4096
                )
                self.assertEqual(reply.error, "")
                self.assertEqual(reply.answer["levels"][0]["code"], trade["rows"][0]["code"])
                request = server.calls[-1][2]
                self.assertEqual(request.get("reasoning_effort"), effort)
                self.assertEqual("response_format" in request, provider == "openai")
                self.assertEqual(
                    request["max_tokens" if provider != "openai" else "max_completion_tokens"], 4096
                )
            self.check_errors(server, session, url, trade)


if __name__ == "__main__":
    unittest.main()
