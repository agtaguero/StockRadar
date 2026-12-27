"""Minute monitor and subscriptions. No price returned here can change a daily bar."""

import time
from datetime import datetime

from radar.base import timing
from radar.base.symbols import STOCK
from radar.market import alert_records
from radar.market import data_center as center17
from radar.market import intraday as minute18
from radar.market import minute_archive as archive25
from radar.strategy import subscriptions as watch18

JOB = "minutes18"
OPERATIONS = {"minute18", "settingsMinute18", "refreshMinute18", "stopMinute18", "watch18"}
DEFAULTS = dict(pool="watch", codes=[], auto=False, notify=False)


def setup(db):
    watch18.setup(db)
    db.execute("""CREATE TABLE IF NOT EXISTS minute18_notices (
        code TEXT,kind TEXT,last TEXT NOT NULL,PRIMARY KEY(code,kind))""")


def validate(core, x):
    if (
        not isinstance(x, dict)
        or x.get("pool") not in ("watch", "local", "custom")
        or any(type(x.get(k)) is not bool for k in ("auto", "notify"))
    ):
        raise ValueError("请检查分钟监测范围与开关")
    codes = x.get("codes")
    if not isinstance(codes, list) or len(codes) > 20 or (not codes and x["pool"] == "custom"):
        raise ValueError("请指定 1 至 20 只本地股票")
    if any(not isinstance(c, str) or not STOCK.fullmatch(c) or c not in core.q for c in codes):
        raise ValueError("请先载入指定股票的本地报价")
    return dict(pool=x["pool"], codes=list(dict.fromkeys(codes)), auto=x["auto"], notify=x["notify"])


def select(core, settings, focus):
    data = core.db.snapshot()
    blocked = {w["code"] for w in data["watch"] if w["group"] == "黑名单"}
    local = [c for c in core.q if STOCK.fullmatch(c) and c not in blocked]
    if settings["pool"] == "watch":
        codes = [
            r["code"]
            for r in data["positions"] + data["watch"]
            if r["code"] in core.q and r["code"] not in blocked
        ] or local[:10]
    elif settings["pool"] == "custom":
        codes = settings["codes"]
    else:
        codes = local
    return [
        c
        for c in dict.fromkeys([focus, *codes])
        if c in core.q and c not in blocked and STOCK.fullmatch(c)
    ][:20]


def notices(core, events):
    if core.mode != "live":
        return []
    db = core.db.connection
    result = []
    with db:
        for e in events:
            c, kind, stamp = e["code"], e["kind"], e["time"]
            if not e["eligible"] or c not in core.q:
                continue
            last = db.execute(
                "SELECT last FROM minute18_notices WHERE code=? AND kind=?", (c, kind)
            ).fetchone()
            if (
                last
                and (datetime.fromisoformat(stamp) - datetime.fromisoformat(last[0])).total_seconds()
                < 300
            ):
                continue
            db.execute("INSERT OR REPLACE INTO minute18_notices VALUES(?,?,?)", (c, kind, stamp))
            msg = f"{e['name']} · {e['label']} {e['price']:.2f} 元　{e['detail']}"
            alert_records.append(db, c, stamp, msg)
            result.append(dict(message=msg))
    return result


def collect(items, mode, token, post):
    packets = []
    errors = []
    for i, (code, q, bars) in enumerate(items):
        if token.wait(0.5 if i and mode == "live" else 0):
            break
        post("progress", f"更新分钟线　{i + 1} / {len(items)}　{code}")
        try:
            packets.append(minute18.fetch(code, q, bars, mode, timing.now()))
        except (RuntimeError, ValueError, OSError, KeyError, StopIteration) as exc:
            errors.append(f"{code} · {str(exc)[:180] or '分钟数据不可用'}")
    return packets, errors


