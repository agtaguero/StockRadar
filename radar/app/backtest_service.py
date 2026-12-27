"""Desktop integration for local backtests and independent paper accounts."""

import threading

from radar.backtest import daily as lab16
from radar.backtest import daily_account as paper16
from radar.base import database as sqlite3
from radar.base import error_log as errorlog

PAPER = {"paper16", "openPaper16", "orderPaper16", "cancelPaper16", "stepPaper16"}
OPERATIONS = PAPER | {"lab16", "run16", "cancel16", "batch16", "report16", "runs16"}
JOB = "backtest16"


class Service:
    def __init__(self, bridge):
        self.b = bridge
        self.progress = ""
        self.params = None

    def request(self, op, x):
        b = self.b
        c = b.core
        db = c.db.connection
        if op in PAPER:
            if op != "paper16" and {"quality", "sweep"}.intersection(b.jobs):
                raise ValueError("请在收盘扫描或数据修复结束后再操作模拟账户")
            return paper16.request(db, c.mode, op, x)
        if op == "lab16":
            return dict(lab16.options(c), busy=JOB in b.jobs, progress=self.progress)
        if op == "runs16":
            return dict(runs=lab16.recent_runs(db, x.get("before")))
        if op == "batch16":
            return lab16.batch(db, x["id"])
        if op == "report16":
            return lab16.report(db, x["id"])
        if op == "cancel16":
            token = b.jobs.get(JOB)
            if token:
                token.set()
            return dict(jobs=list(b.jobs))
        if op != "run16":
            raise ValueError("未知的回测请求")
        if {JOB, "validation20", "study22", "tester26", "maintain25", "screen26"}.intersection(b.jobs):
            raise ValueError("回测或样本外验证仍在运行")
        if {"quality", "scan", "sweep", "refresh", "rank15"}.intersection(b.jobs):
            raise ValueError("请等待行情、扫描或修复任务完成再回测")
        params = lab16.parameters(c, x)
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
                rows = lab16.compute(path, params, token, lambda s: post("progress", s))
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
                    key = lab16.save(b.core.db.connection, self.params, data)
                    out.update(labReady=key, message=f"回测完成 · 已保存 {len(data)} 份报告")
                except (sqlite3.Error, OSError, ValueError) as e:
                    event, data = "error", f"回测报告未保存 · {e}"
            if event == "error":
                b.services.record_error(data)
                out.update(labError=data, message=data)
        self.params = None
        b.send(**out)
