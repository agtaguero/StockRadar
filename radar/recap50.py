"""Local-only closing context. Neither the private book nor its aggregates go to a model."""

from collections import defaultdict
from statistics import median

from . import listings50, market50, mood, research50
from .market50 import classify, pct, stock

# Preserve the exchanges' broad categories. Never merge a vendor's narrower segments here.
CATEGORIES = (
    ("A 农林牧渔", "农、林、牧、渔业"),
    ("B 采矿业", "采矿业"),
    ("C 制造业", "制造业"),
    ("D 水电煤气", "电力、热力、燃气及水生产和供应业"),
    ("E 建筑业", "建筑业"),
    ("F 批发零售", "批发和零售业"),
    ("G 运输仓储", "交通运输、仓储和邮政业"),
    ("H 住宿餐饮", "住宿和餐饮业"),
    ("I 信息技术", "信息传输、软件和信息技术服务业"),
    ("J 金融业", "金融业"),
    ("K 房地产", "房地产业"),
    ("L 商务服务", "租赁和商务服务业"),
    ("M 科研服务", "科学研究和技术服务业"),
    ("N 公共环保", "水利、环境和公共设施管理业"),
    ("O 居民服务", "居民服务、修理和其他服务业"),
    ("P 教育", "教育"),
    ("Q 卫生", "卫生和社会工作"),
    ("R 文化传播", "文化、体育和娱乐业"),
    ("S 综合", "综合"),
)
INDUSTRIES = {label: short for short, full in CATEGORIES for label in (short, full)}
MAX_CODES = 50


def industry(profile, day):
    if profile and "1989-01-01" <= profile.get("listed", "") <= day:
        return INDUSTRIES.get(profile.get("industry"), "")
    return ""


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
    if q.get("exRight") or mood._exception(q["name"]) == "除权除息":
        return "除权除息"
    t = r.get("time", "")
    if not r.get("hasTime") or not (
        t == "09:25:00" or "09:30:00" <= t <= "11:30:00" or "13:00:00" <= t <= "15:00:00"
    ):
        return "成交时点待核"
    if not research50.number(r.get("price")) or not q["low"] <= r["price"] <= q["high"]:
        return "成交价待核"
    close = mood._fen(q["price"])
    if not close:
        return "收盘价待核"
    value = close * r["qty"] - r["gross"]
    return value if r["side"] == "buy" else -value


def activity(db, quotes, day):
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
    rows = sorted(groups.values(), key=lambda r: (-r["gross"], r["code"], r["side"]))[:MAX_CODES]
    for row in rows:
        row["avg"] = round(row["gross"] / row["qty"] / 100, 4)
        row["gross"] /= 100
        row["fees"] /= 100
        row["diff"] = None if row["issue"] else row["diff"] / 100
    return dict(
        edits=edits,
        trades=trades,
        unknown=unknown,
        other=other,
        groups=len(groups),
        rows=rows,
        **{k: v / 100 for k, v in totals.items()},
    )
