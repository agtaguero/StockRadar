"""First complete close-day snapshots. Queries never consult current prices or settings."""

import json
import math
import re
from collections import Counter
from datetime import date, datetime

from radar.strategy import classic as strategy

# Version the scoring and ranking rules independently of the desktop application.
STRATEGY_VERSION = "sr-1.2"
_STYLES = ("短线", "波段")
_DONE = {"scored", "short", "filtered", "excluded", "suspended"}
# candidates() merges the two shortlists in score order, short-term first on ties.
_ORDER = "picked DESC, score DESC, (style='短线') DESC, code, style"


def setup(db):
    """Keep reports from 1.2 in place, including dates with an empty shortlist."""
    db.execute("""CREATE TABLE IF NOT EXISTS reports (
        day TEXT PRIMARY KEY, result TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS archive_days (
        day TEXT PRIMARY KEY REFERENCES reports(day), version TEXT NOT NULL,
        metadata TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS archive_members (
        day TEXT NOT NULL REFERENCES archive_days(day), code TEXT NOT NULL,
        state TEXT NOT NULL, name TEXT, price REAL, stamp TEXT, source TEXT,
        PRIMARY KEY (day, code)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS archive_signals (
        day TEXT NOT NULL, code TEXT NOT NULL, style TEXT NOT NULL, strategy TEXT NOT NULL,
        score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100), status TEXT NOT NULL,
        picked INTEGER NOT NULL CHECK (picked IN (0, 1)), evidence TEXT NOT NULL,
        PRIMARY KEY (day, code, style),
        FOREIGN KEY (day, code) REFERENCES archive_members(day, code))""")
    # Cover both the count and the page lookup. Only a page of evidence needs decoding.
    db.execute(f"""CREATE INDEX IF NOT EXISTS archive_browse
        ON archive_signals(day, {_ORDER}, status)""")


def _dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _metadata(report, summary, signals, universe, blocked):
    day, total, scored = report["date"], report["total"], report["scored"]
    config = summary["config"]
    close_date = date.fromisoformat(day)
    if (
        summary.get("status") != "complete"
        or not summary.get("listed")
        or summary.get("failed")
        or summary.get("done", total) != total
        or day != summary["date"]
        or close_date.isoformat() != day
        or close_date.weekday() >= 5
        or scored != summary["scored"]
        or total != summary["total"]
        or not 0 <= scored <= total
        or total == 0
        or report["minScore"] != config["minScore"]
    ):
        raise ValueError("清单未完成或与首份报告不符")
    codes = {s["code"] for s in signals}
    pairs = {(s["code"], s["style"]) for s in signals}
    if (
        len(codes) != scored
        or len(pairs) != len(signals)
        or pairs != {(c, style) for c in codes for style in _STYLES}
    ):
        raise ValueError("每只已评分股票须有短线和波段各一条信号")
    if universe is None:
        # Library callers may have only the scored set. Never invent excluded symbols.
        universe = dict.fromkeys(codes, "scored")
    elif (
        len(universe) != total
        or not set(universe.values()) <= _DONE
        or {c for c, state in universe.items() if state == "scored"} != codes
    ):
        raise ValueError("股票范围与已评分清单不符")
    picks = {(s["code"], s["style"]): s for s in report["picks"]}
    if len(picks) != len(report["picks"]) or not picks.keys() <= pairs:
        raise ValueError("入选名单与信号清单不符")
    rules = dict(
        minScore=config["minScore"],
        growth=config["growth"],
        tech=config["tech"],
        blocked=sorted(blocked) if blocked is not None else None,
        minBars=strategy._WINDOW,
        weights=strategy._WEIGHTS,
        eligible=["条件满足", "等待确认"],
        perStyle=5,
        order="评分降序，同分按代码升序",
        exclude=["黑名单", "ST", "退市标记", "停牌", "日线不足或无效", "一字涨跌停"],
    )
    metadata = dict(
        total=total,
        scored=scored,
        signals=len(signals),
        picked=len(picks),
        states=Counter(s["status"] for s in signals),
        strategies={s["style"]: s["strategy"] for s in signals},
        scopeComplete=len(universe) == total,
        scope=Counter(universe.values()),
        config=rules,
    )
    return metadata, universe, picks


def _members(day, universe, quotes):
    for code, state in universe.items():
        if not re.fullmatch("[0-9]{6}", code):
            raise ValueError("股票清单包含无效代码")
        if state != "scored":
            yield day, code, state, None, None, None, None
            continue
        q = quotes[code]
        stamp = datetime.fromisoformat(q["time"])
        if (
            q["code"] != code
            or stamp.isoformat(" ") != q["time"]
            or stamp.tzinfo is not None
            or stamp.date().isoformat() != day
            or stamp.hour < 15
            or q.get("suspended")
            or not (math.isfinite(q["volume"]) and q["volume"] > 0)
            or not (math.isfinite(q["price"]) and q["price"] > 0)
        ):
            raise ValueError("缺少同日有效收盘报价")
        yield day, code, state, q["name"], q["price"], q["time"], q.get("source")


def _signals(day, signals, quotes, picks):
    for s in signals:
        code, style = s["code"], s["style"]
        pick = picks.get((code, style))
        if pick and pick != dict(s, price=quotes[code]["price"], name=quotes[code]["name"]):
            raise ValueError("入选快照与原始信号不符")
        evidence = {
            k: s[k] for k in ("risk", "parts", "reasons", "risks", "support", "resistance", "stop")
        }
        yield day, code, style, s["strategy"], s["score"], s["status"], bool(pick), _dump(evidence)


