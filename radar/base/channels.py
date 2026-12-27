"""Local opt-ins. No credentials in SQLite, UI responses, diagnostics or process arguments."""

import json
import os
import re
import secrets
import socket
import stat
import tempfile
import time
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from radar.base import database as sql41
from radar.base import host as host45
from radar.base import quote_fields

PRIVATE = ".channels34.json"
MAX_SIZE = 1024 * 1024


def write(path, data):
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    raw = sql41.private(raw, path.name, sql41.key())
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".sr-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        # On Windows a reader can transiently hold the previous heartbeat
        # open during a restart. Keep the same private file and atomic rename.
        for delay in (0.01, 0.03, 0.06, 0):
            try:
                host45.replace(name, path)
                break
            except PermissionError as exc:
                if not (delay and host45.WINDOWS and getattr(exc, "winerror", None) in (5, 32, 33)):
                    raise
                time.sleep(delay)
    finally:
        Path(name).unlink(missing_ok=True)


def read(path, *, strict=False):
    try:
        with host45.reader(path) as f:
            st = os.fstat(f.fileno())
            if (
                not stat.S_ISREG(st.st_mode)
                or st.st_size > MAX_SIZE
                or st.st_nlink != 1
                or not host45.safe(path, st, private=True, fd=f.fileno())
            ):
                raise ValueError
            data = json.loads(sql41.private(f.read(MAX_SIZE + 1), path.name, sql41.key(), decrypt=True))
        if not isinstance(data, dict):
            raise ValueError
        return data
    except FileNotFoundError:
        return {}
    except (ValueError, RecursionError, OSError):
        if strict:
            if host45.WINDOWS:
                raise ValueError("本机配置损坏或权限不安全，请检查当前用户的资料目录权限") from None
            raise ValueError("本机配置损坏或权限不安全，请检查文件归属及 0600 权限") from None
        return {}


def valid_quote(url, token):
    try:
        u = urlsplit(url)
        if (
            u.scheme != "https"
            or not u.hostname
            or u.username is not None
            or u.password is not None
            or u.fragment
            or u.query
            or u.port == 0
            or "\\" in url
            or len(url) > 512
            or not re.fullmatch(r"https://[a-zA-Z0-9./:_~-]+", url)
        ):
            raise ValueError
    except (AttributeError, TypeError, ValueError):
        raise ValueError("授权地址须为 HTTPS，不能包含账号、参数或密钥") from None
    if not re.fullmatch(r"[!-~]{6,512}", token):
        raise ValueError("请提供有效的授权令牌")
    return dict(url=url, token=token)


def valid_phone(kind, token, dest, detail):
    if kind == "wechat":
        token = token.removeprefix("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{12,160}", token):
            raise ValueError("请填写企业微信群机器人的密钥或完整 webhook 地址")
        dest = ""
    elif kind == "telegram":
        if not (
            re.fullmatch(r"\d{5,16}:[a-zA-Z0-9_-]{20,110}", token) and re.fullmatch(r"-?\d{1,20}", dest)
        ):
            raise ValueError("请填写 Telegram 机器人令牌和数字会话 ID")
    else:
        raise ValueError("请选择推送渠道")
    return dict(kind=kind, token=token, dest=dest, detail=detail is True)


def set_channel(home, x, alert_id):
    key = x.get("type")
    if key not in ("phone", "quote"):
        raise ValueError("请选择渠道")
    file = home / PRIVATE
    channels = read(file, strict=True)
    if x.get("remove") is True:
        channels.pop(key, None)
    else:
        if x.get("consent") is not True:
            raise ValueError("须单独授权所选渠道，默认不发送任何数据")
        token = str(x.get("token", "")).strip()
        if key == "phone":
            channels["phone"] = dict(
                valid_phone(x.get("kind"), token, str(x.get("dest", "")).strip(), x.get("detail")),
                after=alert_id,
                channel_id=secrets.token_hex(12),
            )
        else:
            channels["quote"] = valid_quote(str(x.get("url", "")).strip(), token)
    if channels:
        write(file, channels)
    else:
        file.unlink(missing_ok=True)
    return public(home)


def public(home):
    data = read(home / PRIVATE, strict=True)
    p = data.get("phone") or {}
    return dict(quote=bool(data.get("quote")), phone=p.get("kind", ""), detail=p.get("detail", False))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class UncertainReceipt(ValueError):
    """The remote endpoint might have accepted a request before the error."""


def post(url, payload, token=None):
    """Never propagate network error strings: Telegram and WeCom URLs contain secrets."""
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        req = Request(
            url, data=json.dumps(payload, ensure_ascii=False).encode(), headers=headers, method="POST"
        )
        with build_opener(NoRedirect()).open(req, timeout=5) as reply:
            raw = reply.read(MAX_SIZE + 1)
            if reply.status != 200 or len(raw) > MAX_SIZE:
                raise ValueError
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError
        return data
    except Exception as exc:
        # A lost response, redirect, proxy failure or ambiguous 5xx is unsafe to replay.
        refused = isinstance(exc, HTTPError) and 400 <= exc.code < 500 and exc.code != 408
        not_connected = isinstance(exc, URLError) and isinstance(
            exc.reason, (socket.gaierror, ConnectionRefusedError)
        )
        error = ValueError if refused or not_connected else UncertainReceipt
        raise error("连接失败，请核对网络、接口授权及返回格式") from None


def licensed(config, codes):
    valid_quote(config["url"], config["token"])
    body = post(config["url"], {"codes": codes}, config["token"])
    out = {}
    rows = body.get("quotes")
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("授权源缺少报价列表")
    for r in rows:
        try:
            if r["code"] not in codes:
                continue
            symbol = quote_fields.symbol(r["code"])
            stamp = datetime.fromisoformat(r["time"])
            if stamp.isoformat(" ", timespec="seconds") != r["time"]:
                continue
            row = quote_fields.quote(
                symbol,
                *(
                    r[k]
                    for k in ("name", "price", "prev", "open", "high", "low", "volume", "amount", "time")
                ),
                "授权接口",
            )
            if row["time"] > out.get(row["code"], {}).get("time", ""):
                out[row["code"]] = row
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return out


def send(config, message=None):
    phone = valid_phone(**{k: config.get(k) for k in ("kind", "token", "dest", "detail")})
    content = (
        "观潮 · 推送测试，未包含证券或账户信息。"
        if message is None
        else (
            "观潮 · " + str(message)[:340]
            if phone["detail"]
            else "观潮 · 有新的监测提醒，请在本机查看。"
        )
    )
    if phone["kind"] == "wechat":
        out = post(
            "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=" + phone["token"],
            dict(msgtype="text", text=dict(content=content)),
        )
        if type(out.get("errcode")) is not int:
            raise UncertainReceipt("未能确认平台回执")
        ok = out["errcode"] == 0
    else:
        out = post(
            "https://api.telegram.org/bot" + phone["token"] + "/sendMessage",
            dict(chat_id=phone["dest"], text=content),
        )
        if type(out.get("ok")) is not bool:
            raise UncertainReceipt("未能确认平台回执")
        ok = out["ok"]
    if not ok:
        raise ValueError("渠道未接受消息，请检查机器人权限及会话设置")
    return "推送平台已接收测试，请核对手机端送达情况"
