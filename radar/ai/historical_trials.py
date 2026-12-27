"""One-use authorization, pause/stop and persistent audit for historical experiments."""

import json
import os
import secrets
import threading

from radar.ai import anonymous_protocol as blind55
from radar.ai import capabilities as modelprofile50
from radar.ai import historical_engine as trial55
from radar.ai import providers as model29
from radar.backtest import run_history as log54
from radar.base import timing
from radar.base.job_policy import BLOCKING
from radar.market import dataset as point52
from radar.market import execution as execution16
from radar.strategy import versions as strategy54

PREVIEW = "historyPreview55"
JOB = "historyRun55"
JOBS = {PREVIEW, JOB}
OPERATIONS = {
    "experiment55",
    "profile55",
    "forget55",
    "preview55",
    "discard55",
    "run55",
    "pause55",
    "stop55",
    "report55",
    "audit55",
}
TABLE = "experiments55"
TTL = 600
SLOTS = ("A", "B", "C")
STATES = {
    "running": "未完成",
    "done": "已完成",
    "stopped": "已停止",
    "partial": "不完整",
    "budget": "达到停止线",
    "error": "失败",
}


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS experiments55(
        id INTEGER PRIMARY KEY, created TEXT NOT NULL, state TEXT NOT NULL, summary TEXT NOT NULL, body BLOB)""")


def providers(b=None):
    result = {
        k: dict(label=a[0], model=a[1], endpoint=a[2], env=a[3])
        for k, a in model29._PROVIDERS.items()
        if k != "ollama"
    }
    models = getattr(getattr(b, "plus", None), "desks", {}).get(model29)
    access = getattr(models, "access", None)
    if access and access.plan:
        status = access.plan.status()
        result["chatgpt"].update(
            models=status["models"], session=status["session"], problem=status["problem"]
        )
    return result


class Credential:
    """Session-only, separate from both earlier research and live-trading profiles."""

    def __init__(self, params, limits, access=None):
        if params.get("consent") is not True:
            raise ValueError("请单独启用本次会话的历史模型")
        source = params.get("provider")
        if not isinstance(source, str) or source not in providers():
            raise ValueError("历史操盘需要 ChatGPT 订阅授权或云端 HTTPS 服务")
        preset = model29._PROVIDERS[source]
        fields = model29._settings(
            source, params.get("model"), params.get("endpoint", preset[2]), params.get("auth", "memory")
        )
        _, name, address, auth = fields
        if not model29._cloud_address(address) or auth not in ("memory", "env"):
            raise ValueError("历史实验需要 ChatGPT 订阅授权或云端 HTTPS 地址及密钥")
        key, plan = "", None
        if source == "chatgpt":
            if not access:
                raise ValueError("请先连接 ChatGPT 账号")
            plan = access.authorize(params, name)
        else:
            key = os.getenv(preset[3], "") if auth == "env" else params.get("key")
            if not isinstance(key, str) or not model29._KEY.fullmatch(key) or len(key) < 6:
                raise ValueError("请检查密钥或指定服务的环境变量")
            if key in name or key in address:
                raise ValueError("请勿在地址或模型名内填写密钥")
        if any(v in name.lower() for v in ("search", "browsing", "online", "web-preview")):
            raise ValueError("本实验不允许联网检索型模型，请使用纯文本聊天模型")
        self.session = model29._Session()
        self.session.secret = key
        self.session.plan = plan
        self.config = model29._Config(*fields, self.session, limits)
        self.meta = dict(provider=source, name=preset[0], model=name, auth=auth, endpoint=address)
        self.meta["rates"] = modelprofile50.hints(self.meta)["rates"]

    def revoke(self):
        self.session.revoked.set()
        self.session.secret = ""

    def current(self):
        if self.session.plan:
            return not self.session.revoked.is_set() and not self.session.plan.reason(self.config.model)
        return bool(
            self.session.secret
            and not self.session.revoked.is_set()
            and (
                self.config.auth != "env"
                or self.session.secret == os.getenv(model29._PROVIDERS[self.config.provider][3])
            )
        )


class Control:
    """Thread-safe checkpoints. Never hold a DB transaction while paused."""

    def __init__(self, stop, paused, profile, post):
        self.stop, self.paused, self.profile, self.post = stop, paused, profile, post

    def is_set(self):
        return self.stop.is_set() or bool(self.profile and not self.profile.current())

    def can_send(self):
        return not self.is_set() and not self.paused.is_set()

    def checkpoint(self):
        while self.paused.is_set() and not self.is_set():
            self.stop.wait(0.075)
        if self.is_set():
            raise blind55.Stopped

    def ask(self, stage, system, user, usage):
        self.checkpoint()
        if not self.profile:
            return blind55.demo_reply(json.loads(user))
        config = self.profile.config
        while (wait := config.limits.wait()) > 0:
            self.post("progress", f"等待模型速率间隔 · {wait} 秒，可暂停或停止")
            self.stop.wait(min(1, wait))
            self.checkpoint()
        self.post("progress", "正在分组评审" if stage == "scout" else "正在等待逐日决策")
        return model29.generate(
            config, system, user, self, json_object=True, usage=usage, stage=stage, limit=2048
        )


def summary(case, params, profile):
    meta = case.meta
    entry = profile.meta if profile else {}
    name = (
        params["local"]["spec"]["name"]
        if params["kind"] == "fixed"
        else entry.get("model", "离线协议演练")
    )
    return dict(
        kind=params["kind"],
        name=name,
        first=meta["first"],
        last=meta["last"],
        scope=meta["scope"],
        selection=params["selection"] if not params.get("local") else "",
        fingerprint=case.fingerprint,
        capital=params["capital"],
        mode=meta["mode"],
        profile=entry,
    )


def reserve(db, record):
    """Join the caller's transaction so a failed comparison leaves no orphan runs."""
    return db.execute(
        "INSERT INTO experiments55(created,state,summary) VALUES(?,?,?)",
        (timing.now().isoformat(" ", timespec="seconds"), "running", strategy54.canonical(record)),
    ).lastrowid


