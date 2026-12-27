"""Qt web channel. Resolve requests and background replies against the active library."""

import json
import threading
import time
import traceback

from PySide6 import QtGui
from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtWidgets import QFileDialog

from radar.ai import quant_controller, session_controller
from radar.app import (
    backtest_service,
    channel_frames,
    companion,
    data_hub,
    diagnostics,
    dispatch,
    file_actions,
    file_picker,
    intraday_monitor,
    job_results,
    library_actions,
    market_desk,
    native_dialogs,
    quote_jobs,
    review_service,
    routes,
    strategy_workshop,
    tasks,
)
from radar.app.core import Core
from radar.app.services import OPERATIONS, DesktopServices
from radar.backtest import screening_service
from radar.base import clock_check as clockcheck
from radar.base import error_log, host, schema
from radar.base import sessions as trading
from radar.base.job_policy import BLOCKING
from radar.base.symbols import INDICES, UNIVERSE
from radar.base.timing import CLOSED, LIVE, CloseSchedule, confirmed, now, phase
from radar.market import announcements, articles, market_scan, refresh_schedule, universe_versions
from radar.market import opening as market_opening
from radar.market import quotes as feeds
from radar.portfolio import event_calendar, plans
from radar.research import assessment
from radar.strategy import rating_warmup, subscriptions


