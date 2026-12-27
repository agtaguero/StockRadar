"""Freeze the first live publication within the caller's signal transaction."""

import hashlib
import json
from collections import defaultdict

from radar.base import sessions as trading
from radar.base import timing
from radar.market import breadth as mood
from radar.market import execution as execution16

ORIGINS = {"daily": "关注行情收盘", "sweep": "全市场首轮", "multi": "多策略首轮"}


def setup(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS forward36(
        day TEXT,origin TEXT,stamp TEXT,payload TEXT,digest TEXT,PRIMARY KEY(day,origin))""")


def payload(day, picks, quotes, params, *, legacy=False):
    sample = [
        r
        for r in quotes.values()
        if r.get("time", "")[:10] == day
        and r.get("time", "")[11:] >= "15:00:00"
        and not r.get("suspended")
        and r.get("volume", 0) > 0
    ]
    brief = mood.breadth(sample)
    members = defaultdict(list)
    for q in sample:
        if q.get("sector") and len(q["code"]) == 6:
            members[q["sector"]].append(q["code"])
    locked = []
    for s in picks:
        code = s["code"]
        q = quotes.get(code, {})
        sector = q.get("sector", "")
        peers = sorted(c for c in members[sector] if c != code)
        locked.append(
            dict(
                code=code,
                name=s.get("name") or q.get("name", code),
                sector=sector,
                peers=peers[:40],
                peerCount=len(peers),
                score=s["score"],
                style=s["style"],
                strategy=s["strategy"],
                signal=s,
                source=q.get("source", ""),
                price=s.get("price", q.get("price")),
                time=q.get("time") or s.get("time", ""),
            )
        )
    return dict(
        rows=locked,
        params=params,
        regime=brief["state"] if not legacy else "未归档",
        breadth=brief["ratio"],
        count=brief["total"],
        costs=execution16.validate_costs(),
        budget=20000,
    )


def freeze(db, day, origin, picks, quotes, params, mode, clock):
    """Called inside the first publication transaction on live data only."""
    if (
        mode != "live"
        or origin not in ORIGINS
        or str(clock.date()) != day
        or clock.hour < 15
        or not trading.is_session(clock.date())
        or not quotes
    ):
        return False
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='forward36'").fetchone():
        return False
    if db.execute("SELECT 1 FROM forward36 WHERE day=? AND origin=?", (day, origin)).fetchone():
        return False
    valid = {
        c: q
        for c, q in quotes.items()
        if q.get("source") not in ("本地 CSV", "模拟") and timing.confirmed(q, clock)
    }
    if not valid or any(p["code"] not in valid for p in picks):
        return False
    record = payload(day, picks, valid, params)
    raw = json.dumps(record, sort_keys=True, allow_nan=False, ensure_ascii=False, separators=(",", ":"))
    stamp = clock.isoformat(" ", timespec="microseconds")
    digest = hashlib.sha256((day + origin + stamp + raw).encode()).hexdigest()
    return bool(
        db.execute(
            "INSERT OR IGNORE INTO forward36 VALUES(?,?,?,?,?)", (day, origin, stamp, raw, digest)
        ).rowcount
    )
