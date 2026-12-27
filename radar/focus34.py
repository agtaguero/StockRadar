"""Owner-thread controls for the focused, read-only market monitor."""

import os
import re
import time

from . import channels34 as ch
from . import delivery43, gaps43, quality44, sources17, sql41, store, timing, trading, watch18
from . import sentinel34 as worker
from .sentinel34 import setup as setup
from .symbols import STOCK

JOB = "tryChannel34"
OPERATIONS = {
    "focus34",
    "saveFocus34",
    "pauseFocus34",
    "channel34",
    "report44",
    "stop44",
    quality44.JOB,
    JOB,
}
JOBS = {JOB, quality44.JOB}


def parse(x, enabled):
    codes = list(
        dict.fromkeys(filter(None, re.split(r"[\s,，、;；]+", str(x.get("codes", "")).strip())))
    )
    if len(codes) > worker.LIMIT or not all(STOCK.fullmatch(c) for c in codes):
        raise ValueError("请提供不超过 30 个沪深 A 股六位代码")
    if str(x.get("interval")) not in ("3", "5", "10", "15", "30"):
        raise ValueError("请选择 3、5、10、15 或 30 秒")
    if x.get("background") is True and not enabled:
        raise ValueError("请先启用重点监测，再允许退出后继续运行")
    return dict(
        codes=codes,
        interval=int(x["interval"]),
        enabled=enabled,
        attached=os.getpid(),
        suspended=False,
        east=sources17.enabled(),
        **{
            k: x.get(k) is True
            for k in ("watch", "positions", "ledger", "background", "authorizedFirst")
        },
    )


def _observation(db, previous):
    """Keep a running session across preference edits, start fresh after a pause or library switch."""
    if (
        worker.allowed(previous)
        and previous.get("session43")
        and type(previous.get("after43")) is int
        and previous["after43"] >= 0
    ):
        return dict(session43=previous["session43"], after43=previous["after43"])
    after = db.execute("SELECT COALESCE(MAX(id),0) FROM alerts").fetchone()[0]
    return dict(session43=time.time_ns(), after43=after)


def summary(core, t=None):
    t = t or timing.now()
    home = core.home
    db = core.db.connection
    live = core.mode == "live"
    cfg = {**worker.DEFAULT, **(ch.read(home / worker.CONFIG, strict=True) if live else {})}
    book = ch.read(home / worker.HEART) if live else {}
    active = live and worker.running(home)
    targets = worker.resolve(db, cfg)
    quotes = []
    for c in targets[: worker.LIMIT]:
        q = max(
            (core.q.get(c, {}), book.get("quotes", {}).get(c, {})),
            key=lambda q: (q.get("time") or "", store.usable_tick(q)),
        )
        age = worker.seconds(t, q.get("time")) if live else None
        label = timing.quality(q, t, core.mode)
        if label == timing.LIVE and not worker.age_ok(q, t):
            label = "超出 45 秒"
        gap = (
            book.get("gaps", {}).get(c, {})
            if active
            and cfg["enabled"]
            and book.get("session43") == cfg.get("session43")
            and book.get("gapSession") == gaps43.session(t)
            else {}
        )
        quotes.append(
            dict(
                code=c,
                name=q.get("name", "等待数据"),
                price=q.get("price"),
                stamp=q.get("time"),
                age=age,
                label=label,
                source=q.get("source", "—"),
                gap=gap,
            )
        )
    elapsed = worker.seconds(t, book.get("beat"))
    status = (
        "示例数据"
        if not live
        else "暂停中"
        if not cfg["enabled"] and active
        else "已暂停"
        if not cfg["enabled"]
        else "等待启动"
        if not active
        else "心跳延迟"
        if elapsed is not None and elapsed > 40
        else book.get("status", "正在启动")
    )
    logs = [dict(r) for r in db.execute("SELECT * FROM focuslog34 ORDER BY id DESC LIMIT 100")]
    return dict(
        demo=not live,
        phase=timing.phase(t),
        manualNotice=trading.describe(t.date())["notice"] if live and trading.manual(t.date()) else "",
        now=worker.stamp(t),
        cfg={k: cfg[k] for k in worker.DEFAULT},
        status=status,
        running=active,
        metrics=list(book.get("metrics", {}).values()),
        quotes=quotes,
        skipped=max(0, len(targets) - worker.LIMIT),
        delivery=book.get("delivery", ""),
        fault=book.get("error", ""),
        beat=book.get("beat", ""),
        checked=book.get("checked", ""),
        next=book.get("next", ""),
        channel=ch.public(home) if live else dict(quote=False, phone="", detail=False),
        logs=logs,
        receipts=delivery43.summary(db),
        protected=sql41.active(),
    )


