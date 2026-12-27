"""Browser sign-in for this desktop installation. The web view never receives a URL or token."""

import base64
import hashlib
import json
import re
import secrets
import selectors
import socket
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from radar.ai import chatgpt_responses, transport
from radar.base import host as system_host

DYNAMIC = "dynamic_agent_client"
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
FILE = ".chatgpt-device.json"
_CLIENT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._~-]{1,199}")
_CALLBACK = "/auth/callback"
_BAD = "未能核对 ChatGPT 授权，请重新登录"
_DEVICE = "本机 ChatGPT 登记无法读取或保存，请检查本机目录和文件权限"
_WAIT = 300


def _client(value):
    return isinstance(value, str) and value != DYNAMIC and bool(_CLIENT.fullmatch(value))


def _valid(item):
    return (
        isinstance(item, dict)
        and set(item) == {"client", "identity", "id", "welcomed"}
        and _client(item["client"])
        and re.fullmatch(r"[a-f0-9]{64}", item["identity"])
        and re.fullmatch(r"[a-f0-9]{16}", item["id"])
        and type(item["welcomed"]) is bool
    )


class Device:
    """Local account bindings only. Persist the installation ID before launching the browser."""

    def __init__(self, home):
        self.path = Path(home) / FILE
        self.data = None

    def load(self, *, create=False):
        if self.data is not None:
            return self.data
        try:
            system_host.owned(self.path.parent, directory=True)
            try:
                info = system_host.owned(self.path)
            except FileNotFoundError:
                if not create:
                    return dict(accounts=[])
                self._save(dict(host=uuid.uuid4().urn, accounts=[]))
                return self.data
            if info.st_size > 65536 or not system_host.safe(self.path, info, private=True):
                raise ValueError
            with system_host.reader(self.path) as f:
                data = transport.strict_json(f.read(65537).decode("utf-8"))
            accounts = data["accounts"]
            if (
                set(data) != {"accounts", "host"}
                or uuid.UUID(data["host"]).urn != data["host"]
                or not isinstance(accounts, list)
                or len(accounts) > 100
                or not all(_valid(item) for item in accounts)
                or len({item["id"] for item in accounts}) != len(accounts)
                or len({item["client"] for item in accounts}) != len(accounts)
            ):
                raise ValueError
            self.data = data
            return data
        except (OSError, ValueError, TypeError, KeyError, RecursionError, AttributeError):
            raise ValueError(_DEVICE) from None

    def _save(self, data):
        try:
            system_host.write_private(self.path, json.dumps(data).encode("ascii"))
        except (OSError, ValueError):
            raise ValueError(_DEVICE) from None
        self.data = data

    def options(self):
        return [
            dict(id=a["id"], label=f"账号 {i} · {a['id'][:4].upper()}")
            for i, a in enumerate(self.load()["accounts"], 1)
        ]

    def account(self, key):
        for item in self.load()["accounts"]:
            if item["id"] == key:
                return item
        raise ValueError("请重新选择本机已登记的账号，或添加账号")

    def bind(self, client, identity, granted):
        data = self.load(create=True)
        accounts = data["accounts"].copy()
        index = next((n for n, item in enumerate(accounts) if item["client"] == client), len(accounts))
        if index == len(accounts):
            if index >= 100:
                raise ValueError("本机登记数量已达上限，请选择已有账号")
            accounts.append(
                dict(client=client, identity=identity, id=secrets.token_hex(8), welcomed=False)
            )
        item = accounts[index].copy()
        if item["identity"] != identity or not _valid(item):
            raise ValueError("ChatGPT 账号与原登记不一致，未切换账号")
        welcome = granted and not item["welcomed"]
        item["welcomed"] |= welcome
        accounts[index] = item
        if accounts != data["accounts"]:
            self._save(dict(data, accounts=accounts))
        return item["id"], welcome


def _encode(value):
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _decode(value):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _public_key(key):
    from cryptography.hazmat.primitives.asymmetric import rsa

    if key["kty"] != "RSA" or key.get("use", "sig") != "sig" or key.get("alg", "RS256") != "RS256":
        raise ValueError
    if any(not isinstance(key[k], str) or not 1 <= len(key[k]) <= 1500 for k in ("e", "n")):
        raise ValueError
    e, n = (int.from_bytes(_decode(key[name]), "big") for name in ("e", "n"))
    if not 2048 <= n.bit_length() <= 8192:
        raise ValueError
    return rsa.RSAPublicNumbers(e, n).public_key()


