"""Desktop entry point. Static UI and a private Qt channel, no HTTP listener."""

import json
import os
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QColor, QIcon
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMenu, QSystemTrayIcon

from radar import (
    account37,
    alerts26,
    assessment64,
    assistant29,
    calendar38,
    clockcheck,
    cloud50,
    companion51,
    errorlog,
    factors15,
    facts41,
    feeds,
    frames50,
    host45,
    lab16,
    lab39,
    maintenance,
    native41,
    opening461,
    paper16,
    plan19,
    pool32,
    quality30,
    quant47,
    ratings50,
    report50,
    runtime60,
    safety41,
    scanner,
    schedule31,
    service16,
    service17,
    service18,
    service20,
    service24,
    service27,
    sql41,
    trading,
    tray50,
    updater46,
    watch18,
    work50,
    workbench15,
)
from radar.core import INDICES, STOCK, Core, now, tick_bar
from radar.services import BLOCKING, EXTRA_JOBS, OPERATIONS, DesktopServices
from radar.timing import CLOSED, LIVE, CloseSchedule, confirmed, finalize_series, phase

ASSETS = Path(__file__).resolve().parent / "ui"
UNIVERSE = (
    "600519",
    "002463",
    "601899",
    "300750",
    "600036",
    "000001",
    "600276",
    "300308",
    "601318",
    "002594",
    "002475",
    "600900",
    "600580",
    "600030",
    "600547",
    "000858",
    "000063",
    "603259",
)
HOME = host45.profile()


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def active_codes(listing, tracked, config, excluded):
    """The undated market snapshot is an independent ranking input only."""
    eligible = {
        q["code"]: q["amount"]
        for q in listing
        if STOCK.fullmatch(q["code"])
        and not any(k in q["name"].upper() for k in ("ST", "退"))
        and q["code"] not in excluded
        and (config["growth"] or not q["code"].startswith("30"))
        and (config["tech"] or not q["code"].startswith("68"))
    }
    priority = [c for c in tracked if c in eligible]
    return list(dict.fromkeys(priority + sorted(eligible, key=eligible.get, reverse=True)))[:60]


