"""Resolve each operation and worker result against the active desktop services."""

import os
import tempfile
from pathlib import Path

from radar.ai import (
    agent,
    historical_trials,
    model_comparison,
    providers,
    quant_controller,
    research_chat,
    session_controller,
    training_desk,
)
from radar.app import manual, market_desk, monitor_desk, research_desk, routes, schedule_settings
from radar.backtest import historical_universe, joint, minute, strategy_grid
from radar.base.job_policy import BLOCKING
from radar.market import (
    bar_versions,
    capital_flows,
    corporate_actions,
    disclosures,
    etfs_and_bse,
    event_review,
    fundamentals,
    gap_repair,
    refresh_schedule,
    security_status,
    universe_versions,
    watchlist_refresh,
)
from radar.portfolio import account, event_calendar, execution_review, exercise, workspace
from radar.research import forward_tracking
from radar.strategy import (
    coverage_calendar,
    formulas,
    sentiment_cycle,
    strategy_alerts,
    strategy_drafts,
    versions,
)
from radar.workers import collector

DESKS = (
    agent,
    training_desk,
    model_comparison,
    historical_trials,
    research_desk,
    market_desk,
    exercise,
    session_controller,
    quant_controller,
    collector,
    security_status,
    minute,
    event_calendar,
    account,
    forward_tracking,
    monitor_desk,
    research_chat,
    coverage_calendar,
    event_review,
    fundamentals,
    capital_flows,
    joint,
    strategy_drafts,
    providers,
    watchlist_refresh,
    historical_universe,
    etfs_and_bse,
    sentiment_cycle,
    gap_repair,
    strategy_grid,
)
SCREEN = "screen26"
# Desk factories and stateless modules share a single checked namespace.
# Store modules instead of bound methods so switching libraries cannot retain an old desk.
STATELESS = (
    versions,
    universe_versions,
    workspace,
    execution_review,
    manual,
    corporate_actions,
    bar_versions,
    disclosures,
    strategy_alerts,
    formulas,
)
REQUESTS = routes.owners(
    *((module.OPERATIONS, module) for module in (*DESKS, *STATELESS)),
    ({"saveUpdates63"}, schedule_settings),
    ({"stopScreen26"}, formulas),
)
RESULTS = routes.owners(*((module.JOBS, module) for module in DESKS), ({SCREEN}, formulas))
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
                return dict(spec=versions.import_json(f.read(65537)))
            return dict(rule=formulas.import_json(f.read(65537)))
    if op not in ("exportFormula26", "exportStrategy54"):
        raise ValueError("未知策略文件操作")
    text = (
        versions.export_json(core.db.read(versions.load, x.get("id"))["spec"])
        if op == "exportStrategy54"
        else formulas.export_json(x.get("rule"))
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
        self.desks[providers].on_plan_disconnected = self._plan_disconnected
        self.desks[session_controller].review_mode = self.desks[market_desk].review_mode
        self.task = None
        self.reset_models = False

    def _plan_disconnected(self, *, paper):
        self.desks[historical_trials].disconnect_plan()
        if paper:
            self.desks[session_controller].invalidated()

    def attach(self):
        self.desks[market_desk].attach()
        self.desks[session_controller].attach()
        self.desks[quant_controller].attach()
        self.desks[monitor_desk].attach()
        self.desks[collector].attach()
        if self.reset_models:
            self.reset_models = False
            self.b.send(modelReset50=True)

    def detach(self, switch=False):
        self.desks[agent].detach()
        self.desks[training_desk].detach()
        self.desks[research_desk].detach()
        self.desks[model_comparison].detach()
        self.desks[historical_trials].detach()
        self.desks[market_desk].detach()
        self.desks[exercise].detach()
        self.desks[session_controller].detach()
        self.desks[session_controller].refresh_on_attach = True
        self.desks[providers].detach()
        self.desks[research_chat].preview = None
        if research_chat.MODEL in self.b.jobs:
            self.b.jobs[research_chat.MODEL].set()
        self.reset_models = True
        self.desks[quant_controller].detach()
        self.desks[monitor_desk].detach(switch)
        self.desks[collector].detach(switch)
        self.desks[watchlist_refresh].detach()

    def poll(self, t):
        # The authorized full-universe scan reserves its quote jobs before optional ranking refresh.
        self.desks[session_controller].poll(t)
        self.desks[agent].poll()
        self.desks[market_desk].poll(t)
        self.desks[quant_controller].poll(t)
        self.desks[monitor_desk].poll(t)
        self.desks[collector].poll(t)
        self.desks[event_calendar].poll(t)
        self.desks[watchlist_refresh].poll(t)
        self.desks[gap_repair].poll(t)
        self.desks[research_desk].poll(t)

    def offer(self, directory, frame):
        self.desks[market_desk].offer(directory, frame)

    def observe(self, codes):
        b = self.b
        try:
            notices = strategy_alerts.observe(b.core, set(codes))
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
            schedule_settings.save(self.desks[collector], x)
            b.send(scheduleChanged31=True, scheduleAlerts31=c.db.read(refresh_schedule.alert_count))
            return refresh_schedule.snapshot(self.desks[watchlist_refresh])
        owner = REQUESTS.get(op)
        if owner is None:
            raise ValueError("不支持的操作")
        if op in {"financeRefresh28", "financeImport28", "refreshFunds28", "importFunds28"} and (
            watchlist_refresh.JOB in b.jobs
        ):
            raise ValueError("正在批量更新，请等更新完成或先停止，再单独更新或导入")
        if owner in self.desks:
            result = self.desks[owner].request(op, x)
            if (
                owner is providers
                and x.get("purpose") == "cloud50"
                and op in ("saveModel29", "clearModelKey29")
            ):
                self.desks[session_controller].invalidated()
            return result
        if op == "stopScreen26":
            if SCREEN in b.jobs:
                b.jobs[SCREEN].set()
            return dict(jobs=list(b.jobs))
        if op != SCREEN:
            return owner.request(c, op, x)
        if (BLOCKING | {SCREEN, "backtest16"}).intersection(b.jobs):
            raise ValueError("行情更新或研究计算中，请稍后再试")
        page, task = formulas.prepare(c, x)
        if page is not None:
            return page
        self.task = task
        path = c.home / f"{c.mode}.sqlite3"
        b.hub.run(
            SCREEN,
            lambda cancel, post: formulas.compute(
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
        if owner is not formulas:
            self.desks[owner].receive(name, event, arg, token)
            if event in ("done", "error"):
                self.desks[providers].access.changed()
            if name == gap_repair.JOB and event == "done" and not token.is_set():
                self.observe(strategy_alerts.codes(b.core))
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
                result = formulas.finish(b.core, task, arg)
            except Exception as exc:
                result = dict(error=str(exc))
        b.send(jobs=list(b.jobs), screenResult26=result)
