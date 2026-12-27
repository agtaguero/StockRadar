"""Explicit, session-scoped system routing for the two ChatGPT plan origins."""

import re
import sys
from dataclasses import dataclass
from http.client import HTTPSConnection
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass, proxy_bypass_environment

from radar.ai import transport as transport29

_HOSTS = ("auth.openai.com", "api.openai.com")
_MISSING = "系统未配置 HTTPS 代理。请检查系统设置，或取消勾选后使用直连"
_BAD = "仅支持无需账号密码的静态 HTTP CONNECT 代理，请检查系统的 HTTPS 代理设置"
_BYPASS = "系统已为 OpenAI 设置代理例外。请核对系统设置或取消勾选后直连"


@dataclass(frozen=True, slots=True, repr=False)
class _Tunnel:
    host: str
    port: int

    def __reduce_ex__(self, protocol):
        raise TypeError("订阅线路仅限本次连接")

    def https(self, url, context):
        if url.scheme != "https" or url.hostname not in _HOSTS or url.port not in (None, 443):
            raise transport29._Failure("订阅连接仅支持 OpenAI 官方服务")
        # Windows proxy exceptions can depend on DNS. Check on the bounded network
        # thread, never in a GUI handler. Do not change routes on a bypass.
        if sys.platform == "win32" and proxy_bypass(url.hostname):
            raise transport29._Failure(_BYPASS)
        conn = HTTPSConnection(self.host, self.port, timeout=8, context=context)
        # CONNECT has no user credentials. HTTPSConnection wraps the tunnel with
        # the original server name, so certificate and host validation still apply.
        conn.set_tunnel(url.hostname, 443)
        return conn


def select(enabled=False):
    """Only the local OS may supply the route. No URL crosses the web channel."""
    if type(enabled) is not bool:
        raise ValueError("请确认本次 ChatGPT 连接方式")
    if not enabled:
        return None
    try:
        settings = getproxies()
        raw = settings.get("https")
        if not raw:
            raise LookupError
        if not isinstance(raw, str) or not re.fullmatch(r"[!-~]{1,300}", raw):
            raise ValueError
        url = urlsplit(raw if "://" in raw else "http://" + raw)
        host = url.hostname or ""
        authority = f"[{host}]" if host == "::1" else host
        if url.port is not None:
            authority += f":{url.port}"
        if (
            url.scheme != "http"
            or url.netloc.lower() != authority
            or url.port == 0
            or len(host) > 253
            or (host != "::1" and not transport29._HOST.fullmatch(host))
            or url.path not in ("", "/")
            or any(c in raw for c in "@?#%\\")
        ):
            raise ValueError
        excluded = any(proxy_bypass_environment(h + ":443", settings) for h in _HOSTS)
    except LookupError:
        raise ValueError(_MISSING) from None
    except (OSError, TypeError, ValueError, AttributeError):
        raise ValueError(_BAD) from None
    if excluded:
        raise ValueError(_BYPASS)
    return _Tunnel(host, url.port or 80)
