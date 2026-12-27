"""Twenty verified exchange days of local monitor evidence. Never infer uptime from price history."""

import json
import math
from collections import Counter, defaultdict
from datetime import timedelta

from radar.base import sessions as trading
from radar.base import timing
from radar.market import quote_gaps as gaps43
from radar.market import store
from radar.research import forward_tracking as forward36

SIZE = 20
BUCKETS = (100, 250, 500, 1000, 2000, 5000, 10000)
JOB = "outcomes44"


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS qday44(
        day TEXT PRIMARY KEY, last TEXT NOT NULL, minutes TEXT NOT NULL,
        rounds INTEGER NOT NULL, outages INTEGER NOT NULL, closes INTEGER NOT NULL) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS qcode44(
        day TEXT, code TEXT, asked INTEGER DEFAULT 0, valid INTEGER DEFAULT 0, skipped INTEGER DEFAULT 0,
        reason TEXT DEFAULT '', age INTEGER DEFAULT 0, oldest INTEGER DEFAULT 0, gap INTEGER DEFAULT 0,
        incidents INTEGER DEFAULT 0, recoveries INTEGER DEFAULT 0, source TEXT DEFAULT '',
        price REAL, stamp TEXT DEFAULT '', closing TEXT DEFAULT '', PRIMARY KEY(day,code)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS qsource44(
        day TEXT, name TEXT, calls INTEGER DEFAULT 0, asked INTEGER DEFAULT 0, valid INTEGER DEFAULT 0,
        ms INTEGER DEFAULT 0, peak INTEGER DEFAULT 0, failed INTEGER DEFAULT 0,
        faults INTEGER DEFAULT 0, bins TEXT DEFAULT '[]', PRIMARY KEY(day,name)) WITHOUT ROWID""")


def window(t):
    d = t.date()
    if (t.hour, t.minute) < (9, 30):
        d -= timedelta(days=1)
    days = []
    for _ in range(430):
        if not trading.verified(d):
            if days:
                break
        elif trading.is_session(d):
            days.append(str(d))
            if len(days) == SIZE:
                break
        d -= timedelta(days=1)
    return days


def _sources(db, day, sources):
    for row in sources:
        name = row["source"]
        ms = max(0, row["ms"])
        db.execute("INSERT OR IGNORE INTO qsource44(day,name) VALUES(?,?)", (day, name))
        bins = json.loads(
            db.execute("SELECT bins FROM qsource44 WHERE day=? AND name=?", (day, name)).fetchone()[0]
        ) or [0] * (len(BUCKETS) + 1)
        bins[sum(ms > x for x in BUCKETS)] += 1
        db.execute(
            """UPDATE qsource44 SET calls=calls+1,asked=asked+?,valid=valid+?,ms=ms+?,peak=max(peak,?),
                   failed=failed+?,faults=faults+?,bins=? WHERE day=? AND name=?""",
            (
                row["asked"],
                row["valid"],
                ms,
                ms,
                int(row["valid"] == 0),
                int(row["error"]),
                json.dumps(bins),
                day,
                name,
            ),
        )


def record(db, t, codes, quotes, skip, book, sources, notices=(), outage=False):
    """One transaction per actual round. A day cursor prevents duplicate and reversed timestamps on restart."""
    day, stamp = str(t.date()), str(t)[:19]
    live = bool(gaps43.session(t))
    close = trading.automatic(t.date()) and (t.hour, t.minute) in ((15, 0), (15, 1), (15, 2))
    if not codes or not trading.verified(t.date()) or not (live or close) or not (sources or skip):
        return False
    results = {r["code"]: r for r in quotes}
    signals = set((c, k) for c, k, _ in notices)
    polled = bool(live and sources)
    with db:
        db.execute("BEGIN IMMEDIATE")
        history = db.execute("SELECT last,minutes FROM qday44 WHERE day=?", (day,)).fetchone()
        if history and history[0] >= stamp:
            return False
        mask = int(history[1], 16) if history else 0
        if not history:
            cutoff = str(t.date() - timedelta(days=90))
            for table in ("qday44", "qsource44", "qcode44"):
                db.execute(f"DELETE FROM {table} WHERE day<?", (cutoff,))
        if polled:
            minute = t.hour * 60 + t.minute - (570 if t.hour < 12 else 660)
            mask |= 1 << minute
            _sources(db, day, sources)
        db.execute(
            """INSERT INTO qday44 VALUES(?,?,?,?,?,?) ON CONFLICT(day) DO UPDATE SET
                   last=excluded.last, minutes=excluded.minutes, rounds=rounds+excluded.rounds,
                   outages=outages+excluded.outages, closes=closes+excluded.closes""",
            (
                day,
                stamp,
                format(mask, "x"),
                int(polled),
                int(polled and outage),
                int(close and bool(sources)),
            ),
        )
        values = []
        for c in codes:
            q = results.get(c)
            excluded = c in skip
            asked = polled and not excluded
            usable = bool(q and store.usable_tick(q) and not excluded)
            age = int((t - store._time(q)).total_seconds()) if usable else 0
            valid = bool(asked and usable and 0 <= age <= 45 and timing.fresh(q, t))
            age = age if valid else 0
            closed = close and usable and timing.confirmed(q, t)
            gap = book.get("gaps", {}).get(c, {}).get("seconds", 0) if asked else 0
            values.append(
                (
                    day,
                    c,
                    int(asked),
                    int(valid),
                    int(live and excluded),
                    skip.get(c, ""),
                    age,
                    age,
                    gap,
                    int((c, "断报") in signals),
                    int((c, "恢复") in signals),
                    q["source"] if valid else "",
                    q["price"] if closed else None,
                    q["time"] if closed else "",
                    q["source"] if closed else "",
                )
            )
        db.executemany(
            """INSERT INTO qcode44 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(day,code) DO UPDATE SET
                   asked=asked+excluded.asked,valid=valid+excluded.valid,skipped=skipped+excluded.skipped,
                   reason=coalesce(nullif(excluded.reason,''),reason),age=age+excluded.age,oldest=max(oldest,excluded.oldest),
                   gap=max(gap,excluded.gap),incidents=incidents+excluded.incidents,recoveries=recoveries+excluded.recoveries,
                   source=coalesce(nullif(excluded.source,''),source),
                   price=CASE WHEN excluded.stamp>stamp THEN excluded.price ELSE price END,
                   closing=CASE WHEN excluded.stamp>stamp THEN excluded.closing ELSE closing END,
                   stamp=max(stamp,excluded.stamp)""",
            values,
        )
    return True


def ratio(n, d):
    return round(100 * n / d, 2) if d else None


def _providers(rows):
    sources = defaultdict(Counter)
    histograms = defaultdict(Counter)
    for row in rows:
        name = row["name"]
        val = sources[name]
        val.update({k: row[k] for k in ("calls", "asked", "valid", "ms", "failed", "faults")})
        val["peak"] = max(row["peak"], val["peak"])
        val["days"] += 1
        histograms[name].update(dict(enumerate(json.loads(row["bins"]))))
    result = []
    for name, val in sources.items():
        i = 0
        remaining = math.ceil(0.95 * val["calls"])
        while i < len(BUCKETS) and remaining > histograms[name][i]:
            remaining -= histograms[name][i]
            i += 1
        result.append(
            dict(
                name=name,
                **val,
                avg=round(val["ms"] / val["calls"]),
                p95="≤ " + str(BUCKETS[i]) if i < len(BUCKETS) else "> " + str(BUCKETS[-1]),
                rate=ratio(val["valid"], val["asked"]),
                success=ratio(val["calls"] - val["failed"], val["calls"]),
            )
        )
    return sorted(result, key=lambda r: (-r["asked"], r["name"]))


def report(core, x, t=None):
    # One consistent cut even if the monitor finishes a poll while the UI is reading.
    db = core.db.connection
    if db.in_transaction:
        return _snapshot(core, x, t)
    with db:
        db.execute("BEGIN")
        return _snapshot(core, x, t)


def _snapshot(core, x, t):
    t = t or timing.now()
    days = window(t)
    chosen = x.get("day", "")
    if chosen and chosen not in days:
        raise ValueError("请选择观测窗口内的交易日")
    live = core.mode == "live"
    db = core.db.connection
    trend = {
        day: dict(
            day=day,
            minutes=0,
            rounds=0,
            valid=0,
            asked=0,
            skipped=0,
            closes=0,
            incidents=0,
            outages=0,
            conflicts=0,
            prices=0,
            mismatch=0,
            matched=0,
        )
        for day in days
    }
    codes = []
    providers = []
    notifications = Counter()
    if days and live:
        start, end = days[-1], days[0]
        for row in db.execute("SELECT * FROM qday44 WHERE day BETWEEN ? AND ?", (start, end)):
            if row["day"] in trend:
                trend[row["day"]].update(
                    rounds=row["rounds"],
                    outages=row["outages"],
                    closes=row["closes"],
                    minutes=int(row["minutes"], 16).bit_count(),
                )
        for row in db.execute(
            """SELECT q.*,b.close AS daily FROM qcode44 q LEFT JOIN bars b
                   ON b.code=q.code AND b.date=q.day AND b.finalized=1 WHERE q.day BETWEEN ? AND ?
                   ORDER BY q.day DESC,q.code""",
            (start, end),
        ):
            if row["day"] not in trend:
                continue
            line = trend[row["day"]]
            for k in ("asked", "valid", "skipped", "incidents"):
                line[k] += row[k]
            if row["price"] is None:
                reason = "暂无收盘报价" if line["day"] < str(t.date()) or t.hour >= 15 else "待收盘"
            elif row["daily"] is None:
                reason = "缺确认日线"
            elif abs(row["price"] - row["daily"]) >= 0.005:
                reason = "收盘不符"
                line["mismatch"] += 1
            else:
                reason = "一致"
                line["matched"] += 1
            if not chosen or chosen == row["day"]:
                codes.append(
                    dict(
                        row,
                        rate=ratio(row["valid"], row["asked"]),
                        avg=round(row["age"] / row["valid"], 1) if row["valid"] else None,
                        check=reason,
                    )
                )
        for field, query in (
            (
                "conflicts",
                "SELECT substr(stamp,1,10),count(*) FROM conflicts42 WHERE stamp BETWEEN ? AND ? GROUP BY 1",
            ),
            (
                "prices",
                "SELECT substr(time,1,10),count(*) FROM alerts a JOIN price_ids43 p ON a.id=p.id WHERE time BETWEEN ? AND ? GROUP BY 1",
            ),
        ):
            for d, n in db.execute(query, (start, end + " 23:59:59")):
                if d in trend:
                    trend[d][field] = n
        a, b = (chosen, chosen) if chosen else (start, end)
        providers = _providers(
            r
            for r in db.execute("SELECT * FROM qsource44 WHERE day BETWEEN ? AND ?", (a, b))
            if r["day"] in trend
        )
        for d, state, count in db.execute(
            """SELECT substr(created,1,10),state,count(*) FROM delivery43
                          WHERE created BETWEEN ? AND ? GROUP BY 1,2""",
            (a, b + " 23:59:59"),
        ):
            if d in trend:
                notifications[state] += count
    for d, r in trend.items():
        r["rate"] = ratio(r["valid"], r["asked"])
        r["complete"] = r["minutes"] == 240 and (d < str(t.date()) or t.hour >= 15)
        r["status"] = (
            "240 分钟均有采样"
            if r["complete"]
            else "部分采样"
            if r["minutes"]
            else "仅收盘"
            if r["closes"]
            else "仅暂停交易"
            if r["skipped"]
            else "无观测"
        )
    lines = list(trend.values())
    focus = [trend[chosen]] if chosen else lines
    total = Counter()
    for r in focus:
        total.update(
            {
                k: r[k]
                for k in (
                    "asked",
                    "valid",
                    "incidents",
                    "outages",
                    "mismatch",
                    "matched",
                    "conflicts",
                    "prices",
                )
            }
        )
    return dict(
        demo=not live,
        verified=trading.verified(t.date()),
        days=lines,
        count=sum(r["minutes"] > 0 for r in lines),
        complete=sum(r["complete"] for r in lines),
        selected=chosen,
        codes=codes,
        providers=providers,
        receipts=dict(notifications),
        rate=ratio(total["valid"], total["asked"]),
        totals=dict(total),
        observed=str(t)[:19],
    )


def maturities(path, t, cancel):
    """Use the original first-publication evaluator, never a present-day rescreen or legacy history."""

    if not trading.verified(t.date()):
        raise ValueError("请核验当前年份交易日历")
    days = set(window(t))
    cutoff = (
        str(t.date())
        if t.hour >= 15 and trading.automatic(t.date())
        else str(trading.previous_session(t.date()))
    )
    groups = []
    for origin, title in forward36.ORIGINS.items():
        if cancel.is_set():
            raise InterruptedError
        p = forward36.options(dict(origin=origin, track="forward", until=cutoff), "live")
        result = forward36.compute(path, p, cancel)
        for h in forward36.HORIZONS:
            data = Counter()
            for item in result["rows"]:
                metric = item["horizons"][str(h)]
                if metric["day"] not in days or metric["day"] > result["asof"]:
                    continue
                data["due"] += 1
                data[
                    "valid"
                    if metric.get("net") is not None
                    else "unfilled"
                    if item["entry"] is False
                    else "missing"
                ] += 1
            if data["due"]:
                groups.append(
                    dict(
                        origin=title,
                        h=h,
                        due=data["due"],
                        valid=data["valid"],
                        missing=data["missing"],
                        unfilled=data["unfilled"],
                    )
                )
    return dict(rows=groups, cutoff=cutoff, observed=str(t)[:19])