def begin(db, record):
    with db:
        return reserve(db, record)


def finish(db, key, state, record, blob):
    with db:
        db.execute(
            "UPDATE experiments55 SET state=?,summary=?,body=? WHERE id=? AND state='running'",
            (state, strategy54.canonical(record), blob, key),
        )


def recent(db, limit=100):
    return [
        dict(json.loads(summary), id=i, created=t, state=state)
        for i, t, state, summary in db.execute(
            "SELECT id,created,state,summary FROM experiments55 ORDER BY id DESC LIMIT ?", (limit,)
        )
    ]


def archived(db, key):
    if type(key) is int and key > 0:
        row = db.execute("SELECT body FROM experiments55 WHERE id=?", (key,)).fetchone()
        if row and row[0]:
            return log54.unpack(row[0])
    raise ValueError("这次实验没有可读取的完整记录")


def public_report(result):
    report = {
        k: result[k]
        for k in (
            "meta",
            "kind",
            "state",
            "issue",
            "ready",
            "rejected",
            "usage",
            "selection",
            "fingerprint",
            "profile",
            "sample",
        )
    }
    p = result["parameters"]
    report["settings"] = {
        k: p[k] for k in ("costs", "capital", "calls", "tokens", "rateIn", "rateOut") if k in p
    }
    if p.get("local"):
        report["local"] = p["local"]
    ledger = result["ledger"]
    if ledger:
        report.update(metrics=ledger["metrics"], curve=ledger["curve"], ledger=log54.table(ledger))
    report["requests"] = len(result["audit"])
    return report


def audit(result, index):
    if type(index) is not int or not 0 <= index < len(result["audit"]):
        raise ValueError("请核对模型请求序号")
    record = result["audit"][index]
    lookup = {r[0]: result["aliases"][r[0]] for r in record["request"]["candidates"]}
    return dict(
        record, aliases=lookup, system=result["system"], prompt=strategy54.canonical(record["request"])
    )


