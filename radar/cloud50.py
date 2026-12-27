"""Five-session cloud experiments. All authority, requests and commits belong to the Qt owner."""

import secrets
import time as clock
from datetime import datetime, time, timedelta

from . import (
    audit50,
    cloud_schedule,
    contrast50,
    dossier50,
    example50,
    flow50,
    impact50,
    levels50,
    liveflow50,
    market50,
    model29,
    modelprofile50,
    paper50,
    picklesson50,
    pilot50,
    quality30,
    score50,
    scout50,
    session47,
    sql41,
    timing,
    transport29,
    trial50,
    usage50,
    work50,
)
from .market50 import INDEX, dump, stamp

LIST, MARKET, INPUTS, SERIES, TICK, CALL = (
    "cloudList50",
    "cloudMarket50",
    "cloudInfo50",
    "cloudSeries50",
    "cloudTick50",
    "cloudCall50",
)
MONEY = "cloudFlow50"
JOBS = {LIST, MARKET, INPUTS, SERIES, TICK, CALL, MONEY, trial50.JOB}
OPERATIONS = {
    *trial50.OPERATIONS,
    picklesson50.OP,
    "cloud50",
    "previewCloud50",
    "discardPreview50",
    "authorizeCloud50",
    "controlCloud50",
    "evidence50",
    "cloudHistory50",
    "samePlan50",
    "exampleReport50",
    "screenCheck50",
}
TITLES = {
    LIST: "正在核对沪深清单",
    MARKET: "正在核对全市场报价",
    INPUTS: "正在补充候选资料",
    SERIES: "后台更新候选日线、资金及公告",
    TICK: "正在核对新报价",
    MONEY: "后台核对盘中资金时点",
    CALL: "等待云端模型回答",
}
STATE = {"running": "运行中", "paused": "已暂停", "finished": "周报已生成", "ended": "提前结束"}


def _elapsed(t, stamp):
    return (t - datetime.fromisoformat(stamp)).total_seconds() if stamp else float("inf")


def _ceil_second(t):
    """Whole-second deadlines must never shorten a mandatory wait."""
    return t + timedelta(microseconds=1_000_000 - t.microsecond) if t.microsecond else t


def _model(snapshot):
    return {k: snapshot[k] for k in ("provider", "providerName", "model", "endpoint")}


def _conflict(core, c, at, price):
    seen = core.q.get(c, {})
    return bool(seen.get("time") == at and seen.get("price") != price) or dossier50.price_conflict(
        core.db.connection, c, at
    )


def _account(core, s, rows, t):
    """A late contradiction of the decision sample invalidates even an otherwise fresh fill."""
    db = core.db.connection
    reported = getattr(rows, "disputed", ())
    rows = [
        q
        for q in rows
        if isinstance(q, dict) and (market50.stock(q.get("code")) or q.get("code") == INDEX)
    ]
    codes = [q["code"] for q in rows]
    halted = quality30.trading_halts(db, codes, t)
    blocked = {c for (c,) in db.execute("SELECT code FROM watch WHERE group_name='黑名单'")}
    conflicts = {
        (q["code"], q["time"])
        for q in rows
        if isinstance(q.get("time"), str) and _conflict(core, q["code"], q["time"], q.get("price"))
    }
    conflicts.update(reported)
    for o in s["pending"]:
        if _conflict(core, o["code"], o["sample"], o["proposal"]):
            conflicts.add((o["code"], o["sample"]))
    levels = s.get("watchLevels", {})
    for i, row in enumerate(levels.get("items", [])):
        c = row["code"]
        if _conflict(core, c, row["at"], row["base"]):
            conflicts.add((c, row["at"]))
        hit = levels.get("hits", {}).get(str(i))
        if hit and _conflict(core, c, hit["at"], hit["value"]):
            conflicts.add((c, hit["at"]))
    if session47.window(t) == "close":
        for trade in impact50.trades(s):
            c = trade["code"]
            for at, value in (
                (trade["sample"], trade["proposal"]),
                (trade["time"], trade["quote"] / 100),
            ):
                if _conflict(core, c, at, value):
                    conflicts.add((c, at))
        for c in impact50.needs(s) | set(s["book"]["holdings"]):
            row = s["observations"].get(c)
            if row and c in s["today"]["closes"] and _conflict(core, c, row["time"], row["price"]):
                conflicts.add((c, row["time"]))
        for c, row in s.get("sample", {}).get("rows", {}).items():
            if (c, row["at"]) in conflicts or _conflict(core, c, row["at"], row["start"]):
                row["issue"] = "判断前报价存在同秒冲突"
    valid = paper50.mark(s, t, rows, halted=halted, conflicts=conflicts, blocked=blocked)
    return valid, conflicts


def _missing_close(s):
    required = set(s["book"]["holdings"]) | {INDEX} | score50.needs(s) | impact50.needs(s)
    return required - set(s["today"]["closes"])


def _incomplete(scan):
    return bool(scan and not scan.get("abandoned") and scan["index"] < scan["parts"])


def _cancel_scan(s, t):
    scan = s["scan"]
    if _incomplete(scan):
        scan["abandoned"] = True
        paper50.event(
            s,
            t,
            "expire",
            f"本批初选已中断，仅完成 {scan['index']}/{scan['parts']} 批，不据此下单",
            scan=scan.copy(),
        )


def _room_for_scan(s, t, minutes, *, before_final=False):
    """No request for further scans beyond consent, known costs or the afternoon cut-off."""
    remaining = s["today"]["callsLeft"] - int(before_final)
    scans = s["today"]["scans"] + int(before_final)
    batches = s["scan"]["parts"]
    if scans >= s["config"]["scans"] or remaining < batches + 1 or usage50.stop(s):
        return False
    due = t + timedelta(minutes=minutes)
    end = datetime.combine(t.date(), session47.CUTOFF)
    return due + timedelta(seconds=batches * pilot50.gap(s["config"])) < end


def _empty(s, t, answer):
    day = s["today"]
    day["waits"] += 1
    day["decisions"] += 1
    note = "各批均未入围，本次保持空仓。"
    minutes = answer.get("revisit", 0)
    if minutes and _room_for_scan(s, t, minutes):
        s.update(rescan=True, decisionDue=stamp(t + timedelta(minutes=minutes)))
        note += f"模型安排 {minutes} 分钟后重新扫描，限连续交易时段"
    elif minutes:
        note += "剩余时段或用量不足，无法执行重选"
    else:
        note += "今天继续跟踪指数，不再调用模型"
    paper50.event(s, t, "empty", note, number=s["serial"])


