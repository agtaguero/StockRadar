"""Local history coverage, incremental downloads and nondestructive maintenance."""

import json
from contextlib import closing
from datetime import date

from radar.base import database as sqlite3
from radar.base import sessions as trading
from radar.base import timing
from radar.base.quote_fields import tick_bar
from radar.base.symbols import STOCK
from radar.market import maintenance
from radar.market import quotes as feeds
from radar.market import volume_units as volume50
from radar.market.bar_inputs import valid_bar


def setup(db):
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS prefs17(key TEXT PRIMARY KEY,value TEXT NOT NULL)")


def read(db, key, default=None):
    row = db.execute("SELECT value FROM prefs17 WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def write(db, key, value):
    with db:
        stage(db, key, value)


def stage(db, key, value):
    """Write within the caller's transaction without committing unrelated changes."""
    db.execute(
        "INSERT OR REPLACE INTO prefs17 VALUES(?,?)",
        (key, json.dumps(value, ensure_ascii=False, allow_nan=False)),
    )


def latest(clock):
    return str(
        clock.date() if timing.phase(clock) == timing.CLOSED else trading.previous_session(clock.date())
    )


def stats(core):
    db = core.db.connection
    info = core.db.history_info()
    info = {c: v for c, v in info.items() if STOCK.fullmatch(c)}
    day = latest(timing.now()) if core.mode == "live" else max((v[1] for v in info.values()), default="")
    universe = {c for c in core.q if STOCK.fullmatch(c)} | set(info)
    ready = sum(1 for n, d in info.values() if n and d == day)
    return dict(
        total=len(universe),
        candles=sum(n for n, _ in info.values()),
        ready=ready,
        latest=day,
        deep=sum(n >= 150 for n, _ in info.values()),
        size=db.execute("PRAGMA page_count").fetchone()[0]
        * db.execute("PRAGMA page_size").fetchone()[0],
        auto=read(db, "auto17", False),
        report=read(db, "report17", ""),
        cached=len(core.cache) + len(core.intra),
        quantityFix=volume50.status(db) if core.mode == "live" else {},
    )


def compact(home, mode):
    maintenance.create_backup(home, mode)
    path = home / f"{mode}.sqlite3"
    before = path.stat().st_size
    with closing(sqlite3.connect(path, timeout=8, require_current=True)) as db:
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("数据库检查未通过，已取消整理")
        db.execute("VACUUM")
        db.execute("PRAGMA optimize")
    return f"已备份并整理数据库 · 释放 {max(0, before - path.stat().st_size) / 1048576:.2f} MB"


def pool(core, scope, defaults):
    s = core.db.snapshot()
    excluded = {r["code"] for r in s["watch"] if r["group"] == "黑名单"}
    codes = [r["code"] for r in s["positions"] + s["watch"]]
    if scope == "local":
        codes.extend(sorted(set(core.q) | core.bars_available))
    elif scope == "watch" and not any(c not in excluded for c in codes):
        codes.extend(defaults)
    elif scope not in ("all", "watch"):
        raise ValueError("请选择下载范围")
    return [c for c in dict.fromkeys(codes) if STOCK.fullmatch(c) and c not in excluded], excluded


def download(codes, excluded, scope, limit, info, clock, token, post):
    day = latest(clock)
    if scope == "all":
        for page in feeds.iter_market():
            if token.is_set():
                return "已暂停下载"
            codes.extend(
                q["code"] for q in page if STOCK.fullmatch(q["code"]) and q["code"] not in excluded
            )
            post("progress", f"获取沪深列表 · {len(codes)}")
    codes = list(dict.fromkeys(codes))
    if not codes:
        raise ValueError("所选范围没有可用的沪深股票")
    todo = [c for c in codes if info.get(c, (0, ""))[0] < limit or info[c][1] != day]
    failures = []
    seen = 0
    for start in range(0, len(todo), 16):
        if token.is_set():
            break
        group = todo[start : start + 16]
        post("progress", f"核验报价 · {start} / {len(todo)}")
        try:
            quotes = {
                q["code"]: q for q in feeds.fetch_quotes(group) if q.get("time") and q["code"] in group
            }
        except feeds.FeedError:
            quotes = {}
        for c in group:
            if token.wait(0.5):
                break
            n, last = info.get(c, (0, ""))
            depth = min(640, limit + 1)
            if n >= limit and last and last < day:
                depth = min(depth, max(5, (date.fromisoformat(day) - date.fromisoformat(last)).days + 3))
            q = quotes.get(c, {})
            try:
                rows = feeds.fetch_history(c, depth, include_source=True)
                # A full sweep can take an hour. Keep its target date fixed but
                # validate quote timestamps against the actual receipt time.
                received = timing.now()
                check_at = max(clock, received) if received.date() == clock.date() else clock
                clean = {
                    b["date"]: b
                    for b in timing.finalize_series(rows, q, check_at)
                    if b["finalized"] and b["date"] <= day and valid_bar(b, c)
                }
                if timing.confirmed(q, check_at, today=False) and q["time"][:10] == day:
                    bar = tick_bar(q)
                    if valid_bar(bar, c):
                        clean[day] = dict(bar, finalized=True, source=q.get("source") or "收盘报价")
                if clean:
                    post("store", (c, q, [clean[d] for d in sorted(clean)[-limit:]]))
                if day not in clean or not q:
                    failures.append(c)
            except (feeds.FeedError, ValueError, KeyError, TypeError):
                failures.append(c)
            seen += 1
            post("progress", f"补充日线 · {seen} / {len(todo)}　{c}　待核对 {len(failures)}")
    status = "已暂停" if token.is_set() else "已完成"
    return (
        f"{day} · {status} {seen} / {len(todo)} 只 · 已有 {len(codes) - len(todo)} 只 · "
        f"待核对 {len(failures)} 只 " + " ".join(failures[:10])
    ).strip()


def commit(core, batch):
    c, q, rows = batch
    if q:
        core.accept([q], evaluate=False)
    # A downloaded series can be shorter than requested or less accurate than a verified import.
    known = {
        r[0]
        for r in core.db.connection.execute(
            "SELECT date FROM bars WHERE code=? AND finalized=1 AND date>=?", (c, rows[0]["date"])
        )
    }
    core.save_bars(c, [b for b in rows if b["date"] not in known])
