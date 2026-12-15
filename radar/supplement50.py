"""Optional, resumable daily price downloads. One public request at a time."""

import hashlib
from datetime import datetime

from . import (
    feeds,
    market50,
    mood,
    quality30,
    recommend50,
    research50,
    sources17,
    timing,
)
from .market50 import check

SCOPES = ("personal", "next", "all")
SIZE = 200
DELAY = 0.75
CHUNK = 100


def _valid(c, b, *, public=True):
    from .quality import valid_bar

    return (
        valid_bar(b, c)
        and b.get("finalized", True) is True
        and not b.get("adjusted")
        and not b.get("exRight")
        and (not public or b.get("source") in sources17.NAMES)
        and all(mood._fen(b[k]) is not None for k in ("open", "high", "low", "close"))
    )


def checked(c, rows, day, q, *, public=True):
    """Only a contiguous raw-price tail ending at the checked close and previous close."""
    if not rows or not market50.stock(c):
        return []
    if q is not None and (
        c != q.get("code")
        or q.get("exRight")
        or q.get("adjusted")
        or q.get("suspended")
        or q["time"][:10] != day
    ):
        return []
    usable = []
    expected = day
    rate = 20 if c.startswith(("30", "68")) else 10
    for b in reversed(rows):
        if not isinstance(b, dict) or not isinstance(b.get("date"), str):
            return []
        if b["date"] > day:
            if usable:
                return []
            continue
        if b["date"] != expected or not _valid(c, b, public=public):
            break
        close = mood._fen(b["close"])
        if q is not None and not usable and mood._fen(q["price"]) != close:
            return []
        if q is not None and len(usable) == 1 and mood._fen(q["prev"]) != close:
            return []
        if usable:
            newer = usable[-1]
            hi, lo = mood._bounds(close, rate)
            if (
                mood._fen(newer.get("prev", b["close"])) != close
                or mood._fen(newer["low"]) < lo
                or mood._fen(newer["high"]) > hi
            ):
                break
        usable.append(b)
        if len(usable) >= SIZE:
            break
        expected = mood._previous(expected)
    return usable[::-1] if len(usable) >= 21 else []


def agrees(db, c, rows):
    """Do not use a network supplement to rank through a known historical contradiction."""
    values = {b["date"]: b["close"] for b in rows}
    args = (c, rows[0]["date"], rows[-1]["date"])
    for d, p in db.execute(
        "SELECT date,close FROM bars WHERE code=? AND date BETWEEN ? AND ? AND finalized=1", args
    ):
        if d in values and p != values[d]:
            return False
    for d, p, bad, ex in db.execute(
        "SELECT day,price,conflict,ex FROM observations50 WHERE code=? AND day BETWEEN ? AND ?", args
    ):
        if d in values and (bad or ex or values[d] != p):
            return False
    return True


def save(core, c, rows):
    """Recheck today's stored values on the owner thread. Preserve every confirmed bar and import."""
    db = core.db.connection
    if not rows or rows[-1]["date"] > market50.asof(timing.now()) or not agrees(db, c, rows):
        return 0
    existing = {
        day: (close, final, data)
        for day, close, final, data in db.execute(
            "SELECT date,close,finalized,data FROM bars WHERE code=? AND date BETWEEN ? AND ?",
            (c, rows[0]["date"], rows[-1]["date"]),
        )
    }
    inserts = []
    for b in rows:
        current = existing.get(b["date"])
        if current:
            close, final, data = current
            if final:
                if close != b["close"]:
                    return 0
                continue
            if research50.obj(data).get("source") not in sources17.NAMES:
                continue
        inserts.append(dict(b, finalized=True))
    if inserts:
        core.save_bars(c, inserts)
    return len(inserts)


def _ready(db, c, q, day, n):
    raw = db.execute(
        """SELECT data FROM bars WHERE code=? AND date<=? AND finalized=1
           ORDER BY date DESC LIMIT ?""",
        (c, day, n),
    ).fetchall()
    if len(raw) != n:
        return False
    return len(checked(c, [research50.obj(r[0]) for r in reversed(raw)], day, q, public=False)) >= n


def rotation(day, code):
    return hashlib.sha256((day + code).encode("ascii")).digest()