def _next_check(retry):
    due = datetime.fromisoformat(retry).time()
    if due >= session47.CUTOFF:
        return "今天只跟踪估值"
    if time(11, 30) <= due < time(13):
        return "13:00 后再检查"
    return f"{retry[11:]} 后再检查"


def _caption(s, t, throttle=0):
    if s["status"] != "running":
        return s["message"]
    day = s["today"]
    if stamp(t) < s["clock"]:
        return "本机时间倒退，已停止发送与成交"
    if day["day"] != str(t.date()):
        return f"等待 {day['day']} 开市"
    if not session47.window(t):
        return (
            "等待收盘报价"
            if t.hour >= 14
            else "午休，13:00 后继续"
            if t.time() >= time(11, 30)
            else "等待 09:30 开盘"
        )
    if session47.window(t) == "close":
        pending = len(_missing_close(s))
        if pending == 0:
            return "收盘价已核实，正在结算"
        return f"还有 {pending} 项收盘待核实，15:05 起或当天唤醒后最多再核对 45 秒"
    if s["pending"]:
        return f"{len(s['pending'])} 笔模拟委托等待决策后的新报价"
    if issue := usage50.stop(s):
        return issue + "，继续跟踪持仓估值"
    if day.get("modelStop"):
        return day["modelStop"]
    if not day["callsLeft"]:
        return "今日请求已用完，继续跟踪持仓估值"
    if s.get("serviceWait", "") > stamp(t):
        return "按服务要求等待至 " + s["serviceWait"][11:] + "，继续跟踪持仓估值"
    if s["retry"] > stamp(t):
        if s["scan"].get("shortfall"):
            return f"仅 {s['scan']['valid']:,} 只符合要求，未调用模型 · " + _next_check(s["retry"])
        if s["retry"][11:] == "13:00:00" and s["scan"].get("abandoned"):
            return "上午时段不足以完成分批初选，13:00 后重新取价"
        if s["retry"][11:] == "15:00:00" and s["scan"].get("abandoned"):
            return "今天剩余时段不足以完成初选，继续跟踪持仓"
        return f"等待 {s['retry'][11:]} 重试"
    scan = s["scan"]
    if _incomplete(scan):
        caption = f"云端初选已完成 {scan['index']} / {scan['parts']} 批"
        if throttle:
            return caption + f" · 本机每分钟请求已满，约 {throttle} 秒后再检查"
        if _elapsed(t, s["lastCall"]) < pilot50.gap(s["config"]):
            ready = datetime.fromisoformat(s["lastCall"]) + timedelta(seconds=pilot50.gap(s["config"]))
            caption += " · 下一批最早 " + _ceil_second(ready).strftime("%H:%M:%S")
        return caption
    if levels50.requested(s, t):
        return "观察价位已触及，等待下一笔行情确认"
    if s.get("watchLevels"):
        return f"正在跟踪 {len(s['watchLevels']['items'])} 个观察价位 · {s['watchLevels']['stop'][11:]} 到期"
    if s["decisionDue"] > stamp(t):
        due = datetime.fromisoformat(s["decisionDue"]).time()
        if time(11, 30) <= due < time(13):
            return "模型安排的复查落在午休，13:00 后重新核价"
        if due >= session47.CUTOFF:
            return "模型安排的复查已过委托截止时间，今天仅跟踪估值"
        return f"模型安排 {s['decisionDue'][11:]} 后复查，限连续交易时段"
    if scan.get("completed") and not s["candidates"] and not s["book"]["holdings"]:
        return "等待空仓重新扫描" if s["rescan"] else "整轮未入围，今天只跟踪指数"
    if throttle:
        return f"本机每分钟请求已满，约 {throttle} 秒后再检查"
    return "等待本次行情或模型判断"