def library_error(exc, *, switching=False):
    """Only these library exceptions carry a user-safe reason without file paths."""
    known = isinstance(exc, (schema.UnsupportedVersion, host.WritersRunning))
    if switching:
        reason = str(exc) if known else "请检查目标库的权限、磁盘空间和完整性。"
        return "切换失败，已保留原行情库。" + reason
    reason = str(exc) + "。" if known else "未能加载行情库。请检查磁盘空间、文件权限及备份。"
    return reason + "请保留原数据目录，切勿删除数据库、加密密钥或恢复点。"


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class Bridge(QObject):
    changed = Signal(str)
    received = Signal(object)

    def __init__(self, window, home):
        super().__init__(window)
        self.window = window
        self.sensitive = False
        self.core = Core(home)
        self.health41 = diagnostics.health(self.core.home)
        self.received.connect(self.receive, Qt.ConnectionType.QueuedConnection)
        self.jobs = tasks.Jobs()
        self.frames = channel_frames.Stream()
        self.ratings = rating_warmup.Warmup(self, QTimer(self))
        self.reset_schedule()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(5000)
        self.ready = False

    def reset_schedule(self):
        self.console60 = tasks.Desk(self)
        self.services = DesktopServices(self)
        self.services.last_seen = now()
        self.hub = data_hub.Hub(self, UNIVERSE)
        self.audit64 = assessment.Desk(self)
        self.minutes = intraday_monitor.Monitor(self)
        self.desk20 = review_service.Desk(self)
        self.workshop = strategy_workshop.Workshop(self)
        self.plus = dispatch.Desk(self)
        self.last_date = str(now().date())
        self.close_schedule = CloseSchedule()
        self.opening = market_opening.Board([*INDICES, *UNIVERSE])
        self.bell = market_opening.Schedule(now())
        self.last_opening = market_opening.stage(now())
        self.last_tick = 0
        self.last_phase = phase(now())
        self.last_snapshot = 0
        self.last_clock = clockcheck.notice().get("label", "")[:6]
        self.auto_started = ""
        self.market_list = []
        self.list_time = None
        self.sweep_path = self.core.home / f"{self.core.mode}.scan.sqlite3"
        self.scan = market_scan.summary(self.sweep_path)
        if (
            self.scan["status"] == "complete"
            and self.scan["date"]
            and (self.core.last_report() or {}).get("date") != self.scan["date"]
        ):
            try:
                valid = self.core.publish(
                    self.scan,
                    market_scan.completed_codes(self.sweep_path),
                    universe=market_scan.universe(self.sweep_path),
                )
            except Exception as exc:
                valid = False
                self.services.record_error(exc)
            if not valid:
                self.scan.update(
                    status="error", stage="结果待核对", message="归档数据不一致，请重新扫描"
                )

    def context(self):
        return dict(
            jobs=list(self.jobs),
            opening=self.opening.view(self.core, now()),
            hasTray=self.window.has_tray,
            platform="Windows" if host.WINDOWS else "Linux",
            calendar=trading.describe(now().date()),
            faults=self.services.faults,
            scan=self.scan,
            closing=self.close_schedule.summary(),
            scheduleAlerts31=self.core.db.read(refresh_schedule.alert_count)
            if self.core.mode == "live"
            else 0,
            marketTime=self.list_time or "",
            quantBadge47=self.plus.desks[quant_controller].badge(),
            cloudBadge50=self.plus.desks[session_controller].badge(),
            workBadge50=self.plus.desks[market_desk].badge(),
            personal50=self.plus.desks[market_desk].personal(),
            health41=getattr(self, "health41", []),
            clock606=clockcheck.notice() if self.core.mode == "live" else {},
        )

    def snapshot(self, record=False):
        self.last_snapshot = time.monotonic()
        return dict(**self.core.state(record, prepare=self.ratings.prepare), **self.context())

    def send(self, **kw):
        try:
            self.changed.emit(encode(self.frames.pack(kw)))
        except Exception:
            self.frames.reset()
            raise

    def capture_pool(self, t, *, notify=True):
        if self.core.mode != "live" or t.hour < 15:
            return
        try:
            if universe_versions.capture(self.core, t) and notify:
                self.send(poolChanged32=True)
        except Exception as exc:
            if self.services.record_error(exc) and notify:
                self.send(message="股票池留档失败，请检查本地存储后在「股票池与日线」重试")

    def poll(self):
        core = self.core
        if not self.ready:
            return
        t = now()
        today = str(t.date())
        if hasattr(self, "console60"):
            self.console60.poll(t)
        if {"compact17", "calendar17"}.intersection(self.jobs):
            return
        self.services.daily(t)
        woke = self.services.woke(t)
        if today != self.last_date:
            self.last_date = today
            self.send(state=self.snapshot())
        if core.mode != "live":
            return
        skew = clockcheck.notice().get("label", "")[:6]
        if skew != self.last_clock:
            # Only the direction matters here. A changing number waits for the next snapshot.
            self.last_clock = skew
            self.send(state=self.snapshot())
        self.capture_pool(t)
        self.hub.poll(t)
        self.plus.poll(t)
        self.minutes.poll(t)
        period = phase(t)
        opening = market_opening.stage(t)
        # Expire cached picks even if the network stalls or automatic updates are disabled.
        if (
            period != self.last_phase
            or (opening and opening != self.last_opening)
            or (
                (period == LIVE or opening == market_opening.CALL)
                and time.monotonic() - self.last_snapshot >= 15
            )
        ):
            self.last_phase = period
            self.last_opening = opening
            self.send(state=self.snapshot())
        if (
            not core.config["auto"]
            or {"quality", "refresh30"}.intersection(self.jobs)
            or not trading.automatic(t.date())
        ):
            return
        if core.config["auctionAuto"]:
            self.services.multi.capture(t, UNIVERSE)
        busy = BLOCKING.intersection(self.jobs)
        if woke is True and not busy and period == LIVE:
            self.services.wake = str(t)[:19]
            self.send(message="已恢复运行，正在刷新关注行情与日线")
            self.launch("refresh")
            return
        if (period == LIVE or opening) and not busy and "tick" not in self.jobs:
            due = self.bell.due(t)
            if due:
                self.launch("tick" if due == "tick" else "refresh", retry=due == "retry")
                return
        if (
            period == LIVE or (not busy and opening in (market_opening.CALL, market_opening.WAIT))
        ) and time.monotonic() - self.last_tick >= core.config["interval"]:
            self.launch("tick")
        if not busy and self.close_schedule.due(t):
            self.launch("refresh", retry=self.close_schedule.day == today)
        elif (
            not busy
            and core.config["autoSweep"]
            and self.services.scanner_active() is not True
            and self.auto_started != today
            and period == CLOSED
            and (t.hour, t.minute) >= (15, 30)
            and (self.close_schedule.complete or self.close_schedule.attempts >= 3)
            and not (
                self.scan.get("date") == today
                and self.scan["status"] in ("complete", "paused", "partial")
            )
        ):
            self.launch_sweep()

    def stop(self, *, switching=False):
        if hasattr(self, "console60"):
            self.console60.clear()
        self.capture_pool(now(), notify=False)
        self.frames.reset()
        self.ratings.cancel()
        self.bell.cancel()
        for token in self.jobs.values():
            token.set()
        if "sweep" in self.jobs:
            self.scan.update(status="paused", stage="暂停中", message="下次继续已写入的批次")
        self.core.scan_busy = False
        self.plus.detach(switching)
        self.jobs.clear()

    def launch_sweep(self, restart=False):
        """Throttle network work outside Qt. Acknowledge each batch only after SQLite commits."""
        if BLOCKING.intersection(self.jobs) or self.services.scanner_active():
            raise ValueError("正在下载行情，请稍后再开始盘后扫描")
        core = self.core
        simulate = core.mode == "demo"
        if not simulate and trading.is_session(now().date()) and now().hour < 15:
            raise ValueError("交易日 15:00 后开放全市场扫描，盘中可使用活跃股扫描")
        token = threading.Event()
        path = self.sweep_path
        excluded = {w["code"] for w in core.db.snapshot()["watch"] if w["group"] == "黑名单"}
        history = core.db.history_info()
        index = core.q.get("sh000300", {})
        index_day = index.get("time", "")[:10] if confirmed(index, now(), today=False) else ""
        cfg = core.config.copy()
        self.jobs["sweep"] = token
        core.scan_busy = True
        self.auto_started = str(now().date())
        self.scan = dict(self.scan, status="running", stage="准备扫描", message="")
        self.send(scan=self.scan, jobs=list(self.jobs))

        def emit(kind, payload):
            if self.jobs.get("sweep") is token and (not token.is_set() or kind == "finish"):
                self.received.emit(("sweep", token, kind, payload))

        def commit(batch):
            ack = threading.Event()
            out = {}
            emit("commit", (batch, ack, out))
            while not ack.wait(0.1):
                if token.is_set():
                    raise InterruptedError("已停止，未确认批次将重新扫描")
            if "error" in out:
                raise RuntimeError(out["error"])
            return out

        def run():
            try:
                info = market_scan.run(
                    path,
                    config=cfg,
                    excluded=excluded,
                    history_info=history,
                    cancel=token,
                    progress=lambda data: emit("scan", data),
                    commit=commit,
                    restart=restart,
                    simulate=simulate,
                )
                universe = market_scan.universe(path) if info["status"] == "complete" else {}
                codes = {c for c, state in universe.items() if state == "scored"}
                if (
                    codes
                    and not simulate
                    and not token.is_set()
                    and (index_day != info["date"] or history.get("sh000300", (0, ""))[0] < 21)
                ):
                    # An optional benchmark must not invalidate a successful stock sweep.
                    try:
                        emit("index15", screening_service.fetch_benchmark(info["date"]))
                    except feeds.FeedError as exc:
                        emit("indexWarning", str(exc))
            except Exception as exc:
                error_log.record(exc)
                info = dict(status="error", stage="任务失败", message=str(exc))
                codes = set()
                universe = {}
            emit("finish", (info, codes, universe, excluded))

        thread = threading.Thread(target=run, daemon=True, name="market-sweep")
        self.services.thread_map["sweep"] = thread
        thread.start()

    def notify(self, alerts):
        if alerts:
            self.window.notify(alerts)
            self.send(message=alerts[0]["message"])

    def check_risk(self):
        try:
            messages = plans.alerts(self.core)
            self.notify([dict(message=text) for text in messages])
            return bool(messages)
        except Exception as exc:
            if self.services.record_error(exc):
                self.send(message=f"风控检查暂不可用 · {exc}")
            return False

    def sweep_event(self, event, arg):
        if event == "commit":
            batch, ack, out = arg
            try:
                out.update(self.core.commit_batch(batch))
            except Exception as exc:
                out["error"] = str(exc)
            finally:
                ack.set()
            if not out.get("error"):
                self.notify(subscriptions.observe(self.core, [q["code"] for q, _ in batch]))
            self.notify(self.core.pending_alerts)
            self.core.pending_alerts.clear()
        elif event == "index15":
            q, bars = arg
            self.core.accept([q], evaluate=False)
            self.core.save_bars(q["code"], bars)
        elif event == "indexWarning":
            self.services.record_error(arg)
        elif event == "scan":
            self.scan = arg
            self.send(scan=arg)
        elif event == "finish":
            self.scan, codes, universe, excluded = arg
            self.jobs.pop("sweep", None)
            self.core.scan_busy = False
            self.check_risk()
            if self.scan["status"] == "complete" and not self.core.publish(
                self.scan, codes, universe=universe, blocked=excluded
            ):
                self.scan.update(
                    status="error", stage="结果待核对", message="本地日期与扫描清单不一致，请重新扫描"
                )
            if self.scan["status"] == "complete":
                self.services.multi.rank(universe, self.scan["date"], excluded)
            if self.scan["status"] in ("error", "partial"):
                self.services.record_error(self.scan["message"] or self.scan["stage"])
            self.send(
                state=self.snapshot(), message=self.scan["message"] or self.scan["stage"], progress=""
            )

    def launch(self, name, code=None, *, retry=False):
        quote_jobs.launch(self, name, code, retry=retry, clock=now)

    @Slot(object)
    def receive(self, packet):
        job_results.receive(self, packet, now)

    @Slot()
    def activity41(self):
        self.window.guard.touch()

    @Slot(str, result=str)
    def request(self, raw):
        try:
            op, x = json.loads(raw)
            _guard_request(self, op)
            handler = REQUESTS.get(op)
            if handler is None:
                raise ValueError("未知操作")
            return encode(handler(self, op, x))
        except file_picker.Cancelled as exc:
            return encode(exc.response)
        except ValueError as exc:
            return encode(dict(error=str(exc) or "请检查输入"))
        except Exception as exc:
            traceback.print_exc()
            error_log.record(exc)
            return encode(dict(error=str(exc) or "操作失败"))

    def _restore_frame(self, op, x):
        if not self.ready:
            raise ValueError("未知操作")
        self.frames.reset()
        self.send(state=self.snapshot())
        return {}

    def _switch_library(self, x):
        core = self.core
        # Never queue a database switch on the worker. The interactive
        # client may wait for this one automatic demo snapshot, then
        # make a fresh request through every normal guard below.
        if (
            x.get("waitDemo50") is True
            and core.mode == "demo"
            and x.get("mode") == "live"
            and "backupLocal" in self.jobs
            and self.jobs["backupLocal"] is self.services.daily_backup
        ):
            return False
        if "backupLocal" in self.jobs or self.services.has_writer():
            raise ValueError("请等待备份或多策略计算完成，或先暂停扫描，再切换行情")
        self.stop(switching=True)
        companion.clear(self.window)
        try:
            core.switch(x["mode"])
        except Exception as exc:
            self.plus.attach()
            self.send(jobs=list(self.jobs))
            raise ValueError(library_error(exc, switching=True)) from exc
        self.reset_schedule()
        return True

    def _open(self, op, x):
        core = self.core
        if op == "init":
            self.frames.reset()
            self.frames.enabled = x.get("frames50") is True
        elif not Bridge._switch_library(self, x):
            return {"waitingForDemoBackup50": True}
        self.ready = True
        self.plus.attach()
        self.capture_pool(now(), notify=False)
        if core.mode == "live" and core.config["auto"] and trading.automatic(now().date()):
            self.launch("refresh")
        state = self.snapshot(record=core.mode == "demo")
        self.services.daily(now())
        state["jobs"] = list(self.jobs)
        return self.frames.initial(state) if x.get("frames50") is True else state

    def _source(self, op, x):
        if op == "source38":
            url = self.core.db.read(event_calendar.link, x.get("id"))
            error = "未能打开系统浏览器，请从依据中复制原文链接"
        else:
            code, ref = x.get("code"), x.get("ref")
            url = (
                articles.select(self.core, code, ref)
                if op == "sourcePress50"
                else announcements.link(self.core, code, ref, x.get("doc"))
            )
            error = "无法打开系统浏览器，请核对系统的默认浏览器"
        if not QtGui.QDesktopServices.openUrl(QUrl(url)):
            raise ValueError(error)
        return dict(opened=True)

    def _plan(self, op, x):
        core = self.core
        result = plans.request(core, op, x)
        if op in ("saveRisk19", "savePlan19", "deletePlan19") and self.check_risk():
            result["notices"] = plans.request(core, "plan19", {"account": result["account"]})["notices"]
            self.send(state=self.snapshot())
        return result

    def _lab(self, op, x):
        result = self.services.lab.request(op, x)
        if op == "stepPaper16" and self.check_risk():
            self.send(state=self.snapshot())
        return result

    def _launch_quote(self, op, x):
        if op == "refresh" and self.core.mode == "demo":
            return dict(message="示例数据固定在模拟收盘日，切换到联网行情可获取新数据")
        self.launch("detail" if op == "load" else op, x.get("code"))
        return dict(jobs=list(self.jobs))

    def _sweep(self, op, x):
        if op == "sweep":
            self.launch_sweep(bool(x.get("restart")))
        elif "sweep" in self.jobs:
            self.jobs["sweep"].set()
            self.scan.update(stage="正在暂停", message="等待当前网络请求返回")
            self.send(scan=self.scan)
        return self.context()

    def _stop_quotes(self, op, x):
        self.bell.cancel()
        # Footer "stop" cancels price downloads only. A backup, data repair,
        # or signal snapshot owns its own completion and cancellation path.
        for name in ("refresh", "tick", "scan", "market", "detail"):
            token = self.jobs.pop(name, None)
            if token:
                token.set()
        if self.close_schedule.pending:
            self.close_schedule.finish(now())
        return self.snapshot()

    def _mutate(self, op, x):
        core = self.core
        _guard_scan(self, op, x)
        result = core.mutate(op, x, prepare=self.ratings.prepare)
        if op in ("watch", "settings", "position"):
            self.capture_pool(now())
        if op == "position" and self.check_risk():
            result = core.state(prepare=self.ratings.prepare)
        if (
            op == "subscribe"
            and core.mode == "live"
            and core.config["auto"]
            and "quality" not in self.jobs
            and trading.automatic(now().date())
        ):
            self.launch("detail", x["code"])
        if op not in ("detail", "study"):
            result.update(self.context())
        return result


