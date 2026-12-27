"""Five-session simulation. The Qt owner holds authorization, session lifecycle and commits."""

import secrets
import time as clock
from datetime import datetime

from radar.ai import audit as audit50
from radar.ai import capabilities as modelprofile50
from radar.ai import cloud_engine as paper50
from radar.ai import cloud_jobs, cloud_policy, cloud_results, cloud_schedule, decision_protocol
from radar.ai import decision_inputs as pilot50
from radar.ai import example as example50
from radar.ai import format_check as trial50
from radar.ai import providers as model29
from radar.ai import selection_exercise as picklesson50
from radar.ai import transport as transport29
from radar.backtest import five_sessions as session47
from radar.backtest import intraday_flows as liveflow50
from radar.base import database as sql41
from radar.base import timing
from radar.market import flow_evidence as flow50
from radar.market import snapshots as market50
from radar.market.snapshots import stamp
from radar.research import screen_comparison as contrast50

JOBS = {*cloud_jobs.TITLES, trial50.JOB}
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
STATE = {"running": "运行中", "paused": "已暂停", "finished": "周报已生成", "ended": "提前结束"}


class Desk:
    def __init__(self, b):
        self.b = b
        self.trial = trial50.Trial(b)
        self.review_mode = None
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
        self.reset_day()

    @property
    def db(self):
        return self.b.core.db.connection

    @property
    def models(self):
        return self.b.plus.desks[model29].paper

    def reset_day(self):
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

    def cancel_tasks(self, *names):
        for name in names or JOBS:
            token = self.b.jobs.pop(name, None)
            if token:
                token.set()
            task = self.tasks.pop(name, None)
            if name == cloud_jobs.SERIES and task:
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
        return dict(
            tray=tray,
            hide=bool(tray and self.b.core.config["tray"]),
            secure=secure,
            idle=getattr(guard, "timeout", 0) if secure else 0,
            review=self.review_mode() if self.review_mode is not None else "off",
        )

    def _disarm(self):
        if self.controls:
            self.controls.invalidate()
        self.trial.reset()
        self.auth = None
        self.ticket = None
        self.cancel_tasks()
        self.reset_day()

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
                    self.pause(s, t, "会话已结束，需重新授权。期间不补单")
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
                    self.pause(s, timing.now(), "已退出或切换资料库，请重新授权。期间不补单")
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
                (
                    self.progress[k]
                    for k in (cloud_jobs.CALL, cloud_jobs.MARKET, cloud_jobs.LIST, cloud_jobs.INPUTS)
                    if k in self.progress
                ),
                "",
            ),
        )

    def notify(self, message=""):
        if self.controls:
            self.controls.sync()
        if self.attached:
            self.b.send(
                cloudChanged50=True,
                cloudBadge50=self.badge(),
                jobs=list(self.b.jobs),
                **(dict(message=message) if message else {}),
            )

    def commit(self, s):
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

    def pause(self, s, t, reason):
        self._disarm()
        if stamp(t) < s["clock"]:
            t = datetime.fromisoformat(s["clock"])
        if s["status"] == "running":
            cloud_policy.cancel_scan(s, t)
            paper50.control(s, "pause", t)
            if s["status"] == "paused":
                paper50.event(s, t, "pause", reason)
            self.commit(s)

    def invalidated(self):
        stale = bool(self.ticket or self.trial.ticket or self.trial.report or self.trial.config)
        self.trial.reset()
        self.ticket = None
        if self.auth is not None and not self.models.current(self.auth):
            s = audit50.read(self.db, active=True)
            self._disarm()
            if s:
                self.pause(s, timing.now(), "模型设置或密钥发生变化，需要重新授权")
            self.notify()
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
        return dict(cloud_policy.model_identity(snap), ready=not reason, reason=reason)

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
            caption=cloud_policy.caption(s, t, self.auth.limits.wait() if self.auth else 0) if s else "",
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
        meta = cloud_policy.model_identity(settings)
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
            fields=decision_protocol.UNITS,
            structured=meta["provider"] in ("openai", "chatgpt")
            and decision_protocol.schema(meta["model"], "scout") is not None,
            scouts=decision_protocol.SCOUT,
            decisions=decision_protocol.prompt(
                "decide", levels=bool(cfg.get("priceReview")), rebalance=bool(cfg.get("rebalance"))
            ),
        )
        self.ticket = (auth, preview, clock.monotonic(), stamp(t))
        return preview

    @staticmethod
    def _expired(created, then, t):
        return (
            clock.monotonic() - created > 300 or stamp(t) < then or cloud_policy.elapsed(t, then) > 300
        )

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
            cloud_policy.cancel_scan(s, t)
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
        self.commit(s)
        if self.active:
            self.auth = auth
        self.notify()
        self.poll(t)
        return self.page({"id": s["id"]})

    def request(self, op, x):
        if op == picklesson50.OP:
            if not self.attached or self.locked():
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
            if self.locked():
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
                return self.trial.preview(
                    self.models.prepare(), cloud_policy.model_identity(settings), t, x
                )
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
        cloud_policy.cancel_scan(s, t)
        paper50.control(s, x["action"], t)
        self.commit(s)
        self.notify()
        return self.page({"id": s["id"]})

    def _rotate(self, s, t):
        if stamp(t) < s["clock"]:
            self.pause(s, t, "本机时间倒退，已暂停云端请求，请先校时")
            self.notify()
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
            and (today < day or cloud_policy.missing_close(s))
        ):
            if not self.end_day or self.end_day.date() != t.date():
                self.end_day = t
            defer = (t - self.end_day).total_seconds() < 45
        if paper50.roll(s, t, defer_today=defer):
            closed = s["status"] == "finished" or s["today"]["day"] != today
            if closed:
                self.cancel_tasks()
                self.reset_day()
                if defer:
                    self.end_day = t
            self.commit(s)
            self.notify("云端模拟 · " + s["message"] if closed else "")
        return s["status"] == "running" and s["today"]["day"] == str(t.date())

    def poll(self, t):
        if not self.attached or self.b.core.mode != "live" or self.locked():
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
                self.pause(s, t, "本轮授权已失效，请重新授权")
                self.notify()
                return
            if self._rotate(s, t):
                cloud_jobs.advance(self, s, t)
            if self.active and self.status == s["status"] and not self.tasks:
                self.wake = cloud_schedule.next_check(
                    s,
                    t,
                    version,
                    listed=self.directory.get("day") == str(t.date()),
                    last_tick=self.last_tick,
                )
        except Exception:
            self.fail_closed()

    def locked(self):
        guard = getattr(getattr(self.b, "window", None), "guard", None)
        return getattr(self.b, "sensitive", False) is True or getattr(guard, "locked", False) is True

    def fail_closed(self):
        self._disarm()
        issue = "云端模拟更新未完成，已停止请求。请检查磁盘或数据完整性后恢复。"
        try:
            s = audit50.read(self.db, active=True)
            if s:
                self.pause(s, timing.now(), issue)
        except Exception:
            self.active = None
            self.label = "请检查本地存储"
        self.fault = issue
        if self.controls and not self.active:
            self.controls.sync("fault")
        self.b.services.record_error(issue)
        self.notify(issue)

    def receive(self, name, event, arg, token):
        cloud_results.receive(self, name, event, arg, token)
