"""First-party ChatGPT plan HTTP routes. Never route a plan credential to a provider URL."""

import json
import re
from urllib.parse import urlencode, urlsplit

from radar.ai import transport as transport29
from radar.base import usage as usage50

ISSUER = "https://auth.openai.com"
RESOURCE = "https://api.openai.com/v1"
ENDPOINT = RESOURCE + "/responses"
USAGE = "https://chatgpt.com/settings/usage"
AUTHORIZE = ISSUER + "/api/accounts/authorize"
_ROUTES = {
    "keys": ISSUER + "/.well-known/jwks.json",
    "exchange": ISSUER + "/api/accounts/oauth/token",
    "revoke": ISSUER + "/api/accounts/oauth/revoke",
    "models": RESOURCE + "/models",
    "response": ENDPOINT,
}
EXPIRED = frozenset(
    {
        "invalid_grant",
        "invalid_refresh_token",
        "token_expired",
        "refresh_token_expired",
        "refresh_token_invalidated",
        "refresh_token_reused",
    }
)
LIMIT = "subscription_sharing_usage_limit_exceeded"
_ERRORS = {
    LIMIT: "ChatGPT 套餐或本应用达到用量限制，请在「管理用量」核对后再继续",
    "subscription_sharing_user_not_eligible": "此账号、工作区或策略不允许使用 ChatGPT 套餐",
    "subscription_sharing_usage_unavailable": "暂时无法确认 ChatGPT 用量，请稍后再试",
    "subscription_sharing_user_unavailable": "暂时无法确认 ChatGPT 账号，请稍后再试",
    "subscription_sharing_unsupported_capability": "当前套餐不支持所选模型或请求参数，请调整选择",
    "subscription_sharing_route_not_supported": "当前套餐不允许使用此接口，请核对应用版本与授权",
    "subscription_sharing_invalid_user": "无法验证 ChatGPT 账号，请核对已选账号和授权",
    "chatpass_v2_scope_not_authorized": "未获准使用 ChatGPT 套餐，请检查应用权限",
    "chatpass_v2_invalid_authorization_context": "ChatGPT 授权状态异常，请检查应用权限",
    "invalid_client": "ChatGPT 客户端登记无效，请检查登记或新增账号",
    **dict.fromkeys(EXPIRED, "ChatGPT 授权已失效，请重新登录"),
}
_STATUS = {
    400: "ChatGPT 未接受请求，请核对授权及模型支持情况",
    401: "ChatGPT 未接受当前授权，请重新登录",
    403: "ChatGPT 访问受限，请检查工作区、账号权限或可用地区",
    404: "ChatGPT 未找到所选模型或接口，请刷新模型目录",
    413: "请求过大，请缩小研究范围",
    429: "ChatGPT 请求过于频繁或用量受限，请检查「管理用量」",
    503: "ChatGPT 服务暂不可用，请稍后再试",
}
_BAD = "未收到有效的 ChatGPT 响应"
_MB = 1024 * 1024


class PlanError(transport29.ServiceError):
    """Bounded diagnostics, never interpolate the server's raw message or authentication body."""

    def __init__(self, response, data):
        error = data.get("error") if isinstance(data, dict) else None
        if isinstance(error, str):
            error = {"code": error}
        if not isinstance(error, dict):
            error = data if isinstance(data, dict) else {}
        code, param = error.get("code"), error.get("param")
        self.code = code if isinstance(code, str) and code in _ERRORS else ""
        self.param = (
            param
            if isinstance(param, str)
            and re.fullmatch(
                r"(?:input|model|text|reasoning|stream|store|instructions)(?:\.[a-z_]{1,24}){0,2}", param
            )
            else ""
        )
        req = response.getheader("x-request-id", "")
        self.request_id = req if re.fullmatch(r"req_[a-fA-F0-9]{12,64}", req or "") else ""
        status = response.status
        message = _ERRORS.get(self.code) or _STATUS.get(status) or "ChatGPT 请求未完成，请检查服务状态"
        if 300 <= status < 400:
            message = "已拒绝 ChatGPT 请求重定向"
        if self.param:
            message += f"（{self.param}）"
        if status != 200:
            message += f" · HTTP {status}"
        delay = transport29._retry_after(response.getheader("Retry-After"))
        super().__init__(status, message, delay if status in (429, 503) else 0)


def _json(raw):
    try:
        return transport29.strict_json(raw.decode("utf-8"))
    except (ValueError, RecursionError, OverflowError):
        raise transport29._Failure(_BAD) from None


