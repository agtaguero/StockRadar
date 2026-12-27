"""Explicit optional end-of-day data expansion. No model calls or real orders."""

from radar.base import timing
from radar.market import data_center as center17
from radar.market import fundamentals as finance28
from radar.market import inputs as research50
from radar.market import peer_valuation as value50
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.market.snapshots import check
from radar.market.watchlist_quality import report_target
from radar.research import close_schedule as closeplan50
from radar.research import price_downloads as supplement50
from radar.research.price_downloads import rotation

JOB = "expand50"
KEY = "lastExpansion50"
MAX_REPORTS = 200


def financials(path, codes, t, token, post, scope="reports", *, automatic=False, preferred=()):
    """Only the UI thread publishes verified batches. Neither step needs a personal portfolio."""

    day = market50.asof(t)
    with research50.read(path) as db:
        groups = research50.financials(db, codes, t)
    check(token)
    result = dict(needed={}, issues=[])
    if scope in ("values", "all"):
        missing = [c for c in codes if groups.get(c, {}).get("value", {}).get("period") != day]
        result["needed"]["value"] = len(missing)
        try:
            rows = list(value50.fetch(day, missing, token, post).values())
        except InterruptedError:
            raise
        except (feeds.FeedError, ValueError, OSError) as exc:
            result["issues"].append("未取得一致的估值表，保留本地记录")
            if "HTTP 429" in str(exc):
                result["limited"] = True
                result["issues"].append("已限流，停止本次查询")
                return result
        else:
            for index in range(0, len(rows), 60):
                check(token)
                if index and token.wait(0.04):
                    raise InterruptedError
                post("reports", rows[index : index + 60])
                if index % 600 == 0:
                    post(
                        "progress",
                        f"保存 {day} 估值 · {min(index + 60, len(rows)):,} / {len(rows):,} 只",
                    )
    if scope == "values":
        return result
    target = report_target(t.date())
    todo = [c for c in codes if groups.get(c, {}).get("report", {}).get("period", "") < target]
    if automatic:
        todo = sorted(todo, key=lambda c: (c not in preferred, rotation(day, c)))[:MAX_REPORTS]
    result["needed"]["report"] = len(todo)
    n, bad, size = 0, 0, research50.REPORT_BATCH
    for i in range(0, len(todo), size):
        check(token)
        if (i or scope == "all") and token.wait(0.8):
            raise InterruptedError
        if market50.asof(timing.now()) != day:
            result["issues"].append("已跨收盘日，已完成的记录保留")
            break
        try:
            rows = research50.enrich(todo[i : i + size], t, token, group=size, halt_on_limit=True)
        except feeds.FeedError:
            result["limited"] = True
            result["issues"].append("财报接口限流，已停止。已完成的财报保留，下次可继续")
            break
        check(token)
        if rows:
            n += len(rows)
            bad = 0
            post("reports", list(rows.values()))
        else:
            bad += 1
        post("progress", f"近期财报 · {min(i + size, len(todo)):,} / {len(todo):,} · 取得 {n:,} 只")
        if bad >= 2:
            result["issues"].append("连续两批无有效记录，已停止。已完成的财报保留，下次可继续")
            break
    return result


class _Hours:
    def __init__(self, token, day):
        self.token = token
        self.day = day

    def is_set(self):
        t = timing.now()
        return self.token.is_set() or not closeplan50.eligible(t) or market50.asof(t) != self.day

    def wait(self, delay):
        return self.is_set() or self.token.wait(delay) or self.is_set()


def run(path, cfg, day, token, post):
    """Validate the exact published close again in a worker. No database access from the network code."""
    clock = _Hours(token, day)
    try:
        check(clock)
        with research50.read(path) as db:
            frame = market50.stored(db, "closing")
            directory = market50.stored(db, "directory")
        t = timing.now()
        check(clock)
        codes = sorted(c for c in directory.get("names", {}) if market50.stock(c))
        priced = sum(
            1 for c in codes if (q := frame.get("quotes", {}).get(c)) and market50.current(q, t)
        )
        if (
            not directory.get("complete")
            or not frame.get("complete")
            or len(codes) < market50.MIN_LIST
            or priced < len(codes) * 0.8
            or not day <= directory.get("day", "") <= str(t.date())
            or not day <= frame.get("date", "") <= str(t.date())
            or frame.get("phase") not in (timing.CLOSED, timing.PREVIOUS)
        ):
            return dict(issues=["没有与复盘日期一致的完整沪深清单与足够收盘报价，已跳过补充"])
        post("progress", "盘后补资料 · 核对行业估值和近期财报")
        with research50.read(path) as db:
            _, _, eligible, watched, _ = supplement50.universe(db, frame, cfg, t)
        check(clock)
        result = financials(
            path, codes, t, clock, post, "all", automatic=True, preferred=eligible | watched
        )
        if result.get("limited"):
            return result
        check(clock)
        post("progress", "盘后补资料 · 核对日线，优先自选和持仓")
        try:
            r = supplement50.run(path, frame, cfg, t, "next", clock, post, automatic=True)
        except ValueError as exc:
            result["issues"].append(str(exc)[:120])
        else:
            result["needed"]["bars"] = r["total"]
            if r["limited"]:
                result["issues"].append("日线接口限流，已停止")
            elif r["stopped"]:
                result["issues"].append("连续三次未取得日线，已停止")
            if r["absent"]:
                result["issues"].append(f"自选与持仓有 {r['absent']:,} 只缺可用收盘")
        check(clock)
        return result
    except InterruptedError:
        if token.is_set():
            raise
        return dict(issues=["已过盘后补资料时段，本次不再继续"])


def eligible(cfg, plan, state, day, t):
    return (
        cfg.get("enabled") is True
        and cfg.get("network") is True
        and cfg.get("expand") is True
        and plan.get("day") == day
        and plan.get("status") == "done"
        and state.get("day", "") < day
        and closeplan50.eligible(t)
        and market50.asof(t) == day
    )


class Tracker:
    """Reserve one start per close before the worker runs, including after a crash."""

    def __init__(self):
        self.state = {}

    def load(self, db):
        self.state = center17.read(db, KEY, {})
        if self.running():
            self.finish(db, "interrupted", ["上次补资料中断，已保留写入的记录，可手动继续"])

    def running(self):
        return self.state.get("status") == "running"

    def start(self, db, day, t):
        state = dict(
            day=day, status="running", start=market50.stamp(t), saved=dict(report=0, value=0, bars=0)
        )
        center17.write(db, KEY, state)
        self.state = state

    def write(self, core, event, rows):
        if not self.running():
            return
        db = core.db.connection
        if event == "reports":
            key = rows[0]["kind"]
            n = finance28._save(db, rows)
        else:
            key = "bars"
            n = int(bool(supplement50.save(core, *rows)))
        self.state["saved"][key] += n
        if n:
            center17.write(db, KEY, self.state)

    def finish(self, db, status, issues=(), needed=None):
        if self.running():
            if status == "done" and any(
                self.state["saved"].get(k, 0) < v for k, v in (needed or {}).items()
            ):
                status = "partial"
            self.state = dict(
                self.state,
                status=status,
                issues=list(issues),
                needed=needed or {},
                end=market50.stamp(timing.now()),
            )
            center17.write(db, KEY, self.state)

    def changed(self):
        return any(self.state.get("saved", {}).values())
