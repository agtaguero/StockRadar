"""A revocable, memory-only plan session shared by independently enabled AI features."""

import re
import secrets
import threading
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime

from . import responses662 as wire
from . import transport29, usage50

_PERMISSION = {"chatgpt.tokens.use.direct", "resource.invoke"}
_TOKEN = re.compile(r"[!-~]{1,65536}")
_RELOGIN = "ChatGPT 授权已失效，请重新登录"
_NO_PLAN = "已登录，尚未允许使用 ChatGPT 套餐，请在设置中开启"
_NO_MODEL = "此账号未列出所选模型，请刷新目录或重新选择"
_REVOKED = "已在本机断开。未能确认远端撤销，请前往 ChatGPT 设置断开应用"


def _scopes(data, default=""):
    text = data.get("scope", default)
    return frozenset(text.split()) if isinstance(text, str) else frozenset()


def _token(value):
    return isinstance(value, str) and bool(_TOKEN.fullmatch(value))


@dataclass(frozen=True, slots=True, repr=False)
class _Grant:
    access: str
    refresh: str
    scopes: frozenset
    renew: float
    expires: float
    epoch: float

    def __reduce_ex__(self, protocol):
        raise TypeError("订阅令牌不可序列化")


def _earliest(value):
    """Treat the optional service hint as an absolute time, including across suspend."""
    if value is None:
        return 0
    if isinstance(value, str):
        if value.isascii() and value.isdigit() and len(value) <= 13:
            value = int(value)
        else:
            try:
                stamp = datetime.fromisoformat(value)
                if stamp.tzinfo is not None:
                    value = stamp.timestamp()
            except (ValueError, OSError, OverflowError):
                pass
    if type(value) in (int, float) and 0 <= value < 10**13:
        return value / 1000 if value >= 10**12 else value
    raise ValueError("ChatGPT 刷新时间无效，请重新登录")


def _grant(data, old=None):
    scopes = _scopes(data, " ".join(old.scopes) if old else "")
    access = data.get("access_token")
    refresh = data.get("refresh_token")
    seconds = data.get("expires_in")
    if (
        not _token(access)
        or not _token(refresh)
        or not isinstance(data.get("token_type"), str)
        or data["token_type"].lower() != "bearer"
        or not _PERMISSION <= scopes
        or type(seconds) is not int
        or not 1 <= seconds <= 86400
    ):
        raise ValueError("未获得完整的 ChatGPT 套餐授权，请重新登录并确认权限")
    now, wall = time.monotonic(), time.time()
    earliest = _earliest(data.get("earliest_refresh_at"))
    wait = max(0, earliest - wall)
    renew = max(seconds - min(120, seconds / 4), wait)
    return _Grant(access, refresh, scopes, now + renew, now + seconds, wall - now)


def _catalog(data, grant):
    from .model29 import _KEY_LIKE, _MODEL

    items = data.get("models")
    if not isinstance(items, list):
        raise ValueError("没有收到 ChatGPT 模型目录，请稍后刷新")
    seen, options = set(), []
    for item in items:
        if not isinstance(item, dict) or item.get("visibility") != "list":
            continue
        slug, label = item.get("slug"), item.get("display_name")
        if (
            not isinstance(slug, str)
            or not 1 <= len(slug) <= 128
            or not _MODEL.fullmatch(slug)
            or _KEY_LIKE.search(slug)
            or slug in seen
            or grant.access in slug
            or grant.refresh in slug
        ):
            continue
        if (
            not isinstance(label, str)
            or not label.strip()
            or len(label) > 128
            or any(unicodedata.category(c).startswith("C") for c in label)
            or "sk-" in label.lower()
            or grant.access in label
            or grant.refresh in label
        ):
            label = slug
        seen.add(slug)
        options.append(dict(id=slug, label=label))
        if len(options) >= 150:
            break
    return tuple(options)


def revoke(client, refresh, cancel, route=None):
    if not refresh:
        return "已在本机断开"
    for n in range(2):
        if n and cancel.wait(0.6):
            break
        try:
            wire.request(
                "revoke",
                cancel,
                route=route,
                payload=dict(
                    token=refresh,
                    token_type_hint="refresh_token",
                    client_id=client,
                ),
            )
            return "已断开 ChatGPT 并撤销本次会话"
        except wire.PlanError as exc:
            if exc.status < 500:
                break
        except (OSError, RuntimeError, ValueError):
            pass
    return _REVOKED


class _Guard:
    def __init__(self, cancel, session):
        self.cancel = cancel
        self.session = session
        self.can_send = getattr(cancel, "can_send", None)

    def is_set(self):
        return self.cancel.is_set() or self.session.closed.is_set()


