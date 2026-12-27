"""Qt bridge for local screens, forward returns, replay and portfolio stress."""

from pathlib import Path

from radar.app import routes as routes66
from radar.backtest import event_study as study22
from radar.base.job_policy import BLOCKING
from radar.portfolio import blind_replay as replay23
from radar.portfolio import stress as stress24
from radar.strategy import rules as rules21

JOB = "study22"
SCREEN = "screen21"
EXPORT = "exportStudy22"


class Workshop:
    def __init__(self, bridge):
        self.b = bridge
        self.progress = ""
        self.params = None
        self.screen_task = None

    def request(self, op, x):
        if not isinstance(x, dict):
            raise ValueError("请检查研究参数")
        handle = REQUESTS.get(op)
        if handle is None:
            raise ValueError("未知研究操作")
        return handle(self, op, x)

    def _screen(self, op, x):
        b = self.b
        core = b.core
        if SCREEN in b.jobs:
            raise ValueError("正在运行选股，请稍候")
        page, task = rules21.prepare(core, x)
        if page is not None:
            return page
        self.screen_task = task
        path = core.home / f"{core.mode}.sqlite3"
        b.hub.run(
            SCREEN,
            lambda token, post: rules21.compute(path, task, token, lambda text: post("progress", text)),
        )
        return dict(screenPending21=True)

    def _options(self, op, x):
        return dict(study22.options(self.b.core), busy=JOB in self.b.jobs, progress=self.progress)

    def _stop(self, op, x):
        jobs = self.b.jobs
        if JOB in jobs:
            jobs[JOB].set()
        return dict(jobs=list(jobs))

    def _report(self, op, x):
        return study22.report(self.b.core.db.connection, x.get("id"))

    def _run(self, op, x):
        b = self.b
        core = b.core
        if (BLOCKING | {"backtest16", "detail"}).intersection(b.jobs) or b.services.scanner_active():
            raise ValueError("行情更新或研究任务正在进行，请完成后再检验")
        params = study22.prepare(core, x)
        path = core.home / f"{core.mode}.sqlite3"
        self.params = params
        self.progress = "正在读取已确认日线"
        return b.hub.run(
            JOB,
            lambda cancel, post: study22.compute(
                path, params, cancel, lambda message: post("progress", message)
            ),
        )

    def receive_screen(self, event, data, token):
        b = self.b
        if b.jobs.get(SCREEN) is not token:
            return
        if event == "progress":
            if not token.is_set():
                b.send(screenProgress21=str(data))
            return
        del b.jobs[SCREEN]
        task, self.screen_task = self.screen_task, None
        if token.is_set():
            result = dict(error="本次选股已停止")
        elif event != "done":
            result = dict(error=str(data))
            b.services.record_error(data)
        else:
            try:
                result = rules21.finish(b.core, task, data)
            except Exception as exc:
                result = dict(error=str(exc))
        b.send(screenResult21=result, jobs=list(b.jobs))

    def receive(self, event, data, token):
        b = self.b
        if b.jobs.get(JOB) is not token:
            return
        if event == "progress":
            if not token.is_set():
                self.progress = str(data)
                b.send(studyProgress22=self.progress)
            return
        del b.jobs[JOB]
        params, self.params, self.progress = self.params, None, ""
        result = dict(jobs=list(b.jobs), studyReady22=True)
        if token.is_set():
            result["message"] = "已取消历史检验，本次结果未写入"
        elif event != "done":
            result["studyError22"] = str(data)
            b.services.record_error(data)
        else:
            try:
                result["studyId22"] = study22.save(b.core.db.connection, params, data)
            except Exception as exc:
                result["studyError22"] = f"报告未保存 · {exc}"
                b.services.record_error(exc)
        if result.get("studyError22"):
            result["message"] = result["studyError22"]
        b.send(**result)

    def export(self, x, path):
        core = self.b.core
        dest = Path(path)
        if dest.resolve().is_relative_to(core.home.resolve()) or dest.suffix.lower() != ".csv":
            raise ValueError("请在应用数据目录以外选择 CSV 文件")
        study22.export_csv(core.db.connection, x.get("id"), path)
        return dict(message="已导出历史信号与各期涨跌明细")


# screen21 can use a cached page or start a cancellable screen of the requested pool.
REQUESTS = routes66.build(
    ((SCREEN,), Workshop._screen),
    (rules21.OPERATIONS - {SCREEN}, routes66.core_request(rules21)),
    (replay23.OPERATIONS, routes66.core_request(replay23)),
    (stress24.OPERATIONS, routes66.core_request(stress24)),
    ((JOB,), Workshop._options),
    (("stopStudy22",), Workshop._stop),
    (("reportStudy22",), Workshop._report),
    (("runStudy22",), Workshop._run),
)
OPERATIONS = frozenset(REQUESTS)
