"""Qt bridge logic for read-only research, evidence snapshots and split validation."""

from pathlib import Path
from secrets import token_hex

from radar.ai import ollama as local20
from radar.app import routes as routes66
from radar.backtest import daily as lab16
from radar.backtest import validation as validation20
from radar.base import timing
from radar.portfolio import journal as diary20
from radar.portfolio import plans as plan19
from radar.research import daily_brief as brief20
from radar.research import review_archive as review20

CHECK = "validation20"
MODEL = "local20"
JOBS = {CHECK, MODEL}


def _manual_overview(core):
    # The risk page normally advances trailing-stop peaks. Reading a report must not.
    db = core.db.connection
    db.execute("SAVEPOINT overview20")
    try:
        return plan19.request(core, "plan19", {"account": 0})
    finally:
        db.execute("ROLLBACK TO overview20")
        db.execute("RELEASE overview20")


class Desk:
    def __init__(self, bridge):
        self.b = bridge
        self.progress = ""
        self.params = None
        self.models = []
        self.snapshots = {}

    def _remember(self, report, topic, **extra):
        key = token_hex(12)
        self.snapshots[key] = report
        if len(self.snapshots) > 8:
            self.snapshots.pop(next(iter(self.snapshots)))
        return dict(ticket=key, report=report, topic=topic, **extra)

    def _snapshot(self, x):
        report = self.snapshots.get(x.get("ticket"))
        if not report or report["mode"] != self.b.core.mode:
            raise ValueError("这份复盘已过期，请重新生成或从历史打开")
        return report

    def review(self, x):
        b = self.b
        core = b.core
        query = x.get("query", "每日复盘")
        codes, topic = review20.resolve(core, query)
        if codes:
            report = review20.stocks(core, [brief20.stock(core, c) for c in codes])
            return self._remember(report, topic)
        multi = b.services.multi
        book = multi.book if multi.stamp == multi._stamp(timing.now()) else None
        brief = brief20.build(core, book)
        busy = False
        wait = ""
        if brief["day"] and book is None and not x.get("noRank"):
            pending = multi.request("picks15", {})
            busy = pending.get("busy", False)
            wait = pending.get("progress", "")
            if not busy:
                brief = brief20.build(core, multi.book)
        ledger = diary20.summary(core, 0)
        account = _manual_overview(core)
        report = review20.daily(core, brief, ledger, account)
        recent = validation20.recent(core.db.connection)
        report["validation"] = recent[0] if recent else None
        return self._remember(report, topic, busy=busy, progress=wait)

    def request(self, op, x):
        handle = REQUESTS.get(op)
        if handle is None:
            raise ValueError("未知研究操作")
        return handle(self, op, x)

    def _history(self, op, x):
        db = self.b.core.db.connection
        return review20.archive(db, x.get("before"))

    def _read_review(self, op, x):
        db = self.b.core.db.connection
        return self._remember(review20.read(db, x.get("id")), "history", saved=x["id"])

    def _delete_review(self, op, x):
        db = self.b.core.db.connection
        review20.remove(db, x.get("id"))
        return dict(message="复盘记录已删除")

    def _save_review(self, op, x):
        db = self.b.core.db.connection
        report = review20.annotated(self._snapshot(x), x.get("note", ""))
        key = review20.save(db, report)
        return dict(saved=key, message="已保存本次复盘与笔记")

    def _stop(self, op, x):
        b = self.b
        name = CHECK if op == "stopValidation20" else MODEL
        if name in b.jobs:
            b.jobs[name].set()
        return dict(jobs=list(b.jobs))

    def _validation_options(self, op, x):
        b = self.b
        c = b.core
        db = c.db.connection
        opts = lab16.options(c)
        opts.update(runs=validation20.recent(db), busy=CHECK in b.jobs, progress=self.progress)
        opts["defaults"].update(trainPct=60, folds=2, split=True)
        return opts

    def _validation_report(self, op, x):
        db = self.b.core.db.connection
        return validation20.report(db, x.get("id"))

    def _validate(self, op, x):
        b = self.b
        c = b.core
        if {
            CHECK,
            "backtest16",
            "study22",
            "maintain25",
            "tester26",
            "screen26",
            "history17",
            "quality",
            "sweep",
            "refresh",
            "scan",
            "rank15",
        }.intersection(b.jobs):
            raise ValueError("已有计算或日线更新任务，请在完成后开始验证")
        params = validation20.prepare(c, x)
        self.params = params
        path = c.home / f"{c.mode}.sqlite3"
        self.progress = "准备按交易日切分数据"
        return b.hub.run(
            CHECK,
            lambda cancel, post: validation20.compute(
                path, params, cancel, lambda msg: post("progress", msg)
            ),
        )

    def _local_model(self, op, x):
        b = self.b
        if MODEL in b.jobs:
            raise ValueError("请等待本机模型完成或停止当前任务")
        if op == "models20":
            self.models = []
            return b.hub.run(MODEL, lambda cancel, post: dict(models20=local20.models(cancel)))
        model = x.get("model")
        if model not in self.models:
            raise ValueError("请先连接本机 Ollama 并选择已安装的模型")
        report = self._snapshot(x)
        if not report.get("day"):
            raise ValueError("没有可供解读的有效行情")
        evidence = review20.evidence(report)[:6000]
        question = x.get("question", "")
        ticket = x["ticket"]

        def work(cancel, post):
            reply = local20.explain(model, question, evidence, cancel)
            return dict(explanation20=reply, model20=model, ticket20=ticket)

        return b.hub.run(MODEL, work)

    def export(self, op, x, path):
        core = self.b.core
        if Path(path).resolve().is_relative_to(core.home.resolve()):
            raise ValueError("请选择应用数据库目录以外的导出位置")
        if op == "exportReview20":
            report = review20.annotated(self._snapshot(x), x.get("note", ""))
            review20.export(report, path)
            return dict(message="复盘与笔记已导出到 Markdown 文件")
        if Path(path).suffix.lower() != ".csv":
            raise ValueError("请选择 CSV 文件")
        if op == "exportDiary20":
            count = diary20.export_csv(core, x, path)
            return dict(message=f"已导出 {count} 条交易日志")
        if op == "exportValidation20":
            validation20.export_csv(core.db.connection, x.get("id"), path)
            return dict(message="样本外验证明细已导出")
        raise ValueError("未知的导出类型")

    def receive(self, name, event, arg, token):
        b = self.b
        if event == "progress":
            if not token.is_set():
                self.progress = arg
                b.send(validationProgress=arg)
            return
        b.jobs.pop(name, None)
        packet = dict(jobs=list(b.jobs))
        if name == CHECK:
            self.progress = ""
            params, self.params = self.params, None
            packet["validationReady"] = True
        else:
            packet["localReady20"] = True
        if token.is_set():
            packet["message"] = "本次验证已取消，未写入报告" if name == CHECK else "已停止本机模型请求"
        elif event == "error":
            packet["message"] = arg
            if name == CHECK:
                b.services.record_error(arg)
        elif name == CHECK:
            try:
                packet["validationId"] = validation20.save(b.core.db.connection, params, arg)
                packet["message"] = "样本外验证完成，已保存报告"
            except Exception as exc:
                packet["message"] = f"验证报告未保存 · {exc}"
                b.services.record_error(exc)
        else:
            packet.update(arg)
            if "models20" in arg:
                self.models = arg["models20"]
        b.send(**packet)


REQUESTS = routes66.build(
    (diary20.OPERATIONS, routes66.core_request(diary20)),
    (("review20",), lambda desk, op, x: desk.review(x)),
    (("history20",), Desk._history),
    (("readReview20",), Desk._read_review),
    (("deleteReview20",), Desk._delete_review),
    (("saveReview20",), Desk._save_review),
    (("stopValidation20", "stopLocal20"), Desk._stop),
    (("validation20",), Desk._validation_options),
    (("report20",), Desk._validation_report),
    (("validate20",), Desk._validate),
    (("models20", "explain20"), Desk._local_model),
)
OPERATIONS = frozenset(REQUESTS)