_DURING_MAINTENANCE = frozenset(
    (
        "updates46",
        *assessment.OPERATIONS,
        "companion51",
        "runtime60",
        "discard60",
        "exchangePage60",
        "center17",
        "detail",
        "tools",
    )
)


def _guard_request(bridge, op):
    guard = getattr(bridge.window, "guard", None)
    if bridge.sensitive is True and getattr(bridge.window, "quitting", False) is True:
        raise ValueError("程序正在退出，已停止接收请求")
    if bridge.sensitive is True or getattr(guard, "locked", False) is True:
        raise ValueError("正在维护或窗口已锁定")
    if op not in _DURING_MAINTENANCE and {"compact17", "calendar17"}.intersection(bridge.jobs):
        raise ValueError("请等待数据库维护或交易日历核验结束")


def _guard_scan(bridge, op, x):
    core = bridge.core
    if op in ("settings", "watch") and {"sweep", "rank15"}.intersection(bridge.jobs):
        if op == "settings" and any(
            k in x and type(core.config[k])(x[k]) != core.config[k]
            for k in ("growth", "tech", "minScore")
        ):
            raise ValueError("请先暂停扫描，再调整入选范围或评分门槛")
        if op == "watch" and (
            x.get("group") == "黑名单"
            or any(
                w["code"] == x.get("code") and w["group"] == "黑名单"
                for w in core.db.snapshot()["watch"]
            )
        ):
            raise ValueError("请先暂停扫描，再调整黑名单")