def run(case, p, token, post, paused, profile):
    ctrl = Control(token, paused, profile, post)
    if p["kind"] == "cloud" and not profile:
        raise ValueError("未授权历史云模型")
    result = trial55.run(case, p, ctrl, post, ctrl.ask)
    result["profile"] = profile.meta if profile else {}
    result["system"] = blind55.SYSTEM if result["audit"] else ""
    return public_report(result), log54.pack(result)


class Desk:
    def __init__(self, b):
        self.b = b
        self.profiles = {}
        self.paused = threading.Event()
        self.reset()

    def reset(self):
        self.pending = self.prepared = self.ticket = None
        self.issue = self.progress = ""
        self.params = {}
        self.key = None
        self.owner = None
        self.selected = None
        self.active = ""
        self.recent_report = None
        self.paused.clear()

    def disconnect_plan(self):
        for slot, credential in list(self.profiles.items()):
            if credential.config.provider == "chatgpt":
                self.profiles.pop(slot).revoke()

    def detach(self):
        for job in JOBS:
            if job in self.b.jobs:
                self.b.jobs[job].set()
        for profile in self.profiles.values():
            profile.revoke()
        self.profiles.clear()
        self.prepared = self.ticket = None
        self.paused.clear()

    def busy(self):
        if self.active or (set(self.b.jobs) & BLOCKING) or self.b.services.scanner_active():
            raise ValueError("已有计算或维护任务，请稍后再试")

    def home(self):
        db = self.b.core.db.connection
        default = point52.defaults(self.b.core)
        if self.ticket and timing.preview_expired(self.ticket[1]):
            self.ticket = self.prepared = None
            self.issue = "预览已过期，请重新核对当时数据"
        return dict(
            **default,
            fixed=trial55.available(db),
            costs=execution16.DEFAULT_COSTS,
            providers=providers(self.b),
            slots=SLOTS,
            profiles={k: r.meta for k, r in self.profiles.items() if r.current()},
            choices=trial55.CHOICES,
            selections=trial55.SELECTION,
            states=STATES,
            items=recent(db),
            active=self.active,
            paused=self.paused.is_set(),
            progress=self.progress,
            issue=self.issue,
            preview=self.pending if self.ticket else None,
            latest=self.recent_report,
        )

    def configure(self, op, x):
        if self.active or {"contestRun56", "contestPreview56"} & set(self.b.jobs):
            raise ValueError("请先停止本次历史任务，再修改模型")
        slot = x.get("slot", "A")
        if slot not in SLOTS:
            raise ValueError("请选择历史模型")
        if op == "profile55" and self.b.core.mode != "live":
            raise ValueError("示例库不能授权云端模型")
        models = self.b.plus.desks[model29]
        profile = (
            Credential(x, models._limits, getattr(models, "access", None)) if op == "profile55" else None
        )
        if slot in self.profiles:
            self.profiles.pop(slot).revoke()
        if profile:
            self.profiles[slot] = profile
        self.prepared = self.ticket = self.pending = None
        self.issue = ""
        return self.home()

    def prepare(self, x):
        self.busy()
        b = self.b
        self.reset()
        self.owner = b.core.db
        if x.get("kind") == "cloud":
            slot = x.get("slot", "A")
            if (
                b.core.mode != "live"
                or slot not in SLOTS
                or slot not in self.profiles
                or not self.profiles[slot].current()
            ):
                raise ValueError("请先在联网库单独设置历史云模型")
            self.selected = self.profiles[slot]
        plan = self.selected is not None and self.selected.meta["provider"] == "chatgpt"
        p = trial55.parameters(self.owner.connection, x, plan=plan)
        self.params = p
        mode = b.core.mode
        path = b.core.home / f"{mode}.sqlite3"

        def work(token, post):
            world = trial55.prepare(path, mode, p, token, post)
            return world, trial55.preview(world, p)

        self.active = PREVIEW
        self.progress = "核对成员、行情与各日可见版本"
        try:
            return b.hub.run(PREVIEW, work)
        except Exception:
            self.active = ""
            raise

    def start(self, x):
        self.busy()
        ticket, self.ticket = self.ticket, None
        world, self.prepared = self.prepared, None
        if (
            not ticket
            or not world
            or x.get("ticket") != ticket[0]
            or timing.preview_expired(ticket[1])
            or self.owner is not self.b.core.db
            or x.get("confirm") is not True
        ):
            raise ValueError("预览未确认、已过期或已使用，请重新预览")
        params = self.params
        profile = self.selected
        if params["kind"] == "cloud" and (
            not profile
            or not profile.current()
            or x.get("cost") is not True
            or x.get("privacy") is not True
            or not self.pending["allowed"]
        ):
            raise ValueError("需确认外发范围、费用及足够的调用上限，请重新预览")
        self.active = JOB
        self.progress = "已确认，准备逐日实验"
        self.paused.clear()
        self.record = summary(world, params, profile)
        try:
            self.key = begin(self.owner.connection, self.record)
            return self.b.hub.run(
                JOB, lambda token, post: run(world, params, token, post, self.paused, profile)
            )
        except Exception:
            self.active = ""
            if self.key:
                finish(self.owner.connection, self.key, "error", self.record, None)
            raise

    def request(self, op, x):
        db = self.b.core.db.connection
        if op == "experiment55":
            return self.home()
        if op in ("profile55", "forget55"):
            return self.configure(op, x)
        if op == "preview55":
            return self.prepare(x)
        if op == "discard55":
            self.prepared = self.pending = self.ticket = None
            self.issue = ""
            return self.home()
        if op == "run55":
            return self.start(x)
        if op == "pause55" and self.active == JOB:
            if x.get("paused") is True:
                self.paused.set()
            elif x.get("paused") is False:
                self.paused.clear()
            return self.home()
        if op == "stop55":
            if self.active in self.b.jobs:
                self.b.jobs[self.active].set()
            self.paused.clear()
            return self.home()
        if op in ("report55", "audit55"):
            item = archived(db, x.get("id"))
            if op == "audit55":
                return audit(item, x.get("index"))
            if x.get("tab"):
                return log54.table(item["ledger"], x["tab"], x.get("page", 0))
            return dict(**public_report(item), id=x["id"])
        raise ValueError("请核对实验状态和操作")

    def receive(self, name, event, value, token):
        b = self.b
        if name != self.active or token is not b.jobs.get(name):
            return
        if event == "progress":
            if self.owner is b.core.db and not token.is_set():
                self.progress = str(value)[:140]
                b.send(experimentProgress55=self.progress)
            return
        if event not in ("done", "error"):
            return
        del b.jobs[name]
        self.active = self.progress = ""
        self.paused.clear()
        if self.owner is not b.core.db:
            return
        if event == "error" or (name == PREVIEW and token.is_set()):
            if name == JOB:
                self.issue = "实验异常终止，已保留未完成标记。未写入不可信的服务错误正文。"
                finish(
                    self.owner.connection, self.key, "error", dict(self.record, issue=self.issue), None
                )
            else:
                self.issue = "已停止预览" if token.is_set() else str(value)[:220]
        elif name == PREVIEW:
            self.prepared, preview = value
            self.ticket = (secrets.token_urlsafe(24), timing.preview_window(TTL))
            self.pending = dict(
                preview, ticket=self.ticket[0], profile=self.selected.meta if self.selected else None
            )
        else:
            report, blob = value
            item = dict(
                self.record, issue=report["issue"], usage=report["usage"], metrics=report.get("metrics")
            )
            finish(self.owner.connection, self.key, report["state"], item, blob)
            self.recent_report = dict(report, id=self.key)
        b.send(experimentReady55=name, jobs=list(b.jobs))
