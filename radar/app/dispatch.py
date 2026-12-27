"""Resolve each operation and worker result against the active desktop services."""

import os
import tempfile
from pathlib import Path

from radar.ai import agent as agent662
from radar.ai import historical_trials as experiment55
from radar.ai import model_comparison as contest56
from radar.ai import providers as model29
from radar.ai import quant_controller as quant47
from radar.ai import research_chat as assistant29
from radar.ai import session_controller as cloud50
from radar.ai import training_desk as study59
from radar.app import manual as manual41
from radar.app import market_desk as work50
from radar.app import monitor_desk as focus34
from radar.app import research_desk as research52
from radar.app import routes as routes66
from radar.app import schedule_settings as updates63
from radar.backtest import historical_universe as replay32
from radar.backtest import joint as joint30
from radar.backtest import minute as lab39
from radar.backtest import strategy_grid as tester26
from radar.base.job_policy import BLOCKING
from radar.market import bar_versions as bars32
from radar.market import capital_flows as funds28
from radar.market import corporate_actions as rights33
from radar.market import disclosures as history30
from radar.market import etfs_and_bse as assets25
from radar.market import event_review as events29
from radar.market import fundamentals as finance28
from radar.market import gap_repair as data25
from radar.market import refresh_schedule as schedule31
from radar.market import security_status as facts41
from radar.market import universe_versions as pool32
from radar.market import watchlist_refresh as refresh30
from radar.portfolio import account as account37
from radar.portfolio import event_calendar as calendar38
from radar.portfolio import execution_review as profile40
from radar.portfolio import exercise as practice50
from radar.portfolio import workspace as cockpit35
from radar.research import forward_tracking as forward36
from radar.strategy import coverage_calendar as calendar31
from radar.strategy import formulas as formula26
from radar.strategy import sentiment_cycle as cycle27
from radar.strategy import strategy_alerts as alerts26
from radar.strategy import strategy_drafts as language29
from radar.strategy import versions as strategy54
from radar.workers import collector as collector41

DESKS = (
    agent662,
    study59,
    contest56,
    experiment55,
    research52,
    work50,
    practice50,
    cloud50,
    quant47,
    collector41,
    facts41,
    lab39,
    calendar38,
    account37,
    forward36,
    focus34,
    assistant29,
    calendar31,
    events29,
    finance28,
    funds28,
    joint30,
    language29,
    model29,
    refresh30,
    replay32,
    assets25,
    cycle27,
    data25,
    tester26,
)
SCREEN = "screen26"
# Desk factories and stateless modules share a single checked namespace.
# Store modules instead of bound methods so switching libraries cannot retain an old desk.
STATELESS = (
    strategy54, pool32, cockpit35, profile40, manual41, rights33, bars32, history30, alerts26, formula26,
)
REQUESTS = routes66.owners(
    *((module.OPERATIONS, module) for module in (*DESKS, *STATELESS)),
    ({"saveUpdates63"}, updates63),
    ({"stopScreen26"}, formula26),
)
RESULTS = routes66.owners(*((module.JOBS, module) for module in DESKS), ({SCREEN}, formula26))
OPERATIONS = frozenset(REQUESTS)
JOBS = frozenset(RESULTS)


