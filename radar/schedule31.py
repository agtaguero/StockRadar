"""Opt-in post-close scheduling and local reminders for refresh30 batches."""

import re
from datetime import datetime, timedelta

from . import center17, quality30, timing, trading

OPERATIONS = {"schedule31", "saveSchedule31", "retrySchedule31", "dismissSchedule31"}
DEFAULT = dict(enabled=False, scope="all", time="16:30", autoRetry=False)
DELAY = timedelta(minutes=30)


def setup(db):
    # One durable claim per session. Item details and the retry chain stay in
    # refresh30, even after a reminder is dismissed or a retry replaces it.
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS schedule31(
            day TEXT PRIMARY KEY,
            run INTEGER NOT NULL UNIQUE REFERENCES refresh30_runs(id) ON DELETE CASCADE,
            attempt TEXT NOT NULL, issue INTEGER NOT NULL DEFAULT 0,
            dismissed INTEGER NOT NULL DEFAULT 0, allow_retry INTEGER NOT NULL DEFAULT 0,
            retry_at TEXT NOT NULL DEFAULT '')""")
        db.execute("""CREATE INDEX IF NOT EXISTS schedule31_alerts ON schedule31(run)
                       WHERE issue=1 AND dismissed=0""")


def _validate(x):
    if (
        not isinstance(x, dict)
        or set(x) != set(DEFAULT)
        or type(x["enabled"]) is not bool
        or type(x["autoRetry"]) is not bool
        or x["scope"] not in ("all", "watch", "positions")
    ):
        raise ValueError("请核对自动更新范围和开关")
    if not isinstance(x["time"], str) or not re.fullmatch(r"(?:1[5-9]|2[0-3]):[0-5][0-9]", x["time"]):
        raise ValueError("请填写北京时间 15:00 至 23:59，格式为 HH:MM")
    return dict(x, autoRetry=x["enabled"] and x["autoRetry"])


def settings(db):
    db = getattr(db, "connection", db)
    try:
        return _validate(center17.read(db, "schedule31", DEFAULT))
    except (ValueError, TypeError, RecursionError):
        # Malformed local preferences must never authorise a network request.
        return DEFAULT.copy()


def save(db, x):
    with db:
        stage(db, x)


def stage(db, x):
    prefs = _validate(x)
    if not prefs["autoRetry"] or prefs["scope"] != settings(db)["scope"]:
        db.execute("UPDATE schedule31 SET allow_retry=0, retry_at='' WHERE allow_retry=1")
    center17.stage(db, "schedule31", prefs)


def alert_count(db):
    db = getattr(db, "connection", db)
    return db.execute("SELECT COUNT(*) FROM schedule31 WHERE issue=1 AND dismissed=0").fetchone()[0]


def alert(db, key):
    return (
        db.execute("SELECT 1 FROM schedule31 WHERE run=? AND issue=1 AND dismissed=0", (key,)).fetchone()
        is not None
    )


def dismiss(db, key):
    with db:
        if not db.execute(
            """UPDATE schedule31 SET dismissed=1,allow_retry=0,retry_at=''
               WHERE run=? AND issue=1 AND dismissed=0""",
            (key,),
        ).rowcount:
            raise ValueError("该提醒已处理，请重新检查")


def cancel_retry(db, key):
    with db:
        db.execute("UPDATE schedule31 SET allow_retry=0,retry_at='' WHERE run=?", (key,))


def claim(db, key, day, retry, automatic, allow_retry):
    """Claim and create the refresh batch in the same SQLite transaction."""
    if retry is None:
        if not automatic:
            return False
        db.execute(
            "INSERT INTO schedule31(day,run,attempt,allow_retry) VALUES(?,?,'auto',?)",
            (day, key, allow_retry),
        )
        return True
    # Retrying from the V3.0 journal also resolves the matching reminder.
    changed = db.execute(
        """UPDATE schedule31 SET run=?,attempt=?,allow_retry=0,retry_at='',issue=0
           WHERE run=? AND issue=1 AND dismissed=0""",
        (key, "retry" if automatic else "manual", retry),
    ).rowcount
    if automatic and not changed:
        raise ValueError("该提醒已处理，请重新检查")
    return bool(changed)


def finish(db, key, state, counts, ended):
    """Update the reminder atomically with the terminal refresh state."""
    issue = state != "done" or any(counts.get(s) for s in ("failed", "missing", "skipped"))
    retry_at = ""
    if issue and state != "stopped":
        retry_at = (datetime.fromisoformat(ended) + DELAY).isoformat(" ")
    db.execute(
        """UPDATE schedule31 SET issue=?,
            retry_at=CASE WHEN allow_retry=1 AND day=? THEN ? ELSE '' END
            WHERE run=?""",
        (issue, retry_at[:10], retry_at, key),
    )


def _today(db, day):
    return db.execute(
        """SELECT run,retry_at,issue,dismissed,scope,state FROM schedule31
           JOIN refresh30_runs ON id=run WHERE day=?""",
        (day,),
    ).fetchone()


def due(db, t):
    """Return the selected scope, parent batch and retry permission, or None."""
    if t.hour < 15 or not trading.verified(t.date()) or not trading.is_session(t.date()):
        return None
    prefs = settings(db)
    if not prefs["enabled"]:
        return None
    today = _today(db, t.date().isoformat())
    if not today:
        if t.strftime("%H:%M") >= prefs["time"]:
            return prefs["scope"], None, prefs["autoRetry"]
    elif (
        prefs["autoRetry"]
        and prefs["scope"] == today["scope"]
        and today["retry_at"]
        and t.isoformat(" ") >= today["retry_at"]
    ):
        return prefs["scope"], today["run"], False
    return None


def _runs(db, alerts=False):
    # Limit the selected batches before grouping. The refresh journal itself
    # can hold many years of five-item histories.
    where = "WHERE issue=1 AND dismissed=0" if alerts else ""
    limit = 30 if alerts else 1
    return [
        dict(row)
        for row in db.execute(f"""SELECT r.*, s.day, s.attempt, COUNT(*) AS total,
                SUM(i.status='ok') AS ok, SUM(i.status='missing') AS missing,
                SUM(i.status='failed') AS failed, SUM(i.status='skipped') AS skipped
            FROM (SELECT * FROM schedule31 {where} ORDER BY run DESC LIMIT {limit}) AS s
            JOIN refresh30_runs AS r ON r.id=s.run JOIN refresh30_items AS i ON i.run=r.id
            GROUP BY r.id ORDER BY r.id DESC""")
    ]


def _status(desk, prefs, t, today, total):
    if desk.b.core.mode != "live":
        return "示例库不发起自动更新，请切换至联网行情库"
    if not prefs["enabled"]:
        return "自动更新已关闭"
    if not trading.verified(t.date()):
        return "本年度交易日历未核验，已暂停自动更新，请到数据中心核验后续年度"
    if not trading.is_session(t.date()):
        return "今日休市，不自动更新"
    if today:
        if today["state"] == "running":
            if today["run"] != desk.key:
                return "更新记录未能完整保存，请检查磁盘空间和写入权限后重新打开行情库"
            return "今日任务正在执行"
        if today["retry_at"]:
            if t.isoformat(" ") >= today["retry_at"]:
                return "等待后台任务结束后重试" if busy(desk.b) else "即将重试未成功项"
            return f"预计 {today['retry_at'][11:]} 自动重试一次"
        if today["issue"]:
            return "今日提醒已清除" if today["dismissed"] else "今日更新有未成功项，请查看提醒"
        return "今日更新已完成，全天不重复执行"
    if not total:
        return "当前范围暂无可更新股票，今日加入后仍可执行"
    if t.strftime("%H:%M") < prefs["time"]:
        return f"今日计划 {prefs['time']} 更新"
    if desk.poll_error == t.date():
        return "自动更新未能启动，请检查本地存储权限"
    return "等待后台任务结束后更新" if busy(desk.b) else "已到计划时间，等待启动"


def busy(b):
    writer = getattr(getattr(b, "services", None), "has_writer", None)
    return bool(b.jobs or (writer and writer()))


def snapshot(desk):
    from . import updates63

    b = desk.b
    core = b.core
    db = core.db.connection
    prefs = settings(db) if core.mode == "live" else DEFAULT.copy()
    t = timing.now()
    day = t.date().isoformat()
    today = _today(db, day)
    codes, watch, held, _ = quality30._members(core, "all")
    counts = dict(
        all=len(codes), watch=len(watch.keys() & codes), positions=len(held.intersection(codes))
    )
    total = counts[prefs["scope"]]
    latest = _runs(db)
    running = desk.key is not None and desk.owner is core.db
    return dict(
        **prefs,
        updates=updates63.preview(core, prefs),
        mode=core.mode,
        total=total,
        counts=counts,
        busy=running,
        jobs=list(b.jobs),
        progress=desk.progress if running else "",
        status=_status(desk, prefs, t, today, total),
        today=day,
        last=latest[0] if latest else None,
        alerts=_runs(db, alerts=True),
        alertCount=alert_count(db),
        retryAt=today["retry_at"] if today else "",
        id=desk.key if running else None,
    )
