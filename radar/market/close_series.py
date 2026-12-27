"""Small verified close series, shared by research measures and dated candidate reviews."""

from datetime import date
from hashlib import sha256

from radar.base import price_rules
from radar.base import sessions as trading
from radar.market import feed_policy
from radar.market.snapshots import INDEX, dump, stock

DURATIONS = (1, 3, 5, 10, 20, 60, 120, 250)
KEEP = 65


def setup(db):
    # One transaction appends an entire day. Keep its pages together, including when
    # encrypted. Early development databases with the reverse key keep their own index.
    db.execute("""CREATE TABLE IF NOT EXISTS observations50(
        code TEXT NOT NULL, day TEXT NOT NULL, price REAL NOT NULL, prev REAL NOT NULL,
        volume REAL NOT NULL, source TEXT NOT NULL, ex INTEGER NOT NULL, conflict INTEGER NOT NULL,
        PRIMARY KEY(day,code)) WITHOUT ROWID""")
    db.execute("CREATE TABLE IF NOT EXISTS followed50(code TEXT PRIMARY KEY) WITHOUT ROWID")


def _special(q):
    return int(bool(q.get("exRight")) or price_rules.name_warning(q["name"]) == "除权除息")


def reconcile(db, day, quotes, crossed):
    """A stable market summary can hide a substitution or a corrected print outside the top five."""
    prices = {c: (float(q["price"]), float(q["prev"]), _special(q)) for c, q in sorted(quotes.items())}
    excluded = set()
    for c, price, prev, ex, bad in db.execute(
        "SELECT code,price,prev,ex,conflict FROM observations50 WHERE day=?", (day,)
    ):
        if c in crossed or c in prices and (bad or prices[c] != (price, prev, ex)):
            excluded.add(c)
    clean = {c: q for c, q in quotes.items() if c not in excluded}
    return clean, dict(
        priceDigest=sha256(dump(prices).encode()).hexdigest(),
        conflicts=len(crossed),
        disputes=sorted(excluded),
        received=sum(stock(c) for c in prices.keys() | excluded),
    )


def flag(db, day, codes):
    """Keep the original price. Conflicts invalidate comparisons even if a smaller report is rejected."""
    db.executemany(
        "UPDATE observations50 SET conflict=1 WHERE day=? AND code=? AND conflict=0",
        ((day, c) for c in codes),
    )


def disputed(db, day):
    return [
        r[0]
        for r in db.execute(
            "SELECT code FROM observations50 WHERE day=? AND conflict=1 ORDER BY code", (day,)
        )
    ]


def store(db, report, quotes):
    """Run inside the close revision transaction. Retain observations for every published pick."""
    day = report["day"]
    tracked = {p["code"] for group in report["groups"].values() for p in group["picks"]}
    db.executemany("INSERT OR IGNORE INTO followed50 VALUES(?)", ((c,) for c in tracked | {INDEX}))
    # Full OHLC records in bars are kept separately. Never infer a high or an open from a close.
    db.executemany(
        """INSERT INTO observations50 VALUES(?,?,?,?,?,?,?,0)
        ON CONFLICT(code,day) DO UPDATE SET
            conflict=1 WHERE conflict=0 AND (excluded.price<>price OR excluded.prev<>prev OR excluded.ex<>ex)""",
        (
            (
                c,
                day,
                q["price"],
                q["prev"],
                q["volume"],
                q["source"],
                _special(q),
            )
            for c, q in quotes.items()
            if q["time"][:10] == day and not q.get("adjusted")
        ),
    )
    cutoff = db.execute(
        "SELECT day FROM closes50 GROUP BY day ORDER BY day DESC LIMIT 1 OFFSET ?", (KEEP,)
    ).fetchone()
    if cutoff:
        db.execute("DELETE FROM observations50 WHERE day=? AND code NOT IN followed50", cutoff)


# The first close revision is permanent. Use the covering (day, revision) index as a
# calendar, probing the exact (day, code) key once per date. CROSS JOIN fixes the
# outer loop even in a fresh database without SQLite planner statistics. Apply LIMIT
# after matching the stock so suspensions do not truncate the requested history.
_RECENT = """SELECT o.day,o.price,o.prev,o.volume,o.source,o.ex,o.conflict
             FROM closes50 d CROSS JOIN observations50 o ON o.day=d.day
             WHERE d.revision=1 AND o.code=? AND d.day<=? ORDER BY d.day DESC LIMIT ?"""
_RANGE = """SELECT o.day,o.price,o.prev,o.source,o.ex,o.conflict
            FROM closes50 d CROSS JOIN observations50 o ON o.day=d.day
            WHERE d.revision=1 AND o.code=? AND d.day BETWEEN ? AND ? ORDER BY d.day"""


def window(db, code, start, end):
    return db.execute(_RANGE, (code, start, end))


def series_batch(db, ordered, start, end):
    """Read a bounded range of adjacent codes at once for a market-wide close review."""
    result = {c: [] for c in ordered}
    rows = db.execute(
        """SELECT o.code,o.day,o.price,o.prev,o.volume,o.source,o.ex,o.conflict
           FROM closes50 d CROSS JOIN observations50 o ON o.day=d.day
           WHERE d.revision=1 AND d.day BETWEEN ? AND ? AND o.code BETWEEN ? AND ?""",
        (start, end, ordered[0], ordered[-1]),
    )
    for r in rows:
        if r[0] in result:
            result[r[0]].append(r[1:])
    return result


