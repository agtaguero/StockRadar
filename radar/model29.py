"""Model settings and one-shot connection tests. No network access on load, save or preview."""

import ipaddress
import math
import os
import re
import secrets
import threading
import time
import unicodedata
from collections import deque
from dataclasses import dataclass
from urllib.parse import urlsplit

from . import access662, local20, modelprofile50, responses662, timing, transport29

JOB = "modelTest29"
PAPER_JOB = "paperModelTest50"
JOBS = {JOB, PAPER_JOB} | access662.JOBS
OPERATIONS = {
    access662.OP,
    "model29",
    "saveModel29",
    "clearModelKey29",
    "previewModelTest29",
    "testModel29",
    "stopModelTest29",
}
# URL and environment variable are bound to the provider, never caller-controlled for presets.
_PROVIDERS = {
    "ollama": ("Ollama", "qwen3:8b", "http://127.0.0.1:11434/api/chat", ""),
    "chatgpt": ("ChatGPT 订阅", "", responses662.ENDPOINT, ""),
    "deepseek": (
        "DeepSeek",
        "deepseek-chat",
        "https://api.deepseek.com/chat/completions",
        "DEEPSEEK_API_KEY",
    ),
    "qwen": (
        "通义千问",
        "qwen-plus",
        "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        "DASHSCOPE_API_KEY",
    ),
    "openai": (
        "OpenAI",
        modelprofile50.DEFAULT,
        "https://api.openai.com/v1/chat/completions",
        "OPENAI_API_KEY",
    ),
    "compatible": ("其他兼容 API", "", "", "STOCKRADAR_COMPAT_API_KEY"),
}
_TEST_SYSTEM = "这是一次连接测试，请用简体中文简短回答。"
_TEST_USER = "请只回复“连接正常”。"
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:+-]*(?:/[A-Za-z0-9][A-Za-z0-9._:+-]*)*")
_KEY = re.compile(r"[!-~]{1,1024}")
_KEY_LIKE = re.compile(r"(?:^|/)sk-[a-z0-9_-]{6,}", re.I)