class Desk:
    def __init__(self, b):
        self.b = b
        self.next_attempt = 0
        self.proc = None
        self.last = ""
        self.logid = 0
        self.active = False

    def attach(self):
        c = self.b.core
        if c.mode != "live":
            return
        self.logid = c.db.connection.execute("SELECT COALESCE(MAX(id),0) FROM focuslog34").fetchone()[0]
        path = c.home / worker.CONFIG
        cfg = ch.read(path)
        if cfg.get("enabled"):
            cfg.update(_observation(c.db.connection, cfg))
            cfg.update(attached=os.getpid(), suspended=False, east=sources17.enabled())
            ch.write(path, cfg)
            self.active = True
            self.ensure()

    def detach(self, switch=False):
        if not self.active:
            return
        self.active = False
        path = self.b.core.home / worker.CONFIG
        cfg = ch.read(path)
        if cfg and cfg.get("attached") == os.getpid():
            cfg.update(attached=0, suspended=switch)
            ch.write(path, cfg)
            if switch or not cfg.get("background"):
                delivery43.cancel(self.b.core.db.connection)

    def ensure(self):
        if not self.active or time.monotonic() < self.next_attempt:
            return
        self.next_attempt = time.monotonic() + 15
        home = self.b.core.home
        if self.proc and self.proc.poll() is None:
            return
        self.proc = worker.start(home)

    def poll(self, t):
        if not self.active:
            return
        self.ensure()
        b = self.b
        c = b.core
        book = ch.read(c.home / worker.HEART)
        key = (book.get("beat"), book.get("checked"), book.get("status"))
        if not book or key == self.last:
            return
        self.last = key
        rows = [
            r
            for r in book.get("quotes", {}).values()
            if (worker.age_ok(r, t) or timing.confirmed(r, t, today=False))
            and store.advances(r, c.q.get(r["code"]))
        ]
        alarms = c.accept(rows) if rows else []
        if rows:
            b.check_risk()
            alarms.extend(watch18.observe(c, [q["code"] for q in rows]))
        for a in c.db.connection.execute(
            "SELECT * FROM focuslog34 WHERE id>? ORDER BY id", (self.logid,)
        ):
            self.logid = a["id"]
            if a["kind"] != "推送":
                alarms.append(dict(message=a["message"]))
        if alarms:
            b.notify(alarms)
        if rows or alarms:
            b.send(state=b.snapshot(), focusTick34=True)
        else:
            b.send(focusTick34=True)

    def request(self, op, x):
        b = self.b
        c = b.core
        if op == "focus34":
            return summary(c)
        if op == "report44":
            return dict(quality44.report(c, x), busy=quality44.JOB in b.jobs)
        if op == "stop44":
            if quality44.JOB in b.jobs:
                b.jobs[quality44.JOB].set()
            return dict(stopping=True)
        if c.mode != "live":
            raise ValueError("示例数据不会开启本机后台服务或推送，请先切换到联网行情")
        path = c.home / worker.CONFIG
        if op == quality44.JOB:
            file = c.home / "live.sqlite3"
            t = timing.now()
            b.hub.run(quality44.JOB, lambda token, post: quality44.maturities(file, t, token))
            return dict(busy=True)
        if op == "channel34":
            if JOB in b.jobs:
                raise ValueError("请等待渠道测试结束")
            alert = c.db.connection.execute("SELECT COALESCE(MAX(id),0) FROM alerts").fetchone()[0]
            ch.set_channel(c.home, x, alert)
            if x.get("type") == "phone":
                delivery43.cancel(c.db.connection)
            return summary(c)
        if op == JOB:
            if x.get("confirm") is not True:
                raise ValueError("请确认发送测试消息")
            phone = ch.read(c.home / ch.PRIVATE, strict=True).get("phone")
            if not phone:
                raise ValueError("尚未授权推送")
            b.hub.run(JOB, lambda token, post: ch.send(phone) if not token.is_set() else "")
            return dict(pending=True)
        if op == "pauseFocus34":
            cfg = ch.read(path, strict=True)
            cfg.update(enabled=False, attached=0, background=False)
            ch.write(path, cfg)
            self.active = False
            delivery43.cancel(c.db.connection)
        elif op == "saveFocus34":
            cfg = parse(x, x.get("enabled") is True)
            if sql41.active():
                cfg["background"] = False
            if cfg["enabled"] and not worker.resolve(c.db.connection, cfg):
                raise ValueError("没有重点股票。请填写代码或选择持仓、重点关注，黑名单将排除")
            if cfg["enabled"]:
                cfg.update(_observation(c.db.connection, ch.read(path, strict=True)))
            ch.write(path, cfg)
            self.active = cfg["enabled"]
            if not self.active:
                delivery43.cancel(c.db.connection)
            if self.active:
                self.next_attempt = 0
                self.ensure()
        return summary(c)

    def receive(self, name, event, arg, token):
        if name not in JOBS or token is not self.b.jobs.get(name) or event == "progress":
            return
        del self.b.jobs[name]
        if name == quality44.JOB:
            self.b.send(
                jobs=list(self.b.jobs),
                outcomes44=dict(fault="已停止核验")
                if token.is_set()
                else dict(fault=arg)
                if event == "error"
                else arg,
            )
            return
        self.b.send(
            jobs=list(self.b.jobs),
            testChannel34=arg if event == "done" else "测试未通过，请检查网络或机器人权限",
        )