def check_network(cancel, route):
    """Check only public issuer metadata. Never submit a code, grant or prompt."""
    if cancel.is_set():
        raise InterruptedError
    label = "系统代理" if route else "直连"
    try:
        keys = chatgpt_responses.request("keys", cancel, route=route)
    except InterruptedError:
        raise
    except (ValueError, RuntimeError, OSError):
        raise ValueError(f"{label}未能读取 OpenAI 身份公钥，请核对网络、系统时间和证书") from None
    for key in keys["keys"] if isinstance(keys.get("keys"), list) else ():
        if isinstance(key, dict) and isinstance(key.get("kid"), str) and key["kid"]:
            try:
                _public_key(key)
            except (TypeError, KeyError, ValueError, OverflowError):
                continue
            return f"{label}可读取 OpenAI 身份公钥。账号权限和模型可用性需登录后确认。"
    raise ValueError("未取得可用的 OpenAI 身份公钥，请稍后重试")


def identity(raw, keys, client, nonce):
    """Verify the ID token with the issuer's fixed JWKS. Never use a URL from the token."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    try:
        if not isinstance(raw, str) or len(raw) > 65536:
            raise ValueError
        head, body, signature = raw.split(".")
        h = transport.strict_json(_decode(head).decode())
        if (
            h["alg"] != "RS256"
            or not isinstance(h["kid"], str)
            or not h["kid"]
            or "crit" in h
            or not isinstance(keys["keys"], list)
        ):
            raise ValueError
        (key,) = [k for k in keys["keys"] if k.get("kid") == h["kid"]]
        public = _public_key(key)
        public.verify(
            _decode(signature), (head + "." + body).encode("ascii"), padding.PKCS1v15(), hashes.SHA256()
        )
        claims = transport.strict_json(_decode(body).decode("utf-8"))
        aud = claims["aud"]
        aud = [aud] if isinstance(aud, str) else aud
        now = time.time()
        subject = claims["sub"]
        if (
            claims["iss"] != chatgpt_responses.ISSUER
            or not isinstance(aud, list)
            or client not in aud
            or claims.get("azp", client if len(aud) == 1 else None) != client
            or type(claims["exp"]) is not int
            or claims["exp"] <= now
            or type(claims.get("nbf", 0)) is not int
            or claims.get("nbf", 0) > now + 30
            or type(claims.get("iat", 0)) is not int
            or claims.get("iat", 0) > now + 60
            or not secrets.compare_digest(claims["nonce"], nonce)
            or not isinstance(subject, str)
            or not 1 <= len(subject) <= 1024
        ):
            raise ValueError
        return hashlib.sha256((client + "\0" + subject).encode()).hexdigest()
    except (
        InvalidSignature,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        raise ValueError("无法验证 ChatGPT 身份，请检查系统时间并重新登录") from None


def _reply(conn, success):
    # Plain, fixed pages without any request content, external resources or HTTP logging.
    text = (
        "已收到浏览器授权。请返回观潮查看验证结果，可以关闭此页面。"
        if success
        else "本次授权未完成。请返回观潮查看详情。"
    )
    body = (
        '<!doctype html><html lang="zh"><meta charset="utf-8"><title>观潮 StockRadar</title>'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<style>body{margin:14vh auto;padding:1.8rem;max-width:32rem;font:18px/1.7 system-ui;"
        "color:#cbd9ee;background:#0b1526}h1{color:white;font-size:23px}</style>"
        f"<h1>观潮 · StockRadar</h1><p>{text}</p></html>"
    ).encode("utf-8")
    header = (
        "HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
        "Cache-Control: no-store\r\nReferrer-Policy: no-referrer\r\n"
        "Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'\r\n"
        f"Connection: close\r\nContent-Length: {len(body)}\r\n\r\n"
    )
    try:
        conn.settimeout(0.25)
        conn.sendall(header.encode("ascii") + body)
    except OSError:
        pass


class Attempt:
    def __init__(self, device, key="", *, consent=False, route=None):
        self.route = route
        self.account = device.account(key) if key else None
        host = device.load(create=True)["host"]
        self.state = secrets.token_urlsafe(32)
        self.nonce = secrets.token_urlsafe(32)
        self.verifier = secrets.token_urlsafe(48)
        self.deadline = time.monotonic() + _WAIT
        try:
            self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        except OSError:
            raise ValueError("无法创建本机登录回调，请检查应用的本地网络权限") from None
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            self.listener.bind(("127.0.0.1", 0))
            self.listener.listen(8)
            self.listener.setblocking(False)
        except OSError:
            self.close()
            raise ValueError("无法启动本机登录回调，请检查本机回环网络是否可用") from None
        self.host = f"127.0.0.1:{self.listener.getsockname()[1]}"
        self.redirect = f"http://{self.host}{_CALLBACK}"
        params = dict(
            client_id=self.account["client"] if key else DYNAMIC,
            ext_agent_host_id=host,
            response_type="code",
            redirect_uri=self.redirect,
            scope=SCOPES,
            resource=chatgpt_responses.RESOURCE,
            state=self.state,
            nonce=self.nonce,
            code_challenge_method="S256",
            code_challenge=_encode(hashlib.sha256(self.verifier.encode()).digest()),
        )
        if not key:
            params["agent_name_hint"] = "StockRadar"
        elif consent:
            params["prompt"] = "consent"
        self.url = chatgpt_responses.AUTHORIZE + "?" + urlencode(params)

    def __reduce_ex__(self, protocol):
        raise TypeError("登录仅限本机内存使用")

    def close(self):
        self.listener.close()

    def _callback(self, head):
        try:
            lines = head.decode("ascii").split("\r\n")
            method, uri, version = lines[0].split(" ")
            hosts = [h.split(":", 1)[1].strip() for h in lines[1:] if h.lower().startswith("host:")]
            url = urlsplit(uri)
            if (
                method != "GET"
                or version not in ("HTTP/1.1", "HTTP/1.0")
                or hosts != [self.host]
                or url.scheme
                or url.netloc
                or url.path != _CALLBACK
                or url.fragment
            ):
                return None
            params = parse_qs(url.query, keep_blank_values=True, max_num_fields=24)
            if any(len(v) != 1 for v in params.values()):
                return None
            values = {k: v[0] for k, v in params.items()}
            if not secrets.compare_digest(values.get("state", ""), self.state):
                return None
        except (TypeError, ValueError):
            return None
        if "error" in values:
            raise ValueError("未获得 ChatGPT 授权，已停止登录")
        client = values.get("client_id", self.account["client"] if self.account else "")
        code = values.get("code", "")
        if (
            not _client(client)
            or (self.account and self.account["client"] != client)
            or not re.fullmatch(r"[!-~]{1,8192}", code)
        ):
            raise ValueError(_BAD)
        return client, code

    def _listen(self, cancel):
        # Some browsers open idle sockets first. A preconnection must not block the actual callback.
        with selectors.DefaultSelector() as mux:
            mux.register(self.listener, selectors.EVENT_READ)
            pending = {}
            try:
                while time.monotonic() < self.deadline and not cancel.is_set():
                    for key, _ in mux.select(0.1):
                        conn = key.fileobj
                        if conn is self.listener:
                            try:
                                peer, addr = conn.accept()
                            except BlockingIOError:
                                continue
                            if addr[0] != "127.0.0.1" or len(pending) >= 16:
                                peer.close()
                                continue
                            peer.setblocking(False)
                            pending[peer] = (time.monotonic(), bytearray())
                            mux.register(peer, selectors.EVENT_READ)
                            continue
                        buf = pending[conn][1]
                        try:
                            raw = conn.recv(8192)
                        except BlockingIOError:
                            continue
                        except OSError:
                            raw = b""
                        buf.extend(raw)
                        if raw and len(buf) <= 16384:
                            if b"\r\n\r\n" not in buf:
                                continue
                            try:
                                result = self._callback(bytes(buf).split(b"\r\n\r\n", 1)[0])
                            except ValueError:
                                _reply(conn, False)
                                raise
                            if result:
                                _reply(conn, True)
                                return result
                        mux.unregister(conn)
                        pending.pop(conn)
                        conn.close()
                    for conn, (opened, _) in tuple(pending.items()):
                        if time.monotonic() - opened > 3:
                            mux.unregister(conn)
                            pending.pop(conn)
                            conn.close()
            finally:
                for conn in pending:
                    conn.close()
        if cancel.is_set():
            raise InterruptedError("已取消登录")
        raise ValueError("等待浏览器授权超时，请重新登录")

    def exchange(self, cancel):
        try:
            client, code = self._listen(cancel)
        except InterruptedError:
            raise
        except OSError:
            raise ValueError("本机登录回调中断，请重试") from None
        finally:
            self.close()
        data = chatgpt_responses.request(
            "exchange",
            cancel,
            route=self.route,
            payload=dict(
                grant_type="authorization_code",
                client_id=client,
                code=code,
                code_verifier=self.verifier,
                redirect_uri=self.redirect,
                resource=chatgpt_responses.RESOURCE,
            ),
        )
        keys = chatgpt_responses.request("keys", cancel, route=self.route)
        subject = identity(data.get("id_token"), keys, client, self.nonce)
        if self.account and self.account["identity"] != subject:
            raise ValueError("ChatGPT 账号不匹配，请重新选择相应账号")
        return client, subject, data