def transfer(core, op, x, path):
    p = Path(path)
    if p.suffix.lower() != ".json" or p.resolve().is_relative_to(core.home.resolve()):
        raise ValueError("请选择软件数据目录外的 JSON 文件")
    if op in ("importFormula26", "importStrategy54"):
        if not p.is_file():
            raise ValueError("请选择普通策略文件")
        with p.open("rb") as f:
            if op == "importStrategy54":
                return dict(spec=strategy54.import_json(f.read(65537)))
            return dict(rule=formula26.import_json(f.read(65537)))
    if op not in ("exportFormula26", "exportStrategy54"):
        raise ValueError("未知策略文件操作")
    text = (
        strategy54.export_json(strategy54.load(core.db.connection, x.get("id"))["spec"])
        if op == "exportStrategy54"
        else formula26.export_json(x.get("rule"))
    )
    with tempfile.NamedTemporaryFile(dir=p.parent, mode="w", encoding="utf-8", delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(tmp, p)
        finally:
            tmp.unlink(missing_ok=True)
    return dict(message="策略模板已导出", path=str(p))


class Desk:
    def __init__(self, b):
        self.b = b
        self.desks = {m: m.Desk(b) for m in DESKS}
        self.desks[model29].on_plan_disconnected = self._plan_disconnected
        self.desks[cloud50].review_mode = self.desks[work50].review_mode
        self.task = None
        self.reset_models = False

    def _plan_disconnected(self, *, paper):
        self.desks[experiment55].disconnect_plan()
        if paper:
            self.desks[cloud50].invalidated()

    def attach(self):
        self.desks[work50].attach()
        self.desks[cloud50].attach()
        self.desks[quant47].attach()
        self.desks[focus34].attach()
        self.desks[collector41].attach()
        if self.reset_models:
            self.reset_models = False
            self.b.send(modelReset50=True)

    def detach(self, switch=False):
        self.desks[agent662].detach()
        self.desks[study59].detach()
        self.desks[research52].detach()
        self.desks[contest56].detach()
        self.desks[experiment55].detach()
        self.desks[work50].detach()
        self.desks[practice50].detach()
        self.desks[cloud50].detach()
        self.desks[cloud50].refresh_on_attach = True
        self.desks[model29].detach()
        self.desks[assistant29].preview = None
        if assistant29.MODEL in self.b.jobs:
            self.b.jobs[assistant29.MODEL].set()
        self.reset_models = True
        self.desks[quant47].detach()
        self.desks[focus34].detach(switch)
        self.desks[collector41].detach(switch)
        self.desks[refresh30].detach()

    def poll(self, t):
        # The authorized full-universe scan reserves its quote jobs before optional ranking refresh.
        self.desks[cloud50].poll(t)
        self.desks[agent662].poll()
        self.desks[work50].poll(t)
        self.desks[quant47].poll(t)
        self.desks[focus34].poll(t)
        self.desks[collector41].poll(t)
        self.desks[calendar38].poll(t)
        self.desks[refresh30].poll(t)
        self.desks[data25].poll(t)
        self.desks[research52].poll(t)

    def offer(self, directory, frame):
        self.desks[work50].offer(directory, frame)

    def observe(self, codes):
        b = self.b
        try:
            notices = alerts26.observe(b.core, set(codes))
            if notices:
                b.notify(notices)
        except Exception as exc:
            b.services.record_error(f"自定义策略提醒未完成 · {exc}")

    def request(self, op, x):
        b = self.b
        c = b.core
        if not isinstance(x, dict):
            raise ValueError("请核对参数")
        if op == "saveUpdates63":
            updates63.save(self.desks[collector41], x)
            b.send(scheduleChanged31=True, scheduleAlerts31=schedule31.alert_count(c.db))
            return schedule31.snapshot(self.desks[refresh30])
        owner = REQUESTS.get(op)
        if owner is None:
            raise ValueError("不支持的操作")
        if op in {"financeRefresh28", "financeImport28", "refreshFunds28", "importFunds28"} and (
            refresh30.JOB in b.jobs
        ):
            raise ValueError("正在批量更新，请等更新完成或先停止，再单独更新或导入")
        if owner in self.desks:
            result = self.desks[owner].request(op, x)
            if (
                owner is model29
                and x.get("purpose") == "cloud50"
                and op in ("saveModel29", "clearModelKey29")
            ):
                self.desks[cloud50].invalidated()
            return result
        if op == "stopScreen26":
            if SCREEN in b.jobs:
                b.jobs[SCREEN].set()
            return dict(jobs=list(b.jobs))
        if op != SCREEN:
            return owner.request(c, op, x)
        if (BLOCKING | {SCREEN, "backtest16"}).intersection(b.jobs):
            raise ValueError("行情更新或研究计算中，请稍后再试")
        page, task = formula26.prepare(c, x)
        if page is not None:
            return page
        self.task = task
        path = c.home / f"{c.mode}.sqlite3"
        b.hub.run(
            SCREEN,
            lambda cancel, post: formula26.compute(
                path, task, cancel, lambda text: post("progress", text)
            ),
        )
        return dict(screenPending26=True)

    def receive(self, name, event, arg, token):
        b = self.b
        if token is not b.jobs.get(name):
            return
        owner = RESULTS.get(name)
        if owner is None:
            return
        if owner is not formula26:
            self.desks[owner].receive(name, event, arg, token)
            if event in ("done", "error"):
                self.desks[model29].access.changed()
            if name == data25.JOB and event == "done" and not token.is_set():
                self.observe(alerts26.codes(b.core))
            return
        if event == "progress":
            if not token.is_set():
                b.send(screenProgress26=arg)
            return
        del b.jobs[name]
        task, self.task = self.task, None
        if token.is_set():
            result = dict(error="已取消筛选")
        elif event != "done":
            result = dict(error=str(arg))
        else:
            try:
                result = formula26.finish(b.core, task, arg)
            except Exception as exc:
                result = dict(error=str(exc))
        b.send(jobs=list(b.jobs), screenResult26=result)
