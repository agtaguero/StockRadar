"""Desktop data center. The bridge thread alone commits app data and publishes state."""

import threading

from . import adjust17, calendar17, center17, quality, sources17, timing, trading
from .core import STOCK

JOBS = {"history17", "compact17", "diagnose17", "calendar17", "syncAdjust17"}
OPERATIONS = JOBS | adjust17.OPERATIONS | {"center17", "toggle17", "clearCache17", "stop17"}


class Hub:
    def __init__(self, bridge, defaults):
        self.b = bridge
        self.defaults = defaults
        self.progress = ""
        self.diagnosis = ""
        self.auto_day = ""
        core = bridge.core
        self.auto = center17.read(core.db.connection, "auto17", False) is True
        sources17.set_enabled(
            core.mode == "live" and center17.read(core.db.connection, "east17", False) is True
        )

    def poll(self, t):
        b = self.b
        if (
            self.auto
            and not b.jobs
            and not b.services.has_writer()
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
                post("error", str(exc)[:300] or "请稍后重试")
            else:
                post("done", result)

        thread = threading.Thread(target=worker, daemon=True, name=name)
        b.services.thread_map[name] = thread
        thread.start()
        b.send(jobs=list(b.jobs))
        return dict(jobs=list(b.jobs))

    def request(self, op, x):
        from .services import BLOCKING

        b = self.b
        core = b.core
        home, mode = core.home, core.mode
        db = core.db.connection
        if op in adjust17.OPERATIONS:
            return adjust17.request(core, op, x)
        if op == "center17":
            return dict(
                **center17.stats(core),
                sources=sources17.status(),
                diagnosis=self.diagnosis,
                progress=self.progress,
                calendar=trading.describe(timing.now().date()),
                conflicts=[
                    dict(row)
                    for row in db.execute("SELECT * FROM conflicts42 ORDER BY id DESC LIMIT 30")
                ],
                adjusted=[
                    dict(row)
                    for row in db.execute("SELECT * FROM adjustments42 ORDER BY day DESC,owner LIMIT 30")
                ],
                jobs=list(b.jobs),
            )
        if op == "stop17":
            if "history17" in b.jobs:
                b.jobs["history17"].set()
            return dict(jobs=list(b.jobs))
        if op == "clearCache17":
            core.cache.clear()
            if mode == "live":
                core.intra.clear()
                core.history.clear()
                b.market_list = []
                b.list_time = None
            return dict(message="已清理内存缓存，保留全部报价、日线与账户记录")
        if op == "compact17":
            if b.jobs or b.services.has_writer():
                raise ValueError("请等待后台更新结束后整理数据库")
            return self.run(op, lambda token, post: center17.compact(home, mode))
        if mode != "live":
            raise ValueError("请先切换到联网行情")
        if op == "toggle17":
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
        if op == "history17":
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
        if op == "syncAdjust17":
            code = x.get("code", "")
            if code not in core.q or not STOCK.fullmatch(code):
                raise ValueError("请先载入沪深股票")
            if op in b.jobs:
                raise ValueError("正在同步公司资料")
            self.adjust_code = code
            return self.run(op, lambda token, post: adjust17.fetch(code))
        if op == "calendar17":
            if b.jobs:
                raise ValueError("请等待后台任务完成后再更新交易日历")
            return self.run(op, lambda token, post: calendar17.update(home))
        if op == "diagnose17":
            return self.run(op, lambda token, post: sources17.diagnose())
        raise ValueError("未知任务")

    def receive(self, name, event, arg, token):
        b = self.b
        core = b.core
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
                if name == "calendar17":
                    calendar17.load(core.home)
                    quality._session.cache_clear()
                    core.cache.clear()
                elif name == "history17":
                    center17.write(core.db.connection, "report17", message)
                    b.check_risk()
        except Exception as exc:
            token.set()
            message = f"任务未完成 · {exc}"
            b.services.record_error(message)
        b.jobs.pop(name, None)
        if name == "history17":
            self.progress = ""
        packet = dict(message=message, jobs=list(b.jobs), centerReady=True)
        if name == "syncAdjust17":
            packet["adjust17"] = self.adjust_code
        if name in ("history17", "calendar17"):
            packet["state"] = b.snapshot()
        b.send(**packet)
