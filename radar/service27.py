"""Dispatch V2.5–3.2 work on the Qt owner thread and its existing worker hub."""

import os
import tempfile
from pathlib import Path

from . import (
    account37,
    agent662,
    alerts26,
    assets25,
    assistant29,
    bars32,
    calendar31,
    calendar38,
    cloud50,
    cockpit35,
    collector41,
    contest56,
    cycle27,
    data25,
    events29,
    experiment55,
    facts41,
    finance28,
    focus34,
    formula26,
    forward36,
    funds28,
    joint30,
    lab39,
    language29,
    manual41,
    model29,
    pool32,
    practice50,
    profile40,
    quant47,
    refresh30,
    replay32,
    research52,
    rights33,
    strategy54,
    study59,
    tester26,
    work50,
)
from .services import BLOCKING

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
OPERATIONS = (
    formula26.OPERATIONS
    | strategy54.OPERATIONS
    | alerts26.OPERATIONS
    | pool32.OPERATIONS
    | bars32.OPERATIONS
    | rights33.OPERATIONS
    | manual41.OPERATIONS
    | profile40.OPERATIONS
    | cockpit35.OPERATIONS
    | {"stopScreen26", "history30", "saveUpdates63"}
    | set.union(*(m.OPERATIONS for m in DESKS))
)
JOBS = {SCREEN} | set.union(*(m.JOBS for m in DESKS))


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
        self.task = None
        self.reset_models = False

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
            from . import schedule31, updates63

            updates63.save(self.desks[collector41], x)
            b.send(scheduleChanged31=True, scheduleAlerts31=schedule31.alert_count(c.db))
            return schedule31.snapshot(self.desks[refresh30])
        if op in strategy54.OPERATIONS:
            return strategy54.request(c, op, x)
        if op in pool32.OPERATIONS:
            return pool32.request(c, op, x)
        if op in cockpit35.OPERATIONS:
            return cockpit35.request(c, op, x)
        if op in profile40.OPERATIONS:
            return profile40.request(c, op, x)
        if op in manual41.OPERATIONS:
            return manual41.request(c, op, x)
        if op in rights33.OPERATIONS:
            return rights33.request(c, op, x)
        if op in bars32.OPERATIONS:
            return bars32.request(c, op, x)
        if op == "history30":
            from . import history30

            return history30.request(c, op, x)
        if op in {"financeRefresh28", "financeImport28", "refreshFunds28", "importFunds28"} and (
            refresh30.JOB in b.jobs
        ):
            raise ValueError("正在批量更新，请等更新完成或先停止，再单独更新或导入")
        for m, desk in self.desks.items():
            if op in m.OPERATIONS:
                result = desk.request(op, x)
                if (
                    m is model29
                    and x.get("purpose") == "cloud50"
                    and op in ("saveModel29", "clearModelKey29")
                ):
                    self.desks[cloud50].invalidated()
                return result
        if op in alerts26.OPERATIONS:
            return alerts26.request(c, op, x)
        if op == "stopScreen26":
            if SCREEN in b.jobs:
                b.jobs[SCREEN].set()
            return dict(jobs=list(b.jobs))
        if op != SCREEN:
            return formula26.request(c, op, x)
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
        for m, desk in self.desks.items():
            if name in m.JOBS:
                desk.receive(name, event, arg, token)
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