def _observed(db, c, q, day):
    """A checked 21-close series suffices to calculate the swing signal, not to plot OHLC."""
    rows = research50.history(db, c, day, 21, public=True)
    return (
        len(rows) == 21
        and mood._fen(rows[-1]["close"]) == mood._fen(q["price"])
        and mood._fen(rows[-2]["close"]) == mood._fen(q["prev"])
        and "pct20" in research50.chart_data(rows, day)
    )


def universe(db, frame, cfg, t):
    from . import daily50

    day = market50.asof(t)
    if frame.get("phase") not in (timing.CLOSED, timing.PREVIOUS):
        frame = market50.stored(db, "closing")
    raw, _ = daily50._eod(db, frame, t, day, False)
    got = {c: q for c, q in raw.items() if market50.stock(c) and q["source"] in sources17.NAMES}
    blocked = set()
    personal = {c for (c,) in db.execute("SELECT code FROM positions WHERE qty>0")}
    for c, group in db.execute("SELECT code,group_name FROM watch"):
        if group == "黑名单":
            blocked.add(c)
        else:
            personal.add(c)
    clock = datetime.fromisoformat(day + " 15:00:00")
    halted = quality30.trading_halts(db, list(got), clock)
    eligible, _ = recommend50.universe(got, cfg, blocked, halted)
    watched = {
        c
        for c in personal & got.keys() - blocked - halted.keys()
        if not got[c].get("exRight") and not mood._exception(got[c]["name"])
    }
    return day, got, set(eligible), watched, len(personal - blocked - watched)


def _plan(db, frame, cfg, t, scope, token, *, automatic=False):
    from . import daily50

    day, got, eligible, watched, absent = universe(db, frame, cfg, t)
    subset = watched if scope == "personal" else watched | eligible
    # During an optional nightly fill, vary the rest of the sample to avoid repeatedly
    # spending the quota on the same securities with short histories.
    if automatic:
        ordered = sorted(subset, key=lambda c: (c not in watched, rotation(day, c)))
    else:
        ordered = sorted(subset, key=lambda c: (c not in watched, daily50._score_order(got[c])))
    if not ordered:
        if scope == "personal":
            raise ValueError("自选和持仓里没有可核对的公共收盘。请先同步最近收盘，或扩大补充范围")
        raise ValueError("暂无可补充的公共收盘样本，请在盘后更新全市场收盘")
    todo = []
    skipped = 0
    for i, c in enumerate(ordered):
        if not i % 80:
            check(token)
        if (automatic and c not in watched and _observed(db, c, got[c], day)) or _ready(
            db, c, got[c], day, 80 if c in watched else 21
        ):
            skipped += 1
            continue
        todo.append(got[c])
        if scope == "next" and len(todo) >= CHUNK:
            break
    return day, todo, skipped, absent


def run(path, frame, cfg, t, scope, token, post, *, automatic=False):
    if scope not in SCOPES:
        raise ValueError("请选择日线补充范围")
    with research50.read(path) as db:
        day, todo, skipped, absent = _plan(db, frame, cfg, t, scope, token, automatic=automatic)
    missed = 0
    limited = False
    errors = 0
    done = 0
    for i, q in enumerate(todo, 1):
        check(token)
        if i > 1 and token.wait(DELAY):
            raise InterruptedError
        check(token)
        if market50.asof(timing.now()) != day:
            raise ValueError("已跨过下一个收盘时点。已存的日线保留，可用最新收盘继续")
        c = q["code"]
        post("progress", f"补充日线 · {i:,} / {len(todo):,} · 已齐全 {skipped:,} · 未通过 {missed:,}")
        try:
            raw = feeds.fetch_history(c, SIZE, include_source=True)
            errors = 0 if raw else errors + 1
            rows = checked(c, raw, day, q)
        except (feeds.FeedError, OSError, ValueError, KeyError, TypeError) as exc:
            if "HTTP 429" in str(exc):
                limited = True
            rows = []
            errors += 1
        check(token)
        if rows:
            post("bars", (c, rows))
            done += 1
        else:
            missed += 1
        if limited or errors >= 3:
            break
    return dict(
        fetched=done,
        missing=missed,
        absent=absent,
        ready=skipped,
        total=len(todo),
        stopped=limited or errors >= 3,
        limited=limited,
    )
