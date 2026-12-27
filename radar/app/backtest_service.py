"""Desktop integration for local backtests and independent paper accounts."""

import threading

from radar.app import routes
from radar.backtest import daily, daily_account
from radar.base import database as sqlite3
from radar.base import error_log as errorlog

PAPER = frozenset({"paper16", "openPaper16", "orderPaper16", "cancelPaper16", "stepPaper16"})
JOB = "backtest16"


class Service:
    def __init__(self, bridge):
        self.b = bridge
        self.progress = ""
        self.params = None

    def request(self, op, x):
        handle = REQUESTS.get(op)
        if handle is None:
            raise ValueError("未知的回测请求")
        return handle(self, op, x)

    def _paper(self, op, x):
        if op != "paper16" and {"quality", "sweep"}.intersection(self.b.jobs):
            raise ValueError("请在收盘扫描或数据修复结束后再操作模拟账户")
        core = self.b.core
        return daily_account.request(core.db.connection, core.mode, op, x)

    def _options(self, op, x):
        return dict(daily.options(self.b.core), busy=JOB in self.b.jobs, progress=self.progress)

    def _runs(self, op, x):
        return dict(runs=daily.recent_runs(self.b.core.db.connection, x.get("before")))

    def _batch(self, op, x):
        return daily.batch(self.b.core.db.connection, x["id"])

    def _report(self, op, x):
        return daily.report(self.b.core.db.connection, x["id"])

    def _cancel(self, op, x):
        token = self.b.jobs.get(JOB)
        if token:
            token.set()
        return dict(jobs=list(self.b.jobs))

    def _run(self, op, x):
        b = self.b
        c = b.core
        if {JOB, "validation20", "study22", "tester26", "maintain25", "screen26"}.intersection(b.jobs):
            raise ValueError("回测或样本外验证仍在运行")
        if {"quality", "scan", "sweep", "refresh", "rank15"}.intersection(b.jobs):
            raise ValueError("请等待行情、扫描或修复任务完成再回测")
        params = daily.parameters(c, x)
        self.params = params
        path = c.home / f"{c.mode}.sqlite3"
        token = threading.Event()
        b.jobs[JOB] = token
        self.progress = "正在读取已收盘行情"
        b.send(jobs=list(b.jobs), labProgress=self.progress)

        def post(kind, data):
            if b.jobs.get(JOB) is token:
                b.received.emit((JOB, token, kind, data))

        def work():
            try:
                rows = daily.compute(path, params, token, lambda s: post("progress", s))
                post("ready", rows)
            except InterruptedError:
                post("cancelled", None)
            except Exception as e:
                errorlog.record(e)
                post("error", str(e) or "计算失败")

        thread = threading.Thread(name="strategy-backtest", target=work, daemon=True)
        b.services.thread_map[JOB] = thread
        thread.start()
        return dict(jobs=list(b.jobs))

    def receive(self, event, data, token):
        b = self.b
        if event == "progress":
            if not token.is_set():
                self.progress = data
                b.send(labProgress=data)
            return
        del b.jobs[JOB]
        self.progress = ""
        out = dict(jobs=list(b.jobs))
        if token.is_set() or event == "cancelled":
            out.update(labCancelled=True, message="本次回测已取消，未保存报告")
        else:
            if event == "ready":
                try:
                    key = daily.save(b.core.db.connection, self.params, data)
                    out.update(labReady=key, message=f"回测完成 · 已保存 {len(data)} 份报告")
                except (sqlite3.Error, OSError, ValueError) as e:
                    event, data = "error", f"回测报告未保存 · {e}"
            if event == "error":
                b.services.record_error(data)
                out.update(labError=data, message=data)
        self.params = None
        b.send(**out)


REQUESTS = routes.build(
    (PAPER, Service._paper),
    (("lab16",), Service._options),
    (("runs16",), Service._runs),
    (("batch16",), Service._batch),
    (("report16",), Service._report),
    (("cancel16",), Service._cancel),
    (("run16",), Service._run),
)
OPERATIONS = frozenset(REQUESTS)
