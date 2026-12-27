"""UI gateway for local, independent training and account review."""

from radar.ai import behavior, experiment_replay
from radar.base.job_policy import BLOCKING
from radar.portfolio import personal_evidence

JOBS = {"preparing59", "habits59"}
OPERATIONS = {
    "drill59",
    "prepare59",
    "play59",
    "advance59",
    "retry59",
    "habits59",
    "calc59",
    "habitPage59",
    "stop59",
    "archive59",
}


class Desk:
    def __init__(self, b):
        self.b = b
        self.active = self.progress = ""
        self.issues = {}
        self.cache = {}
        self.owner = self.token = self.last = self.game = None

    def detach(self):
        if self.token is not None:
            self.token.set()
            if self.b.jobs.get(self.active) is self.token:
                del self.b.jobs[self.active]
        self.owner = self.token = self.last = self.game = None
        self.active = self.progress = ""
        self.issues.clear()
        self.cache.clear()

    def request(self, op, x):
        b = self.b
        store = b.core.db
        mode = b.core.mode
        if op == "archive59":
            return store.read(personal_evidence.page, x)
        if op in ("drill59", "habits59"):
            job = "preparing59" if op == "drill59" else "habits59"
            summary = dict(
                active=self.active, progress=self.progress, errorText=self.issues.get(job, "")
            )
            if op == "drill59":
                return dict(store.read(experiment_replay.home), game=self.game, **summary)
            report = behavior.page(self.last, {}) if self.last else None
            return dict(store.read(behavior.menu, mode), report=report, **summary)
        if op == "play59":
            return store.read(experiment_replay.view, x, self.cache)
        if op == "advance59":
            return store.run(experiment_replay.advance, x, self.cache)
        if op == "retry59":
            key = store.run(experiment_replay.retry, x.get("id"))
            return store.read(experiment_replay.view, dict(id=key), self.cache)
        if op == "habitPage59":
            if not self.last or self.last["source"] != x.get("source") or self.last["id"] != x.get("id"):
                raise ValueError("账本已切换，请重新读取")
            return behavior.page(self.last, x)
        if op == "stop59":
            if self.active == x.get("job") and self.token:
                self.token.set()
            return dict(jobs=list(b.jobs))
        if op not in ("prepare59", "calc59"):
            raise ValueError("未知复盘操作")
        if self.active or set(b.jobs) & BLOCKING or b.services.scanner_active():
            raise ValueError("已有计算或维护任务，请稍后再试")
        job = "preparing59" if op == "prepare59" else "habits59"
        path = b.core.home / f"{mode}.sqlite3"

        def compute(token, post):
            if job == "preparing59":
                return experiment_replay.prepare(path, mode, x.get("source"), token, post)
            return behavior.worker(path, mode, x, token)

        self.owner = b.core.db
        self.active = job
        self.progress = "正在核对实验资料" if job == "preparing59" else "正在核对本地成交与交易计划"
        self.issues.pop(job, None)
        if job == "preparing59":
            self.game = None
        else:
            self.last = None
        try:
            result = b.hub.run(job, compute)
            self.token = b.jobs.get(job)
            return result
        except Exception:
            self.progress = self.active = ""
            raise

    def receive(self, name, event, value, token):
        b = self.b
        if token is not b.jobs.get(name) or token is not self.token or name != self.active:
            return
        if event == "progress":
            if not token.is_set() and self.owner is b.core.db:
                self.progress = str(value)[:120]
                b.send(studyProgress59=self.progress, studyTask59=name)
            return
        if event not in ("error", "done"):
            return
        del b.jobs[name]
        self.active = self.progress = ""
        self.token = None
        if self.owner is not b.core.db:
            return
        if token.is_set():
            self.issues[name] = "已停止，未写入本次结果"
        elif event == "error":
            self.issues[name] = str(value)[:240]
        elif name == "preparing59":
            try:
                self.game = b.core.db.run(experiment_replay.begin, value)
            except Exception as exc:
                self.issues[name] = f"练习未保存 · {str(exc)[:180]}"
        else:
            self.last = value
        b.send(ready59=name, jobs=list(b.jobs))