def combine(db, code, until, limit, rows, *, observed=None):
    """Use public observations for missing days. A contradiction breaks the usable window."""
    merged = {r["date"]: r for r in rows}
    if observed is None:
        observed = db.execute(_RECENT, (code, until, limit))
    for day, close, prev, volume, source, ex, conflict in observed:
        r = merged.get(day)
        if conflict:
            merged.pop(day, None)
            continue
        if source not in feed_policy.NAMES:
            continue
        if r and r["close"] != close:
            merged.pop(day, None)
            continue
        if not r:
            merged[day] = dict(
                date=day,
                close=close,
                volume=volume,
                source=source,
                observed=True,
                prev=prev,
                exRight=bool(ex),
            )
        else:
            merged[day] = dict(r, prev=prev, exRight=bool(ex or r.get("exRight")))
    return [merged[d] for d in sorted(merged)[-limit:]]


def _sessions(day):
    d = date.fromisoformat(day)
    out = []
    if trading.automatic(d):
        for _ in range(max(DURATIONS)):
            d = trading.next_session(d)
            if not trading.automatic(d):
                break
            out.append(str(d))
    return out


def tapes(db, report, end):
    """Touch each day's pages together for all picks plus the benchmark."""
    codes = {p["code"] for group in report["groups"].values() for p in group["picks"]}
    codes.add(INDEX)
    result = {c: {} for c in codes}
    marks = ",".join("?" for _ in codes)
    rows = db.execute(
        f"""SELECT o.code,o.day,o.price,o.prev,o.source,o.ex,o.conflict
            FROM closes50 d CROSS JOIN observations50 o ON o.day=d.day
            WHERE d.revision=1 AND d.day BETWEEN ? AND ? AND o.code IN ({marks})""",
        (report["day"], end, *sorted(codes)),
    )
    for c, d, price, prev, src, ex, bad in rows:
        result[c][d] = price, prev, src, ex, bad
    return result


def _changes(tape, sessions, day, price, through, late, *, index=False, final_only=False):
    """Conservative, unadjusted close comparisons. A gap invalidates all longer horizons."""
    output = {}
    start = tape.get(day)
    issue = ""
    if late:
        issue = "生成时次日已开盘"
    elif not start or not price:
        issue = "缺起始收盘"
    elif start[4] or start[0] != price:
        issue = "起始价格冲突"
    prior = price
    for d in sessions:
        if d > through:
            break
        entry = tape.get(d)
        if not issue:
            if not entry:
                issue = "缺收盘 " + d
            elif entry[4]:
                issue = "价格冲突 " + d
            elif entry[3]:
                issue = "除权除息 " + d
            elif not index and (
                not (cents := price_rules.price_fen(prior)) or cents != price_rules.price_fen(entry[1])
            ):
                issue = "昨收不连续 " + d
            elif index and abs(entry[1] - prior) > 0.01:
                issue = "指数昨收不连续 " + d
        if not final_only or d == through:
            output[d] = dict(
                day=d,
                price=entry[0] if entry and not entry[4] else None,
                source=entry[2] if entry else "",
                issue=issue,
                change=None if issue else 100 * (entry[0] / price - 1),
            )
        if entry:
            prior = entry[0]
    return output


def _comparison(r, idx):
    value = r["change"]
    bench = idx["change"]
    excess = round(value - bench, 2) if value is not None and bench is not None else None
    return dict(
        r,
        change=round(value, 2) if value is not None else None,
        benchmark=round(bench, 2) if bench is not None else None,
        benchmarkIssue=idx["issue"],
        excess=excess,
    )


def attach(db, report):
    """Produce a read-time overlay only. Never change an archived edition or its ranking."""
    day = report["day"]
    report["disputesNow"] = disputed(db, day)
    sessions = _sessions(day)
    targets = [dict(n=n, day=sessions[n - 1] if n <= len(sessions) else "") for n in DURATIONS]
    through = db.execute("SELECT max(day) FROM closes50").fetchone()[0]
    report["tracking"] = dict(through=through, targets=targets)
    if not sessions or day >= through:
        return
    late = report["created"] >= sessions[0] + " 09:30:00"
    benchmark = next((i for i in report["market"]["indexes"] if i["code"] == INDEX), {})
    batch = tapes(db, report, sessions[-1])
    idx = _changes(batch[INDEX], sessions, day, benchmark.get("price"), through, late, index=True)
    seen = {}
    for group in report["groups"].values():
        for p in group["picks"]:
            c = p["code"]
            key = c, p["price"]
            if key not in seen:
                seen[key] = _changes(batch[c], sessions, day, p["price"], through, late)
            data = seen[key]
            p["windows"] = [
                dict(_comparison(data[t["day"]], idx[t["day"]]), n=t["n"])
                for t in targets
                if t["day"] in data
            ]
            if data:
                last = next(reversed(data))
                p["follow"] = _comparison(data[last], idx[last])


def agrees(db, c, rows):
    """Do not use a network supplement to rank through a known historical contradiction."""
    values = {b["date"]: b["close"] for b in rows}
    args = (c, rows[0]["date"], rows[-1]["date"])
    for d, p in db.execute(
        "SELECT date,close FROM bars WHERE code=? AND date BETWEEN ? AND ? AND finalized=1", args
    ):
        if d in values and p != values[d]:
            return False
    for d, p, _, _, ex, bad in window(db, *args):
        if d in values and (bad or ex or values[d] != p):
            return False
    return True