class Session:
    """A single verified account. Do not pass instances across the web channel."""

    def __init__(self, client, identity, tokens, *, route=None):
        self.route = route
        self.client, self.identity = client, identity
        self.key = ""
        self.id = secrets.token_hex(12)
        self.closed = threading.Event()
        self._lock = threading.Lock()
        self._rotate = threading.Lock()
        self._grant = _grant(tokens) if _PERMISSION <= _scopes(tokens) else None
        self._refresh = tokens.get("refresh_token", "") if _token(tokens.get("refresh_token")) else ""
        self.models = ()
        self.blocked = ""
        self.detail = ""
        self.diagnostic = ""
        self.usage = dict(calls=0, **usage50.counts())

    def __reduce_ex__(self, protocol):
        raise TypeError("订阅会话不可序列化")

    @property
    def granted(self):
        return self._grant is not None

    def status(self):
        with self._lock:
            return dict(
                active=self.key,
                systemProxy=self.route is not None,
                session=self.id,
                allowed=self.granted,
                models=list(self.models),
                problem=self.reason(),
                blocked=bool(self.blocked),
                diagnostic=self.diagnostic,
                usage=self.usage.copy(),
            )

    def reason(self, model=""):
        if self.closed.is_set():
            return _RELOGIN
        if self.blocked:
            return self.blocked
        if not self.granted:
            return _NO_PLAN
        if not self.models:
            return self.detail or "未找到可用的 ChatGPT 模型，请刷新目录"
        if model and not any(item["id"] == model for item in self.models):
            return _NO_MODEL
        return ""

    def reject(self, text):
        grant = self._grant
        return bool(grant and (grant.access in text or grant.refresh in text))

    def close(self):
        with self._lock:
            self.closed.set()
            refresh, self._refresh = self._refresh, ""
            self._grant = None
            self.models = ()
            return self.client, refresh

    def _fail(self, exc):
        with self._lock:
            self.diagnostic = " · ".join(s for s in (exc.code, exc.request_id) if s)
            if exc.code in wire.EXPIRED or exc.code == "invalid_client":
                self._grant, self._refresh = None, ""
                self.blocked = _RELOGIN
                self.models = ()
            elif (
                exc.code == wire.LIMIT
                or exc.status in (401, 403)
                or exc.code
                in (
                    "subscription_sharing_user_not_eligible",
                    "subscription_sharing_invalid_user",
                    "chatpass_v2_scope_not_authorized",
                    "chatpass_v2_invalid_authorization_context",
                )
            ):
                self.blocked = str(exc)

    def _current(self, cancel):
        # Serialize rotating refreshes. No GUI operation waits on this network lock.
        with self._rotate:
            before = self._grant
            if cancel.is_set() or not before:
                raise InterruptedError("ChatGPT 会话已停止")
            # Linux monotonic time may omit the interval spent suspended.
            now = max(time.monotonic(), time.time() - before.epoch)
            if now < before.renew:
                if now >= before.expires:
                    raise ValueError("ChatGPT 登录已到期，请稍后刷新或重新登录")
                return before
            data = wire.request(
                "exchange",
                cancel,
                route=self.route,
                payload=dict(
                    grant_type="refresh_token",
                    client_id=self.client,
                    refresh_token=before.refresh,
                    resource=wire.RESOURCE,
                ),
            )
            try:
                new = _grant(data, before)
            except ValueError:
                self.close()
                raise
            with self._lock:
                if not self.closed.is_set() and self._grant is before:
                    self._grant = new
                    self._refresh = new.refresh
                    return new
            raise InterruptedError("ChatGPT 会话已停止")

    def catalog(self, cancel):
        if not self.granted:
            raise ValueError(self.reason())
        guard = _Guard(cancel, self)
        try:
            grant = self._current(guard)
            rows = _catalog(wire.request("models", guard, token=grant.access, route=self.route), grant)
        except wire.PlanError as exc:
            self._fail(exc)
            raise
        with self._lock:
            if guard.is_set():
                raise InterruptedError("已取消刷新")
            self.models = rows
            self.detail = "" if rows else "当前账号没有列出可用模型，请检查工作区权限"
            self.blocked = self.diagnostic = ""

    def generate(self, model, messages, cancel, *, usage=None, **options):
        if problem := self.reason(model):
            raise ValueError(problem)
        guard = _Guard(cancel, self)
        attempted = False
        try:
            grant = self._current(guard)
            if problem := self.reason(model):
                raise ValueError(problem)
            if any(self.reject(m["content"]) for m in messages):
                raise ValueError("消息可能包含凭据，已停止发送")
            with self._lock:
                self.usage["calls"] += 1
                attempted = True
            data = wire.request(
                "response",
                guard,
                token=grant.access,
                payload=wire.payload(model, messages, **options),
                route=self.route,
            )
        except transport29.SendBlocked:
            # A deferred refresh has no inference attempt to undo.
            if attempted:
                with self._lock:
                    self.usage["calls"] -= 1
            raise
        except wire.PlanError as exc:
            self._fail(exc)
            raise
        if guard.is_set():
            raise InterruptedError("ChatGPT 会话已停止")
        measured = {}
        try:
            answer = wire.message(data, measured)
        finally:
            if usage is not None:
                usage.update(measured)
            with self._lock:
                usage50.record(self.usage, measured)
        if grant.access in answer["content"] or grant.refresh in answer["content"]:
            raise RuntimeError("已拦截可能包含认证信息的回答")
        if usage is not None and getattr(usage, "record_model", False):
            from .model29 import _KEY_LIKE, _MODEL

            name = data.get("model")
            if (
                isinstance(name, str)
                and len(name) <= 128
                and _MODEL.fullmatch(name)
                and not _KEY_LIKE.search(name)
                and grant.access not in name
                and grant.refresh not in name
            ):
                usage["model"] = name
        return answer


def authorize(attempt, cancel):
    client, identity, data = attempt.exchange(cancel)
    session = Session(client, identity, data, route=attempt.route)
    if session.granted:
        try:
            session.catalog(cancel)
        except InterruptedError:
            session.close()
            raise
        except (ValueError, RuntimeError) as exc:
            session.detail = str(exc)[:200]
    return session
