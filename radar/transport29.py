"""One bounded request. Direct by default, no redirects or automatic retries."""

import json
import math
import re
import socket
import ssl
import threading
import time
from email.utils import parsedate_to_datetime
from http.client import HTTPConnection, HTTPSConnection
from urllib.parse import urlsplit

_TIMEOUT = 90
_MAX_BYTES = 1024 * 1024
_TIMEOUT_MESSAGE = "模型响应超时，已停止等待。请检查网络或更换模型"
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_PATH = re.compile(r"(?:/[a-zA-Z0-9_-][a-zA-Z0-9._~-]*)*")
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def endpoint(raw):
    """Return canonical URL and whether its literal destination is loopback."""
    invalid = "请填写 API 基础地址或完整对话地址，不能含密钥、用户信息、查询参数或片段"
    if (
        not isinstance(raw, str)
        or len(raw) > 320
        or not re.fullmatch(r"[\x21-\x7e]+", raw)
        or any(c in raw for c in "@#?%\\")
        or re.search(r"sk-[A-Za-z0-9_-]{6,}", raw, re.I)
    ):
        raise ValueError(invalid)
    try:
        url = urlsplit(raw)
        host, port = url.hostname or "", url.port
    except ValueError:
        raise ValueError(invalid) from None
    authority = f"[{host}]" if host == "::1" else host
    if port is not None:
        authority += f":{port}"
    local = host in _LOOPBACK
    if (
        url.netloc.lower() != authority
        or port == 0
        or len(host) > 253
        or (host != "::1" and not _HOST.fullmatch(host))
    ):
        raise ValueError(invalid)
    if url.scheme != "https" and not (local and url.scheme == "http"):
        raise ValueError("兼容 API 仅允许 HTTPS。本机可用 http://127.0.0.1:端口/v1")
    path = url.path.rstrip("/")
    if not _PATH.fullmatch(path):
        raise ValueError(invalid)
    if not path.endswith("/chat/completions"):
        path = (path or "/v1") + "/chat/completions"
    if host == "localhost":
        authority = authority.replace("localhost", "127.0.0.1")
    result = f"{url.scheme}://{authority}{path}"
    if len(result) > 320:
        raise ValueError(invalid)
    return result, local


class _Failure(Exception):
    """Only internally authored messages may cross the transport boundary."""


class SendBlocked(RuntimeError):
    """The final permission check stopped a request before any HTTP bytes were sent."""


class ServiceError(RuntimeError):
    """Safe status and bounded delay. No remote text, cookies or credentials."""

    def __init__(self, status, message, delay=0):
        super().__init__(message)
        self.status = status
        self.delay = delay


class DocumentError(ValueError):
    """Local explanation of a duplicate field or a non-finite JSON number."""


def _retry_after(value):
    if not isinstance(value, str) or len(value) > 64:
        return 0
    value = value.strip()
    if re.fullmatch(r"[0-9]+", value):
        return min(86400, int(value))
    if not re.fullmatch(
        r"[A-Za-z]{3}, [0-9]{2} [A-Za-z]{3} [0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2} GMT", value
    ):
        return 0
    try:
        seconds = parsedate_to_datetime(value).timestamp() - time.time()
        return max(0, min(86400, math.ceil(seconds)))
    except (TypeError, ValueError, OverflowError, OSError):
        return 0


def strict_json(text):
    """Reject ambiguous fields and non-JSON numbers in both layers of a model response."""

    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise DocumentError("JSON 中有重复字段")
        return obj

    def finite(s):
        value = float(s)
        if not math.isfinite(value):
            raise DocumentError("JSON 中有无效数字")
        return value

    return json.loads(text, object_pairs_hook=unique, parse_float=finite, parse_constant=finite)


