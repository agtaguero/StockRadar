"""A local, temporary identity issuer and HTTP fixture. No login or external network access."""

import io
import json
import threading
import time
from http.client import HTTPConnection, HTTPSConnection
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urlsplit

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from radar.ai import chatgpt_responses as wire
from radar.ai import chatgpt_session as sub
from radar.ai import chatgpt_signin

MODEL = "gpt-6.2-sol"
CLIENT = "client_test_662"
ACCESS = "fixture-access-only"
REFRESH = "fixture-renew-only"
CATALOG = {
    "models": [
        dict(slug="hidden", display_name="隐藏", visibility="hide"),
        dict(slug=MODEL, display_name="测试推理", visibility="list"),
        dict(slug="other-sample", display_name="测试模型", visibility="list"),
        dict(slug=MODEL, display_name="重复", visibility="list"),
        dict(slug="<img>", display_name="错误", visibility="list"),
    ]
}


def tokens(**changes):
    return dict(
        dict(
            token_type="Bearer",
            access_token=ACCESS,
            refresh_token=REFRESH,
            expires_in=3600,
            scope=chatgpt_signin.SCOPES,
        ),
        **changes,
    )


def connected():
    plan = sub.Session(CLIENT, "f" * 64, tokens())
    plan.models = sub._catalog(CATALOG, plan._grant)
    plan.key = "f" * 16
    return plan


def _int(value):
    return chatgpt_signin._encode(value.to_bytes((value.bit_length() + 7) // 8, "big"))


class Issuer:
    def __init__(self):
        self.private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        key = self.private.public_key().public_numbers()
        self.keys = dict(keys=[dict(kty="RSA", kid="test", n=_int(key.n), e=_int(key.e), use="sig")])

    def sign(self, value, **changes):
        claims = dict(
            dict(
                sub="fixture-person",
                email="fixture@invalid.test",
                aud=CLIENT,
                exp=int(time.time()) + 300,
                nonce=value,
                iss=wire.ISSUER,
            ),
            **changes,
        )
        payload = ".".join(
            chatgpt_signin._encode(json.dumps(part).encode())
            for part in (dict(alg="RS256", kid="test"), claims)
        )
        sig = self.private.sign(payload.encode(), padding.PKCS1v15(), hashes.SHA256())
        return payload + "." + chatgpt_signin._encode(sig)


def callback(url, **params):
    values = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    target = urlsplit(values["redirect_uri"])
    assert target.hostname == "127.0.0.1" and target.scheme == "http"
    query = dict(dict(code="fixture-grant", client_id=CLIENT, state=values["state"]), **params)
    conn = HTTPConnection(target.hostname, target.port, timeout=4)
    try:
        conn.request("GET", target.path + "?" + urlencode(query))
        return conn.getresponse().read()
    finally:
        conn.close()


def complete(text="连接正常", **changes):
    return dict(
        dict(
            status="completed",
            model=MODEL,
            output=[
                dict(type="reasoning", summary=[]),
                dict(type="message", role="assistant", content=[dict(type="output_text", text=text)]),
            ],
            usage=dict(
                input_tokens=14,
                output_tokens=5,
                total_tokens=19,
                input_tokens_details=dict(cached_tokens=7),
            ),
        ),
        **changes,
    )


def event(kind, value):
    return (
        "event: " + kind + "\r\ndata: " + json.dumps(dict(type=kind, response=value)) + "\r\n\r\n"
    ).encode()


def stream(text="连接正常", **changes):
    return (
        b': ignored\r\n\r\ndata: {"type":"response.output_text.delta","delta":"UNTRUSTED"}\r\n\r\n'
        + event("response.completed", complete(text, **changes))
    )


def http(value, status=200, *, headers=""):
    binary = isinstance(value, bytes)
    body = value if binary else json.dumps(value).encode()
    mime = "text/event-stream" if binary else "application/json"
    return (
        f"HTTP/1.1 {status} Test\r\nContent-Length: {len(body)}\r\nContent-Type: {mime}; charset=utf-8\r\n"
        f"{headers}\r\n"
    ).encode() + body


class Routes:
    def __init__(self):
        self.sent = []
        self.replies = []
        self.lock = threading.Lock()
        self.hook = None

    def stub(self):
        router = self

        def connect(conn):
            sock = conn.sock = Mock()
            buf = bytearray()
            with router.lock:
                router.sent.append((conn.host, buf))
            sock.sendall.side_effect = buf.extend

            def makefile(*a, **kw):
                if router.hook:
                    return io.BytesIO(router.hook(conn.host, bytes(buf)))
                with router.lock:
                    return io.BytesIO(router.replies.pop(0))

            sock.makefile.side_effect = makefile

        return patch.object(HTTPSConnection, "connect", connect)

    def packet(self, index):
        host, raw = self.sent[index]
        h, body = bytes(raw).split(b"\r\n\r\n", 1)
        headers = h.decode("ascii").split("\r\n")
        if b"application/x-www-form-urlencoded" in h:
            value = {k: v[0] for k, v in parse_qs(body.decode()).items()}
        else:
            value = json.loads(body) if body else None
        return host, headers, value


def historical(host, raw):
    from radar.ai import anonymous_protocol

    assert host == "api.openai.com"
    body = json.loads(raw.split(b"\r\n\r\n", 1)[1])
    assert "tools" not in body and body["store"] is False
    assert body["text"]["format"] == {"type": "json_object"}
    params = json.loads(body["input"][0]["content"])
    return http(stream(anonymous_protocol.demo_reply(params)))