class Bridge(QObject):
    changed = Signal(str)
    received = Signal(object)

    def __init__(self, window, home):
        super().__init__(window)
        self.window = window
        self.sensitive = False
        self.core = Core(home)
        self.health41 = safety41.health(self.core.home)
        self.received.connect(self.receive, Qt.ConnectionType.QueuedConnection)
        self.jobs = runtime60.Jobs()
        self.frames = frames50.Stream()
        self.ratings = ratings50.Warmup(self, QTimer(self))
        self.reset_schedule()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(5000)
        self.ready = False

    def reset_schedule(self):
        self.console60 = runtime60.Desk(self)
        self.services = DesktopServices(self)
        self.services.last_seen = now()
        self.hub = service17.Hub(self, UNIVERSE)
        self.audit64 = assessment64.Desk(self)
        self.minutes = service18.Monitor(self)
        self.desk20 = service20.Desk(self)
        self.workshop = service24.Workshop(self)
        self.plus = service27.Desk(self)
        self.last_date = str(now().date())
        self.close_schedule = CloseSchedule()
        self.opening = opening461.Board([*INDICES, *UNIVERSE])
        self.bell = opening461.Schedule(now())
        self.last_opening = opening461.stage(now())
        self.last_tick = 0
        self.last_phase = phase(now())
        self.last_snapshot = 0
        self.last_clock = clockcheck.notice().get("label", "")[:6]
        self.auto_started = ""
        self.market_list = []
        self.list_time = None
        self.sweep_path = self.core.home / f"{self.core.mode}.scan.sqlite3"
        self.scan = scanner.summary(self.sweep_path)
        if (
            self.scan["status"] == "complete"
            and self.scan["date"]
            and (self.core.last_report() or {}).get("date") != self.scan["date"]
        ):
            try:
                valid = self.core.publish(
                    self.scan,
                    scanner.completed_codes(self.sweep_path),
                    universe=scanner.universe(self.sweep_path),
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
            platform="Windows" if host45.WINDOWS else "Linux",
            calendar=trading.describe(now().date()),
            faults=self.services.faults,
            scan=self.scan,
            closing=self.close_schedule.summary(),
            scheduleAlerts31=schedule31.alert_count(self.core.db) if self.core.mode == "live" else 0,
            marketTime=self.list_time or "",
            quantBadge47=self.plus.desks[quant47].badge(),
            cloudBadge50=self.plus.desks[cloud50].badge(),
            workBadge50=self.plus.desks[work50].badge(),
            personal50=self.plus.desks[work50].personal(),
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
            if pool32.capture(self.core, t) and notify:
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
        opening = opening461.stage(t)
        # Expire cached picks even if the network stalls or automatic updates are disabled.
        if (
            period != self.last_phase
            or (opening and opening != self.last_opening)
            or (
                (period == LIVE or opening == opening461.CALL)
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
            period == LIVE or (not busy and opening in (opening461.CALL, opening461.WAIT))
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
                info = scanner.run(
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
                universe = scanner.universe(path) if info["status"] == "complete" else {}
                codes = {c for c, state in universe.items() if state == "scored"}
                if (
                    codes
                    and not simulate
                    and not token.is_set()
                    and (index_day != info["date"] or history.get("sh000300", (0, ""))[0] < 21)
                ):
                    # An optional benchmark must not invalidate a successful stock sweep.
                    try:
                        emit("index15", workbench15.fetch_benchmark(info["date"]))
                    except feeds.FeedError as exc:
                        emit("indexWarning", str(exc))
            except Exception as exc:
                errorlog.record(exc)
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
            messages = plan19.alerts(self.core)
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
                self.notify(watch18.observe(self.core, [q["code"] for q, _ in batch]))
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
        """One cancellable job per category. Workers never touch the primary DB or widgets."""
        core = self.core
        if core.mode != "live":
            return
        if "quality" in self.jobs:
            raise ValueError("请先结束日线检查或修复")
        if name in ("scan", "refresh", "market") and BLOCKING.intersection(self.jobs):
            raise ValueError("正在更新行情，请等待完成或先暂停")
        if name == "detail":
            if "refresh30" in self.jobs:
                raise ValueError("正在更新关注数据，请稍后再获取个股行情")
            if not (code in INDICES or STOCK.fullmatch(code or "")):
                raise ValueError("请输入沪深 A 股六位代码")
            if name in self.jobs:
                self.jobs.pop(name).set()
        if name in self.jobs:
            return
        data = core.db.snapshot()
        subs = core.lifecycle.subscriptions()
        subs.extend(r for r in watch18.listing(core) if r["state"] != "黑名单暂停")
        tracked = list(
            dict.fromkeys(
                r["code"]
                for items in (data["positions"], subs, data["rules"], data["watch"])
                for r in items
                if r.get("group") != "黑名单" and r.get("enabled", True)
            )
        )
        tracked.extend(plan19.follow_codes(core))
        tracked.extend(alerts26.codes(core))
        follow = (
            [r["code"] for r in data["records"] if r["returns"]["20"] is None]
            if name == "refresh"
            else []
        )
        if name == "refresh" and core.mode == "live":
            follow.extend(paper16.follow_codes(core.db.connection))
        codes = list(dict.fromkeys([*INDICES, *tracked, *UNIVERSE, *follow]))
        excluded = {w["code"] for w in data["watch"] if w["group"] == "黑名单"}
        config = core.config.copy()
        token = threading.Event()
        t = now()
        closing = name == "refresh" and phase(t) == CLOSED
        if closing:
            if retry and self.close_schedule.pending:
                codes = sorted(self.close_schedule.pending)
            self.close_schedule.begin(t, codes)
        elif retry and self.bell.pending:
            codes = [c for c in codes if c in self.bell.pending]
        period = opening461.stage(t)
        preview = {} if period and name in ("tick", "detail", "refresh") else None
        previous = str(trading.previous_session(t.date()))
        if preview is not None:
            shown = [*self.opening.codes, code] if name == "detail" else codes
            self.opening.prepare(core, t, shown)
            halted = self.opening.halted
        else:
            halted = quality30.trading_halts(
                core.db.connection, [code] if name == "detail" else codes, t
            )
        self.jobs[name] = token
        if name in ("tick", "refresh"):
            self.last_tick = time.monotonic()
            self.bell.begin(t, name, [c for c in codes if c not in halted], token, retry=retry)
        recent_list = (
            self.market_list
            if self.list_time and 0 <= (t - datetime.fromisoformat(self.list_time)).total_seconds() < 300
            else []
        )
        self.send(jobs=list(self.jobs))

        def post(event, arg=None):
            if not token.is_set():
                self.received.emit((name, token, event, arg))

        def work():
            try:
                selected = codes
                listing = recent_list
                if name == "market" or (name == "scan" and not listing):
                    listing = []
                    for batch in feeds.iter_market():
                        if token.is_set():
                            return
                        batch = [q for q in batch if STOCK.fullmatch(q["code"])]
                        listing.extend(batch)
                        post("market", batch)
                        if listing and len(listing) % 600 < len(batch):
                            post("partial")
                        post("progress", f"核对成交额 · 已接收 {len(listing)} 条沪深报价")
                    if not listing:
                        raise feeds.FeedError("未收到沪深列表，无法筛选")
                    post("listing", listing)
                    if name == "market":
                        post("done", f"已取得 {len(listing)} 条沪深列表快照，未标日期的报价仅用于浏览")
                        return
                if name == "scan":
                    selected = active_codes(listing, tracked, config, excluded)
                    if not selected:
                        raise ValueError("没有符合设置的活跃股")
                    selected = ["sh000300", *selected]
                if name == "detail":
                    selected = [code]
                quote_error = ""
                try:
                    quotes = (
                        feeds.fetch_quotes(selected, preview=preview)
                        if preview is not None
                        else feeds.fetch_quotes(selected)
                    )
                except feeds.FeedError as exc:
                    if name == "detail" and code in halted:
                        raise feeds.FeedError(f"{halted[code]} · {exc}") from exc
                    if preview is None or name == "tick":
                        raise
                    # A missing morning snapshot need not prevent reading last session's bars.
                    quotes, quote_error = [], str(exc)
                    post("warning", quote_error)
                if preview is not None:
                    post("preview", preview)
                if quotes:
                    post("quotes", quotes)
                good = {q["code"]: q for q in quotes}
                received = good.keys() | (preview or {}).keys()
                missing = set(selected) - received
                known = len(missing.intersection(halted))
                summary = f"已收到 {len(received)} / {len(selected)} 条" + (
                    "盘前数据" if preview is not None else "报价"
                )
                if known:
                    summary += f" · {known} 项登记停牌或退市"
                if len(missing) > known:
                    summary += f" · {len(missing) - known} 项报价缺失"
                if name == "refresh" and retry and not closing:
                    summary = "开盘补查 · " + summary
                if name == "tick":
                    post("done", summary)
                    return
                todo = [c for c in selected if c in good or preview is not None]
                failures = 0
                for i, c in enumerate(todo, 1):
                    if preview is not None:
                        current = now()
                        if current.date() != t.date() or opening461.stage(current) != period:
                            break
                    if token.wait(0.42 if name != "detail" else 0):
                        return
                    post("progress", f"正在获取日线  {i} / {len(todo)}")
                    try:
                        rows = feeds.fetch_history(c, include_source=True)
                        if preview is not None:
                            rows = [r for r in rows if r["date"] <= previous]
                        if rows:
                            post("bars", (c, rows, good.get(c, {}), closing))
                        else:
                            failures += 1
                    except feeds.FeedError:
                        failures += 1
                        if quote_error and failures == i and i >= 2:
                            break
                        if name == "detail":
                            post("warning", "未取到日线，已保留缓存")
                    if (c in INDICES or name == "detail") and c in good and not token.is_set():
                        try:
                            post("intra", (c, feeds.fetch_intraday(c)))
                        except feeds.FeedError:
                            post("intra", (c, []))
                    if i % 20 == 0:
                        post("partial")
                suffix = f" · {failures} 项日线缺失" if failures else ""
                if quote_error:
                    summary = quote_error + " · 已尝试单独读取上次收盘"
                post(
                    "done",
                    code if name == "detail" else summary + suffix,
                )
            except Exception as e:
                errorlog.record(e)
                post("error", str(e) or "网络请求失败")

        threading.Thread(target=work, daemon=True, name=name).start()

    @Slot(object)
    def receive(self, packet):
        name, token, event, arg = packet
        if token is not self.jobs.get(name):
            return
        if isinstance(self.jobs, runtime60.Jobs):
            self.jobs.received(name, event)
        core = self.core
        try:
            if name == assessment64.JOB:
                self.audit64.receive(event, arg, token)
            elif name in service27.JOBS:
                self.plus.receive(name, event, arg, token)
                if name == work50.CLOSE and core.mode == "demo" and name not in self.jobs:
                    self.services.daily(now())
            elif name == service24.SCREEN:
                self.workshop.receive_screen(event, arg, token)
            elif name == service24.JOB:
                self.workshop.receive(event, arg, token)
            elif name in service20.JOBS:
                self.desk20.receive(name, event, arg, token)
            elif name == service18.JOB:
                self.minutes.receive(event, arg, token)
            elif name in service17.JOBS:
                self.hub.receive(name, event, arg, token)
                if name == "history17" and event == "done" and not token.is_set():
                    self.plus.observe(alerts26.codes(core))
            elif name == service16.JOB:
                self.services.lab.receive(event, arg, token)
            elif name in workbench15.JOBS:
                self.services.multi.receive(name, event, arg)
            elif name in EXTRA_JOBS:
                self.services.receive(name, event, arg, token)
            elif name == "sweep":
                self.sweep_event(event, arg)
            elif event == "preview":
                self.opening.receive(arg, now())
                if name != "tick":
                    self.send(state=self.snapshot())
            elif event in ("market", "quotes"):
                self.notify(core.accept(arg, evaluate=event == "quotes"))
                if event == "quotes":
                    self.check_risk()
                    self.notify(watch18.observe(core, [q["code"] for q in arg]))
                if event == "quotes" and name in ("refresh", "scan"):
                    self.send(state=self.snapshot())
            elif event == "listing":
                self.market_list = arg
                self.list_time = now().isoformat(" ", timespec="seconds")
            elif event == "bars":
                code, rows, q, closing = arg
                t = now()
                cached = core.q.get(code, {})
                if (
                    q.get("time")
                    and cached.get("time") == q["time"]
                    and confirmed(cached, t, today=False)
                ):
                    q = cached
                series = finalize_series(rows, q, t)
                if (
                    series
                    and confirmed(q, t, today=False)
                    and series[-1]["date"] <= q["time"][:10]
                    and series[-1]["date"]
                    >= trading.previous_session(datetime.fromisoformat(q["time"]).date()).isoformat()
                ):
                    # Post-close tick is authoritative even if the history server still has the partial bar.
                    bar = dict(tick_bar(q), source=q.get("source") or "收盘报价")
                    if series[-1]["date"] == bar["date"]:
                        series[-1] = bar
                    else:
                        series.append(bar)
                core.save_bars(code, series)
                self.opening.dirty = True
                if self.bell.active is token and any(
                    row["date"] == str(trading.previous_session(t.date())) and row["finalized"]
                    for row in reversed(series)
                ):
                    self.bell.received(token, code)
                if not q:
                    return
                self.notify(core.observe(code))
                self.notify(watch18.observe(core, code))
                self.plus.observe([code])
                if (
                    closing
                    and series
                    and confirmed(q, t)
                    and q["time"][:10] == self.close_schedule.day
                    and series[-1]["date"] == self.close_schedule.day
                    and series[-1].get("finalized", True)
                ):
                    self.close_schedule.received(code)
            elif event == "intra":
                core.intra[arg[0]] = arg[1]
            elif event == "partial":
                self.send(state=self.snapshot())
            elif event == "warning":
                self.services.record_error(arg)
                self.send(message=arg)
            elif event == "progress":
                self.send(progress=arg)
            else:
                del self.jobs[name]
                opening_job = self.bell.active is token
                self.bell.finish(token, now())
                if opening_job and core.config["auto"] and self.bell.next_at:
                    arg += f" · {self.bell.next_at:%H:%M:%S} 补查 {len(self.bell.pending)} 项"
                if name == "refresh" and self.close_schedule.day == str(now().date()):
                    self.close_schedule.finish(now())
                if event == "error":
                    self.services.record_error(arg)
                    core.status = f"更新失败 · {arg}，可用时保留缓存"
                    self.send(state=self.snapshot(), message=core.status, progress="")
                elif name == "detail":
                    self.send(state=self.snapshot(), detail=arg, progress="")
                else:
                    core.status = arg
                    if "缺失" in arg:
                        if self.services.record_error(arg):
                            self.send(message=arg)
                    record = name == "scan" or (
                        name == "refresh"
                        and self.close_schedule.complete
                        and not core.config["autoSweep"]
                    )
                    self.send(state=self.snapshot(record=record), progress="")
        except Exception as exc:
            traceback.print_exc()
            token.set()
            self.bell.finish(token, now())
            self.jobs.pop(name, None)
            if name == "sweep":
                core.scan_busy = False
                self.scan.update(status="error", stage="结果待核对", message=f"写入或归档失败 · {exc}")
                self.send(scan=self.scan)
            if name == "panorama":
                self.jobs.pop("panoramaWide", None)
            self.services.record_error(exc)
            if name == "refresh":
                self.close_schedule.finish(now())
            self.send(message=f"更新失败 · {exc}", jobs=list(self.jobs), progress="")

    @Slot()
    def activity41(self):
        self.window.guard.touch()

    @Slot(str, result=str)
    def request(self, raw):
        try:
            op, x = json.loads(raw)
            core = self.core
            guard = getattr(self.window, "guard", None)
            if self.sensitive is True and getattr(self.window, "quitting", False) is True:
                return encode(dict(error="程序正在退出，已停止接收请求"))
            if self.sensitive is True or getattr(guard, "locked", False) is True:
                raise ValueError("正在维护或窗口已锁定")
            if op == "updates46":
                return encode(self.window.updater.request(x))
            if op in assessment64.OPERATIONS:
                return encode(self.audit64.request(op, x))
            if op == "companion51":
                return encode(companion51.request(self.window, x))
            if op in ("runtime60", "discard60", "exchangePage60"):
                return encode(self.console60.request(op, x))
            if {"compact17", "calendar17"}.intersection(self.jobs) and op not in (
                "center17",
                "detail",
                "tools",
            ):
                raise ValueError("请等待数据库维护或交易日历核验结束")
            if op in native41.OPS:
                return encode(native41.request(self, op, x))
            if op in runtime60.OPERATIONS:
                return encode(self.console60.request(op, x))
            if op == "restoreFrame50" and self.ready:
                self.frames.reset()
                self.send(state=self.snapshot())
                return encode({})
            if op == "init" or op == "mode":
                if op == "init":
                    self.frames.reset()
                    self.frames.enabled = x.get("frames50") is True
                if op == "mode":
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
                        return encode({"waitingForDemoBackup50": True})
                    if "backupLocal" in self.jobs or self.services.has_writer():
                        raise ValueError("请等待备份或多策略计算完成，或先暂停扫描，再切换行情")
                    self.stop(switching=True)
                    companion51.clear(self.window)
                    try:
                        core.switch(x["mode"])
                    except Exception as exc:
                        self.plus.attach()
                        self.send(jobs=list(self.jobs))
                        raise ValueError(
                            "切换失败，已保留原行情库。请检查目标库的权限、磁盘空间和完整性。"
                        ) from exc
                    self.reset_schedule()
                self.ready = True
                self.plus.attach()
                self.capture_pool(now(), notify=False)
                if core.mode == "live" and core.config["auto"] and trading.automatic(now().date()):
                    self.launch("refresh")
                state = self.snapshot(record=core.mode == "demo")
                self.services.daily(now())
                state["jobs"] = list(self.jobs)
                return encode(self.frames.initial(state) if x.get("frames50") is True else state)
            if op in ("exportQuant47", "exportCloud50"):
                cloud = op == "exportCloud50"
                desk = cloud50 if cloud else quant47
                owner = self.plus.desks[desk]
                key = x.get("id")
                report = report50.report(owner.db, key) if cloud else owner.report(key, True)
                prefix = f"云端模拟-第{key}轮" if cloud else "模拟复盘"
                path, _ = QFileDialog.getSaveFileName(
                    self.window,
                    "导出虚拟账户与策略复盘",
                    f"StockRadar-{prefix}-{report['day']}.md",
                    "Markdown (*.md)",
                )
                if not path:
                    return encode(dict(cancelled=True))
                if not Path(path).suffix:
                    path += ".md"
                    if Path(path).exists():
                        raise ValueError("同名文件已存在，请另选名称")
                if self.plus.desks[desk] is not owner or getattr(guard, "locked", False) is True:
                    raise ValueError("当前行情库或锁定状态已变化")
                assistant29.write_file(core.home, path, report)
                return encode(dict(message="已导出本轮复盘与逐笔记录"))
            if op == "exportResearch29":
                owner = self.plus.desks[assistant29]
                report = owner.report
                if not report:
                    raise ValueError("请先生成报告")
                path, _ = QFileDialog.getSaveFileName(
                    self.window,
                    "导出投研报告",
                    f"StockRadar-投研-{now():%Y%m%d-%H%M%S}.md",
                    "Markdown (*.md)",
                )
                if not path:
                    return encode(dict(cancelled=True))
                if not Path(path).suffix:
                    path += ".md"
                    if Path(path).exists():
                        raise ValueError("同名文件已存在，请另选名称")
                if self.plus.desks[assistant29] is not owner or report is not owner.report:
                    raise ValueError("报告已变化，请重新选择")
                assistant29.write_file(core.home, path, report)
                return encode(dict(message="报告与依据已导出"))
            if op == "fileFacts41":
                desk = self.plus.desks[facts41]
                path, _ = QFileDialog.getOpenFileName(
                    self.window, "预览证券沿革文件", "", "证券沿革 (*.csv)"
                )
                if not path:
                    return encode(dict(cancelled=True))
                if self.plus.desks[facts41] is not desk:
                    raise ValueError("已切换行情，请重新选择")
                return encode(desk.stage_csv(path))
            if op == "file39":
                desk = self.plus.desks[lab39]
                path, _ = QFileDialog.getOpenFileName(self.window, "预览分钟数据", "", "分钟线 (*.csv)")
                if not path:
                    return encode(dict(cancelled=True))
                if self.plus.desks[lab39] is not desk:
                    raise ValueError("已切换行情，请重新选择")
                return encode(desk.stage_csv(path))
            if op == "file38":
                desk = self.plus.desks[calendar38]
                path, _ = QFileDialog.getOpenFileName(
                    self.window, "预览事件日历", "", "事件记录 (*.csv)"
                )
                if not path:
                    return encode(dict(cancelled=True))
                if self.plus.desks[calendar38] is not desk:
                    raise ValueError("已切换行情，请重新选择")
                return encode(desk.prepare(path))
            if op == "pressMaterial50":
                from radar import press50

                return encode(press50.select(core, x.get("code"), x.get("ref"), material=True))
            if op in ("sourceNotice50", "sourcePress50"):
                from PySide6.QtGui import QDesktopServices

                from radar import notice50, press50

                code, ref = x.get("code"), x.get("ref")
                url = (
                    press50.select(core, code, ref)
                    if op == "sourcePress50"
                    else notice50.link(core, code, ref, x.get("doc"))
                )
                if not QDesktopServices.openUrl(QUrl(url)):
                    raise ValueError("无法打开系统浏览器，请核对系统的默认浏览器")
                return encode(dict(opened=True))
            if op == "source38":
                from PySide6.QtGui import QDesktopServices

                url = calendar38.link(core.db.connection, x.get("id"))
                if not QDesktopServices.openUrl(QUrl(url)):
                    raise ValueError("未能打开系统浏览器，请从依据中复制原文链接")
                return encode(dict(opened=True))
            if op in ("file37", "template37"):
                desk = self.plus.desks[account37]
                if op == "file37":
                    path, _ = QFileDialog.getOpenFileName(
                        self.window, "预览交割单", "", "本地交割单 (*.csv *.txt *.xls *.xlsx)"
                    )
                else:
                    path, _ = QFileDialog.getSaveFileName(
                        self.window, "导出合成交割单样例", "观潮-演示交割单.csv", "CSV (*.csv)"
                    )
                if not path:
                    return encode(dict(cancelled=True))
                if self.plus.desks[account37] is not desk:
                    raise ValueError("已切换行情，请重新选择")
                if op == "file37":
                    return encode(desk.read(path))
                return encode(account37.template(core.home, path))
            if op in service27.OPERATIONS:
                return encode(self.plus.request(op, x))
            if op in ("importFormula26", "exportFormula26", "importStrategy54", "exportStrategy54"):
                owner = core.db
                if op in ("importFormula26", "importStrategy54"):
                    path, _ = QFileDialog.getOpenFileName(
                        self.window, "导入策略模板", "", "JSON (*.json)"
                    )
                else:
                    path, _ = QFileDialog.getSaveFileName(
                        self.window,
                        "导出策略模板",
                        f"StockRadar-策略-{now():%Y%m%d-%H%M%S}.json",
                        "JSON (*.json)",
                    )
                    if path and not Path(path).suffix:
                        path += ".json"
                        if Path(path).exists():
                            raise ValueError("同名文件已存在，请另选名称")
                if not path:
                    return encode(dict(cancelled=True))
                if owner is not core.db:
                    raise ValueError("已切换行情库，请重新选择")
                return encode(service27.transfer(core, op, x, path))
            if op in service24.OPERATIONS:
                return encode(self.workshop.request(op, x))
            if op in service20.OPERATIONS:
                return encode(self.desk20.request(op, x))
            if op in service20.EXPORTS or op == service24.EXPORT:
                owner = core.db
                label, stem, ext, kind = {
                    service24.EXPORT: ("导出历史检验", "历史信号", "csv", "CSV"),
                    "exportDiary20": ("导出交易日志", "交易日志", "csv", "CSV"),
                    "exportReview20": ("导出复盘和笔记", "复盘", "md", "Markdown"),
                    "exportValidation20": ("导出验证报告", "样本外验证", "csv", "CSV"),
                }[op]
                path, _ = QFileDialog.getSaveFileName(
                    self.window,
                    label,
                    f"StockRadar-{stem}-{core.mode}-{now():%Y%m%d-%H%M%S}.{ext}",
                    f"{kind} (*.{ext})",
                )
                if not path:
                    return encode(dict(message="已取消导出"))
                if owner is not core.db:
                    raise ValueError("行情库已切换，请重新选择内容")
                if not Path(path).suffix:
                    path += "." + ext
                    if Path(path).exists():
                        raise ValueError("已有同名文件，请选择另一个文件名")
                if op == service24.EXPORT:
                    return encode(self.workshop.export(x, path))
                return encode(self.desk20.export(op, x, path))
            if op in plan19.OPERATIONS:
                result = plan19.request(core, op, x)
                if op in ("saveRisk19", "savePlan19", "deletePlan19") and self.check_risk():
                    result["notices"] = plan19.request(core, "plan19", {"account": result["account"]})[
                        "notices"
                    ]
                    self.send(state=self.snapshot())
                return encode(result)
            if op in service18.OPERATIONS:
                return encode(self.minutes.request(op, x))
            if op in service17.OPERATIONS:
                return encode(self.hub.request(op, x))
            if op in service16.OPERATIONS:
                result = self.services.lab.request(op, x)
                if op == "stepPaper16" and self.check_risk():
                    self.send(state=self.snapshot())
                return encode(result)
            if op == "export16":
                owner = core.db
                path, _ = QFileDialog.getSaveFileName(
                    self.window,
                    "导出策略回测",
                    f"StockRadar-{core.mode}-{now():%Y%m%d-%H%M%S}.zip",
                    "ZIP (*.zip)",
                )
                if not path:
                    return encode(dict(message="已取消"))
                if owner is not core.db:
                    raise ValueError("行情库已切换，请重新选择报告")
                lab16.export_zip(owner.connection, x["ids"], path)
                return encode(dict(message="回测报告已导出，包含 CSV 明细和原始 JSON"))
            if op in workbench15.OPERATIONS:
                return encode(self.services.multi.request(op, x))
            if op == "importAuction15":
                if core.mode != "live":
                    raise ValueError("请先切换到联网行情")
                if {"sweep", "quality", "rank15", "auction15"}.intersection(self.jobs):
                    raise ValueError("请在扫描或计算结束后导入竞价")
                path, _ = QFileDialog.getOpenFileName(self.window, "导入集合竞价记录", "", "CSV (*.csv)")
                if not path:
                    return encode(dict(message="已取消"))
                count = factors15.import_auctions(core.db.connection, path)
                core.revision15 += 1
                return encode(dict(message=f"已写入 {count} 条竞价记录", imported=True))
            if op in OPERATIONS:
                return encode(self.services.request(op, x))
            if op == "refresh" and core.mode == "demo":
                return encode(dict(message="示例数据固定在模拟收盘日，切换到联网行情可获取新数据"))
            if op in ("refresh", "market", "scan", "load"):
                self.launch("detail" if op == "load" else op, x.get("code"))
                return encode(dict(jobs=list(self.jobs)))
            if op == "sweep":
                self.launch_sweep(bool(x.get("restart")))
                return encode(self.context())
            if op == "pauseSweep":
                if "sweep" in self.jobs:
                    self.jobs["sweep"].set()
                    self.scan.update(stage="正在暂停", message="等待当前网络请求返回")
                    self.send(scan=self.scan)
                return encode(self.context())
            if op == "stop":
                self.bell.cancel()
                # Footer "stop" cancels price downloads only. A backup, data repair,
                # or signal snapshot owns its own completion and cancellation path.
                for name in ("refresh", "tick", "scan", "market", "detail"):
                    token = self.jobs.pop(name, None)
                    if token:
                        token.set()
                if self.close_schedule.pending:
                    self.close_schedule.finish(now())
                return encode(self.snapshot())
            if op == "import":
                if {
                    "sweep",
                    "quality",
                    "rank15",
                    "history17",
                    "refresh30",
                    "joint30",
                    "replay32",
                }.intersection(self.jobs):
                    raise ValueError("请先结束扫描或检查，再导入日线")
                path, _ = QFileDialog.getOpenFileName(self.window, "导入不复权日线", "", "CSV (*.csv)")
                if path:
                    core.status = core.import_daily(path)
                return encode(self.snapshot())
            if op == "backup":
                if sql41.active():
                    return encode(native41.request(self, "portable41", {}))
                path, _ = QFileDialog.getSaveFileName(
                    self.window,
                    "导出本地备份",
                    f"stockradar-{core.mode}-{now():%Y%m%d}.sqlite3",
                    "SQLite (*.sqlite3)",
                )
                if path:
                    if Path(path).resolve().parent == core.home.resolve():
                        raise ValueError("请选择应用数据目录以外的备份位置")
                    maintenance.export_backup(core.home, core.mode, path)
                return encode(dict(message="备份已保存" if path else "已取消"))
            if op in ("settings", "watch") and {"sweep", "rank15"}.intersection(self.jobs):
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
            return encode(result)
        except ValueError as exc:
            return encode(dict(error=str(exc) or "请检查输入"))
        except Exception as exc:
            traceback.print_exc()
            errorlog.record(exc)
            return encode(dict(error=str(exc) or "操作失败"))


class LocalPage(QWebEnginePage):
    def acceptNavigationRequest(self, url, nav_type, main_frame):
        return url.isLocalFile() and Path(url.toLocalFile()) == ASSETS / "index.html"


class Window(QMainWindow):
    def __init__(self, home):
        super().__init__()
        self.setWindowTitle("观潮  ·  StockRadar")
        self.setWindowIcon(QIcon(str(ASSETS / "icon.svg")))
        # Qt screen geometry already accounts for desktop scaling and docked panels.
        # Leave room for the window manager's borders and title bar on first show.
        area = self.screen().availableGeometry()
        width = max(1, min(1440, area.width() - 16))
        height = max(1, min(940, area.height() - 52))
        self.setMinimumSize(min(760, width), min(500, height))
        self.resize(width, height)
        self.view = QWebEngineView(self)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setCentralWidget(self.view)
        page = LocalPage(self.view)
        self.view.setPage(page)
        page.setBackgroundColor(QColor("#0b111b"))
        for key in (
            "LocalContentCanAccessRemoteUrls",
            "JavascriptCanOpenWindows",
            "LocalStorageEnabled",
        ):
            page.settings().setAttribute(getattr(QWebEngineSettings.WebAttribute, key), False)
        self.has_tray = QSystemTrayIcon.isSystemTrayAvailable()
        self.bridge = Bridge(self, home)
        self.channel = QWebChannel(page)
        self.channel.registerObject("radar", self.bridge)
        page.setWebChannel(self.channel)
        self.view.load(QUrl.fromLocalFile(str(ASSETS / "index.html")))
        self.quitting = False
        self.guard = native41.Guard(self)
        self.updater = updater46.Updater(self, home)
        self.continuity = tray50.Controls(self)
        if self.has_tray:
            self.tray = QSystemTrayIcon(self.windowIcon(), self)
            self.tray.setToolTip("观潮 StockRadar")
            menu = QMenu(self)
            for label, handler in [("显示观潮", self.restore), ("退出", self.continuity.request_exit)]:
                if label == "退出":
                    self.continuity.install(menu)
                action = QAction(label, self)
                action.triggered.connect(handler)
                menu.addAction(action)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(
                lambda reason: (
                    self.restore() if reason == QSystemTrayIcon.ActivationReason.Trigger else None
                )
            )
            self.tray.show()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # The desktop layout needs at least 1000 × 660 logical pixels. Adjust only
        # below that threshold, never zooming the desktop itself or native dialogs.
        size = event.size()
        scale = min(1.0, size.width() / 1000, size.height() / 660)
        zoom = max(0.5, int(scale * 100) / 100)
        if abs(self.view.zoomFactor() - zoom) > 0.001:
            self.view.setZoomFactor(zoom)

    def notify(self, alerts):
        if self.guard.locked:
            return
        cfg = self.bridge.core.config
        if cfg["sound"]:
            QApplication.beep()
        if cfg["desktop"] and self.has_tray:
            lines = [a["message"] for a in alerts[:5]]
            self.tray.showMessage("观潮 · 监测提醒", "\n".join(lines))

    def test_notification(self):
        if not self.has_tray or not QSystemTrayIcon.supportsMessages():
            return "当前桌面不支持系统托盘通知，触发记录仍保存在应用内"
        self.tray.showMessage("观潮 · 测试通知", "桌面通知自检，不涉及任何证券或交易。")
        return "已向桌面发送测试通知。未看到时请检查勿扰模式和系统通知权限"

    def restore(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit(self):
        self.quitting = True
        self.close()

    def closeEvent(self, event):
        if getattr(self.bridge, "sensitive", False) or self.guard.locked:
            event.ignore()
            return
        if self.bridge.core.config["tray"] and not self.quitting and self.continuity.tray_available():
            companion51.clear(self)
            self.hide()
            self.continuity.hidden()
            event.ignore()
        elif not self.quitting and self.continuity.ask():
            event.ignore()
        else:
            self.quitting = True
            # WebChannel can deliver an already queued page read during shutdown.
            # This branch runs only after tray, lock and cancellation checks.
            self.bridge.sensitive = True
            self.bridge.ready = False
            self.continuity.invalidate()
            self.bridge.timer.stop()
            self.guard.timer.stop()
            self.bridge.stop(switching=sql41.active())
            writers = self.bridge.services.finishing()
            if pending := self.updater.close():
                writers.append(pending)
            if writers:
                # Keep the profile lock and application alive until the atomic files
                # have been published. The dialog pumps Qt while the workers finish.

                def finish():
                    for worker in writers:
                        worker.join()

                label = "正在安全结束写入，随后退出"
                if self.bridge.services.thread_map.get("backupLocal") in writers:
                    label = "正在完成本地备份等写入，随后退出"
                native41.progress(self, label, finish)
            self.bridge.core.db.close()
            if self.updater.pending_install is not None:
                if self.has_tray:
                    self.tray.hide()
                self.updater.install_ready = True
            event.accept()


def run():
    global HOME
    if host45.WINDOWS and sys.argv[1:3] == ["--login", "--profile"]:
        if len(sys.argv) != 4 or not Path(sys.argv[3]).is_absolute():
            return 1
        os.environ["STOCKRADAR_HOME"] = sys.argv[3]
        HOME = host45.profile()
    if sys.argv[1:] == ["--check-updates"]:
        from radar import update46

        try:
            raw = update46.latest(host45.WINDOWS, threading.Event())
            signed = update46.read_manifest(raw, host45.WINDOWS)
            print(
                "StockRadar",
                safety41.VERSION,
                "GitHub",
                signed["version"],
                signed["commit"],
                "Ed25519 OK",
                "有新版本" if update46.newer(signed["version"]) else "无更高版本",
            )
            return 0
        except (ValueError, OSError) as err:
            print("检查未完成", err, file=sys.stderr)
            return 1
    if sys.argv[1:2] == ["--verify-release"]:
        from radar import signature45

        try:
            if len(sys.argv) != 3:
                raise ValueError("用法　stockradar --verify-release 安装包或版本清单")
            result = safety41.local(sys.argv[2])
            if not result["signed"]:
                raise ValueError("未找到受信任的签名，不能确认发布者")
            print("StockRadar", result["version"], result["artifact"], "Ed25519 OK", result["result"])
            print("SPKI SHA-256", signature45.fingerprint())
            return 0
        except (ValueError, OSError) as err:
            print("核验未通过", err, file=sys.stderr)
            return 1
    if sys.argv[1:] == ["--check-initials"]:
        from radar import check41

        print("INITIALS OK", check41.initials())
        return 0
    if sys.argv[1:] in (["--check-security"], ["--check-guide"]):
        from radar import check41

        if sys.argv[1] == "--check-guide":
            check41.guide()
        else:
            check41.security()
        return 0
    if sys.argv[1:] in (["--archive"], ["--monitor"]) and not sql41.child_unlock(HOME):
        return 1
    if sys.argv[1:] in (["--archive"], ["--monitor"]):
        errorlog.install(HOME, sys.argv[1][2:], safety41.VERSION)
    if sys.argv[1:] == ["--archive"]:
        from radar.collector41 import serve

        return serve(HOME)
    if sys.argv[1:] == ["--monitor"]:
        from radar.sentinel34 import serve

        return serve(HOME)
    if sys.argv[1:] == ["--check-https"]:
        # Exercise the packaged HTTPS stack without contacting a provider or opening a database.
        import ssl
        from urllib.request import HTTPSHandler, build_opener

        ctx = ssl.create_default_context()
        if not ctx.check_hostname or ctx.verify_mode != ssl.CERT_REQUIRED:
            raise RuntimeError("HTTPS 证书或主机名校验未开启")
        build_opener(HTTPSHandler(context=ctx))
        print("HTTPS OK")
        return 0
    with host45.qt_input_setup():
        app = QApplication(sys.argv[:1])
    app.setApplicationName("StockRadar")
    app.setDesktopFileName("stockradar")
    if host45.WINDOWS:
        from PySide6.QtCore import QLibraryInfo, QTranslator

        # Keep native Qt buttons consistent with the Chinese desktop, including
        # on machines using a non-Chinese Windows display language.
        translator = QTranslator(app)
        if translator.load("qtbase_zh_CN", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
            app.installTranslator(translator)
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = QLockFile(str(HOME / "stockradar.lock"))
    if not lock.tryLock(0):
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.information(None, "观潮", "数据目录正在使用，请检查正在运行的窗口或托盘。")
        return 1
    errorlog.install(HOME, "app", safety41.VERSION)
    if not native41.start(HOME):
        return 1
    try:
        window = Window(HOME)
    except Exception as exc:
        errorlog.record(exc, fatal=True)
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.critical(
            None,
            "观潮 · 无法打开本机资料",
            "未能加载行情库。请保留原数据目录，检查磁盘空间、文件权限及备份。"
            "切勿删除数据库、加密密钥或恢复点。",
        )
        return 1
    window.show()
    window.updater.start()
    result = app.exec()
    if window.updater.pending_install is not None:
        return native41.finish_install(window.updater, lock)
    if window.updater.gdebi is not None:
        native41.finish_gdebi(window.updater.gdebi, lock)
    return result


if __name__ == "__main__":
    sys.exit(run())
