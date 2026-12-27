"""A single opt-in format check. No real market request, experiment, persistent data or trade."""

import json
import secrets
import time
from datetime import datetime
from functools import partial

from radar.ai import capabilities as modelprofile50
from radar.ai import cloud_engine as paper50
from radar.ai import decision_inputs as pilot50
from radar.ai import decision_protocol
from radar.ai import market_inputs as scout50
from radar.ai import sample_scan as batchtrial50
from radar.market.snapshots import dump, stamp

JOB = "trialCloud50"
PREVIEW = "previewTrial50"
STOP = "stopTrial50"
OPERATIONS = {JOB, PREVIEW, STOP}
TTL = 300


def sample(levels=False, rebalance=False):
    """Use the real decision serializer with two fictitious, explicitly identified quotes."""
    t = datetime(2026, 12, 14, 10, 0)
    s = paper50.new({"priceReview": int(levels), "rebalance": int(rebalance)}, {}, t)
    quotes = {}
    for code, name, price in (("003987", "模拟样本甲", 10.1), ("605998", "模拟样本乙", 9.9)):
        quotes[code] = dict(
            code=code,
            name=name,
            prev=10,
            open=10,
            price=price,
            high=10.25,
            low=9.8,
            amount=90000000,
            volume=9000000,
            time=stamp(t),
        )
    packet = pilot50.decision_message(s, quotes, t, {})
    return dict(sample="本次仅检查格式，全部时间、证券、账户和行情均为虚构样本，不能成交。", **packet)


def _advice(error):
    if "ChatGPT" in error:
        return error[:200]
    for key, help_text in (
        ("401", "密钥认证未通过，请核对当前服务和密钥。"),
        ("403", "请检查账号权限、模型权限与服务区域。"),
        ("404", "请核对 API 地址和模型名称。"),
        ("400", "请核对模型对 Chat Completions 和输出格式的支持。"),
        ("405", "请核对 API 路径与 POST 支持。"),
        ("413", "请求过大，请缩小初选批次。"),
        ("415", "请核对接口是否接受 JSON 请求。"),
        ("422", "请检查模型参数、输入长度和输出格式。"),
        ("429", "请核对账户额度或限速，稍后再试。"),
    ):
        if "HTTP " + key in error:
            return "HTTP " + key + " · " + help_text
    for word, hint in (
        ("TLS", "请核对系统时间、证书和服务地址。"),
        ("连接失败", "连接失败，请检查网络及服务地址。"),
        ("超时", "服务超时，请检查网络或更换模型。"),
        ("截断", "回答不完整，请换用能在输出上限内作答的模型。"),
        ("每分钟", "已达到本机每分钟请求上限，请稍后再试。"),
        ("已有模型", "另一个模型请求正在进行，请稍后再试。"),
        ("证据", "模型引用的证据不满足要求，请检查模型的结构化输出能力。"),
    ):
        if word in error:
            return hint
    return "未取得符合操盘协议的回答。请检查模型的 JSON 和指令遵循能力。"


def _batch(size, token, post):
    # No access to a profile or any model credentials from this worker.
    if not token.is_set():
        return batchtrial50.sample(size)


def _once(auth, kind, raw, limit, token, post):
    started = time.monotonic()
    packet = json.loads(raw)
    reply = scout50.generate(auth, kind, packet, token, limit=limit)
    return dict(
        kind=kind,
        parts=packet.get("parts", 1),
        rows=len(packet["rows"]),
        parameters=modelprofile50.hints(dict(provider=auth.provider, model=auth.model)),
        ok=bool(reply.answer) and not reply.error,
        answer=reply.answer if not reply.error else None,
        seconds=round(time.monotonic() - started, 2),
        usage=reply.usage,
        issue=_advice(reply.error) if reply.error else "",
    )


class Trial:
    """A separate one-use preview cannot be redeemed as an experiment authorization."""

    def __init__(self, b):
        self.b = b
        self.ticket = None
        self.config = None
        self.report = None
        self.pending = None

    def reset(self):
        self.pending = self.config = self.ticket = self.report = None
        token = self.b.jobs.pop(JOB, None)
        if token:
            token.set()

    def state(self):
        return dict(
            running=JOB in self.b.jobs,
            report=self.report,
            **({"preparing": True} if self.pending else {}),
        )

    def preview(self, auth, meta, t, options=None):
        x = {} if options is None else options
        if (
            not isinstance(x, dict)
            or x.keys() - {"priceReview", "outputLimit", "batch", "rebalance"}
            or ("batch" in x and (x.get("priceReview") or x.get("rebalance")))
            or type(x.get("rebalance", False)) is not bool
            or type(x.get("priceReview", False)) is not bool
        ):
            raise ValueError("请核对示例测试参数")
        limit = modelprofile50.output_limit(x.get("outputLimit", 2048))
        if "batch" in x:
            size = pilot50.configuration(dict(batch=x["batch"]))["batch"]
            handle = secrets.token_urlsafe(12)
            self.pending = (handle, meta, t, limit)
            self.config = auth
            self.b.hub.run(JOB, partial(_batch, size))
            return dict(preparing=True, handle=handle)
        return self._ready(
            auth,
            meta,
            t,
            limit,
            "decide",
            sample(x.get("priceReview", False), x.get("rebalance", False)),
        )

    def _ready(self, auth, meta, t, limit, kind, packet):
        levels = packet.get("priceReview") is True
        rebalance = packet.get("rebalance") is True
        system = decision_protocol.prompt(kind, levels=levels, rebalance=rebalance)
        raw = dump(packet)
        key = secrets.token_urlsafe(20)
        self.ticket = (auth, kind, raw, limit, key, time.monotonic(), t)
        return dict(
            kind=kind,
            check=key,
            model=meta,
            system=system,
            outputLimit=limit,
            parameters=modelprofile50.hints(meta),
            packet=packet,
            chars=len(raw) + len(system),
            schema=decision_protocol.schema(auth.model, kind, levels=levels, rebalance=rebalance)
            if auth.provider in ("openai", "chatgpt")
            else None,
        )

    def start(self, x, t, current):
        ticket, self.ticket = self.ticket, None
        if not ticket or x.get("confirm") is not True or x.get("costs") is not True:
            raise ValueError("请先核对示例请求和可能产生的费用")
        auth, kind, raw, limit, key, start, then = ticket
        if (
            x.get("check") != key
            or not 0 <= time.monotonic() - start <= TTL
            or not 0 <= (t - then).total_seconds() <= TTL
            or not current(auth)
        ):
            raise ValueError("示例预览已失效，请重新核对")
        self.report = None
        self.config = auth
        self.b.hub.run(JOB, partial(_once, auth, kind, raw, limit))
        return self.state()

    def receive(self, event, data, token, current):
        if self.b.jobs.get(JOB) is not token or event not in ("error", "done"):
            return
        self.b.jobs.pop(JOB, None)
        extra = {}
        if self.pending:
            handle, meta, t, limit = self.pending
            self.pending = None
            if not token.is_set() and event == "done" and data and current(self.config):
                preview = self._ready(self.config, meta, t, limit, "scout", data)
            else:
                preview = dict(issue="本机样本准备中断。服务商未收到请求，请重新核对。")
            extra["cloudSample50"] = dict(handle=handle, **preview)
        elif not token.is_set() and current(self.config):
            self.report = (
                data if event == "done" else dict(ok=False, issue="示例测试中断，未进入操盘实验。")
            )
        self.config = None
        self.b.send(cloudTrial50=self.state(), jobs=list(self.b.jobs), **extra)