# Keep the channel names explicit, including the operations owned by the core.
# Handlers are unbound. A library switch may replace the service behind a name.
REQUESTS = routes.build(
    (("updates46",), lambda b, op, x: b.window.updater.request(x)),
    (assessment.OPERATIONS, routes.desk("audit64")),
    (("companion51",), lambda b, op, x: companion.request(b.window, x)),
    (native_dialogs.OPS, lambda b, op, x: native_dialogs.request(b, op, x)),
    (tasks.OPERATIONS, routes.desk("console60")),
    (("restoreFrame50",), Bridge._restore_frame),
    (("init", "mode"), Bridge._open),
    (file_actions.ROUTES, lambda b, op, x: file_actions.request(b, op, x, QFileDialog, now)),
    (
        ("pressMaterial50",),
        lambda b, op, x: articles.select(b.core, x.get("code"), x.get("ref"), material=True),
    ),
    (("sourceNotice50", "sourcePress50", "source38"), Bridge._source),
    (dispatch.OPERATIONS, routes.desk("plus")),
    (strategy_workshop.OPERATIONS, routes.desk("workshop")),
    (review_service.OPERATIONS, routes.desk("desk20")),
    (plans.OPERATIONS, Bridge._plan),
    (intraday_monitor.OPERATIONS, routes.desk("minutes")),
    (data_hub.OPERATIONS, routes.desk("hub")),
    (backtest_service.OPERATIONS, Bridge._lab),
    (screening_service.OPERATIONS, routes.desk("services.multi")),
    (OPERATIONS, routes.desk("services")),
    (("refresh", "market", "scan", "load"), Bridge._launch_quote),
    (("sweep", "pauseSweep"), Bridge._sweep),
    (("stop",), Bridge._stop_quotes),
    (library_actions.OPERATIONS, Bridge._mutate),
)
