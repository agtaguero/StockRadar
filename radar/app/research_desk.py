"""Read-only research worker shared by inspection and strategy research pages."""

from datetime import timedelta

from radar.backtest import run_history as log54
from radar.backtest import walk_forward as learning57
from radar.base.job_policy import BLOCKING
from radar.market import dataset as point52
from radar.market import inputs as research50
from radar.strategy import factors as factors53
from radar.strategy import versions as strategy54

JOB = "research52"
JOBS = {JOB}
OPERATIONS = {"research52", "runResearch52", "stopResearch52", "pageResearch52", "detailResearch52"}
OPERATIONS |= log54.OPERATIONS
OPERATIONS |= {"open57", "ledger57"}
TASKS = {
    "coverage": point52.coverage,
    "factors": factors53.scan,
    "custom": strategy54.scan,
    "validate": log54.compute,
    "learn": learning57.research,
}
FOLLOW = {"remind": log54.reminder, "paper": log54.compute}
LIMIT = 20


def compute(path, mode, kind, params, token, post):
    # Capture pool versions and clock up front. Do not keep a rollback-journal read
    # transaction open across ranking, model calls or an interactive pause.
    with research50.read(path) as db:
        data = point52.Dataset(db, mode, params, token, lambda s: post("progress", s))
        point52.check(token)
        result = (TASKS.get(kind) or FOLLOW[kind])(data, params)
        point52.check(token)
        return result


