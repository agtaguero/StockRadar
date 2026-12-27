"""Owner-thread journal and atomic accounting for opt-in cloud paper experiments."""

import json

from radar.ai import cloud_engine as paper50
from radar.ai import decision_protocol
from radar.ai import equity_curve as trace50
from radar.ai import position_evidence as thesis50
from radar.ai import selection_review as score50
from radar.ai import session_comparison as repeat50
from radar.backtest import lots as lots50
from radar.market.snapshots import dump
from radar.portfolio import trade_impact as impact50
from radar.research import screen_comparison as contrast50


def setup(db):
    with db:
        contrast50.setup(db)
        db.execute("""CREATE TABLE IF NOT EXISTS experiments50 (
           id INTEGER PRIMARY KEY, revision INTEGER NOT NULL, status TEXT NOT NULL,
           first TEXT NOT NULL, last TEXT NOT NULL, pnl INTEGER NOT NULL, body TEXT NOT NULL)""")
        db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_running50 ON experiments50((1))
                   WHERE status IN ('running','paused')""")
        db.execute("""CREATE TABLE IF NOT EXISTS evidence50 (
           id INTEGER PRIMARY KEY, owner INTEGER NOT NULL, time TEXT NOT NULL, kind TEXT NOT NULL,
           number INTEGER, heading TEXT NOT NULL, body TEXT NOT NULL)""")
        db.execute(
            "CREATE TABLE IF NOT EXISTS scores50 (owner INTEGER PRIMARY KEY, summary TEXT NOT NULL)"
        )
        db.execute("""CREATE INDEX IF NOT EXISTS dailyCoverage50 ON evidence50(time)
            WHERE kind='coverage'""")
        db.execute("CREATE INDEX IF NOT EXISTS trail50 ON evidence50(owner,id)")
        db.execute("CREATE INDEX IF NOT EXISTS trace50 ON evidence50(owner,number)")


def _id(value):
    if type(value) is not int or not 1 <= value < 2**53:
        raise ValueError("记录编号无效")
    return value


def change_token(db):
    """Detect writes on this connection and committed changes from other processes."""
    if db.in_transaction:
        return None
    return id(db), db.total_changes, db.execute("PRAGMA data_version").fetchone()[0]


def read(db, key=None, *, active=False):
    query = "SELECT id,revision,body FROM experiments50"
    params = ()
    if active:
        query += " WHERE status IN ('running','paused')"
    elif key is not None:
        query += " WHERE id=?"
        params = (_id(key),)
    row = db.execute(query + " ORDER BY id DESC LIMIT 1", params).fetchone()
    if row is None:
        if key is not None:
            raise ValueError("找不到此轮云端实验")
        return None
    return dict(json.loads(row[2]), id=row[0], revision=row[1])


def save(db, s):
    """Commit the book and its evidence in one transaction. Never acknowledge a torn write."""
    if s["config"].get("rebalance") and s["status"] != "paused":
        lots50.reconcile(s["book"], s["config"]["capital"] * 100)
    result = paper50.summary(s)
    pnl = result["pnl"]
    body = dump({k: v for k, v in s.items() if k not in ("id", "revision", "_events")})
    with db:
        if "id" in s:
            key, rev = s["id"], s["revision"] + 1
            saved = db.execute(
                "UPDATE experiments50 SET revision=?,status=?,pnl=?,body=? WHERE id=? AND revision=?",
                (rev, s["status"], pnl, body, key, s["revision"]),
            )
            if saved.rowcount != 1:
                raise ValueError("模拟账户已更新，请刷新后重试")
        else:
            rev = 1
            key = db.execute(
                "INSERT INTO experiments50(revision,status,first,last,pnl,body) VALUES(1,?,?,?,?,?)",
                (s["status"], s["dates"][0], s["dates"][-1], pnl, body),
            ).lastrowid
        score = score50.compact(s, result)
        if study := repeat50.compact(s, result):
            score["repeat"] = study
        db.execute(
            "INSERT OR REPLACE INTO scores50(owner,summary) VALUES(?,?)",
            (key, dump(score)),
        )
        for e in s.get("_events", []):
            n = e.get("number") or e.get("order", {}).get("number") or e.get("trade", {}).get("decision")
            db.execute(
                "INSERT INTO evidence50(owner,time,kind,number,heading,body) VALUES(?,?,?,?,?,?)",
                (key, e["time"], e["kind"], n, e["text"], dump(e)),
            )
    s.update(id=key, revision=rev)
    s.pop("_events", None)
    return s


def same_plan(db, key):
    return repeat50.compare(db, _id(key))


def sessions(db, page=1):
    total = db.execute("SELECT count(*) FROM experiments50").fetchone()[0]
    at = min(_id(page), max(1, (total + 19) // 20))
    return dict(
        total=total,
        page=at,
        rows=[
            dict(id=i, status=status, first=a, last=b, pnl=pnl, **repeat50.visible(summary))
            for i, status, a, b, pnl, summary in db.execute(
                """SELECT id,status,first,last,pnl,summary FROM experiments50
                   LEFT JOIN scores50 ON scores50.owner=experiments50.id ORDER BY id DESC LIMIT 20 OFFSET ?""",
                ((at - 1) * 20,),
            )
        ],
    )


def journal(db, key, page=1, category="all"):
    key = _id(key)
    filters = {
        "all": "",
        "trades": " AND kind IN ('decision','fill','reject','empty','price')",
        "market": " AND kind IN ('scan','scout','coverage','enrich')",
        "calls": " AND kind='request'",
        "issues": " AND kind IN ('error','reject','pause','expire','gap')",
        "reports": " AND kind IN ('close','finish','end','compare')",
    }
    if not isinstance(category, str) or category not in filters:
        raise ValueError("请选择记录类型")
    condition = " FROM evidence50 WHERE owner=?" + filters[category]
    total = db.execute("SELECT count(*)" + condition, (key,)).fetchone()[0]
    at = min(_id(page), max(1, (total + 11) // 12))
    rows = db.execute(
        "SELECT id,time,kind,number,heading" + condition + " ORDER BY id DESC LIMIT 12 OFFSET ?",
        (key, (at - 1) * 12),
    )
    return dict(
        page=at,
        pages=max(1, (total + 11) // 12),
        total=total,
        category=category,
        rows=[dict(id=i, time=t, kind=k, number=n, text=h) for i, t, k, n, h in rows],
    )


def detail(db, x):
    key, event = _id(x.get("id")), x.get("event")
    if "comparison" in x:
        found = db.execute(
            "SELECT id,number,body FROM evidence50 WHERE owner=? AND number=? AND kind='compare'",
            (key, _id(x["comparison"])),
        ).fetchone()
    elif event is not None:
        found = db.execute(
            "SELECT id,number,body FROM evidence50 WHERE owner=? AND id=?", (key, _id(event))
        ).fetchone()
    else:
        found = db.execute(
            """SELECT id,number,body FROM evidence50 WHERE owner=? AND number=?
                   AND kind IN ('decision','scout','request') ORDER BY id DESC LIMIT 1""",
            (key, _id(x.get("number"))),
        ).fetchone()
    if not found:
        raise ValueError("找不到本轮对应记录")
    event, number, body = found
    item = json.loads(body)
    linked = []
    if number:
        for i, r in db.execute(
            "SELECT id,body FROM evidence50 WHERE owner=? AND number=? ORDER BY id", (key, number)
        ):
            other = json.loads(r)
            if i != event:
                linked.append(dict(id=i, time=other["time"], kind=other["kind"], text=other["text"]))
                # Keep diagnostics outside the actual wire packet. A decision
                # shares its request number, even when viewed from a fill.
                if item["kind"] == "decision" and other["kind"] == "request":
                    for field in ("liveFlowCount", "liveFlowHint"):
                        if field in other:
                            item[field] = other[field]
    packet = item.get("request", {})
    rows = packet.get("rows", [])
    entries = thesis50.compare(packet, decision_protocol.DECISION_UNITS)
    count = len(rows)
    at = min(_id(x.get("page", 1)), max(1, (count + 24) // 25))
    if rows:
        packet["rows"] = rows[25 * (at - 1) : 25 * at]
    return dict(
        id=key,
        event=event,
        number=number,
        item=item,
        links=linked,
        page=at,
        pages=max(1, (count + 24) // 25),
        count=count,
        units=decision_protocol.UNITS,
        entries=entries,
    )


def _positions(s):
    for code, pos in s["book"]["holdings"].items():
        if not s["config"].get("rebalance"):
            yield pos
            continue
        day = s["today"]["day"]
        allowed = lots50.available(pos, day)
        yield dict(
            pos,
            lots=[{k: lot[k] for k in ("opened", "qty", "cost", "decision")} for lot in pos["lots"]],
            available=0 if code in s["frozen"] else allowed,
        )


def view(s, *, curve=False):
    """Small display DTO. Full evidence and per-call rows are paged independently."""
    if not s:
        return None
    fields = (
        "id",
        "config",
        "model",
        "status",
        "dates",
        "created",
        "today",
        "daily",
        "scan",
        "message",
        "since",
        "lastMark",
        "lastDecision",
        "decisionDue",
        "weekly",
        "index",
        "candidates",
        "pending",
        "serial",
        "frozen",
        "retry",
        "rescan",
        "clock",
    )
    return dict(
        **{k: s[k] for k in fields},
        lastCall=s["lastCall"][:19],  # Keep the existing whole-second display contract.
        result=paper50.summary(s),
        impact=impact50.summarize(s["daily"]),
        watchLevels=s.get("watchLevels"),
        trace=trace50.view(s) if curve else None,
        positions=list(_positions(s)),
        trades=[
            {k: v for k, v in row.items() if k != "allocations"}
            for row in s["book"]["trades"][-50:][::-1]
        ],
    )
