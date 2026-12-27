"""Bounded quote checks and gap repair. Only the Qt owner writes the primary database."""

import re
from datetime import timedelta

from radar.base import sessions as trading
from radar.base import timing
from radar.base.job_policy import BLOCKING
from radar.market import chart_adjustments as adjust17
from radar.market import data_center as center17
from radar.market import feed_health as health25
from radar.market import minute_archive as archive25
from radar.market import quotes as feeds

OPERATIONS = {"data25", "minuteHistory25", "state25", "settings25", "startData25", "stopData25"}
JOBS = {"maintain25"}
JOB = "maintain25"
DEFAULT = dict(auto=False, actions=False, minutes=False, years=1)
CAP = 40


def selection(core, x):
    pool = x.get("pool", "watch")
    held = [
        r[0] for r in core.db.connection.execute("SELECT code FROM positions WHERE qty>0 ORDER BY code")
    ]
    watches = dict(core.db.connection.execute("SELECT code,group_name FROM watch ORDER BY code"))
    if pool == "custom":
        raw = x.get("codes")
        if not isinstance(raw, str) or len(raw) > 1000:
            raise ValueError("请输入六位股票代码")
        codes = [archive25.ticker(v) for v in re.split(r"[\s,，、;；]+", raw.strip()) if v]
        if not codes or len(codes) > CAP:
            raise ValueError(f"每次可输入 1 至 {CAP} 只股票")
    elif pool == "watch":
        codes = held + list(watches)
    elif pool == "positions":
        codes = held
    elif pool == "local":
        codes = sorted(set(core.q) | core.db.history_codes())
    else:
        raise ValueError("请选择有效范围")
    all_codes = [
        c for c in dict.fromkeys(codes) if archive25.STOCK.fullmatch(c) and watches.get(c) != "黑名单"
    ]
    page = x.get("page", 1)
    if type(page) is not int or not 0 < page < 10**6:
        raise ValueError("无效页码")
    count = len(all_codes)
    pages = max(1, (count + CAP - 1) // CAP)
    page = min(pages, page)
    return all_codes[(page - 1) * CAP : page * CAP], count, page, pages


def fill(tasks, day, mode, token, post):
    errors = []

    def fail(code, e):
        errors.append(f"{code} · {str(e)[:120]}")

    if "check" in mode:
        post("progress", "正在核对腾讯与新浪的报价和时间")
        result = health25.crosscheck(list(tasks))
        post("pairs", result)
        for e in result["errors"]:
            fail("核价", e)
    if not mode - {"check"}:
        return errors
    quotes = {}
    if "daily" in mode and not token.is_set():
        try:
            quotes = {q["code"]: q for q in feeds.fetch_quotes(list(tasks))}
        except (feeds.FeedError, OSError, ValueError) as e:
            fail("报价", e)
    for i, (c, gaps) in enumerate(tasks.items(), 1):
        if token.wait(0.4 if i > 1 else 0):
            break
        for kind, label in (("daily", "日线"), ("actions", "公司资料"), ("minutes", "分钟历史")):
            if kind not in mode or token.is_set():
                continue
            post("progress", f"{label}　{i} / {len(tasks)}　{c}")
            try:
                if kind == "daily":
                    q = quotes.get(c, {})
                    rows = archive25.verified_history(c, gaps, q, timing.now(), token)
                    if q or rows:
                        post("daily", (c, q, rows))
                    if gaps and len(rows) < len(gaps):
                        fail(c, f"仍有 {len(gaps) - len(rows)} 日未返回有效收盘")
                    if day in gaps and not any(b["date"] == day for b in rows):
                        fail(c, "目标收盘待重试")
                elif kind == "actions":
                    data = adjust17.fetch(c)
                    post("actions", data)
                    for msg in data.get("errors", []):
                        fail(c, msg)
                elif kind == "minutes":
                    post("minutes", archive25.fetch_minutes(c))
            except (OSError, ValueError, RuntimeError, KeyError, TypeError, IndexError) as exc:
                fail(c, exc)
    return errors


class Desk:
    def __init__(self, b):
        self.b = b
        self.progress = ""
        self.pairs = None
        self.task = None
        self.backoff = None
        self.attempts = 0
        self.day = ""
        self.cursor = 1
        self.failures = False
        self.settings = dict(DEFAULT, **center17.read(b.core.db.connection, "maintenance25", {}))

    def panel(self, x):
        c = self.b.core
        db = c.db.connection
        codes, total, page, pages = selection(c, x)
        start, end = archive25.bounds(c, x.get("years", self.settings["years"]))
        days = archive25.calendar(start, end)
        focus = x.get("code")
        if focus not in codes:
            focus = codes[0] if codes else ""
        rows = [archive25.coverage(c, code, days, code == focus)[0] for code in codes]
        return dict(
            rows=rows,
            total=total,
            page=page,
            pages=pages,
            cap=CAP,
            code=focus,
            first=days[0],
            last=days[-1],
            estimated=not all(
                trading.verified(start.replace(year=year, day=1))
                for year in range(start.year, end.year + 1)
            ),
            sources=health25.snapshot() if c.mode == "live" else None,
            pairs=self.pairs,
            settings=self.settings,
            report=center17.read(db, "log25"),
            busy=JOB in self.b.jobs,
            progress=self.progress,
        )

    def request(self, op, x):
        b = self.b
        core = b.core
        if op == "data25":
            return self.panel(x)
        if op == "minuteHistory25":
            return archive25.minutes(core, x)
        if op == "stopData25":
            if JOB in b.jobs:
                b.jobs[JOB].set()
            return dict(jobs=list(b.jobs))
        if JOB in b.jobs:
            raise ValueError("请先停止当前维护任务")
        if op == "state25":
            return archive25.change_state(core, x)
        if core.mode != "live":
            raise ValueError("请先切换至联网行情")
        if op == "settings25":
            prefs = x.get("settings")
            if (
                not isinstance(prefs, dict)
                or set(prefs) != set(DEFAULT)
                or any(type(prefs[k]) is not type(v) for k, v in DEFAULT.items())
            ):
                raise ValueError("设置不完整")
            archive25.bounds(core, prefs["years"])
            center17.write(core.db.connection, "maintenance25", prefs)
            center17.write(core.db.connection, "maintained25", "")
            self.settings = prefs.copy()
            self.failures = False
            self.backoff = None
            self.attempts = 0
            self.cursor = 1
            return dict(settings=self.settings, message="已保存日线维护范围")
        if op != "startData25" or x.get("kind") not in ("daily", "actions", "check", "minutes", "all"):
            raise ValueError("请选择数据任务")
        mode = {x["kind"]} if x["kind"] != "all" else {"daily", "actions", "minutes", "check"}
        return self.start(x, mode, False)

    def start(self, x, mode, auto):
        b = self.b
        if (
            BLOCKING | {JOB, "backtest16", "syncAdjust17", "minutes18", "detail", "crosscheck"}
        ).intersection(b.jobs) or b.services.scanner_active():
            raise ValueError("请等待当前行情或研究任务完成")
        core = b.core
        codes, _, page, pages = selection(core, x)
        if not codes:
            raise ValueError("此范围暂无可用的沪深股票")
        start, end = archive25.bounds(core, x.get("years", 1))
        days = archive25.calendar(start, end)
        tasks = {c: archive25.coverage(core, c, days)[1] if "daily" in mode else [] for c in codes}
        self.task = dict(
            day=days[-1],
            auto=auto,
            kind="日线维护"
            if auto
            else dict(
                daily="日线补缺",
                actions="公司资料",
                minutes="分钟归档",
                check="双源核价",
                all="综合更新",
            )[x["kind"]],
            codes=len(codes),
            page=page,
            pages=pages,
            daily=0,
            minutes=0,
            actions=0,
        )
        self.progress = "正在准备维护"
        return b.hub.run(JOB, lambda token, post: fill(tasks, days[-1], mode, token, post))

    def poll(self, t):
        b = self.b
        core = b.core
        if core.mode != "live" or not self.settings["auto"] or b.jobs or b.services.has_writer():
            return
        if trading.is_session(t.date()) and t.hour < 16:
            return
        today = center17.latest(t)
        if self.day != today:
            self.day = today
            self.backoff = None
            self.cursor = 1
            self.attempts = 0
            self.failures = False
        if self.attempts >= 3 or (self.backoff and t < self.backoff):
            return
        if center17.read(core.db.connection, "maintained25", "") == today:
            return
        x = dict(pool="watch", page=self.cursor, years=self.settings["years"])
        if not selection(core, x)[0]:
            return
        self.start(x, {"daily"} | {k for k in ("actions", "minutes") if self.settings[k]}, True)

    def receive(self, name, event, data, token):
        b = self.b
        if name != JOB or b.jobs.get(JOB) is not token:
            return
        db = b.core.db.connection
        task = self.task
        if event not in ("error", "done"):
            if token.is_set():
                return
            try:
                if event == "progress":
                    self.progress = data
                    b.send(progress25=data)
                elif event == "daily":
                    code, q, rows = data
                    if rows:
                        center17.commit(b.core, (code, q, rows))
                    elif q:
                        b.core.accept([q], evaluate=False)
                    task["daily"] += len(rows)
                elif event == "actions":
                    adjust17.save_online(db, data)
                    task["actions"] += 1
                elif event == "minutes":
                    task["minutes"] += archive25.record_minutes(b.core, data)
                elif event == "pairs":
                    self.pairs = data
                return
            except Exception as exc:
                token.set()
                event, data = "error", str(exc)
        del b.jobs[JOB]
        self.task = None
        self.progress = ""
        clock = timing.now()
        errors = [str(data)] if event == "error" else data
        cancelled = token.is_set() and event != "error"
        if task["auto"]:
            self.failures = self.failures or bool(errors)
            if cancelled:
                self.attempts = 3
            elif task["page"] < task["pages"]:
                self.cursor = task["page"] + 1
            else:
                self.cursor = 1
                if not self.failures:
                    center17.write(db, "maintained25", task["day"])
                else:
                    self.attempts += 1
                    self.backoff = clock + timedelta(minutes=5 * self.attempts)
                    self.failures = False
        if errors:
            b.services.record_error(errors[0])
        status = "已暂停" if cancelled else "有待核对项" if errors else "完成"
        task.update(status=status, at=str(clock)[:19], errors=errors[:50], errorCount=len(errors))
        center17.write(db, "log25", task)
        b.send(state=b.snapshot(), ready25=True, message=f"{task['kind']} · {status}")