class Desk:
    def __init__(self, b):
        self.b = b
        self.trial = trial50.Trial(b)
        self.refresh_on_attach = False
        self.attached = False
        self.active = None
        self.label = ""
        self.overview = None
        self.status = ""
        self.days = 0
        self.fault = ""
        self.tasks = {}
        self.progress = {}
        self.ticket = None
        self.preview_serial = 0
        self.planning_key = None
        self.auth = None
        self.directory = {}
        self.flows = liveflow50.Cache()
        self.lesson = picklesson50.Lesson()
        self._reset()

    @property
    def db(self):
        return self.b.core.db.connection

    @property
    def models(self):
        return self.b.plus.desks[model29].paper

    def _reset(self):
        self.wake = None
        self.flows.clear()
        self.reminder = None
        self.parts = []
        self.inputs = None
        self.early = {}
        self.attempted = set()
        self.degraded = set()
        self.flow_budget = flow50.MAX_PUBLIC
        self.picks = []
        self.last_tick = None
        self.tick_error = None
        self.end_day = None

    def _cancel(self, *names):
        for name in names or JOBS:
            token = self.b.jobs.pop(name, None)
            if token:
                token.set()
            task = self.tasks.pop(name, None)
            if name == SERIES and task:
                self.attempted.difference_update(task[3].get("codes", ()))
            self.progress.pop(name, None)

    @property
    def controls(self):
        return getattr(getattr(self.b, "window", None), "continuity", None)

    def runtime(self):
        win = getattr(self.b, "window", None)
        tray = (
            self.controls.tray_available() if self.controls else getattr(win, "has_tray", False) is True
        )
        guard = getattr(win, "guard", None)
        secure = sql41.active()
        config = getattr(self.b.plus.desks.get(work50), "cfg", {})
        return dict(
            tray=tray,
            hide=bool(tray and self.b.core.config["tray"]),
            secure=secure,
            idle=getattr(guard, "timeout", 0) if secure else 0,
            review="full"
            if config.get("enabled") and config.get("network")
            else "local"
            if config.get("enabled")
            else "off",
        )

    def _disarm(self):
        if self.controls:
            self.controls.invalidate()
        self.trial.reset()
        self.auth = None
        self.ticket = None
        self._cancel()
        self._reset()

    def attach(self):
        if self.attached:
            return
        self.attached = True
        if self.b.core.mode != "live":
            if self.refresh_on_attach:
                self.refresh_on_attach = False
                self._refresh_authority()
            return
        s = audit50.read(self.db, active=True)
        if s:
            if stamp(timing.now()) >= s["clock"]:
                t = timing.now()
                if s["status"] == "running":
                    self._pause(s, t, "会话已结束，需重新授权。期间不补单")
                elif paper50.roll(s, t):
                    audit50.save(self.db, s)
            self._active(s)
        else:
            self._active(audit50.read(self.db))
        if self.controls:
            self.controls.sync()
        if self.refresh_on_attach:
            self.refresh_on_attach = False
            self._refresh_authority()

    def _refresh_authority(self):
        if self.attached:
            self.b.send(cloudReset50=True, cloudBadge50=self.badge(), jobs=list(self.b.jobs))

    def detach(self):
        # A locked window can keep its web page. Its consent form and running badge are stale
        # once detached, even when no more timer events are scheduled after unlocking.
        self.refresh_on_attach |= bool(
            self.active or self.ticket or self.trial.ticket or self.trial.report or self.trial.config
        )
        self.refresh_on_attach |= bool(self.lesson.ticket)
        self.lesson.reset()
        self.attached = False
        self._disarm()
        if self.active:
            try:
                s = audit50.read(self.db, active=True)
                if s and s["status"] == "running":
                    self._pause(s, timing.now(), "已退出或切换资料库，请重新授权。期间不补单")
            except Exception:
                # An interrupted write cannot grant authority. attach() always starts disarmed.
                self.fault = "退出时未能归档暂停记录"
        self.active = None
        if self.controls:
            self.controls.sync()

    def _active(self, s):
        self.wake = None
        self.active = s["id"] if s and s["status"] in paper50.ACTIVE else None
        self.status = s["status"] if s else ""
        self.days = len(s["daily"]) if s else 0
        self.label = STATE[self.status] if s else ""
        self.overview = None
        if s and s.get("book"):
            book = s["book"]
            values = book["holdings"].values()
            equity = book["cash"] + sum(p["qty"] * p["mark"] for p in values)
            last = s.get("lastDecision") or {}
            self.overview = dict(
                equity=equity / 100,
                rate=round(equity / s["config"]["capital"] - 100, 4),
                size=len(values),
                mark=s.get("lastMark"),
                decision=last.get("time"),
                orders=len(last.get("orders") or ()) if last else None,
            )

    def badge(self):
        return dict(
            id=self.active,
            label=self.label,
            overview=self.overview,
            status=self.status,
            days=self.days,
            issue=self.fault,
            task=next(
                (self.progress[k] for k in (CALL, MARKET, LIST, INPUTS) if k in self.progress), ""
            ),
        )

    def _notify(self, message=""):
        if self.controls:
            self.controls.sync()
        if self.attached:
            self.b.send(
                cloudChanged50=True,
                cloudBadge50=self.badge(),
                jobs=list(self.b.jobs),
                **(dict(message=message) if message else {}),
            )

    def _commit(self, s):
        previous, days = self.status, self.days
        audit50.save(self.db, s)
        self._active(s)
        if not self.active:
            self._disarm()
        self.fault = ""
        if self.controls and self.attached:
            if self.status == "finished" and previous != self.status:
                self.controls.sync("finish")
            elif self.status == "paused" and previous == "running":
                self.controls.sync("paused")
            elif self.status == "running" and self.days > days:
                self.controls.sync("close")

    def _pause(self, s, t, reason):
        self._disarm()
        if stamp(t) < s["clock"]:
            t = datetime.fromisoformat(s["clock"])
        if s["status"] == "running":
            _cancel_scan(s, t)
            paper50.control(s, "pause", t)
            if s["status"] == "paused":
                paper50.event(s, t, "pause", reason)
            self._commit(s)

    def invalidated(self):
        stale = bool(self.ticket or self.trial.ticket or self.trial.report or self.trial.config)
        self.trial.reset()
        self.ticket = None
        if self.auth is not None and not self.models.current(self.auth):
            s = audit50.read(self.db, active=True)
            self._disarm()
            if s:
                self._pause(s, timing.now(), "模型设置或密钥发生变化，需要重新授权")
            self._notify()
        elif stale:
            self._refresh_authority()

    def _model_status(self):
        snap = self.models.snapshot()
        reason = snap["reason"]
        if (
            not snap["cloud"]
            or (snap["provider"] != "chatgpt" and transport29.endpoint(snap["endpoint"])[1])
            or snap["auth"] == "none"
        ):
            reason = "请选择 OpenAI 或其他有密钥的云端模型，本轮不使用本地模型"
        return dict(_model(snap), ready=not reason, reason=reason)

    def page(self, x=None):
        x = x or {}
        s = audit50.read(self.db, x.get("id"))
        t = timing.now()
        self.planning_key = paper50.planning_key(t)
        return dict(
            **paper50.planning(t),
            demo=self.b.core.mode != "live",
            active=self.active,
            settings=self._model_status(),
            runtime=self.runtime(),
            trial=self.trial.state(),
            defaults=pilot50.DEFAULTS,
            bounds=pilot50.BOUNDS,
            progress=self.progress.copy(),
            fault=self.fault,
            authorized=self.auth is not None and self.models.current(self.auth),
            session=audit50.view(s, curve=x.get("curve", bool(s and s["weekly"])) is True),
            contrasts=contrast50.summary(self.db, s["id"]) if s else None,
            parameters=modelprofile50.hints(s["model"]) if s else None,
            caption=_caption(s, t, self.auth.limits.wait() if self.auth else 0) if s else "",
            history=audit50.sessions(self.db, x.get("roundPage", 1)),
            journal=audit50.journal(self.db, s["id"], x.get("page", 1), x.get("category", "all"))
            if s
            else None,
        )

    def preview(self, x, t):
        self.trial.ticket = None
        self.ticket = None
        settings = self._model_status()
        if not settings["ready"]:
            raise ValueError(settings["reason"])
        auth = self.models.prepare()
        meta = _model(settings)
        existing = audit50.read(self.db, active=True)
        if existing:
            if x.get("id") != existing["id"] or existing["status"] != "paused":
                raise ValueError("请先暂停或结束当前实验")
            if existing["model"] != meta:
                raise ValueError("请恢复本轮原有服务、模型与地址，或结束后重新启动")
            if stamp(t) < existing["clock"]:
                raise ValueError("本机时间倒退，暂停恢复")
            cfg = {k: existing["config"].get(k, v) for k, v in pilot50.DEFAULTS.items()}
            if "full" in x or "config" in x:
                raise ValueError("恢复时不能更改原定日期和配置")
            full = False
            dates = existing["dates"]
        else:
            if x.get("id") is not None:
                raise ValueError("此轮已结束，请新建")
            cfg = pilot50.configuration(x.get("config", {}))
            full = x.get("full", False)
            dates = paper50.schedule(t, full)
        directory = market50.stored(self.db, "directory")
        size = len(directory.get("names", {})) if directory.get("complete") else 0
        cost = pilot50.cost_hint(cfg, size or 5300)
        if cost["daily"] < cost["minCalls"]:
            raise ValueError(
                f"完整初选和首次决策预计至少需要 {cost['minCalls']} 次请求，请增大批次或调整上限"
            )
        self.preview_serial += 1
        preview = dict(
            serial=self.preview_serial,
            id=existing["id"] if existing else None,
            config=cfg,
            dates=dates,
            full=full,
            partial=not existing and paper50.partial(dates, t),
            model=meta,
            runtime=self.runtime(),
            parameters=modelprofile50.hints(meta),
            budget=cost,
            listed=size,
            check=secrets.token_urlsafe(20),
            remaining=existing["today"]["callsLeft"] if existing else cost["daily"],
            fields=pilot50.UNITS,
            structured=meta["provider"] in ("openai", "chatgpt")
            and pilot50.schema(meta["model"], "scout") is not None,
            scouts=pilot50.SCOUT,
            decisions=pilot50.prompt(
                "decide", levels=bool(cfg.get("priceReview")), rebalance=bool(cfg.get("rebalance"))
            ),
        )
        self.ticket = (auth, preview, clock.monotonic(), stamp(t))
        return preview

    @staticmethod
    def _expired(created, then, t):
        return clock.monotonic() - created > 300 or stamp(t) < then or _elapsed(t, then) > 300

    def _check_plan(self, t):
        if not self.ticket and (self.planning_key is None or self.active):
            return
        key = paper50.planning_key(t)
        changes = {}
        if key != self.planning_key:
            self.planning_key = key
            changes["cloudPlan50"] = paper50.planning(t)
        if self.ticket:
            _, plan, created, then = self.ticket
            stale = self._expired(created, then, t)
            if (draft := changes.get("cloudPlan50")) and plan["id"] is None:
                dates = draft["fullDates" if plan["full"] else "dates"]
                stale |= dates != plan["dates"] or paper50.partial(dates, t) != plan["partial"]
            if stale:
                changes["cloudExpired50"] = plan["serial"]
                self.ticket = None
        if changes:
            self.b.send(**changes)

    def _authorize(self, x, t):
        ticket, self.ticket = self.ticket, None
        if not ticket or x.get("confirm") is not True or x.get("costs") is not True:
            raise ValueError("请先核对本轮授权范围与费用")
        auth, plan, created, then = ticket
        if (
            x.get("check") != plan["check"]
            or self._expired(created, then, t)
            or not self.models.current(auth)
        ):
            raise ValueError("授权预览失效，请重新确认参数与模型")
        s = audit50.read(self.db, active=True)
        if (
            plan["id"] is None
            and not s
            and paper50.schedule(t, plan["full"]) == plan["dates"]
            and paper50.partial(plan["dates"], t) == plan["partial"]
        ):
            s = paper50.new(plan["config"], plan["model"], t, full=plan["full"])
        elif s and s["id"] == plan["id"] and s["status"] == "paused" and s["model"] == plan["model"]:
            paper50.control(s, "resume", t)
            _cancel_scan(s, t)
        else:
            raise ValueError("日期或实验状态已变化，请重新预览")
        self._disarm()
        if s["status"] == "running":
            paper50.event(
                s,
                t,
                "consent",
                "已确认本轮自动请求、公开资料范围和可能的模型费用",
                model=s["model"],
                config=s["config"],
                dates=s["dates"],
            )
        self._commit(s)
        if self.active:
            self.auth = auth
        self._notify()
        self.poll(t)
        return self.page({"id": s["id"]})

    def request(self, op, x):
        if op == picklesson50.OP:
            if not self.attached or self._locked():
                self.lesson.reset()
                raise ValueError("请在解锁资料库后重新开始练习")
            return self.lesson.request(self.db, x)
        if op == "exampleReport50":
            if x:
                raise ValueError("教学示例不接受实验编号或输入数据")
            return example50.show()
        if op == "cloud50":
            return self.page(x)
        if op == "samePlan50":
            return audit50.same_plan(self.db, x.get("id"))
        if op == "cloudHistory50":
            return audit50.sessions(self.db, x.get("page", 1))
        if op == "screenCheck50":
            return contrast50.detail(self.db, x.get("id"), x.get("day"), x.get("revision"))
        if op == "evidence50":
            return audit50.detail(self.db, x)
        if self.b.core.mode != "live" or not self.attached:
            raise ValueError("请切换至联网行情，云端实盘行情模拟不使用演示数据")
        t = timing.now()
        if op == trial50.STOP:
            self.trial.reset()
            return self.trial.state()
        if op in (*trial50.OPERATIONS, "previewCloud50", "authorizeCloud50"):
            if self._locked():
                self.ticket = None
                self.trial.reset()
                raise ValueError("请在解锁后重新核对请求")
            if trial50.JOB in self.b.jobs:
                raise ValueError("先等示例完成，或停止本次示例测试")
        if op in trial50.OPERATIONS:
            self.ticket = None
            if self.active or audit50.read(self.db, active=True):
                raise ValueError("已有进行中的实验，不能发起示例测试")
            if op == trial50.PREVIEW:
                self.trial.ticket = None
                settings = self._model_status()
                if not settings["ready"]:
                    raise ValueError(settings["reason"])
                return self.trial.preview(self.models.prepare(), _model(settings), t, x)
            return self.trial.start(x, t, self.models.current)
        if op == "discardPreview50":
            if self.ticket:
                plan = self.ticket[1]
                if (
                    type(x.get("serial")) is int
                    and x["serial"] == plan["serial"]
                    and x.get("check") == plan["check"]
                ):
                    self.ticket = None
            return {}
        if op == "previewCloud50":
            return self.preview(x, t)
        if op == "authorizeCloud50":
            return self._authorize(x, t)
        if (
            op != "controlCloud50"
            or x.get("confirm") is not True
            or x.get("action") not in ("pause", "end")
        ):
            raise ValueError("请确认暂停或提前结束")
        s = audit50.read(self.db, x.get("id"))
        if not s or s["id"] != x.get("id") or s["id"] != self.active:
            raise ValueError("本轮已结束，请刷新")
        self._disarm()
        if stamp(t) < s["clock"]:
            t = datetime.fromisoformat(s["clock"])
        _cancel_scan(s, t)
        paper50.control(s, x["action"], t)
        self._commit(s)
        self._notify()
        return self.page({"id": s["id"]})

    def _run(self, name, s, t, work, **meta):
        self.tasks[name] = (s["id"], str(t.date()), session47.window(t), meta)
        self.progress[name] = TITLES[name]
        self.b.hub.run(name, work)

    def _limited(self, s, t):
        return (
            bool(self.controls and self.controls.prompt is not None)
            or s["retry"] > stamp(t)
            or s.get("serviceWait", "") > stamp(t)
            or _elapsed(t, s["lastCall"]) < pilot50.gap(s["config"])
            or bool(s["today"].get("modelStop"))
            or s["today"]["callsLeft"] <= 0
            or bool(usage50.stop(s))
            or self.auth.limits.slot.locked()
            or self.auth.limits.wait() > 0
        )

    def _call(self, s, t, kind, packet, **meta):
        if self._limited(s, t) or not paper50.live(s, t) or not self.models.current(self.auth):
            return
        limit = modelprofile50.output_limit(s["config"].get("outputLimit", 2048))
        marker = (s["id"], s["today"]["day"], kind, s["scan"].get("observed"), packet.get("part"))
        advice, self.reminder = self.reminder, None
        if advice and advice[0] == marker:
            revised = dict(packet, formatReminder=pilot50.REMINDERS[advice[1]])
            if len(dump(revised)) <= 65536:
                packet = revised
        raw = dump(packet)
        if len(raw) > 65536:
            raise ValueError("本次研究材料超出消息限制，请减小每批数量")
        prompt = pilot50.prompt(
            kind, levels=packet.get("priceReview") is True, rebalance=packet.get("rebalance") is True
        )
        # Persist a reservation BEFORE any socket may be opened. Never replay an ambiguous request.
        # Keep fractional seconds for the configured gap. Both old and new
        # reservation timestamps are parsed with datetime.fromisoformat.
        s["lastCall"] = t.isoformat(" ")
        s["serial"] += 1
        n = s["serial"]
        today = s["today"]
        today["calls"] += 1
        today["callsLeft"] -= 1
        size = len(raw) + len(prompt)
        today["inputChars"] += size
        if kind == "scout":
            s["scan"]["attempts"] += 1
            s["scan"]["sent"] += len(packet["rows"])
            text = f"初选 {packet['part']}/{packet['parts']} · {len(packet['rows'])} 只"
        else:
            text = f"交易判断 · {len(packet['rows'])} 只新报价"
            if signal := packet.get("priceTrigger"):
                levels = s.pop("watchLevels")
                today["advanced"] = today.get("advanced", 0) + 1
                text = f"价位提前复查 · {len(packet['rows'])} 只新报价"
                paper50.event(
                    s,
                    t,
                    "price",
                    f"#{signal['number']} 观察价位已连续确认，发起 #{n} 提前复查",
                    number=signal["number"],
                    levels=levels,
                    priceTrigger=signal,
                    nextNumber=n,
                )
        if kind == "decide" and s["config"].get("liveFlow"):
            count = sum("liveFlowAt" in row for row in packet["rows"])
            meta["liveFlowCount"] = count
            if count < len(packet["rows"]):
                if MONEY in self.tasks:
                    meta["liveFlowHint"] = "发送时盘中资金仍在查询"
                else:
                    meta["liveFlowHint"] = (
                        self.flows.issue(t) or "未附资金的股票缺少与当前报价相符的记录"
                    )
            text += f" · 盘中资金 {count}/{len(packet['rows'])}"
        if "formatReminder" in packet:
            text += " · 附本机校验提示"
        paper50.event(
            s,
            t,
            "request",
            f"#{n} {text} · 已预留 1 次请求",
            number=n,
            stage=kind,
            prompt=prompt,
            request=packet,
            chars=size,
            outputLimit=limit,
            reasoningEffort=modelprofile50.effort(self.auth.provider, self.auth.model, kind),
            model=s["model"],
            **meta,
        )
        self._commit(s)
        auth = self.auth
        self._run(
            CALL,
            s,
            t,
            lambda token, post: scout50.generate(
                auth, kind, packet, scout50.Dispatch(token, t), limit=limit
            ),
            stage=kind,
            number=n,
            packet=packet,
            marker=marker,
            sources=meta.get("sources", {}),
        )
        self._notify()

    def _ticks(self, s, t, decision=False):
        if TICK in self.tasks:
            return
        interval = 5 if s["pending"] else (
            20 if session47.window(t) == "close" else cloud_schedule.QUOTE_INTERVAL
        )
        if (
            not decision
            and self.last_tick
            and 0 <= (t - self.last_tick).total_seconds() < interval
            and session47.window(self.last_tick) == session47.window(t)
        ):
            return
        if session47.window(t) == "close":
            decision = False
            codes = _missing_close(s)
            if not codes:
                return
        else:
            codes = {INDEX, *s["book"]["holdings"]}
            codes.update(o["code"] for o in s["pending"])
            if decision:
                codes.update(p["code"] for p in s["candidates"])
            codes.update(levels50.watching(s, t))
        self.last_tick = t
        self._run(
            TICK,
            s,
            t,
            lambda token, post: scout50.quotes(codes, token, post, decision=decision),
            decision=decision,
        )

    def _enrich_early(self, s, t):
        if SERIES in self.tasks or usage50.stop(s) or not s["today"]["callsLeft"]:
            return
        candidates = self.picks if _incomplete(s["scan"]) else s["candidates"]
        codes = [
            c
            for c in dict.fromkeys([*s["book"]["holdings"], *(p["code"] for p in candidates)])
            if c not in self.attempted
        ]
        if not codes:
            return
        path = self.b.core.home / "live.sqlite3"
        disabled = set(self.degraded)
        self.attempted.update(codes)
        limit = min(self.flow_budget, len(codes))
        self.flow_budget -= limit
        self._run(
            SERIES,
            s,
            t,
            lambda token, post: scout50.prepare(path, codes, t, token, post, disabled, limit),
            codes=codes,
        )

    def _research(self, s, t):
        codes = sorted(
            set(s["book"]["holdings"]) | {p["code"] for p in s["candidates"]} | levels50.watching(s, t)
        )
        if not codes:
            # A deliberate cash position still needs contemporaneous index marks for comparison.
            self._ticks(s, t)
            return
        path = self.b.core.home / "live.sqlite3"
        if self.inputs is None:
            self._run(INPUTS, s, t, lambda token, post: scout50.supplement(path, codes, t, token, post))
            return
        self._enrich_early(s, t)
        self._ticks(s, t, decision=not self._limited(s, t))

    def _rotate(self, s, t):
        if stamp(t) < s["clock"]:
            self._pause(s, t, "本机时间倒退，已暂停云端请求，请先校时")
            self._notify()
            return False
        today = s["today"]["day"]
        # An absent or partial reply must not finalize an otherwise recoverable book.
        # Roll past missed days before acquiring today's quotes, never after the fifth session.
        day = str(t.date())
        defer = False
        if (
            s["status"] == "running"
            and self.auth
            and today <= day
            and day in s["dates"]
            and t.time() >= session47.FINAL
            and session47.window(t) == "close"
            and (today < day or _missing_close(s))
        ):
            if not self.end_day or self.end_day.date() != t.date():
                self.end_day = t
            defer = (t - self.end_day).total_seconds() < 45
        if paper50.roll(s, t, defer_today=defer):
            closed = s["status"] == "finished" or s["today"]["day"] != today
            if closed:
                self._cancel()
                self._reset()
                if defer:
                    self.end_day = t
            self._commit(s)
            self._notify("云端模拟 · " + s["message"] if closed else "")
        return s["status"] == "running" and s["today"]["day"] == str(t.date())

    def poll(self, t):
        if not self.attached or self.b.core.mode != "live" or self._locked():
            return
        self._check_plan(t)
        if not self.active:
            return
        try:
            version = audit50.change_token(self.db)
            if (
                self.wake
                and not self.tasks
                and self.wake.idle(t, version)
                and (self.status == "paused" or self.models.current(self.auth))
            ):
                return
            self.wake = None
            s = audit50.read(self.db, active=True)
            if not s:
                self._active(None)
                self._disarm()
                return
            if s["status"] == "running" and not self.models.current(self.auth):
                self._pause(s, t, "本轮授权已失效，请重新授权")
                self._notify()
                return
            if self._rotate(s, t):
                self._advance(s, t)
            if self.active and self.status == s["status"] and not self.tasks:
                self.wake = cloud_schedule.next_check(
                    s, t, version, listed=self.directory.get("day") == str(t.date()), last_tick=self.last_tick
                )
        except Exception:
            self._failure()

    def _locked(self):
        guard = getattr(getattr(self.b, "window", None), "guard", None)
        return getattr(self.b, "sensitive", False) is True or getattr(guard, "locked", False) is True

    def _failure(self):
        self._disarm()
        issue = "云端模拟更新未完成，已停止请求。请检查磁盘或数据完整性后恢复。"
        try:
            s = audit50.read(self.db, active=True)
            if s:
                self._pause(s, timing.now(), issue)
        except Exception:
            self.active = None
            self.label = "请检查本地存储"
        self.fault = issue
        if self.controls and not self.active:
            self.controls.sync("fault")
        self.b.services.record_error(issue)
        self._notify(issue)

    def _advance(self, s, t):
        day = s["today"]
        period = session47.window(t)
        if period == "live" and s.get("serviceWait", "") > stamp(t):
            self._ticks(s, t)
            return
        if period != "live":
            # The sender checks its own deadline immediately before transmission.
            # Allow an outstanding reply to report usage even at the lunch break.
            for name in (MARKET, INPUTS, SERIES, TICK, MONEY):
                if name in self.tasks and self.tasks[name][2] != period:
                    self._cancel(name)
            if period == "close":
                if not _missing_close(s):
                    paper50.roll(s, t, confirmed=True)
                    self._commit(s)
                    self._reset()
                    self._notify("云端模拟 · " + s["message"])
                else:
                    self._ticks(s, t)
                return
        elif s["pending"] or day.get("modelStop") or not day["callsLeft"] or usage50.stop(s):
            self._ticks(s, t)
            return
        # Establish the daily universe around opening, with a new attempt on an incomplete list.
        if self.directory.get("day") != day["day"]:
            if (
                cloud_schedule.DIRECTORY_START <= t.time() < session47.CUTOFF
                and LIST not in self.tasks
                and stamp(t) >= s["retry"]
            ):
                previous = market50.stored(self.db, "directory")
                if previous.get("day") == day["day"] and previous.get("complete"):
                    self.directory = previous
                else:
                    self._run(LIST, s, t, lambda token, post: scout50.collect(previous, token, post))
        if period != "live":
            return
        if (
            s["retry"] > stamp(t)
            or set(self.tasks) & {LIST, MARKET, CALL, INPUTS}
            or self.directory.get("day") != day["day"]
        ):
            self._ticks(s, t)
            return
        scan = s["scan"]
        if _incomplete(scan) and (not self.parts or _elapsed(t, scan["observed"]) > pilot50.BATCH_LIFE):
            _cancel_scan(s, t)
            self._commit(s)
            self._notify()
        if _incomplete(scan):
            if day["callsLeft"] < scan["parts"] - scan["index"] + 1:
                self._scan_shortfall(s, t, scan["parts"])
                self._notify()
                return
            if not self._limited(s, t):
                # Even an immediate answer cannot make this batch useful before the break.
                required = (scan["parts"] - scan["index"]) * pilot50.gap(s["config"])
                if t + timedelta(seconds=required) >= pilot50.session_end(t):
                    _cancel_scan(s, t)
                    self.parts = []
                    self.picks = []
                    self._cancel(SERIES)
                    morning = t.hour < 12
                    s["retry"] = stamp(
                        t.replace(hour=13 if morning else 15, minute=0, second=0, microsecond=0)
                    )
                    reason = (
                        "剩余时段不足以按间隔完成初选，午后重新取价"
                        if morning
                        else "剩余时段不足以完成初选，保留持仓估值"
                    )
                    paper50.event(s, t, "coverage", reason)
                    self._commit(s)
                    self._notify()
                    self._ticks(s, t)
                    return
                request = pilot50.scout_message(scan, self.parts[scan["index"]])
                if request["part"] == scan["parts"] and _room_for_scan(
                    s, t, pilot50.FREQUENCY[0], before_final=True
                ):
                    # This flag only depends on the approved budget and public time.
                    # Even the last batch has no information about previous picks or the book.
                    request["emptyReview"] = True
                self._call(s, t, "scout", request, providers=scan["providers"])
            self._ticks(s, t)
            return
        # Start a single optional public query just ahead of an expected check.
        # MONEY is never a prerequisite for TICK or CALL, including on a slow feed.
        if (
            s["config"].get("liveFlow")
            and scan
            and scan.get("completed")
            and not s["rescan"]
            and not scan.get("abandoned")
            and MONEY not in self.tasks
            and (_elapsed(t, s["decisionDue"]) >= -cloud_schedule.FLOW_LEAD or levels50.requested(s, t))
        ):
            codes = sorted(set(s["book"]["holdings"]) | {p["code"] for p in s["candidates"]})
            if codes and self.flows.start(t):
                self._run(MONEY, s, t, lambda token, post: liveflow50.fetch(codes, token))
        if s["decisionDue"] > stamp(t) and not levels50.requested(s, t):
            self._ticks(s, t)
            return
        if not scan or scan.get("abandoned") or s["rescan"]:
            if (
                s["rescan"]
                and scan
                and day["callsLeft"] < scan["parts"] + 1
                and not scan.get("abandoned")
            ):
                s["rescan"] = False
                paper50.event(s, t, "coverage", "本日余额不足以重新初选，继续跟踪已有观察名单")
                self._commit(s)
                self._notify()
            else:
                directory = self.directory
                batch = s["config"]["batch"]
                self._run(MARKET, s, t, lambda token, post: scout50.sweep(directory, batch, token, post))
                self._ticks(s, t)
                return
        self._research(s, t)
        self._ticks(s, t)

    def _report_error(self, s, t, name, reason, meta, *, status=0, retry_after=0):
        if name == SERIES:
            self.degraded.update(("bars", "news", "funds"))
            paper50.event(s, t, "gap", "候选日线、资金或公告接口异常，本轮继续使用已核验资料")
            self._commit(s)
            return
        if name == INPUTS:
            self.inputs = {c: dict(r) for c, r in self.early.items()}
            paper50.event(s, t, "gap", "补充资料不可用，仅使用有时间戳的公开报价")
            self._commit(s)
            return
        if name == TICK and not meta.get("decision"):
            if self.tick_error and (t - self.tick_error).total_seconds() < 180:
                # Suppress the repeated notice only. Rejections and frozen positions are final.
                if meta.get("marked") or s.get("_events"):
                    self._commit(s)
                return
            self.tick_error = t
        is_call = name == CALL
        s["today"]["errors"] += 1
        # Do not block marks or order expiry while observing the backoff.
        if is_call:
            s["errors"] += 1
        delay = 300 if name in (LIST, MARKET) else 90 if is_call else 45
        busy = is_call and status in (429, 503)
        if busy:
            delay = max(delay, retry_after)
        when = (_ceil_second(t) if is_call else t) + timedelta(seconds=delay)
        if busy:
            s["serviceWait"] = stamp(when)
            if when.date() > t.date() or when.time() >= session47.CUTOFF:
                s["today"]["modelStop"] = "服务等待时间超过今天的交易时段，今天只跟踪估值"
        if name != TICK or meta.get("decision"):
            s["retry"] = stamp(when)
        if is_call:
            reason = f"#{meta.get('number', s['serial'])} · {reason}"
            s["today"]["lastFailure"] = dict(
                time=stamp(t), stage=meta.get("stage"), text=reason, consecutive=s["errors"]
            )
        paper50.event(s, t, "error", reason, number=meta.get("number"), stage=meta.get("stage", name))
        permanent = 300 <= status < 400 or status in (400, 401, 403, 404, 405, 413, 415, 422)
        if is_call and (s["errors"] >= 3 or permanent or retry_after >= 86400):
            self._pause(s, t, f"{reason}。已暂停，检查模型配置后可恢复")
        else:
            self._commit(s)

    def receive(self, name, event, arg, token):
        if name == trial50.JOB:
            if self.attached and self.b.core.mode == "live" and not self._locked():
                self.trial.receive(event, arg, token, self.models.current)
            elif token is self.b.jobs.get(name):
                self.trial.reset()
            return
        if token is not self.b.jobs.get(name) or name not in self.tasks:
            return
        if event == "progress":
            if not token.is_set():
                self.progress[name] = str(arg)[:100]
                self.b.send(cloudProgress50=self.progress.copy(), cloudBadge50=self.badge())
            return
        if event in ("feature", "notice", "fund"):
            if (
                token.is_set()
                or name != SERIES
                or not self.attached
                or self._locked()
                or not self.auth
                or self.b.core.mode != "live"
                or not self.models.current(self.auth)
                or self.tasks[name][1] != str(timing.now().date())
            ):
                return
            c, item = arg
            if c not in self.tasks[name][3]["codes"]:
                return
            if event == "fund":
                info = flow50.evidence(item, c, market50.asof(timing.now()))
                if not info:
                    return
                try:
                    if not self.db.execute(
                        "SELECT 1 FROM funds28 WHERE code=? AND day=? AND kind='stock' AND reason=''",
                        (c, item["day"]),
                    ).fetchone():
                        dossier50.save(self.b.core, c, "stock", [item])
                        self.b.send(profileChanged50=c)
                except Exception:
                    self._failure()
                item = info
            if event in ("feature", "fund"):
                scout50.merge_features(self.early.setdefault(c, {}), item)
                if self.inputs is not None:
                    scout50.merge_features(self.inputs.setdefault(c, {}), item)
            else:
                try:
                    dossier50.save(self.b.core, c, "news", item)
                    self.b.send(profileChanged50=c)
                except Exception:
                    self._failure()
            return
        key, day, phase, meta = self.tasks.pop(name)
        self.b.jobs.pop(name, None)
        self.progress.pop(name, None)
        try:
            if token.is_set() or not self.attached or key != self.active or self.b.core.mode != "live":
                return
            s = audit50.read(self.db, active=True)
            t = timing.now()
            if not s or s["status"] != "running" or s["id"] != key:
                return
            if self._locked() or not self.models.current(self.auth):
                problem = (
                    self.models.snapshot()["reason"]
                    if self.auth and self.auth.provider == "chatgpt"
                    else ""
                )
                self._pause(s, t, problem or "应用已锁定或本轮授权已失效，未继续操作")
                return
            if s["today"]["day"] != day or str(t.date()) != day or stamp(t) < s["clock"]:
                return
            if name not in (LIST, SERIES, CALL) and phase != session47.window(t):
                return
            if name == MONEY:
                self.flows.receive(arg if event == "done" else ({}, False), t)
            elif event != "done":
                self._report_error(s, t, name, str(arg)[:200], meta)
            elif name == LIST:
                self.directory = arg
                market50.save(self.db, "directory", arg)
            elif name == MARKET:
                self._start_scan(s, t, *arg)
            elif name == SERIES:
                if arg:
                    self.degraded.update(arg)
                    labels = "、".join({"bars": "日线", "news": "公告", "funds": "资金"}[k] for k in arg)
                    paper50.event(s, t, "gap", f"连续未取得候选{labels}，本次初选停止补此项")
                    self._commit(s)
                self._enrich_early(s, t)
            elif name == INPUTS:
                for code, row in self.early.items():
                    if code in arg:
                        scout50.merge_features(arg[code], row)
                self.inputs = arg
                paper50.event(
                    s,
                    t,
                    "enrich",
                    f"候选及持仓 {len(arg)} 只，财报 {sum('roe' in x for x in arg.values())} 只，已确认日线 {sum('pct20' in x for x in arg.values())} 只，上次收盘资金 {sum('flowWan' in x for x in arg.values())} 只，公告概况 {sum('notices7' in x for x in arg.values())} 只",
                )
                self._commit(s)
            elif name == TICK:
                self._mark(s, t, arg, meta)
            elif name == CALL:
                self._answer(s, t, arg, meta)
        except Exception:
            self._failure()
            return
        finally:
            self._notify()

    def _scan_shortfall(self, s, t, count):
        if count + 1 > s["config"]["requests"]:
            self._pause(s, t, f"本次需要 {count} 批初选及至少一次决策。高于整日上限，已暂停")
            return
        self._cancel(SERIES)
        self.parts = []
        self.picks = []
        _cancel_scan(s, t)
        day = s["today"]
        s["rescan"] = False
        day["modelStop"] = (
            f"今日剩余 {day['callsLeft']} 次请求，不足以完成初选及判断。"
            "今天只跟踪估值，原授权和次日上限不变"
        )
        paper50.event(s, t, "coverage", day["modelStop"])
        self._commit(s)

    def _start_scan(self, s, t, frame, scan, parts):
        if _elapsed(t, scan["observed"]) > pilot50.STALE_SECONDS:
            self._report_error(s, t, MARKET, "市场报价已过期，待重新获取", {})
            return
        if s["config"].get("strictCoverage") and scan["valid"] < market50.MIN_LIST:
            scan.update(shortfall=True, abandoned=True)
            s.update(scan=scan, rescan=False, retry=stamp(t + timedelta(minutes=15)))
            paper50.event(
                s,
                t,
                "coverage",
                f"要求有效股票至少 5,000 只，本次仅 {scan['valid']:,} 只。未发送初选，"
                + _next_check(s["retry"]),
                scan=scan.copy(),
            )
            self._commit(s)
            if hasattr(self.b.plus, "offer"):
                self.b.plus.offer(self.directory, frame)
            return
        if s["today"]["callsLeft"] < len(parts) + 1:
            self._scan_shortfall(s, t, len(parts))
            return
        self._cancel(SERIES, MONEY)
        self.flows.clear()
        self.parts = parts
        self.picks = []
        self.early = {}
        self.attempted = set()
        self.degraded = set()
        self.flow_budget = flow50.MAX_PUBLIC
        self.inputs = None
        s.update(scan=scan, rescan=False, retry="")
        paper50.event(
            s,
            t,
            "scan",
            f"沪深 {scan['listed']} 只 · 有效 {scan['valid']} 只 · {scan['parts']} 批",
            scan=scan.copy(),
        )
        self._commit(s)
        if hasattr(self.b.plus, "offer"):
            self.b.plus.offer(self.directory, frame)

    def _mark(self, s, t, rows, meta):
        valid, conflicts = _account(self.b.core, s, rows, t)
        early = s["decisionDue"] > stamp(t)
        signal = None
        if early and meta["decision"] == levels50.requested(s, t):
            signal = levels50.check(s, t, valid, conflicts)
        if not valid or (meta["decision"] and not (valid.keys() - {INDEX})):
            self._report_error(
                s, t, TICK, "暂无有效新报价，未下单。将重新检查行情", dict(meta, marked=True)
            )
            return
        self.tick_error = None
        if meta["decision"] and paper50.live(s, t) and not s["pending"] and not self._limited(s, t):
            if early and not signal:
                self._commit(s)
                return
            packet = pilot50.decision_message(
                s, valid, t, self.inputs or {}, trigger=signal, flows=self.flows
            )
            self._call(s, t, "decide", packet, sources={k: q["source"] for k, q in valid.items()})
        else:
            self._commit(s)

    def _answer(self, s, t, arg, meta):
        answer, error, usage = arg.answer, arg.error, arg.usage
        number = meta["number"]
        if number != s["serial"]:
            return
        today = s["today"]
        today["outputChars"] += arg.size
        usage50.record(today, usage)
        if usage:
            paper50.event(
                s,
                t,
                "usage",
                f"#{number} 服务用量 · 输入 {usage['inputTokens']:,} · 输出 {usage['outputTokens']:,} token",
                number=number,
                usage=usage,
            )
        late = not paper50.live(s, t) or t >= pilot50.session_end(datetime.fromisoformat(s["lastCall"]))
        if error:
            if not late and (guide := pilot50.reminder(arg.size, error)):
                self.reminder = (meta["marker"], guide)
            self._report_error(s, t, CALL, error, meta, status=arg.status, retry_after=arg.retry_after)
            return
        if late:
            info = "已记录服务用量" if usage else "未收到服务用量"
            paper50.event(
                s,
                t,
                "expire",
                f"#{number} 回答已跨交易时段，{info}，未采纳这次判断",
                number=number,
                stage=meta["stage"],
            )
            self._commit(s)
            return
        packet = meta["packet"]
        if meta["stage"] == "scout":
            scan = s["scan"]
            if _elapsed(t, scan["observed"]) > pilot50.BATCH_LIFE:
                _cancel_scan(s, t)
                self._commit(s)
                return
            if packet["part"] != scan["index"] + 1:
                return
            scan["index"] += 1
            scan["seen"] += len(packet["rows"])
            today["maxSeen"] = max(today["maxSeen"], scan["seen"])
            names = {r[0]: r[1] for r in packet["rows"]}
            self.picks.extend(dict(p, number=number, name=names[p["code"]]) for p in answer["picks"])
            paper50.event(
                s,
                t,
                "scout",
                f"第 {scan['index']} 批 · 入围 {len(answer['picks'])} 只 · {answer['view']}",
                number=number,
                answer=answer,
            )
            if scan["index"] == scan["parts"]:
                if scan["seen"] != scan["valid"]:
                    raise ValueError("初选未覆盖所有批次")
                today["scans"] += 1
                scan["completed"] = stamp(t)
                s["candidates"] = self.picks
                self.parts = []
                self.picks = []
                paper50.event(
                    s,
                    t,
                    "coverage",
                    f"云端已完成 {scan['seen']} 只初选，保留 {len(s['candidates'])} 只",
                    scan=scan.copy(),
                )
                if not s["candidates"] and not s["book"]["holdings"]:
                    _empty(s, t, answer)
        else:
            try:
                for match in packet.get("priceTrigger", {}).get("matches", []):
                    if _conflict(
                        self.b.core, match["code"], match["sample"], match["first"]
                    ) or _conflict(self.b.core, match["code"], match["confirmed"], match["current"]):
                        raise ValueError("提前复查的报价发生同秒冲突，已放弃本次判断")
                paper50.accept(s, answer, packet, t, sources=meta.get("sources"))
            except ValueError as exc:
                self._report_error(s, t, CALL, str(exc), meta)
                return
            self.last_tick = None
        s.update(retry="", errors=0)
        today.pop("lastFailure", None)
        self._commit(s)
        if meta["stage"] == "scout":
            self._enrich_early(s, t)