def freeze(db, report, summary, signals, quotes, *, universe=None, blocked=None, on_publish=None):
    """Publish the original report and its evidence atomically. False means already published."""
    day = report["date"]
    with db:
        if not db.in_transaction:
            db.execute("BEGIN")
        inserted = db.execute(
            "INSERT INTO reports(day,result) VALUES(?,?) ON CONFLICT(day) DO NOTHING",
            (day, _dump(report)),
        )
        if not inserted.rowcount:
            # Even if this date has only a 1.2 report, a later run cannot fill its gaps.
            return False
        metadata, members, picks = _metadata(report, summary, signals, universe, blocked)
        db.execute(
            "INSERT INTO archive_days(day,version,metadata) VALUES(?,?,?)",
            (day, STRATEGY_VERSION, _dump(metadata)),
        )
        db.executemany(
            "INSERT INTO archive_members(day,code,state,name,price,stamp,source) VALUES(?,?,?,?,?,?,?)",
            _members(day, members, quotes),
        )
        db.executemany(
            """INSERT INTO archive_signals(day,code,style,strategy,score,status,picked,evidence)
               VALUES(?,?,?,?,?,?,?,?)""",
            _signals(day, signals, quotes, picks),
        )
        if on_publish:
            on_publish()
    return True


def _filters(params, latest):
    code = str(params.get("code", "")).strip()
    if not re.fullmatch("[0-9]{0,6}", code):
        raise ValueError("请输入最多六位股票代码")
    picked = params.get("picked", "")
    if picked not in ("", "0", "1", 0, 1):
        raise ValueError("入选条件无效")
    return dict(
        date=params.get("date") or latest,
        style=params.get("style", ""),
        status=params.get("status", ""),
        code=code,
        picked="" if picked == "" else str(int(picked)),
        page=max(1, int(params.get("page", 1))),
        pageSize=min(50, max(1, int(params.get("pageSize", 25)))),
    )


def _paginate(result, count):
    filters = result["filters"]
    size = filters["pageSize"]
    pages = max(1, (count + size - 1) // size)
    filters["page"] = min(filters["page"], pages)
    result.update(total=count, pages=pages)
    return (filters["page"] - 1) * size, size


def _legacy(result, report):
    picks = report["picks"]
    result["day"] = dict(
        date=report["date"],
        legacy=True,
        version=None,
        total=report["total"],
        scored=report["scored"],
        picked=len(picks),
        signals=len(picks),
        config={"minScore": report["minScore"]},
        strategies={s["style"]: s["strategy"] for s in picks},
        states=Counter(s["status"] for s in picks),
    )
    f = result["filters"]
    rows = [
        dict(s, picked=True)
        for s in picks
        if f["picked"] != "0"
        and (not f["status"] or s["status"] == f["status"])
        and (not f["style"] or s["style"] == f["style"])
        and s["code"].startswith(f["code"])
    ]
    offset, size = _paginate(result, len(rows))
    result["rows"] = rows[offset : offset + size]
    return result


def query(db, filters=None):
    """Read one close date, newest by default. Input and output use JSON-compatible values."""
    dates = [r[0] for r in db.execute("SELECT day FROM reports ORDER BY day DESC")]
    f = _filters(filters or {}, dates[0] if dates else "")
    day = f["date"]
    result = dict(dates=dates, day=None, filters=f, rows=[], total=0, pages=1)
    if day not in dates:
        return result
    row = db.execute("SELECT version,metadata FROM archive_days WHERE day=?", (day,)).fetchone()
    if not row:
        report = db.execute("SELECT result FROM reports WHERE day=?", (day,)).fetchone()
        return _legacy(result, json.loads(report[0]))
    result["day"] = dict(json.loads(row[1]), date=day, version=row[0], legacy=False)
    where, args = ["day=?"], [day]
    for key in ("style", "status", "picked"):
        if f[key] != "":
            where.append(f"{key}=?")
            args.append(f[key])
    if len(f["code"]) == 6:
        where.append("code=?")
        args.append(f["code"])
        member = db.execute(
            "SELECT state FROM archive_members WHERE day=? AND code=?", (day, f["code"])
        ).fetchone()
        result["member"] = member[0] if member else None
    elif f["code"]:
        where.append("code BETWEEN ? AND ?")
        args.extend((f["code"], f["code"].ljust(6, "9")))
    predicate = " AND ".join(where)
    count = db.execute(f"SELECT count(*) FROM archive_signals WHERE {predicate}", args).fetchone()[0]
    offset, size = _paginate(result, count)
    rows = db.execute(
        f"""WITH page AS (
                SELECT rowid AS id FROM archive_signals
                WHERE {predicate} ORDER BY {_ORDER} LIMIT ? OFFSET ?
            )
            SELECT code, name, price, stamp AS time, source, style, strategy, score, status, picked, evidence
            FROM page JOIN archive_signals AS s ON s.rowid=page.id
            JOIN archive_members USING(day, code)
            ORDER BY {_ORDER}""",
        (*args, size, offset),
    )
    keys = [d[0] for d in rows.description]
    for values in rows:
        item = dict(zip(keys, values))
        item["picked"] = bool(item["picked"])
        item.update(json.loads(item.pop("evidence")))
        result["rows"].append(item)
    return result


def last_report(db):
    row = db.execute("SELECT result FROM reports ORDER BY day DESC LIMIT 1").fetchone()
    return json.loads(row[0]) if row else None
