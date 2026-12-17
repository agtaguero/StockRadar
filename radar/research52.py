"""Read-only research worker shared by inspection and strategy research pages."""

from . import factors53, point52, research50
from .services import BLOCKING

JOB = "research52"
JOBS = {JOB}
OPERATIONS = {"research52", "runResearch52", "stopResearch52", "pageResearch52", "detailResearch52"}
TASKS = {"coverage": point52.coverage, "factors": factors53.scan}
LIMIT = 20


def compute(path, mode, kind, params, token, post):
    # Capture pool versions and clock up front. Do not keep a rollback-journal read
    # transaction open across ranking, model calls or an interactive pause.
    with research50.read(path) as db:
        data = point52.Dataset(db, mode, params, token, lambda s: post("progress", s))
        point52.check(token)
        result = TASKS[kind](data, params)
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

    def detach(self):
        if self.token is not None:
            self.token.set()

    def request(self, op, x):
        b = self.b
        kind = x.get("task", "coverage")
        if not isinstance(kind, str) or kind not in TASKS:
            raise ValueError("请选择研究任务")
        result = self.results.get(kind)
        if op == "research52":
            return dict(
                **point52.defaults(b.core),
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
            self.owner = b.core.db
            self.active = kind
            self.progress = "正在建立只读快照"
            self.issues.pop(kind, None)
            self.params[kind] = params
            mode = b.core.mode
            path = b.core.home / f"{mode}.sqlite3"
            try:
                answer = b.hub.run(
                    JOB, lambda token, post: compute(path, mode, kind, params, token, post)
                )
                self.token = b.jobs.get(JOB)
                return answer
            except Exception:
                self.active = self.progress = ""
                raise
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
        else:
            self.results[kind] = Result(value)
        b.send(researchReady52=kind, jobs=list(b.jobs), researchIssue52=self.issues.get(kind, ""))
