"""One direct Chat Completions request. No redirects, proxies, retries or error bodies."""

import json
import re
import socket
import ssl
import threading
import time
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


def _read(conn):
    with conn.getresponse() as response:
        status = response.status
        if 300 <= status < 400:
            raise _Failure("已拒绝重定向。请核对最终 API 地址")
        if status != 200:
            reason = {
                400: "请核对模型和 Chat Completions 参数支持情况",
                401: "请检查此服务的 API 密钥",
                403: "请核对密钥权限与模型可用区域",
                404: "请核对模型名称和 API 地址",
                429: "请求频繁或额度不足，请稍后再试",
            }.get(status, "服务暂时不可用，请稍后重试")
            raise _Failure(f"模型服务返回 HTTP {status}，{reason}")
        raw = response.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES or response.length:
            raise _Failure("模型响应过大或不完整，请缩短输入后重试")
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError, OverflowError):
        raise _Failure("模型响应格式错误，请核对 API 地址与协议") from None


def _post(url, secret, body, stop, result, finished):
    # DNS lookup can block beyond socket timeouts. After a late connection, never send.
    conn = None
    try:
        if url.scheme == "https":
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.load_default_certs()
            conn = HTTPSConnection(url.hostname, url.port, timeout=8, context=context)
        else:
            conn = HTTPConnection(url.hostname, url.port, timeout=4)
        conn.set_debuglevel(0)
        conn.connect()
        sock = result["socket"] = conn.sock
        sock.settimeout(_TIMEOUT)
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Connection": "close",
        }
        if secret:
            headers["Authorization"] = "Bearer " + secret
        if stop():
            return
        conn.request("POST", url.path, body, headers)
        result["data"] = _read(conn)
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
    result, finished = {}, threading.Event()
    deadline = time.monotonic() + _TIMEOUT

    def stop():
        return cancel.is_set() or time.monotonic() >= deadline

    if cancel.is_set():
        raise InterruptedError("已取消模型请求")
    worker = threading.Thread(
        target=_post, args=(urlsplit(address), secret, body, stop, result, finished), daemon=True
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
    if "error" in result:
        raise RuntimeError(result["error"])
    return result["data"]