def _event(response, raw):
    if raw.strip() == b"[DONE]":
        raise transport29._Failure("ChatGPT 数据流缺少完成事件，未采用部分回答")
    event = _json(raw)
    kind = event.get("type") if isinstance(event, dict) else None
    if not isinstance(kind, str):
        raise transport29._Failure(_BAD)
    if kind in ("error", "response.failed"):
        raise PlanError(response, event.get("response") or event)
    if kind == "response.incomplete":
        raise transport29._Failure("ChatGPT 回答未完成，请缩短输入或更换模型")
    if kind == "response.completed":
        result = event.get("response")
        if not isinstance(result, dict) or result.get("status") != "completed" or result.get("error"):
            raise transport29._Failure(_BAD)
        return result
    return None


def _stream(response):
    # Only the terminal event carries an authoritative complete answer. Never act on deltas.
    if response.getheader("Content-Type", "").split(";")[0].strip().lower() != "text/event-stream":
        raise transport29._Failure("ChatGPT 未返回事件流，请检查网络和服务版本")
    parts, total, size = [], 0, 0
    while True:
        raw = response.readline(2 * _MB + 1)
        total += len(raw)
        if len(raw) > 2 * _MB or total > 12 * _MB:
            raise transport29._Failure("ChatGPT 数据流过大，已停止接收")
        line = raw.rstrip(b"\r\n")
        if line.startswith(b"data:"):
            size += len(line)
            if size > 2 * _MB:
                raise transport29._Failure("ChatGPT 单条事件过大，已停止接收")
            parts.append(line[5:].lstrip(b" "))
        if not line and parts:
            result = _event(response, b"\n".join(parts))
            if result is not None:
                return result
            parts, size = [], 0
        if not raw:
            raise transport29._Failure("ChatGPT 数据流中断，没有采用部分回答")


def _read(conn, action):
    with conn.getresponse() as response:
        if response.status != 200:
            data = {}
            if not 300 <= response.status < 400:
                try:
                    data = _json(response.read(65537))
                except (OSError, transport29._Failure):
                    pass
            raise PlanError(response, data)
        if action == "response":
            return _stream(response)
        raw = response.read(4 * _MB + 1)
        if len(raw) > 4 * _MB or response.length:
            raise transport29._Failure("ChatGPT 响应过大或不完整")
        if action == "revoke" and not raw.strip():
            return {}
        result = _json(raw)
        if not isinstance(result, dict):
            raise transport29._Failure(_BAD)
        if result.get("error"):
            raise PlanError(response, result)
        return result


def request(action, cancel, *, token="", payload=None, route=None):
    form = action in ("exchange", "revoke")
    stream = action == "response"
    if (
        action not in _ROUTES
        or (action in ("models", "response")) != bool(token)
        or (form or stream) != (payload is not None)
    ):
        raise ValueError("ChatGPT 请求参数或授权不正确")
    body = None
    if form:
        body = urlencode(payload).encode("ascii")
    elif stream:
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
    return transport29.request(
        urlsplit(_ROUTES[action]),
        token,
        body,
        cancel,
        reader=lambda conn: _read(conn, action),
        timeout=None if stream else (8 if action == "revoke" else 20),
        form=form,
        stream=stream,
        route=route,
    )


def payload(model, messages, *, json_object=False, schema=None, **_):
    data = dict(
        model=model,
        instructions=messages[0]["content"],
        input=[dict(role="user", content=messages[1]["content"])],
        stream=True,
        store=False,
    )
    if json_object:
        data["text"] = dict(
            format={"type": "json_schema", **schema} if schema else {"type": "json_object"}
        )
    return data


def message(data, usage):
    if usage is not None and isinstance((u := data.get("usage")), dict):
        values = dict(
            prompt_tokens=u.get("input_tokens"),
            completion_tokens=u.get("output_tokens"),
            prompt_tokens_details=u.get("input_tokens_details"),
        )
        if "total_tokens" in u:
            values["total_tokens"] = u["total_tokens"]
        usage.update(usage50.measured(values))
    items = data.get("output")
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise RuntimeError(_BAD)
    items = [item for item in items if item.get("type") != "reasoning"]
    if (
        len(items) != 1
        or items[0].get("type") != "message"
        or items[0].get("role") != "assistant"
        or items[0].get("status", "completed") != "completed"
        or not isinstance(items[0].get("content"), list)
    ):
        raise RuntimeError("ChatGPT 未返回单一的助手文本，没有采用本次输出")
    text = []
    for part in items[0]["content"]:
        if (
            not isinstance(part, dict)
            or part.get("type") != "output_text"
            or not isinstance(part.get("text"), str)
        ):
            raise RuntimeError("ChatGPT 拒绝回答或返回了非文本内容，未采用本次输出")
        text.append(part["text"])
    return dict(role="assistant", content="".join(text))
