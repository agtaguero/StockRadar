"""Small live task registry. Handles never confer new model authority or carry input values."""

import secrets
import time
from collections import deque

from radar.ai import agent as agent662
from radar.ai import cloud_jobs
from radar.ai import historical_trials as experiment55
from radar.ai import model_comparison as contest56
from radar.ai import session_controller as cloud50
from radar.ai import training_desk as study59
from radar.app import exchange as exchange60
from radar.app import market_desk as work50
from radar.app import merge as merge60
from radar.app import research_desk as research52
from radar.app import workspace_jobs
from radar.base import database as sql41
from radar.base import timing
from radar.portfolio import workspace as cockpit35
from radar.research import close_schedule as closeplan50
from radar.workers import collector as collector41
from radar.workers import monitor_worker as sentinel34

OPERATIONS = {
    "runtime60",
    "stopTask60",
    "pauseTask60",
    "pauseAccount60",
    "tray60",
    "exchangePage60",
    "discard60",
}
TITLES = {
    "refresh": ("更新关注行情与日线", "home"),
    "tick": ("刷新关注报价", "home"),
    "market": ("更新市场行情", "market"),
    "detail": ("读取个股行情", "profile50"),
    "scan": ("筛选活跃股票", "select"),
    "sweep": ("盘后全市场扫描", "sweep"),
    "backupLocal": ("本机安全备份", "vault41"),
    "compact17": ("整理资料库", "center17"),
    "history17": ("下载历史日线", "center17"),
    "calendar17": ("交易日历核对", "center17"),
    "calendarAuto": ("自动核验后续年度日历", "center17"),
    "syncAdjust17": ("更新复权资料", "center17"),
    "quality": ("核对数据状态", "quality30"),
    "diagnose17": ("数据诊断", "center17"),
    "panorama": ("市场全景", "mood"),
    "flows": ("市场资金", "funds28"),
    "crosscheck": ("核对多源行情", "quality30"),
    "maintain25": ("资料补全", "data25"),
    "refresh30": ("分批更新资料", "quality30"),
    "wide50": ("同步沪深行情", "market50"),
    "cache50": ("打开行情缓存", "market50"),
    "close50": ("生成收盘复盘和推荐", "review50"),
    "detail50": ("更新个股资料", "profile50"),
    "reports50": ("补充财务资料", "ideas50"),
    "studyBars50": ("补充历史行情", "ideas50"),
    "track50": ("核对历史推荐", "ideas50"),
    "audit64": ("检验每日推荐", "ideas50"),
    "viewport50": ("更新可见报价", "market50"),
    "boardCycle50": ("刷新行情排名", "market50"),
    "expand50": ("扩充研究资料", "ideas50"),
    "checkPool50": ("检查股票池", "ideas50"),
    "timeline50": ("个股时间线", "profile50"),
    "profileFlow50": ("更新个股资金", "profile50"),
    "historyPreview55": ("核对历史操盘输入", "lab55"),
    "historyRun55": ("历史逐日操盘", "lab55"),
    "contestPreview56": ("核对同场对照资料", "arena56"),
    "contestRun56": ("同场对照", "arena56"),
    "preparing59": ("准备匿名练习", "challenge59"),
    "habits59": ("交易行为复盘", "habits59"),
    "screen26": ("策略选股", "formula26"),
    "tester26": ("验证策略", "tester26"),
    "replay32": ("历史池回测", "replay32"),
    "joint30": ("联合回测", "joint30"),
    "minutes18": ("盘中异动", "minute18"),
    "study22": ("信号检验", "study22"),
    "research52": ("策略研究", "factor53"),
    agent662.JOB: ("助手 · 自主研究", ""),
    "planLogin662": ("ChatGPT 登录", "model29"),
    "planCheck662": ("检查 ChatGPT 登录网络", "model29"),
    "planModels662": ("刷新订阅模型", "model29"),
    "planLogout662": ("断开订阅会话", "model29"),
    "rank15": ("多策略评分", "multi"),
    "auction15": ("竞价留档", "multi"),
    "backtest16": ("策略回测", "lab16"),
    "validation20": ("样本外验证", "lab16"),
    "learn47": ("本机模型训练", "quant47"),
    "quotes47": ("本机模拟报价", "quant47"),
    "demo47": ("离线模拟", "quant47"),
    **{k: ("云端模拟 · " + v, "cloud50") for k, v in cloud_jobs.TITLES.items()},
}
RESEARCH = {
    "coverage": ("历史数据体检", "coverage52"),
    "factors": ("多因子评分", "factor53"),
    "custom": ("自定义策略选股", "strategy54"),
    "validate": ("策略验证", "strategy54"),
    "learn": ("机器学习验证", "learn57"),
    "paper": ("收盘策略模拟", "strategy54"),
    "remind": ("收盘策略提醒", "strategy54"),
}
STOP = (
    {"sweep", "history17", "research52", "refresh30", "audit64", workspace_jobs.DETAIL, workspace_jobs.TRACK}
    | workspace_jobs.BULK
    | experiment55.JOBS
    | contest56.JOBS
    | study59.JOBS
    | agent662.JOBS
)
PAUSE = {experiment55.JOB, contest56.JOB, agent662.JOB}