class Result:
    """Never send a multi-thousand-row result to the renderer on every paint."""

    def __init__(self, raw):
        self.info = {k: v for k, v in raw.items() if k != "rows" and not k.startswith("_")}
        self.rows = raw.get("rows", [])
        self.private = {k: v for k, v in raw.items() if k.startswith("_")}

    def page(self, x):
        offset, kind = x.get("page", 0), x.get("filter", "all")
        term = x.get("term", "")
        if (
            type(offset) is not int
            or offset < 0
            or kind not in ("all", "eligible", "rejected", "missing", "picked")
            or not isinstance(term, str)
            or len(term) > 40
        ):
            raise ValueError("请核对页码和筛选条件")
        term = term.strip()
        selected = [
            i
            for i, r in enumerate(self.rows)
            if (not term or term in str(r.get("code", "")) or term in str(r.get("name", "")))
            and (kind == "all" or (kind == "rejected" and not r.get("eligible")) or r.get(kind))
        ]
        pages = max(1, (len(selected) + LIMIT - 1) // LIMIT)
        page = min(pages - 1, offset)
        items = [
            dict(
                {
                    k: v
                    for k, v in self.rows[idx].items()
                    if k not in {"parts", "proof", "reasons", "risks", "gates", "gaps"}
                },
                rowIndex=idx,
            )
            for idx in selected[page * LIMIT : (page + 1) * LIMIT]
        ]
        return dict(rows=items, page=page, pages=pages, filter=kind, term=term, total=len(selected))

    def detail(self, x):
        idx = x.get("row")
        if type(idx) is not int or not 0 <= idx < len(self.rows):
            raise ValueError("请先选择有效记录")
        return self.rows[idx]


class Desk:
    def __init__(self, b):
        self.b = b
        self.active = ""
        self.progress = ""
        self.results = {}
        self.params = {}
        self.issues = {}
        self.owner = None
        self.token = None
        self.next_poll = None

    def detach(self):
        if self.token is not None:
            self.token.set()

    def poll(self, t):
        b = self.b
        if self.active or (self.next_poll and t < self.next_poll) or set(b.jobs) & BLOCKING:
            return
        self.next_poll = t + timedelta(seconds=45)
        if b.services.scanner_active():
            return
        try:
            due = log54.due(b.core, t)
            if due:
                self.next_poll = t + timedelta(seconds=3)
                self.start(*due)
        except Exception as exc:
            b.services.record_error(f"收盘跟踪未完成 · {exc}")

    def start(self, kind, params):
        b = self.b
        self.owner = b.core.db
        self.active = kind
        self.progress = "正在建立只读快照"
        self.issues.pop(kind, None)
        self.params[kind] = params
        mode = b.core.mode
        path = b.core.home / f"{mode}.sqlite3"
        try:
            answer = b.hub.run(JOB, lambda token, post: compute(path, mode, kind, params, token, post))
            self.token = b.jobs.get(JOB)
            return answer
        except Exception:
            self.active = self.progress = ""
            raise

    def request(self, op, x):
        b = self.b
        if op in log54.OPERATIONS:
            return log54.request(b.core, op, x)
        kind = x.get("task", "coverage")
        if not isinstance(kind, str) or kind not in TASKS:
            raise ValueError("请选择研究任务")
        result = self.results.get(kind)
        if op == "open57" and kind == "learn":
            if self.active:
                raise ValueError("请先等待当前任务结束")
            raw = learning57.restore(b.core.db.connection, x.get("id"))
            result = self.results[kind] = Result(raw)
            m = raw["meta"]
            self.params[kind] = dict(
                raw["params"],
                pool=m["pool"],
                status=m["status"],
                cutoff=m["cutoff"],
                start=m["first"],
                end=m["last"],
                basis="strict",
            )
            self.issues.pop(kind, None)
            op = "research52"
        if op == "ledger57" and kind == "learn" and result:
            account = x.get("account")
            if account not in ("base", "ridge", "adaptive"):
                raise ValueError("请核对账户")
            return log54.table(
                result.private["_books"][account], x.get("tab", "orders"), x.get("page", 0)
            )
        if op == "research52":
            return dict(
                **(learning57.home(b.core) if kind == "learn" else point52.defaults(b.core)),
                catalog=factors53.catalog() if kind == "factors" else None,
                params=self.params.get(kind),
                active=self.active,
                progress=self.progress,
                errorText=self.issues.get(kind, ""),
                report=result.info if result else None,
                table=result.page({}) if result else None,
            )
        if op == "stopResearch52":
            if self.active == kind:
                self.detach()
            return dict(jobs=list(b.jobs))
        if op == "runResearch52":
            if self.active or set(b.jobs) & BLOCKING or b.services.scanner_active():
                raise ValueError("已有计算或维护任务，请稍后再试")
            params = x.get("params")
            if not isinstance(params, dict):
                raise ValueError("请核对研究参数")
            if kind in ("custom", "validate"):
                params = strategy54.prepare(b.core.db.connection, params)
            return self.start(kind, params)
        if not result:
            raise ValueError("请先完成一次计算")
        if op == "pageResearch52":
            return result.page(x)
        if op == "detailResearch52":
            return result.detail(x)
        raise ValueError("未知研究操作")

    def receive(self, name, event, value, token):
        b = self.b
        if token is not b.jobs.get(JOB) or token is not self.token:
            return
        if event == "progress":
            if not token.is_set() and self.owner is b.core.db:
                self.progress = str(value)[:120]
                b.send(researchProgress52=self.progress, researchTask52=self.active)
            return
        if event not in ("done", "error"):
            return
        del b.jobs[JOB]
        kind, self.active = self.active, ""
        self.progress, self.token = "", None
        if self.owner is not b.core.db:
            return
        if token.is_set():
            self.issues[kind] = "已停止，本次结果未保存"
        elif event == "error":
            self.issues[kind] = str(value)[:240]
        if kind in FOLLOW:
            db = b.core.db.connection
            try:
                alerts = log54.complete(db, self.params[kind], value, self.issues.get(kind, ""))
                if alerts:
                    b.notify(alerts[:1])
                    b.send(state=b.snapshot())
            except Exception as exc:
                b.services.record_error(f"收盘跟踪未保存 · {exc}")
        elif kind not in self.issues:
            try:
                if kind == "validate":
                    db = b.core.db.connection
                    with db:
                        value["runId"] = log54.save(db, value, "history")
                    value.pop("_blob", None)
                if kind == "learn":
                    learning57.save(b.core.db.connection, value)
                self.results[kind] = Result(value)
            except Exception as exc:
                self.issues[kind] = f"结果未保存 · {str(exc)[:180]}"
        b.send(researchReady52=kind, jobs=list(b.jobs), researchIssue52=self.issues.get(kind, ""))
