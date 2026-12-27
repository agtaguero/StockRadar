"""Desktop data center. The bridge thread alone commits app data and publishes state."""

import secrets
import threading
from datetime import datetime, timedelta

from radar.app import diagnostics as safety41
from radar.app import routes as routes66
from radar.base import error_log as errorlog
from radar.base import sessions as trading
from radar.base import timing
from radar.base.job_policy import BLOCKING
from radar.base.symbols import STOCK
from radar.market import bar_quality as quality
from radar.market import calendar_updates as calendar17
from radar.market import chart_adjustments as adjust17
from radar.market import crosscheck
from radar.market import data_center as center17
from radar.market import feed_policy as sources17

# Not an operation. Only the poll below may start this quiet lookup.
AUTO_CALENDAR = "calendarAuto"
JOBS = {"history17", "compact17", "diagnose17", "calendar17", "syncAdjust17", AUTO_CALENDAR}
CALENDAR_KEY = "calendarTried"
CALENDAR_GAP = timedelta(hours=4)


class Hub:
    def __init__(self, bridge, defaults):
        self.b = bridge
        self.defaults = defaults
        self.progress = ""
        self.diagnosis = ""
        self.auto_day = ""
        self.calendar_preview = None
        core = bridge.core
        self.auto = center17.read(core.db.connection, "auto17", False) is True
        sources17.set_enabled(
            core.mode == "live" and center17.read(core.db.connection, "east17", False) is True
        )

    def _calendar_due(self, t):
        if not calendar17.wanted(t):
            return False
        try:
            tried = datetime.fromisoformat(center17.read(self.b.core.db.connection, CALENDAR_KEY, ""))
        except (TypeError, ValueError):
            return True
        # A corrected clock must not postpone the next attempt indefinitely.
        if tried.tzinfo is not None:
            # We store a local, naive time. Treat other formats like an absent setting.
            return True
        return not timedelta() <= t - tried < CALENDAR_GAP

    def poll(self, t):
        b = self.b
        if b.core.mode != "live":
            return
        if (
            b.core.config["auto"] is True
            and not b.jobs
            and not b.services.has_writer()
            and self._calendar_due(t)
        ):
            # The worker only writes a validated file. Pages stay usable and the
            # active calendar changes later on this thread, in receive().
            center17.write(b.core.db.connection, CALENDAR_KEY, str(t)[:19])
            home = b.core.home
            self.run(AUTO_CALENDAR, lambda token, post: calendar17.update(home))
            return
        if (
            self.auto
            and not b.jobs
            and not b.services.has_writer()
            and trading.verified(t.date())
            and timing.phase(t) == timing.CLOSED
            and (t.hour, t.minute) >= (16, 0)
            and self.auto_day != str(t.date())
        ):
            self.auto_day = str(t.date())
            if center17.read(b.core.db.connection, "day17") != self.auto_day:
                self.request("history17", {"scope": "all", "limit": 150})
                center17.write(b.core.db.connection, "day17", self.auto_day)

    def run(self, name, work):
        b = self.b
        if name in b.jobs:
            raise ValueError("此任务正在运行")
        token = threading.Event()
        b.jobs[name] = token

        def post(kind, value):
            if b.jobs.get(name) is token:
                b.received.emit((name, token, kind, value))

        def worker():
            try:
                result = work(token, post)
            except Exception as exc:
                errorlog.record(exc)
                post("error", str(exc)[:300] or "请稍后重试")
            else:
                post("done", result)

        thread = threading.Thread(target=worker, daemon=True, name=name)
        b.services.thread_map[name] = thread
        thread.start()
        b.send(jobs=list(b.jobs))
        return dict(jobs=list(b.jobs))

    def request(self, op, x):
        if op not in _DEMO_OPERATIONS and self.b.core.mode != "live":
            raise ValueError("请先切换到联网行情")
        handle = REQUESTS.get(op)
        if handle is None:
            raise ValueError("未知任务")
        return handle(self, op, x)

    def _overview(self, op, x):
        b = self.b
        core = b.core
        home, mode = core.home, core.mode
        db = core.db.connection
        return dict(
            **center17.stats(core),
            sources=sources17.status(),
            diagnosis=self.diagnosis,
            progress=self.progress,
            calendar=trading.describe(timing.now().date()),
            manualCalendar=calendar17.editor(home) if mode == "live" else None,
            conflicts=[
                dict(row) for row in db.execute("SELECT * FROM conflicts42 ORDER BY id DESC LIMIT 30")
            ],
            adjusted=[
                dict(row)
                for row in db.execute("SELECT * FROM adjustments42 ORDER BY day DESC,owner LIMIT 30")
            ],
            jobs=list(b.jobs),
        )

    def _stop_history(self, op, x):
        b = self.b
        if "history17" in b.jobs:
            b.jobs["history17"].set()
        return dict(jobs=list(b.jobs))

    def _clear_cache(self, op, x):
        b = self.b
        core = b.core
        mode = core.mode
        core.cache.clear()
        if mode == "live":
            core.intra.clear()
            core.history.clear()
            b.market_list = []
            b.list_time = None
        return dict(message="已清理内存缓存，保留全部报价、日线与账户记录")

    def _compact(self, op, x):
        b = self.b
        home, mode = b.core.home, b.core.mode
        if b.jobs or b.services.has_writer():
            raise ValueError("请等待后台更新结束后整理数据库")
        return self.run(op, lambda token, post: center17.compact(home, mode))

    def _preview_calendar(self, op, x):
        home = self.b.core.home
        db = self.b.core.db.connection
        result, proposal = calendar17.draft(home, x)
        key = secrets.token_urlsafe(18)
        self.calendar_preview = (key, db, timing.preview_window(300), proposal)
        return dict(result, token=key)

    def _confirm_calendar(self, op, x):
        b = self.b
        home = b.core.home
        db = b.core.db.connection
        pending = self.calendar_preview
        if (
            not pending
            or x != {"token": pending[0]}
            or pending[1] is not db
            or timing.preview_expired(pending[2])
        ):
            raise ValueError("日历预览已失效，请重新校验日期")
        if b.jobs or b.services.has_writer():
            raise ValueError("请等待后台任务完成后再更新交易日历")
        self.calendar_preview = None
        message = calendar17.apply_draft(home, pending[3])
        self._reload_calendar()
        b.send(state=b.snapshot(), centerReady=True)
        return dict(message=message)

    def _toggle(self, op, x):
        db = self.b.core.db.connection
        key = x.get("key")
        value = x.get("enabled")
        if key not in ("auto17", "east17") or type(value) is not bool:
            raise ValueError("开关参数有误")
        center17.write(db, key, value)
        if key == "east17":
            sources17.set_enabled(value)
        else:
            self.auto = value
        return dict(message="已保存数据源与更新偏好")

    def _history(self, op, x):
        b = self.b
        core = b.core
        if (BLOCKING | {"calendar17", "detail"}).intersection(b.jobs) or b.services.scanner_active():
            raise ValueError("请等待扫描或行情更新完成")
        limit = x.get("limit", 150)
        scope = x.get("scope", "watch")
        if type(limit) is not int or limit not in (150, 320, 640):
            raise ValueError("请选择日线条数")
        codes, excluded = center17.pool(core, scope, self.defaults)
        info = {c: row for c, row in core.db.history_info().items() if core.q.get(c, {}).get("time")}
        clock = timing.now()
        self.progress = "准备核验本地覆盖范围"
        return self.run(
            op,
            lambda token, post: center17.download(
                codes, excluded, scope, limit, info, clock, token, post
            ),
        )

    def _sync_adjustments(self, op, x):
        b = self.b
        core = b.core
        code = x.get("code", "")
        if code not in core.q or not STOCK.fullmatch(code):
            raise ValueError("请先载入沪深股票")
        if op in b.jobs:
            raise ValueError("正在同步公司资料")
        self.adjust_code = code
        return self.run(op, lambda token, post: adjust17.fetch(code))

    def _update_calendar(self, op, x):
        b = self.b
        home = b.core.home
        if b.jobs:
            raise ValueError("请等待后台任务完成后再更新交易日历")
        return self.run(op, lambda token, post: calendar17.update(home))

    def _diagnose(self, op, x):
        return self.run(op, lambda token, post: crosscheck.diagnose())

    def _reload_calendar(self):
        core = self.b.core
        previous = trading._calendar
        calendar17.load(core.home)
        if previous is trading._calendar:
            return
        quality._session.cache_clear()
        core.cache.clear()
        self.b.health41 = safety41.health(core.home)

    def receive(self, name, event, arg, token):
        b = self.b
        core = b.core
        found = False
        try:
            if event == "progress":
                self.progress = arg
                b.send(centerProgress=arg)
                return
            if event == "store":
                center17.commit(core, arg)
                return
            if event == "error":
                raise ValueError(arg)
            if name == "syncAdjust17":
                message = adjust17.save_online(core.db.connection, arg)
            elif name == "diagnose17":
                self.diagnosis = arg
                message = "行情源检查完成"
            else:
                message = arg
                if name in ("calendar17", AUTO_CALENDAR):
                    before = calendar17.next_year()
                    self._reload_calendar()
                    found = calendar17.next_year() > before
                elif name == "history17":
                    center17.write(core.db.connection, "report17", message)
                    b.check_risk()
        except Exception as exc:
            token.set()
            message = f"任务未完成 · {exc}"
            b.services.record_error(message)
        b.jobs.pop(name, None)
        if name == AUTO_CALENDAR and not found:
            # Before the notice is published this is the expected result.
            b.send(jobs=list(b.jobs))
            return
        if name == "history17":
            self.progress = ""
        packet = dict(message=message, jobs=list(b.jobs), centerReady=True)
        if name == "syncAdjust17":
            packet["adjust17"] = self.adjust_code
        if name in ("history17", "calendar17", AUTO_CALENDAR):
            packet["state"] = b.snapshot()
        b.send(**packet)


# Only the listed local actions are available in the demo library. A new operation
# requires a live library unless explicitly included here.
_LOCAL = (
    (adjust17.OPERATIONS, routes66.core_request(adjust17)),
    (("center17",), Hub._overview),
    (("stop17",), Hub._stop_history),
    (("clearCache17",), Hub._clear_cache),
    (("compact17",), Hub._compact),
)
_DEMO_OPERATIONS = frozenset(op for names, _ in _LOCAL for op in names)
REQUESTS = routes66.build(
    *_LOCAL,
    (("previewCalendar66",), Hub._preview_calendar),
    (("confirmCalendar66",), Hub._confirm_calendar),
    (("toggle17",), Hub._toggle),
    (("history17",), Hub._history),
    (("syncAdjust17",), Hub._sync_adjustments),
    (("calendar17",), Hub._update_calendar),
    (("diagnose17",), Hub._diagnose),
)
OPERATIONS = frozenset(REQUESTS)
