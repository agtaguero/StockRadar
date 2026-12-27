"""Qt bridge helpers for read-only analysis, maintenance, and repair."""

import sys
import threading
from datetime import date, timedelta

from radar.app import workspace_jobs
from radar.app.backtest_service import Service
from radar.backtest.screening_service import Workbench
from radar.base import error_log as errorlog
from radar.base import sessions as trading
from radar.base.job_policy import BLOCKING
from radar.base.symbols import INDICES
from radar.base.timing import now
from radar.market import bar_quality as quality
from radar.market import feed_health as health25
from radar.market import maintenance
from radar.market import overview as panorama
from radar.market import sector_rotation as sectors
from radar.strategy import classic_archive as archive
from radar.workers import collector as collector41
from radar.workers import monitor_worker as sentinel34

EXTRA_JOBS = {"panorama", "flows", "crosscheck", "quality", "backupLocal"}
OPERATIONS = EXTRA_JOBS | {"archive", "tools", "startLogin", "testNotify", "restoreBackup", "cancelTool"}


class DesktopServices:
    def __init__(self, bridge):
        self.bridge = bridge
        self.multi = Workbench(bridge)
        self.lab = Service(bridge)
        self.backup_day = ""
        self.daily_backup = None
        self.retry_backup = None
        self.faults = []
        self.thread_map = {}
        self.last_panorama_day = ""
        self.last_quotes = []
        self.last_seen = None
        self.wake = ""

    def record_error(self, detail):
        errorlog.record(sys.exc_info()[1])
        text = str(detail)[:320]
        repeated = bool(self.faults and self.faults[0]["detail"] == text)
        if repeated:
            self.faults.pop(0)
        self.faults.insert(0, {"time": str(now())[:19], "detail": text})
        del self.faults[8:]
        return not repeated

    def context(self):
        core = self.bridge.core
        return dict(
            calendar=trading.describe(now().date()),
            faults=self.faults,
            backups=maintenance.list_backups(core.home, core.mode),
            autostart=maintenance.autostart_enabled(),
            wake=self.wake,
        )

    def daily(self, t):
        b = self.bridge
        # The first demo review creates three related tables' contents in one
        # transaction. Let it commit before taking today's automatic snapshot.
        if b.core.mode == "demo" and workspace_jobs.CLOSE in b.jobs:
            return
        if (
            b.core.config["dailyBackup"]
            and self.backup_day != str(t.date())
            and "backupLocal" not in b.jobs
            and (not self.retry_backup or t >= self.retry_backup)
        ):
            self.backup_day = str(t.date())
            self.start("backupLocal", {"daily": True})
            self.daily_backup = b.jobs.get("backupLocal")

    def woke(self, t):
        # Linux CLOCK_MONOTONIC generally stops during suspend. Compare wall time instead.
        last = self.last_seen
        self.last_seen = t
        return last is not None and (t - last).total_seconds() > 45

    def scanner_active(self):
        thread = self.thread_map.get("sweep")
        return bool(thread and thread.is_alive())

    def has_writer(self):
        return any(
            th.is_alive()
            for key, th in self.thread_map.items()
            if key in ("sweep", "backupLocal", "rank15", "compact17", "calendar17")
        )

    def finishing(self):
        """Local writes that must outlive cancellation, without waiting for remote data."""
        writers = []
        for key in ("backupLocal", "compact17", "rank15"):
            thread = self.thread_map.get(key)
            if thread is not None and thread.is_alive() and (key != "rank15" or not thread.daemon):
                writers.append(thread)
        return writers

    def request(self, op, x):
        b = self.bridge
        core = b.core
        if op == "archive":
            return archive.query(core.db.connection, x)
        if op == "tools":
            return self.context()
        if op == "startLogin":
            if type(x.get("enabled")) is not bool:
                raise ValueError("请选择是否在登录时启动")
            maintenance.set_autostart(x["enabled"], home=core.home)
            return self.context()
        if op == "testNotify":
            return dict(message=b.window.test_notification())
        if op == "restoreBackup":
            if core.mode == "live" and (collector41.running(core.home) or sentinel34.running(core.home)):
                raise ValueError("请暂停重点监测和后台积累并等待进程退出，再恢复数据库")
            if b.jobs or self.has_writer():
                raise ValueError("请等待后台任务结束，或先停止更新再恢复")
            if x.get("mode") != core.mode:
                raise ValueError("当前行情库已改变，请重新选择备份")
            mode = core.mode
            b.timer.stop()
            core.db.close()
            try:
                maintenance.restore_backup(core.home, mode, x["name"], prepare=core.prepare_restore)
            finally:
                core.switch(mode)
                b.reset_schedule()
                b.timer.start(5000)
            core.status = "已恢复数据库 · 安全副本可在数据管理中查看"
            return b.snapshot()
        if op == "cancelTool":
            name = x.get("name")
            if name in EXTRA_JOBS - {"backupLocal"} and name in b.jobs:
                b.jobs[name].set()
            return dict(jobs=list(b.jobs))
        self.start(op, x)
        return dict(jobs=list(b.jobs))

    def start(self, name, x):
        b = self.bridge
        core = b.core
        mode, home = core.mode, core.home
        path = home / f"{mode}.sqlite3"
        if name in b.jobs:
            raise ValueError("已有相同任务在运行")
        if name in self.thread_map and self.thread_map[name].is_alive():
            raise ValueError("上一任务正在退出，请稍后再试")
        if name in ("crosscheck", "flows") and mode != "live":
            raise ValueError("请切换到联网行情")
        wide = bool(x.get("wide"))
        if name == "quality" and (BLOCKING | {"tick", "detail"}).intersection(b.jobs):
            raise ValueError("请在行情更新或扫描结束后再检查数据")
        if name == "panorama" and wide and (BLOCKING | {"panorama"}).intersection(b.jobs):
            raise ValueError("请等待当前行情或扫描任务结束后再获取沪深快照")
        quotes = list(core.q.values()) if name == "panorama" else []
        codes = []
        if name == "crosscheck":
            data = core.db.snapshot()
            tracked = [r["code"] for group in ("positions", "watch", "rules") for r in data[group]]
            tracked += [s["code"] for s in core.lifecycle.subscriptions() if s["enabled"]]
            codes = list(dict.fromkeys([*INDICES, *tracked, *core.q.keys()]))[:80]
        if name in ("flows", "panorama") and {"flows", "panorama"}.intersection(b.jobs):
            raise ValueError("请等待当前分析完成")
        if name == "flows":
            day = self.last_panorama_day
            sample = self.last_quotes
            codes = [
                q["code"]
                for q in sorted(
                    sample,
                    key=lambda q: (
                        bool(sectors.classify(q["code"], q["name"], q.get("sector"))[0]),
                        -(q.get("amount") or 0),
                    ),
                )
            ]
            if not x.get("all"):
                codes = codes[:80]
            if not day or date.fromisoformat(day) > now().date():
                raise ValueError("请先生成有效的板块快照")
        token = threading.Event()
        b.jobs[name] = token
        if name == "panorama" and wide:
            b.jobs["panoramaWide"] = token
        b.send(jobs=list(b.jobs))

        def post(kind, data):
            if b.jobs.get(name) is token and (not token.is_set() or kind == "finished"):
                b.received.emit((name, token, kind, data))

        def commit(batch):
            ack, done = threading.Event(), set()
            post("save", (batch, ack, done))
            while not ack.wait(0.1):
                if token.is_set():
                    raise InterruptedError("已停止修复")
            return done

        def run():
            result = {}
            try:
                if name == "backupLocal":
                    auto = bool(x.get("daily"))
                    saved = maintenance.create_backup(home, mode, daily=auto, now=now())
                    result = dict(saved=saved.name if saved else "", daily=auto)
                elif name == "crosscheck":
                    result = health25.crosscheck(codes)
                elif name == "flows":
                    if x.get("all"):
                        market = sectors.fetch_all(
                            day, codes, token, lambda value: post("progress", value)
                        )
                    else:
                        market = sectors.fetch_flows(day, codes)
                    _, rotation = panorama.compute(path, sample, day, token, lambda s: None, market)
                    result = dict(market=market, sector=rotation)
                elif name == "panorama":
                    result = panorama.analyze(
                        path, quotes, mode, token, lambda s: post("progress", s), wide=wide
                    )
                elif name == "quality":
                    result = quality.run(
                        path,
                        repair=bool(x.get("repair")),
                        simulate=mode == "demo",
                        cancel=token,
                        progress=lambda s: post("progress", s),
                        commit=commit,
                    )
            except Exception as exc:
                errorlog.record(exc)
                result = dict(error=str(exc) or "任务失败，请稍后再试")
            post("finished", result)

        thread = threading.Thread(target=run, daemon=True, name=name)
        self.thread_map[name] = thread
        thread.start()

    def receive(self, name, event, arg, token):
        b = self.bridge
        if event == "save":
            batch, ack, done = arg
            try:
                for code, bars in batch:
                    if token.is_set():
                        break
                    b.core.save_bars(code, bars)
                    done.add(code)
            finally:
                ack.set()
            return
        if event == "progress":
            b.send(toolProgress=dict(name=name, data=arg))
            return
        del b.jobs[name]
        if name == "backupLocal":
            self.daily_backup = None
        if name == "panorama":
            b.jobs.pop("panoramaWide", None)
        if token.is_set() and name != "quality":
            arg = dict(cancelled=True)
        if name == "panorama" and "meta" in arg:
            self.last_quotes = arg.pop("_sample", [])
            b.core.revision15 += 1
            b.core.market_info = {}  # Sector labels belong to this specific snapshot.
        if name == "flows" and "market" in arg:
            b.core.revision15 += 1
            b.core.market_info = arg["market"]
        output = dict(jobs=list(b.jobs), tool=dict(name=name, data=arg, mode=b.core.mode))
        if arg.get("error"):
            if name == "backupLocal":
                self.backup_day = ""
                self.retry_backup = now() + timedelta(minutes=15)
            output["message"] = arg["error"]
            self.record_error(arg["error"])
        elif name == "panorama" and "meta" in arg:
            self.last_panorama_day = arg["meta"]["day"]
        elif name == "backupLocal" and arg.get("saved") and not arg.get("daily"):
            output["message"] = "已创建本地备份"
        elif name == "crosscheck" and arg.get("errors"):
            self.record_error(" · ".join(arg["errors"]))
        elif name == "quality":
            if arg.get("status") in ("partial", "error"):
                self.record_error(arg.get("message", "检查失败"))
            output["state"] = b.snapshot()
        if name in ("backupLocal", "crosscheck") or arg.get("error"):
            output["tools"] = self.context()
        b.send(**output)
