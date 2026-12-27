"""SQLite outbox owned by the local monitor. Credentials and target identifiers stay in base.channels."""

from datetime import datetime, timedelta

from radar.base import channels as ch
from radar.market import quote_gaps

LABELS = dict(
    queued="等待发送",
    sending="正在发送",
    retry="未送达 · 等待重试",
    accepted="平台已接收",
    unknown="回执不明 · 请核对手机",
    failed="未送达 · 已停止重试",
    expired="已过期",
    cancelled="已取消",
)
PENDING = "state IN ('queued','retry')"
WINDOW = 120


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS delivery43(
        id INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT NOT NULL UNIQUE, audience TEXT NOT NULL,
        channel TEXT NOT NULL, kind TEXT NOT NULL, code TEXT NOT NULL, message TEXT NOT NULL,
        created TEXT NOT NULL, state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
        last TEXT NOT NULL DEFAULT '',due TEXT NOT NULL DEFAULT '')""")
    db.execute("CREATE INDEX IF NOT EXISTS delivery43_due ON delivery43(state,due)")
    db.execute("CREATE INDEX IF NOT EXISTS delivery43_created ON delivery43(created)")


def stamp(t):
    return t.isoformat(" ", timespec="seconds")


def audience(phone):
    # Legacy profiles have a monotonic price cursor. Re-authorizing always rotates the opaque id.
    return phone.get("channel_id") or f"legacy-{phone['kind']}-{phone['after']}"


def recover(db):
    # Called only by the one child holding the advisory lock, never by a second desktop.
    with db:
        db.execute("UPDATE delivery43 SET state='unknown',due='' WHERE state='sending'")


def cancel(db):
    with db:
        db.execute(f"UPDATE delivery43 SET state='cancelled',due='' WHERE {PENDING}")


def enqueue(db, phone, codes, events, clock, *, after=0):
    """Reserve price IDs and queue their messages atomically, including those emitted by the GUI."""
    if not phone:
        return
    now = stamp(clock)
    threshold = stamp(clock - timedelta(seconds=WINDOW))
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM pushed34 WHERE time<?", (stamp(clock - timedelta(days=3)),))
        db.execute(
            "DELETE FROM delivery43 WHERE created<? AND state NOT IN ('sending','queued','retry')",
            (stamp(clock - timedelta(days=90)),),
        )
        pending = list(events)
        for ref, _, code, kind, _ in pending:
            # A newer episode supersedes an unsent disconnect or recovery for that instrument.
            if kind in ("连接", "断报", "恢复"):
                db.execute(
                    f"UPDATE delivery43 SET state='cancelled',due='' WHERE {PENDING} AND code=? AND event<>? AND kind IN ('连接','断报','恢复')",
                    (code, ref),
                )
        matched = db.execute(
            """SELECT a.id,a.time,a.code,a.message FROM price_ids43 p JOIN alerts a ON p.id=a.id
        WHERE a.id>? AND a.time BETWEEN ? AND ? AND a.id NOT IN (SELECT id FROM pushed34) ORDER BY a.id""",
            (max(phone["after"], after), threshold, now),
        ).fetchall()
        for key, at, code, text in matched:
            if (
                code in codes
                and db.execute("INSERT OR IGNORE INTO pushed34 VALUES(?,?)", (key, at)).rowcount
            ):
                pending.append(("price-" + str(key), at, code, "价格", text))
        db.executemany(
            """INSERT OR IGNORE INTO delivery43(event,created,code,kind,message,audience,channel,state)
                          VALUES(?,?,?,?,?,?,?,'queued')""",
            ((*row, audience(phone), phone["kind"]) for row in pending),
        )


def dispatch(db, phone, codes, clock, guard=None):
    """Reserve before network I/O. A process loss after reserve cannot cause an automatic duplicate."""
    now = stamp(clock)
    if not phone:
        cancel(db)
        return "", ""
    batch, parts = [], []
    with db:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute(f"SELECT * FROM delivery43 WHERE {PENDING} ORDER BY id").fetchall()
        phase = quote_gaps.session(clock)
        for r in rows:
            created = datetime.fromisoformat(r["created"])
            state = None
            if r["audience"] != audience(phone) or not codes or r["code"] and r["code"] not in codes:
                state = "cancelled"
            elif (
                not phase
                or phase != quote_gaps.session(created)
                or not 0 <= (clock - created).total_seconds() <= WINDOW
            ):
                state = "expired"
            if state:
                db.execute("UPDATE delivery43 SET state=?,due='' WHERE id=?", (state, r["id"]))
                continue
            if r["due"] > now:
                continue
            text = r["message"][:335]
            if batch and (
                len(batch) >= 30 or (phone["detail"] and len("\n".join(parts + [text])) > 340)
            ):
                continue
            batch.append((r["id"], r["attempts"] + 1))
            parts.append(text)
        if batch:
            db.executemany(
                "UPDATE delivery43 SET state='sending',attempts=attempts+1,last=?,due='' WHERE id=?",
                ((now, i) for i, _ in batch),
            )
    notice = ""
    if batch:
        if guard and not guard():
            state = "cancelled"
        else:
            try:
                ch.send(phone, "\n".join(parts))
                state = "accepted"
            except (ch.UncertainReceipt, TimeoutError, OSError):
                state = "unknown"
            except ValueError:
                state = "retry"
        results = []
        with db:
            for key, attempt in batch:
                outcome = "failed" if state == "retry" and attempt >= 3 else state
                due = (
                    stamp(clock + timedelta(seconds=10 if attempt == 1 else 30))
                    if outcome == "retry"
                    else ""
                )
                db.execute(
                    "UPDATE delivery43 SET state=?,due=? WHERE id=? AND state='sending'",
                    (outcome, due, key),
                )
                if outcome not in results:
                    results.append(outcome)
        notice = f"{len(batch)} 条 · " + " / ".join(LABELS[r] for r in results)
    due = db.execute(f"SELECT MIN(due) FROM delivery43 WHERE {PENDING}").fetchone()[0]
    return notice, now if due == "" else (due or "")


def summary(db):
    rows = db.execute("""SELECT id,channel,kind,code,created,state,attempts,last,due
                       FROM delivery43 ORDER BY id DESC LIMIT 100""")
    return [dict(r, label=LABELS.get(r["state"], "未知")) for r in rows]