def timestamp():
    return timing.now().isoformat(" ", timespec="seconds")


class Jobs(dict):
    """Behaves like the existing GUI-owned token map. Worker threads only call get()."""

    def __init__(self):
        super().__init__()
        self.items60 = {}
        self.history = deque(maxlen=35)

    def __setitem__(self, name, token):
        if name in self:
            if self[name] is token:
                return
            self._finish(name, "已替换")
        super().__setitem__(name, token)
        if name != "panoramaWide":
            self.items60[name] = dict(
                id=secrets.token_hex(12), at=timestamp(), start=time.monotonic(), error=False
            )

    def received(self, name, event):
        if event == "error" and name in self.items60:
            self.items60[name]["error"] = True

    def _finish(self, name, status=""):
        v = self.items60.pop(name, None)
        if not v:
            return
        self.history.appendleft(
            dict(
                name=name,
                at=timestamp(),
                id=v["id"],
                failed=v["error"],
                state=status,
                seconds=max(0, round(time.monotonic() - v["start"], 1)),
                token=self[name],
                info=v.get("info", TITLES.get(name, ("后台计算", ""))),
            )
        )

    def __delitem__(self, name):
        self._finish(name)
        super().__delitem__(name)

    def pop(self, name, *args):
        self._finish(name)
        return super().pop(name, *args)

    def clear(self):
        self.items60.clear()
        self.history.clear()
        super().clear()

    def recent(self):
        rows = []
        for r in self.history:
            state = r["state"] or (
                "已停止" if r["token"].is_set() else "未完成" if r["failed"] else "已结束"
            )
            title, page = r["info"]
            if rows and (rows[-1]["title"], rows[-1]["state"]) == (title, state):
                rows[-1]["n"] += 1
            else:
                rows.append(
                    dict(title=title, page=page, seconds=r["seconds"], state=state, at=r["at"], n=1)
                )
        return rows

    def verify(self, name, key):
        if (
            not isinstance(name, str)
            or name not in self
            or not key
            or self.items60.get(name, {}).get("id") != key
            or self[name].is_set()
        ):
            raise ValueError("这项任务已结束或重新开始，请刷新后重试")


