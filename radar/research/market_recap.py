"""Local-only closing context. Neither the private book nor its aggregates go to a model."""

from collections import defaultdict
from statistics import median

from radar.base import price_rules
from radar.market import inputs as research50
from radar.market import listings as listings50
from radar.market import snapshots as market50
from radar.market.industry_groups import industry
from radar.market.snapshots import classify, pct, stock

MAX_CODES = 50


def _breadth(groups):
    data = []
    for key, rows in groups.items():
        n = len(rows)
        changes = [pct(q) for q in rows]
        up = sum(c > 0 for c in changes)
        down = sum(c < 0 for c in changes)
        data.append(
            dict(
                name=key,
                n=n,
                up=up,
                down=down,
                flat=n - up - down,
                ratio=round(up * 100 / n, 1),
                median=round(median(changes), 2),
                amountYi=round(sum(q["amount"] for q in rows) / 1e8, 2),
            )
        )
    return sorted(data, key=lambda r: (-r["median"], -r["n"], r["name"]))


def segments(db, quotes, day, simulated):
    boards, sectors = defaultdict(list), defaultdict(list)
    directory = {} if simulated else market50.stored(db, "directory")
    profiles = {}
    if (
        directory.get("complete")
        and directory.get("source") == listings50.SOURCE
        and directory.get("day") == day
    ):
        profiles = directory.get("profiles", {})
    for c, q in quotes.items():
        if not stock(c):
            continue
        boards[classify(c)].append(q)
        if name := industry(profiles.get(c), day):
            sectors[name].append(q)
    return dict(
        boards=_breadth(boards),
        sectors=_breadth(sectors),
        matched=sum(map(len, sectors.values())),
        source=listings50.SOURCE if sectors else "",
        day=day,
    )


def _changes(db, day):
    edits = {}
    n = 0
    for t, code, old, qty in db.execute(
        "SELECT time,code,old,qty FROM change35 WHERE time>=? AND time<? ORDER BY time,id",
        (day, day + " 24:00:00"),
    ):
        n += 1
        row = edits.setdefault(code, dict(code=code, old=old, count=0))
        row.update(time=t[11:19], qty=qty, count=row["count"] + 1)
    latest = sorted(edits.values(), key=lambda r: r["time"], reverse=True)
    return dict(count=n, codes=len(edits), rows=latest[:MAX_CODES])


def _gap(q, r):
    """Signed gross difference from the day's close. It is neither realized nor tradable P/L."""
    if not q:
        return "缺收盘"
    if q.get("exRight") or price_rules.name_warning(q["name"]) == "除权除息":
        return "除权除息"
    t = r.get("time", "")
    if not r.get("hasTime") or not (
        t == "09:25:00" or "09:30:00" <= t <= "11:30:00" or "13:00:00" <= t <= "15:00:00"
    ):
        return "成交时点待核"
    if not research50.number(r.get("price")) or not q["low"] <= r["price"] <= q["high"]:
        return "成交价待核"
    close = price_rules.price_fen(q["price"])
    if not close:
        return "收盘价待核"
    value = close * r["qty"] - r["gross"]
    return value if r["side"] == "buy" else -value


def activity(db, quotes, day, detail=None):
    """Sum confirmed trades only, in cents. Do not copy descriptions, references or cost history."""
    edits = _changes(db, day)
    totals = dict(buy=0, sell=0, fees=0)
    groups = {}
    trades = unknown = other = 0
    for (raw,) in db.execute(
        "SELECT body FROM fills37 WHERE active=1 AND instr(body,?)>0 ORDER BY id", (day,)
    ):
        r = research50.obj(raw)
        if r.get("date") != day:
            continue
        side = r.get("side")
        if side not in ("buy", "sell"):
            other += 1
            continue
        c = r["code"]
        trades += 1
        totals[side] += r["gross"]
        totals["fees"] += r["fee"]
        unknown += int(r["unknown"])
        row = groups.setdefault(
            (c, side),
            dict(code=c, side=side, count=0, qty=0, gross=0, fees=0, unknown=0, diff=0, issue=""),
        )
        row["count"] += 1
        row["qty"] += r["qty"]
        row["gross"] += r["gross"]
        row["fees"] += r["fee"]
        row["unknown"] += int(r["unknown"])
        gap = _gap(quotes.get(c), r)
        if isinstance(gap, str):
            row["issue"] = gap
        else:
            row["diff"] += gap
    rows = sorted(groups.values(), key=lambda r: (-r["gross"], r["code"], r["side"]))
    for row in rows:
        row["avg"] = round(row["gross"] / row["qty"] / 100, 4)
        row["gross"] /= 100
        row["fees"] /= 100
        row["diff"] = None if row["issue"] else row["diff"] / 100
    if detail is not None:
        detail["trades"] = rows
    return dict(
        edits=edits,
        trades=trades,
        unknown=unknown,
        other=other,
        groups=len(groups),
        rows=rows[:MAX_CODES],
        **{k: v / 100 for k, v in totals.items()},
    )