class Monitor:
    def __init__(self, b):
        self.b = b
        core = b.core
        self.settings = validate(core, center17.read(core.db.connection, "minutes18", DEFAULTS))
        self.focus = ""
        self.packets = []
        self.progress = ""
        self.errors = []
        self.last = None
        self.cached = set()
        if core.mode == "live":
            cache = center17.read(core.db.connection, "cache18", [])
            self.packets = [p for p in cache if p.get("code") in core.q and p.get("mode") == "live"]
            self.cached = {p["code"] for p in self.packets}

    def poll(self, t):
        if (
            self.settings["auto"]
            and timing.phase(t) == timing.LIVE
            and JOB not in self.b.jobs
            and not {"quality", "history17", "sweep"}.intersection(self.b.jobs)
            and (self.last is None or time.monotonic() - self.last >= 60)
        ):
            self.last = time.monotonic()
            if select(self.b.core, self.settings, self.focus):
                self.request("refreshMinute18", {"code": self.focus})

    def view(self, period=1, code=""):
        if type(period) is not int or period not in (1, 5, 15, 30, 60):
            raise ValueError("不支持的分钟周期")
        if not isinstance(code, str):
            raise ValueError("股票代码格式错误")
        data = minute18.analyze(self.packets, period, code, self.b.core.mode, timing.now())
        errors = self.errors.copy()
        if self.cached:
            errors.append(f"保留 {len(self.cached)} 只上次缓存，仅供查看，不触发提醒。")
            for item in data["events"] + data["stocks"]:
                if item["code"] in self.cached or item.get("kind") == "sector":
                    item["eligible"] = False
                    if item.get("quality") == timing.LIVE:
                        item["quality"] = "上次缓存"
        return dict(
            **data,
            settings=self.settings,
            busy=JOB in self.b.jobs,
            progress=self.progress,
            errors=errors,
        )

    def request(self, op, x):
        b = self.b
        core = b.core
        if op == "watch18":
            watch18.save(core, x)
            return b.snapshot()
        if op == "minute18":
            return self.view(x.get("period", 1), x.get("code", ""))
        if op == "stopMinute18":
            if JOB in b.jobs:
                b.jobs[JOB].set()
            return dict(jobs=list(b.jobs))
        if JOB in b.jobs:
            raise ValueError("请等待本轮更新结束或先停止")
        settings = validate(core, x.get("settings", self.settings))
        if settings != self.settings:
            center17.write(core.db.connection, "minutes18", settings)
            self.settings = settings
        if op == "settingsMinute18":
            self.focus = ""
            return dict(settings=self.settings)
        focus = x.get("code", "")
        if not isinstance(focus, str) or (focus and (not STOCK.fullmatch(focus) or focus not in core.q)):
            raise ValueError("请先载入这只股票")
        codes = select(core, settings, focus)
        if not codes:
            raise ValueError("监测范围暂无可用股票，请先刷新行情或调整范围")
        self.focus = focus
        self.codes = codes
        items = [(c, dict(core.q[c]), core.bars(c)) for c in codes]
        mode = core.mode
        self.progress = "正在准备分钟数据"
        self.last = time.monotonic()
        return b.hub.run(JOB, lambda token, post: collect(items, mode, token, post))

    def receive(self, event, arg, token):
        b = self.b
        if event == "progress":
            self.progress = arg
            b.send(minuteProgress=arg)
            return
        self.progress = ""
        b.jobs.pop(JOB, None)
        packet = dict(minuteReady=True, jobs=list(b.jobs))
        try:
            if event == "error":
                raise ValueError(arg)
            if token.is_set():
                packet["message"] = "已停止，本轮数据未应用"
            else:
                packets, self.errors = arg
                archive25.record_minutes(b.core, packets)
                latest = {p["code"]: p for p in self.packets}
                self.cached = set(self.codes)
                for p in packets:
                    c = p["code"]
                    if c not in latest or latest[c]["time"] <= p["time"]:
                        latest[c] = p
                        self.cached.discard(c)
                self.packets = [latest[c] for c in self.codes if c in latest]
                self.cached.intersection_update(latest)
                if b.core.mode == "live":
                    center17.write(b.core.db.connection, "cache18", self.packets)
                    if self.settings["notify"]:
                        alerts = notices(b.core, self.view()["events"])
                        if alerts:
                            b.notify(alerts)
                            packet["state"] = b.snapshot()
                if not packets and self.errors:
                    packet["message"] = "分钟数据暂不可用，请查看来源提示"
        except Exception as exc:
            self.errors = [str(exc)[:220]]
            packet["message"] = f"分钟更新失败 · {exc}"
            b.services.record_error(exc)
        b.send(**packet)