class Desk:
    def __init__(self, b):
        self.b = b
        self.preview = None
        self.wake = ""
        self.last = None

    def clear(self):
        if self.preview:
            self.preview.token = ""
        self.preview = None

    def poll(self, t):
        if self.preview and not self.preview.remaining():
            self.clear()
            self.b.send(discarded60=True)
        if self.last and (t - self.last).total_seconds() > 45:
            self.wake = t.isoformat(" ", timespec="seconds")
        self.last = t

    def _active(self):
        b = self.b
        rows = []
        for name, v in b.jobs.items60.items():
            desc = TITLES.get(name, ("后台计算", ""))
            if name == "research52":
                desc = RESEARCH.get(b.plus.desks[research52].active, desc)
            v["info"] = desc
            stop = b.jobs[name].is_set()
            paused = False
            if name in PAUSE:
                module = {
                    contest56.JOB: contest56,
                    experiment55.JOB: experiment55,
                    agent662.JOB: agent662,
                }[name]
                paused = b.plus.desks[module].paused.is_set()
            rows.append(
                dict(
                    id=v["id"],
                    name=name,
                    title=desc[0],
                    page=desc[1],
                    started=v["at"],
                    seconds=max(0, round(time.monotonic() - v["start"], 1)),
                    stopping=stop,
                    paused=paused,
                    canStop=not stop and name in STOP,
                    canPause=not stop and name in PAUSE,
                )
            )
        return rows

    def status(self):
        b = self.b
        c = b.core
        db = c.db.connection
        planes = b.plus.desks
        cloud = planes[cloud50]
        work = planes[work50]
        plan = closeplan50.badge(work.plan, work.cfg, timing.now()) if c.mode == "live" else {}
        row = (
            db.execute("SELECT id,status FROM simulations47 ORDER BY id DESC LIMIT 1").fetchone()
            if c.mode == "live"
            else None
        )
        tray = b.window.continuity.tray_available()
        return dict(
            active=self._active(),
            history=b.jobs.recent(),
            mode=c.mode,
            wake=self.wake,
            now=timestamp(),
            close=work.card.get("day", "") if work.card else "",
            scheduled=c.mode == "live" and work.cfg["enabled"],
            network=c.mode == "live" and work.cfg["network"],
            plan=plan,
            online=c.mode == "live" and c.config["auto"],
            seconds=c.config["interval"],
            cloud=dict(
                id=cloud.active,
                label=cloud.label,
                enabled=bool(cloud.attached and cloud.active and cloud.auth),
            ),
            local=dict(id=row[0], state=row[1]) if row else None,
            available=bool(tray),
            tray=c.config["tray"],
            backup=c.config["dailyBackup"],
            lastBackup=b.services.backup_day,
            protected=sql41.active(),
            independent=dict(collector=collector41.running(c.home), monitor=sentinel34.running(c.home)),
            inventory=exchange60.inventory(db),
            labels=exchange60.LABELS,
        )

    def _control(self, op, x):
        b = self.b
        name = x.get("name")
        b.jobs.verify(name, x.get("id"))
        if op == "pauseTask60":
            if name not in PAUSE or type(x.get("paused")) is not bool:
                raise ValueError("这项任务不支持暂停")
            if name == agent662.JOB:
                b.plus.desks[agent662].control("pause" if x["paused"] else "resume")
            else:
                b.plus.request(
                    "pause55" if name == experiment55.JOB else "pause56", dict(paused=x["paused"])
                )
        elif name not in STOP or x.get("confirm") is not True:
            raise ValueError("请确认停止当前任务")
        elif name == agent662.JOB:
            b.plus.desks[agent662].control("stop")
        elif name in experiment55.JOBS:
            b.plus.request("stop55", {})
        elif name in contest56.JOBS:
            b.plus.request("stop56", {})
        elif name in study59.JOBS:
            b.plus.request("stop59", dict(job=name))
        elif name == "research52":
            b.plus.desks[research52].detach()
        elif name == "refresh30":
            b.plus.request("stopRefresh30", {})
        elif name == "audit64":
            b.audit64.stop()
        elif name == "history17":
            b.hub.request("stop17", {})
        elif name == "sweep":
            b.jobs[name].set()
            b.scan.update(stage="正在暂停", message="等待当前网络请求返回")
            b.send(scan=b.scan)
        else:
            b.plus.request("stopWork50", dict(name=name))
        b.send(jobs=list(b.jobs))

    def request(self, op, x):
        b = self.b
        c = b.core
        if op == "exchangePage60":
            if not self.preview:
                raise ValueError(merge60.EXPIRED)
            hidden = cockpit35.preferences(c.db.connection).get("hideBalance", False)
            return self.preview.page(c.mode, x, hide=hidden)
        if op == "discard60":
            if self.preview and self.preview.token == x.get("token"):
                self.clear()
            return {}
        if op in ("stopTask60", "pauseTask60"):
            self._control(op, x)
        elif op == "tray60":
            if type(x.get("tray")) is not bool or (
                x["tray"] and not b.window.continuity.tray_available()
            ):
                raise ValueError("当前桌面没有可用托盘，可以最小化窗口继续")
            c.db.configure({"tray": x["tray"]})
            c.config["tray"] = x["tray"]
            b.send(state=b.snapshot())
        elif op == "pauseAccount60":
            if (
                x.get("confirm") is not True
                or type(x.get("id")) is not int
                or x.get("source") not in ("cloud", "local")
            ):
                raise ValueError("请选择运行中的模拟账户并确认")
            is_cloud = x["source"] == "cloud"
            if is_cloud:
                cloud = b.plus.desks[cloud50]
                if not cloud.auth or cloud.active != x["id"]:
                    raise ValueError("本轮授权已结束")
            else:
                row = c.db.connection.execute(
                    "SELECT id FROM simulations47 WHERE status='running'"
                ).fetchone()
                if not row or row[0] != x["id"]:
                    raise ValueError("本轮模拟已停止")
            b.plus.request(
                "controlCloud50" if is_cloud else "controlQuant47",
                dict(id=x["id"], action="pause", confirm=True),
            )
            b.send(state=b.snapshot())
        elif op != "runtime60":
            raise ValueError("未知任务操作")
        return self.status()