def setup(db):
    db = getattr(db, "connection", db)
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS model_settings29(
            id INTEGER PRIMARY KEY CHECK(id=1), provider TEXT NOT NULL, model TEXT NOT NULL,
            endpoint TEXT NOT NULL, auth TEXT NOT NULL, local_enabled INTEGER NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS paper_model50(
            id INTEGER PRIMARY KEY CHECK(id=1), provider TEXT NOT NULL, model TEXT NOT NULL,
            endpoint TEXT NOT NULL, auth TEXT NOT NULL CHECK(auth IN ('memory','env')))""")


def _settings(provider, model, address, auth):
    if not isinstance(provider, str) or provider not in _PROVIDERS:
        raise ValueError("请选择支持的模型服务")
    if (
        not isinstance(model, str)
        or len(model) > 128
        or not _MODEL.fullmatch(model)
        or _KEY_LIKE.search(model)
    ):
        raise ValueError("请填写正确的模型名称，勿在名称中输入密钥或地址")
    local = provider == "ollama"
    if provider == "compatible":
        address, local = transport29.endpoint(address)
    elif address != _PROVIDERS[provider][2]:
        raise ValueError("预设服务地址不可修改，请改用其他兼容 API")
    if provider == "ollama":
        if not local20._valid_name(model) or auth != "none":
            raise ValueError("Ollama 仅支持本机非云端模型，无需密钥")
    elif provider == "chatgpt" and auth != "memory":
        raise ValueError("ChatGPT 订阅仅支持浏览器授权")
    elif auth not in ("memory", "env") and not (local and auth == "none"):
        raise ValueError("请选择会话密钥或专用环境变量。仅回环地址允许免密")
    return provider, model, address, auth


class _Limits:
    """Share a single generation slot and request budget across tests and AI previews."""

    PER_MINUTE = 6

    def __init__(self):
        self.slot = threading.Lock()
        self.starts = deque()

    def wait(self):
        """Advisory on the scheduler thread. The worker still enforces the limit in __enter__."""
        starts = self.starts.copy()
        if len(starts) < self.PER_MINUTE:
            return 0
        return max(0, math.ceil(starts[0] + 60 - time.monotonic()))

    def __enter__(self):
        if not self.slot.acquire(False):
            raise ValueError("已有模型请求进行中，请先等待或停止")
        now = time.monotonic()
        while self.starts and self.starts[0] <= now - 60:
            self.starts.popleft()
        if len(self.starts) >= self.PER_MINUTE:
            self.slot.release()
            raise ValueError("每分钟最多请求模型 6 次，请稍后再试")
        self.starts.append(now)

    def __exit__(self, *args):
        self.slot.release()


class _Session:
    """Share a revocable credential, including with outstanding previews in other desks."""

    __slots__ = ("secret", "revoked", "plan")

    def __init__(self):
        self.secret = ""
        self.plan = None
        self.revoked = threading.Event()

    def __reduce_ex__(self, protocol):
        raise TypeError("会话密钥不可序列化")


@dataclass(frozen=True, slots=True, repr=False)
class _Config:
    provider: str
    model: str
    endpoint: str
    auth: str
    session: _Session
    limits: _Limits

    def __reduce_ex__(self, protocol):
        raise TypeError("模型配置仅限本机内存使用")


class _Cancel:
    def __init__(self, cancel, config):
        self.cancel, self.revoked = cancel, config.session.revoked
        self.plan = config.session.plan
        self.can_send = getattr(cancel, "can_send", None)

    def is_set(self):
        return (
            self.cancel.is_set()
            or self.revoked.is_set()
            or bool(self.plan and self.plan.closed.is_set())
        )


def _ollama(config, messages, cancel, *, schema=None):
    model = config.model
    if model not in local20.models(cancel):
        raise ValueError("本机没有这一模型，请用 ollama list 核对已安装名称及标签")
    info = local20._request("/api/show", cancel, {"model": model})
    if (
        not local20._local(info)
        or not isinstance(info.get("model_info"), dict)
        or not info["model_info"]
    ):
        raise ValueError("无法核实本地权重。请使用已安装的非云端模型")
    caps = info.get("capabilities", ["completion"])
    if not isinstance(caps, list) or "completion" not in caps:
        raise ValueError("此模型不支持文本对话，请改用对话模型")
    payload = dict(
        model=model,
        stream=False,
        think=False,
        messages=messages,
        options=dict(temperature=0.1, num_predict=2048, num_ctx=16384),
    )
    if schema is not None:
        payload["format"] = schema["schema"]
    data = local20._request("/api/chat", cancel, payload)
    if data.get("done") is not True or data.get("done_reason", "stop") != "stop":
        raise RuntimeError("未收到完整的本地回答，请缩短输入或更换模型")
    return data.get("message")


def _subscription(config, messages, cancel, **options):
    plan = config.session.plan
    if (
        not plan
        or config.session.secret
        or config.auth != "memory"
        or config.endpoint != responses662.ENDPOINT
    ):
        raise ValueError("请先使用 ChatGPT 登录并启用订阅")
    return plan.generate(config.model, messages, cancel, **options)


def _compatible(
    config, messages, cancel, *, json_object=False, schema=None, usage=None, stage=None, limit=2048
):
    payload = dict(model=config.model, stream=False, messages=messages)
    # Newer OpenAI models use max_completion_tokens. Other providers use max_tokens.
    payload["max_completion_tokens" if config.provider == "openai" else "max_tokens"] = (
        modelprofile50.output_limit(limit)
    )
    if value := modelprofile50.effort(config.provider, config.model, stage):
        payload["reasoning_effort"] = value
    if json_object and config.provider == "openai":
        payload["response_format"] = (
            {"type": "json_schema", "json_schema": schema} if schema else {"type": "json_object"}
        )
    data = transport29.chat(config.endpoint, config.session.secret, payload, cancel)
    if usage is not None and isinstance(data, dict):
        from . import usage50

        usage.update(usage50.measured(data.get("usage")))
        # Only the closed historical experiment requests the returned model ID.
        # Discard arbitrary metadata and never reflect a credential.
        resolved = data.get("model")
        if (
            getattr(usage, "record_model", False)
            and isinstance(resolved, str)
            and len(resolved) <= 128
            and _MODEL.fullmatch(resolved)
            and not _KEY_LIKE.search(resolved)
            and not (config.session.secret and config.session.secret in resolved)
        ):
            usage["model"] = resolved
    choices = data.get("choices") if isinstance(data, dict) and "error" not in data else None
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        raise RuntimeError("未收到标准 Chat Completions 回答，请核对地址和模型")
    if choices[0].get("finish_reason") == "length":
        raise RuntimeError("模型回答被截断，请检查输出上限或更换模型")
    if choices[0].get("finish_reason") != "stop":
        raise RuntimeError("模型回答未正常结束，没有采用这次输出")
    return choices[0].get("message")


def generate(
    config,
    system: str,
    user: str,
    cancel: threading.Event,
    *,
    json_object=False,
    schema=None,
    usage=None,
    stage=None,
    limit=2048,
) -> str:
    """Dispatch precisely the two previewed messages. Caller owns evidence and advice checks."""
    if not isinstance(config, _Config):
        raise ValueError("请先确认模型设置")
    cancel = _Cancel(cancel, config)
    if cancel.is_set():
        raise InterruptedError("已取消请求或配置已失效，请重新预览")
    for text in (system, user):
        if not isinstance(text, str) or not text.strip() or len(text) > 65536:
            raise ValueError("模型消息为空或超出长度限制")
        if config.session.secret and config.session.secret in text:
            raise ValueError("消息可能包含密钥，已停止发送")
    messages = [dict(role="system", content=system), dict(role="user", content=user)]
    with config.limits:
        invoke = {"ollama": _ollama, "chatgpt": _subscription}.get(config.provider, _compatible)
        if config.provider == "ollama" and json_object and schema is not None:
            message = invoke(config, messages, cancel, schema=schema)
        elif config.provider != "ollama" and (json_object or usage is not None):
            message = invoke(
                config,
                messages,
                cancel,
                json_object=json_object,
                schema=schema,
                usage=usage,
                stage=stage,
                limit=limit,
            )
        else:
            message = invoke(config, messages, cancel)
    if cancel.is_set():
        raise InterruptedError("模型请求已停止")
    if (
        not isinstance(message, dict)
        or message.get("role") != "assistant"
        or message.get("tool_calls")
        or message.get("function_call")
        or message.get("refusal")
        or not isinstance(message.get("content"), str)
    ):
        raise RuntimeError("缺少有效的纯文本回答，请使用文本对话模型")
    answer = message["content"].strip()
    if not answer or len(answer) > 16384:
        raise RuntimeError("模型回答为空或超长，请缩短输入或更换模型")
    if (config.session.secret and config.session.secret in answer) or any(
        unicodedata.category(ch) in ("Cc", "Cf", "Cs") and ch not in "\n\r\t" for ch in answer
    ):
        raise RuntimeError("已拦截包含敏感信息或异常字符的模型回答")
    return answer


def _cloud_address(canonical):
    """Exclude explicitly local addresses without contacting the network to inspect a name."""
    url = urlsplit(canonical)
    host = url.hostname or ""
    if url.scheme != "https" or not host or host.endswith((".localhost", ".local", ".lan")):
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "." in host and not host.split(".")[-1].isdigit()
    return address.is_global and not address.is_multicast


class _Profile:
    """One purpose, one revocable credential, one connection-test ticket."""

    def __init__(self, b, limits, *, trading=False):
        self.b = b
        self._limits = limits
        self.trading = trading
        self.job = PAPER_JOB if trading else JOB
        self._session = _Session()
        self._pending = None
        self.revision = 0
        self.enabled = False
        self.fields = (
            ("openai", *_PROVIDERS["openai"][1:3], "memory")
            if trading
            else ("ollama", *_PROVIDERS["ollama"][1:3], "none")
        )
        db = b.core.db.connection
        row = db.execute(
            "SELECT provider,model,endpoint,auth,0 FROM paper_model50 WHERE id=1"
            if trading
            else "SELECT provider,model,endpoint,auth,local_enabled FROM model_settings29 WHERE id=1"
        ).fetchone()
        if row:
            try:
                self.fields = self._fields(*row[:4])
                self.enabled = row[0] == "ollama" and row[4] == 1
            except ValueError:
                pass  # An invalid row never enables calls or reuses another profile.

    def _fields(self, *args):
        fields = _settings(*args)
        if self.trading and (
            fields[0] == "ollama" or fields[3] == "none" or not _cloud_address(fields[2])
        ):
            raise ValueError("操盘需要已授权的云端模型，请使用 ChatGPT 订阅或 HTTPS 云端 API")
        return fields

    def _revoke(self):
        if self.job in self.b.jobs:
            self.b.jobs[self.job].set()
        self._session.revoked.set()
        self._session.secret = ""
        self._session = _Session()
        self._pending = None
        self.revision += 1

    def _key(self):
        provider, _, _, auth = self.fields
        if auth == "env":
            return os.getenv(_PROVIDERS[provider][3], "")
        return self._session.secret

    def snapshot(self):
        provider, model, address, auth = self.fields
        name, _, _, env = _PROVIDERS[provider]
        key = self._key()
        cloud = provider != "ollama"
        reason = ""
        if not self.enabled:
            reason = "本次会话尚未授权云端或兼容 API" if cloud else "模型已关闭"
        elif provider == "chatgpt":
            plan = self._session.plan
            reason = plan.reason(model) if plan else "请先连接 ChatGPT 账号"
        elif auth != "none" and not _KEY.fullmatch(key):
            reason = f"请配置有效的 {env} 后重新启动" if auth == "env" else "请填写本次会话的 API 密钥"
        return dict(
            enabled=self.enabled,
            cloud=cloud,
            provider=provider,
            providerName=name,
            model=model,
            ready=not reason,
            reason=reason,
            endpoint=address,
            auth=auth,
            env=env,
            hasKey=bool(_KEY.fullmatch(key)),
            revision=self.revision,
        )

    def prepare(self):
        state = self.snapshot()
        if not state["ready"]:
            raise ValueError(state["reason"])
        key = self._key()
        if key != self._session.secret:
            self._revoke()
            self._session.secret = key
        return _Config(*self.fields, self._session, self._limits)

    def current(self, config):
        return (
            isinstance(config, _Config)
            and config.session is self._session
            and not config.session.revoked.is_set()
            and config.session.secret == self._key()
            and (
                config.provider != "chatgpt"
                or (
                    config.session.plan is self.access.plan
                    and self.access.plan is not None
                    and not self.access.plan.closed.is_set()
                    and not self.access.plan.reason(config.model)
                )
            )
            and self.enabled
        )

    def _save(self, x):
        provider = x.get("provider")
        if not isinstance(provider, str) or provider not in _PROVIDERS:
            raise ValueError("请选择模型服务")
        enabled = x.get("enabled")
        if type(enabled) is not bool:
            raise ValueError("请确认是否启用模型")
        if provider != "ollama" and enabled and x.get("cloud") is not True:
            raise ValueError("请先授权本次会话使用云端或兼容 API")
        fields = self._fields(
            provider,
            x.get("model"),
            x.get("endpoint", _PROVIDERS[provider][2]),
            x.get("auth", "none" if provider == "ollama" else "memory"),
        )
        _, model, address, auth = fields
        key = x.get("key", "")
        if not isinstance(key, str) or (key and (auth != "memory" or not _KEY.fullmatch(key))):
            raise ValueError("请核对密钥来源或格式，不要包含空格、换行等字符")
        if (
            auth == "memory"
            and not key
            and (provider, address, auth) == (self.fields[0], *self.fields[2:])
        ):
            key = self._session.secret
        # Never reuse a session credential on a different endpoint or provider.
        plan = None
        if provider == "chatgpt":
            if key:
                raise ValueError("使用 ChatGPT 订阅时请勿输入密钥")
            if enabled:
                plan = self.access.authorize(x, model)
        elif enabled and auth == "memory" and not key:
            raise ValueError("请填写当前服务的 API 密钥。修改地址后须重新输入")
        for secret in (
            key,
            self._session.secret,
            os.getenv(_PROVIDERS[provider][3], "") if auth == "env" else "",
        ):
            if secret and (
                secret == model or (len(secret) >= 6 and (secret in address or secret in model))
            ):
                raise ValueError("请勿将密钥填写在模型名或服务地址中")
        db = self.b.core.db.connection
        with db:
            if self.trading:
                db.execute(
                    """INSERT OR REPLACE INTO paper_model50
                    (id,provider,model,endpoint,auth) VALUES(1,?,?,?,?)""",
                    fields,
                )
            else:
                db.execute(
                    """INSERT OR REPLACE INTO model_settings29
                    (id,provider,model,endpoint,auth,local_enabled) VALUES(1,?,?,?,?,?)""",
                    (*fields, int(provider == "ollama" and enabled)),
                )
        self._revoke()
        self.fields, self.enabled = fields, enabled
        if enabled and auth == "memory":
            self._session.secret = key
            self._session.plan = plan

    def request(self, op, x):
        b = self.b
        if not isinstance(x, dict) or op not in OPERATIONS:
            raise ValueError("请检查模型设置操作")
        if self.trading and b.core.mode != "live":
            raise ValueError("请先切换到联网行情，再设置操盘模型")
        if op == "stopModelTest29":
            self._pending = None
            if self.job in b.jobs:
                b.jobs[self.job].set()
            return dict(jobs=list(b.jobs))
        if op == "saveModel29":
            self._save(x)
        elif op == "clearModelKey29":
            self._revoke()
            self.enabled = False
        elif op == "previewModelTest29":
            if self.job in b.jobs:
                raise ValueError("已有测试进行中")
            config = self.prepare()
            ticket = secrets.token_urlsafe(24)
            self._pending = (ticket, timing.preview_window(120), config)
            return dict(ticket=ticket, system=_TEST_SYSTEM, user=_TEST_USER, **self.snapshot())
        elif op == "testModel29":
            pending, self._pending = self._pending, None
            if (
                not pending
                or x.get("confirm") is not True
                or x.get("ticket") != pending[0]
                or timing.preview_expired(pending[1])
                or not self.current(pending[2])
            ):
                raise ValueError("测试预览已失效，请重新预览并确认")
            config = pending[2]

            def work(cancel, post):
                started = time.monotonic()
                generate(config, _TEST_SYSTEM, _TEST_USER, cancel)
                return round(time.monotonic() - started, 2)

            return b.hub.run(self.job, work)
        providers = [
            dict(id=k, name=v[0], model=v[1], endpoint=v[2], env=v[3])
            for k, v in _PROVIDERS.items()
            if not self.trading or k != "ollama"
        ]
        if self.trading:
            providers.sort(key=lambda p: p["id"] != "openai")
        return dict(
            **self.snapshot(),
            providers=providers,
            suggestions=list(modelprofile50.RATES),
            busy=self.job in b.jobs,
        )

    def receive(self, name, event, data, token):
        b = self.b
        if name != self.job or token is not b.jobs.get(name) or event == "progress":
            return
        del b.jobs[name]
        if token.is_set():
            result = dict(note="已停止测试")
        elif event == "done":
            result = dict(note=f"连接正常 · 收到文本回答 · 用时 {data:.2f} 秒")
        else:
            detail = str(data)
            key = self._key()
            if key and key in detail:
                detail = "模型测试未完成，请核对地址和认证设置"
            result = dict(error=detail[:300])
        if self.trading:
            b.send(jobs=list(b.jobs), paperModelTestResult50=result)
        else:
            b.send(jobs=list(b.jobs), modelTestResult29=result)


class Desk(_Profile):
    """Old unscoped clients use research only. Never import credentials into the simulator."""

    def __init__(self, b):
        limits = _Limits()
        super().__init__(b, limits)
        self.paper = _Profile(b, limits, trading=True)
        self.access = self.paper.access = access662.Control(b, self)

    def disconnect_plan(self):
        from . import cloud50, experiment55

        for profile in (self, self.paper):
            if profile.fields[0] == "chatgpt":
                profile._revoke()
                profile.enabled = False
        if hasattr(self.b, "plus"):
            desks = self.b.plus.desks
            if experiment55 in desks:
                lab = desks[experiment55]
                for slot, credential in list(lab.profiles.items()):
                    if credential.config.provider == "chatgpt":
                        lab.profiles.pop(slot).revoke()
            if cloud50 in desks and self.paper.fields[0] == "chatgpt":
                desks[cloud50].invalidated()

    def request(self, op, x):
        if op == access662.OP and isinstance(x, dict):
            return self.access.request(x)
        if isinstance(x, dict) and "purpose" in x:
            if x["purpose"] != "cloud50":
                raise ValueError("请检查模型设置用途")
            return self.paper.request(op, x)
        return super().request(op, x)

    def receive(self, name, event, data, token):
        if name in access662.JOBS:
            return self.access.receive(name, event, data, token)
        if name == PAPER_JOB:
            return self.paper.receive(name, event, data, token)
        return super().receive(name, event, data, token)

    def detach(self):
        self.access.detach()
        for profile in (self, self.paper):
            profile._revoke()
            if profile.fields[0] != "ollama":
                profile.enabled = False