def _read(conn):
    with conn.getresponse() as response:
        status = response.status
        if 300 <= status < 400:
            raise ServiceError(status, "已拒绝重定向。请核对最终 API 地址")
        if status != 200:
            reason = {
                400: "请核对模型和 Chat Completions 参数支持情况",
                401: "请检查此服务的 API 密钥",
                403: "请核对密钥权限与模型可用区域",
                404: "请核对模型名称和 API 地址",
                405: "请核对接口路径及是否支持 POST",
                413: "请求过大，请缩小批次或检查服务端上限",
                415: "服务不接受 JSON 请求，请核对 API 地址",
                422: "请检查模型参数、消息长度及输出格式",
                429: "请求频繁或额度不足，请稍后再试",
            }.get(status, "服务暂时不可用，请稍后重试")
            delay = _retry_after(response.getheader("Retry-After")) if status in (429, 503) else 0
            raise ServiceError(status, f"模型服务返回 HTTP {status}，{reason}", delay)
        raw = response.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES or response.length:
            raise _Failure("模型响应过大或不完整，请缩短输入后重试")
    try:
        return strict_json(raw.decode("utf-8"))
    except DocumentError as exc:
        raise _Failure("模型响应格式错误，" + str(exc)) from None
    except (ValueError, RecursionError, OverflowError):
        raise _Failure("模型响应格式错误，请核对 API 地址与协议") from None


def _send(url, secret, body, stop, result, finished, reader, timeout, form, stream, route):
    # DNS lookup can block beyond socket timeouts. After a late connection, never send.
    conn = None
    try:
        if url.scheme == "https":
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.load_default_certs()
            conn = (
                route.https(url, context)
                if route is not None
                else HTTPSConnection(url.hostname, url.port, timeout=8, context=context)
            )
        else:
            conn = HTTPConnection(url.hostname, url.port, timeout=4)
        conn.set_debuglevel(0)
        conn.connect()
        sock = result["socket"] = conn.sock
        sock.settimeout(timeout)
        headers = {
            "Accept": "text/event-stream" if stream else "application/json",
            "Connection": "close",
        }
        if body is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
        if secret:
            headers["Authorization"] = "Bearer " + secret
        if stop():
            return
        conn.request("GET" if body is None else "POST", url.path, body, headers)
        result["data"] = reader(conn)
    except ServiceError as exc:
        result["service"] = exc.with_traceback(None)
    except _Failure as exc:
        result["error"] = str(exc)
    except ssl.SSLError:
        result["error"] = "TLS 证书或安全连接校验失败，请检查地址、系统时间与受信证书"
    except TimeoutError:
        result["error"] = _TIMEOUT_MESSAGE
    except Exception:
        # HTTP parser, socket and TLS exceptions may contain untrusted text.
        result["error"] = "模型连接失败，请检查服务地址、网络和服务状态"
    finally:
        if conn:
            conn.close()
        finished.set()


def chat(address, secret, payload, cancel):
    canonical, _ = endpoint(address)
    if canonical != address:
        raise ValueError("API 地址已变化，请重新确认")
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
    return request(urlsplit(address), secret, body, cancel, reader=_read)


def request(url, secret, body, cancel, *, reader, timeout=None, form=False, stream=False, route=None):
    """Internal adapter. The caller validates the destination and sanitizes all remote errors."""
    timeout = _TIMEOUT if timeout is None else timeout
    result, finished = {}, threading.Event()
    deadline = time.monotonic() + timeout

    def stop():
        return cancel.is_set() or time.monotonic() >= deadline

    def blocked():
        # A delayed DNS or TLS connection may have used up the authorized time slot.
        # This guard runs immediately before POST, not while awaiting a sent reply.
        if stop():
            return True
        can_send = getattr(cancel, "can_send", None)
        if can_send is not None and not can_send():
            result["blocked"] = True
            return True
        return False

    if cancel.is_set():
        raise InterruptedError("已取消模型请求")
    worker = threading.Thread(
        target=_send,
        args=(url, secret, body, blocked, result, finished, reader, timeout, form, stream, route),
        daemon=True,
    )
    worker.start()
    while not finished.wait(0.05):
        if stop():
            sock = result.get("socket")
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            break
    if cancel.is_set():
        raise InterruptedError("已取消模型请求")
    if time.monotonic() >= deadline:
        raise RuntimeError(_TIMEOUT_MESSAGE)
    if "blocked" in result:
        raise SendBlocked("交易时段已变化，未发送请求")
    if "service" in result:
        raise result["service"] from None
    if "error" in result:
        raise RuntimeError(result["error"])
    return result["data"]
