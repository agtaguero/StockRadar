"""Upgrade an existing desktop library in a single SQLite transaction."""

import json
from contextlib import ExitStack, contextmanager
from pathlib import Path

from radar.base import host as host45
from radar.base import schema
from radar.market import bar_versions as bars32
from radar.market import maintenance
from radar.market import volume_units as volume50

_FINALIZED = "finalized INTEGER NOT NULL DEFAULT 1 CHECK (finalized IN (0, 1))"
_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS quotes (
        code TEXT PRIMARY KEY, time TEXT, data TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS conflicts42 (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL, stamp TEXT NOT NULL,
        kept REAL NOT NULL, proposed REAL NOT NULL, origin TEXT NOT NULL, alternative TEXT NOT NULL,
        UNIQUE(code,stamp,kept,proposed,origin,alternative)
    )""",
    "CREATE INDEX IF NOT EXISTS conflicts42_time ON conflicts42(stamp,code)",
    f"""CREATE TABLE IF NOT EXISTS bars (
        code TEXT, date TEXT, close REAL NOT NULL, data TEXT NOT NULL,
        {_FINALIZED},
        PRIMARY KEY (code, date)
    )""",
    """CREATE TABLE IF NOT EXISTS watch (
        code TEXT PRIMARY KEY, group_name TEXT NOT NULL, note TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS positions (
        code TEXT PRIMARY KEY, cost REAL NOT NULL, qty INTEGER NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS peak_days42 (
        owner TEXT PRIMARY KEY, day TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS adjustments42 (
        owner TEXT,code TEXT,day TEXT,before REAL,adjusted REAL,note TEXT,PRIMARY KEY(owner,day)
    )""",
    """CREATE TABLE IF NOT EXISTS peaks19 (
        code TEXT PRIMARY KEY, price INTEGER NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS rules (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT NOT NULL, kind TEXT NOT NULL, value REAL NOT NULL,
        cooldown INTEGER NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
        peak REAL, last_seen TEXT, last_alert TEXT,
        UNIQUE (code, kind)
    )""",
    """CREATE TABLE IF NOT EXISTS alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL,
        time TEXT NOT NULL, message TEXT NOT NULL, read INTEGER NOT NULL DEFAULT 0
    )""",
    "CREATE INDEX IF NOT EXISTS alerts_time43 ON alerts(time)",
    "CREATE TABLE IF NOT EXISTS price_ids43(id INTEGER PRIMARY KEY)",
    """CREATE TABLE IF NOT EXISTS records (
        code TEXT, date TEXT, style TEXT, name TEXT NOT NULL,
        price REAL NOT NULL, signal TEXT NOT NULL,
        PRIMARY KEY (code, date, style)
    )""",
    "CREATE INDEX IF NOT EXISTS records_by_date ON records(date)",
    """CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY, value TEXT NOT NULL
    )""",
)


def _legacy(db, quote_time, trade_price):
    if "finalized" not in {r[1] for r in db.execute("PRAGMA table_info(bars)")}:
        db.execute(f"ALTER TABLE bars ADD COLUMN {_FINALIZED}")
        # 1.0 saved whole daily series, including a possibly live last
        # candle. Its age alone cannot certify it, even after a restart.
        latest = db.execute(
            """SELECT b.code, b.date, b.close, q.data
               FROM (SELECT code, MAX(date) AS date FROM bars GROUP BY code) AS last
               JOIN bars AS b USING(code, date) LEFT JOIN quotes AS q USING(code)"""
        ).fetchall()
        for code, day, close, data in latest:
            quote = json.loads(data) if data else {}
            stamp = quote_time(quote)
            if not (
                stamp
                and stamp.date().isoformat() == day
                and stamp.weekday() < 5
                and stamp.hour >= 15
                and quote.get("code") == code
                and trade_price(quote) == close
            ):
                db.execute("UPDATE bars SET finalized=0 WHERE code=? AND date=?", (code, day))
    # 1.0 seeded these from undated or stale quotes. Never reset an
    # observed peak, or a fresh explicit seed from a later version.
    db.execute("UPDATE rules SET peak=NULL WHERE kind='drawdown' AND last_seen IS NULL")


@contextmanager
def opening(db, path, *, demo, worker, restoring, quote_time, trade_price):
    """Only a verified, disposable restore copy already has a preserved original."""
    mode = "demo" if demo else "live"
    db.execute("PRAGMA foreign_keys=ON")
    # Refuse future versions even before requesting a write lock.
    schema.active_version(db, worker=worker)
    if worker:
        yield bars32.setup(db, initialize=False), False
        return
    with ExitStack() as locks, db:
        db.execute("BEGIN IMMEDIATE;")
        # A different opener could have finished while we waited.
        old = schema.active_version(db)
        fresh = not db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
        if old != schema.VERSION and not fresh and not restoring:
            library = Path(path)
            locks.enter_context(host45.pause_writers(library.parent, mode))
            maintenance.safety_copy(library.parent, mode, filename=library.name)

        # executescript would commit the writer reservation before the DDL.
        for statement in _SCHEMA:
            db.execute(statement)
        if old == 0 and not fresh:
            _legacy(db, quote_time, trade_price)
        db.execute("CREATE INDEX IF NOT EXISTS bars_for_review ON bars(code, date, finalized, close)")
        versions = bars32.setup(db, check_clock=not demo)
        if not demo:
            volume50.migrate(db)
        # Application tables, demo seed and startup reads all join this transaction.
        yield versions, fresh
        if not db.in_transaction:
            raise RuntimeError("初始化事务已提前结束")
        if old != schema.VERSION:
            if not fresh:
                schema.validate(db, mode, upgraded=True)
            db.execute(f"PRAGMA user_version={schema.VERSION}")
            if schema.version(db) != schema.VERSION:
                raise RuntimeError("数据库版本写入失败")
