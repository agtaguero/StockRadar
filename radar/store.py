"""Local, per-mode persistence. All timestamps are exchange-local wall times."""

import json
import math
from copy import copy
from datetime import date, datetime
from pathlib import Path

from . import bars32, rights42, volume50, waits66
from . import sql41 as sqlite3

_FINALIZED = "finalized INTEGER NOT NULL DEFAULT 1 CHECK (finalized IN (0, 1))"
_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS quotes (
    code TEXT PRIMARY KEY, time TEXT, data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conflicts42 (
    id INTEGER PRIMARY KEY, code TEXT NOT NULL, stamp TEXT NOT NULL,
    kept REAL NOT NULL, proposed REAL NOT NULL, origin TEXT NOT NULL, alternative TEXT NOT NULL,
    UNIQUE(code,stamp,kept,proposed,origin,alternative)
);
CREATE INDEX IF NOT EXISTS conflicts42_time ON conflicts42(stamp,code);
CREATE TABLE IF NOT EXISTS bars (
    code TEXT, date TEXT, close REAL NOT NULL, data TEXT NOT NULL,
    {_FINALIZED},
    PRIMARY KEY (code, date)
);
CREATE TABLE IF NOT EXISTS watch (
    code TEXT PRIMARY KEY, group_name TEXT NOT NULL, note TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS positions (
    code TEXT PRIMARY KEY, cost REAL NOT NULL, qty INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS peak_days42 (
    owner TEXT PRIMARY KEY, day TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS adjustments42 (
    owner TEXT,code TEXT,day TEXT,before REAL,adjusted REAL,note TEXT,PRIMARY KEY(owner,day)
);
CREATE TABLE IF NOT EXISTS peaks19 (
    code TEXT PRIMARY KEY, price INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL, kind TEXT NOT NULL, value REAL NOT NULL,
    cooldown INTEGER NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
    peak REAL, last_seen TEXT, last_alert TEXT,
    UNIQUE (code, kind)
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL,
    time TEXT NOT NULL, message TEXT NOT NULL, read INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS alerts_time43 ON alerts(time);
CREATE TABLE IF NOT EXISTS price_ids43(id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS records (
    code TEXT, date TEXT, style TEXT, name TEXT NOT NULL,
    price REAL NOT NULL, signal TEXT NOT NULL,
    PRIMARY KEY (code, date, style)
);
CREATE INDEX IF NOT EXISTS records_by_date ON records(date);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);
"""
_HORIZONS = (1, 3, 5, 10, 20)
_KINDS = {"above", "below", "gain", "loss", "drawdown"}


def _dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _time(quote):
    stamp = quote.get("time")
    if not isinstance(stamp, str) or len(stamp) != 19:
        return None
    try:
        parsed = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    # Text ordering in SQLite requires the canonical, timezone-free format.
    return parsed if parsed.isoformat(" ") == stamp else None


def _positive(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _trade_price(quote):
    if quote.get("suspended") or not _positive(quote.get("volume")):
        return None
    return _positive(quote.get("price"))


def usable_tick(q):
    """A real trade outranks an empty or suspended same-second placeholder."""
    if not (_trade_price(q) and _positive(q.get("prev")) and _time(q)):
        return False
    if any(k in q for k in ("open", "high", "low")):
        op, hi, lo = (_positive(q.get(k)) for k in ("open", "high", "low"))
        price = float(q["price"])
        return bool(op and hi and lo and lo <= min(op, price) <= max(op, price) <= hi)
    return True


def advances(q, old):
    if not old or not old.get("time"):
        return True
    stamp = q.get("time") or ""
    return stamp > old["time"] or (stamp == old["time"] and usable_tick(q) and not usable_tick(old))


def _batch_previous(db, quotes):
    """Bound the lookup to symbols in this batch. Call only inside the write transaction."""
    if not isinstance(quotes, (tuple, list)) or len(quotes) < 32:
        return None
    keys = list(dict.fromkeys(q["code"] for q in quotes))
    if not all(isinstance(k, str) for k in keys):
        return None
    previous = {}
    for i in range(0, len(keys), 480):
        chunk = keys[i : i + 480]
        marks = ",".join("?" for _ in chunk)
        for k, stamp, raw in db.execute(
            f"SELECT code,time,data FROM quotes WHERE code IN ({marks})", chunk
        ):
            previous[k] = (stamp, raw)
    return previous


def merge_quotes(db, quotes):
    """Single transaction shared by GUI and workers. Return the winners in feed order."""
    winners = []
    conflict = False
    with db:
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
        previous = _batch_previous(db, quotes)
        upsert = """INSERT INTO quotes(code,time,data) VALUES(?,?,?) ON CONFLICT(code) DO UPDATE
                       SET time=excluded.time,data=excluded.data"""
        changes = []
        for q in quotes:
            key = q["code"]
            stamp = q.get("time") if _time(q) else None
            existing = (
                previous.get(key)
                if previous is not None
                else db.execute("SELECT time,data FROM quotes WHERE code=?", (key,)).fetchone()
            )
            if existing and existing[0] and (not stamp or stamp <= existing[0]):
                old = json.loads(existing[1])
                if (
                    stamp == existing[0]
                    and q.get("price") != old.get("price")
                    and usable_tick(q)
                    and usable_tick(old)
                ):
                    db.execute(
                        """INSERT OR IGNORE INTO conflicts42(code,stamp,kept,proposed,origin,alternative)
                    VALUES(?,?,?,?,?,?)""",
                        (
                            key,
                            stamp,
                            old["price"],
                            q["price"],
                            str(old.get("source") or "未注明")[:60],
                            str(q.get("source") or "未注明")[:60],
                        ),
                    )
                    conflict = True
                if not advances(q, old) or not stamp:
                    winners.append(old)
                    continue
            payload = _dump(q)
            if previous is not None:
                # A later duplicate must compare against the current winner, not the old database.
                previous[key] = (stamp, payload)
                changes.append((key, stamp, payload))
            else:
                db.execute(upsert, (key, stamp, payload))
            winners.append(q)
        if changes:
            db.executemany(upsert, changes)
        if conflict:
            db.execute("DELETE FROM conflicts42 WHERE id <= (SELECT MAX(id)-10000 FROM conflicts42)")
    return winners


def _message(rule, price, prev):
    """Return the matched condition in Chinese, or None when it did not fire."""
    kind, value = rule["kind"], rule["value"]
    if kind == "above":
        return f"股价达到或高于 {value:g} 元" if price >= value else None
    if kind == "below":
        return f"股价达到或低于 {value:g} 元" if price <= value else None
    if kind == "drawdown":
        reference, label = rule["peak"], "自峰值回撤"
    else:
        reference, label = prev, "涨幅" if kind == "gain" else "跌幅"
    # Remove binary float noise at inclusive percentage boundaries.
    change = round(100 * (price / reference - 1), 8)
    magnitude = change if kind == "gain" else -change
    if magnitude >= value:
        return f"{label} {magnitude:.2f}%（阈值 {value:g}%）"
    return None


def write_watch(db, code, group, note=""):
    if not group:
        db.execute("DELETE FROM watch WHERE code=?", (code,))
        return
    db.execute(
        """INSERT INTO watch(code, group_name, note) VALUES (?, ?, ?)
           ON CONFLICT(code) DO UPDATE SET group_name=excluded.group_name, note=excluded.note""",
        (code, group, note),
    )


def write_position(db, code, cost, qty, *, stamp=None):
    # Match the same position lot and reset its trailing high atomically.
    # Local backup validation intentionally rejects databases containing triggers.
    db.execute(
        """DELETE FROM peaks19 WHERE code=? AND NOT EXISTS(
            SELECT 1 FROM positions WHERE code=? AND cost=? AND qty=? AND qty>0)""",
        (code, code, cost, qty),
    )
    if not db.execute("SELECT 1 FROM peaks19 WHERE code=?", (code,)).fetchone():
        db.execute("DELETE FROM peak_days42 WHERE owner=?", ("position:" + code,))
    if stamp:
        old = db.execute("SELECT qty,cost FROM positions WHERE code=?", (code,)).fetchone()
        if (old and tuple(old) != (qty, cost)) or (not old and qty):
            db.execute(
                "INSERT INTO change35(time,code,old,qty,cost) VALUES(?,?,?,?,?)",
                (stamp, code, old[0] if old else 0, qty, cost),
            )
    if qty == 0:
        db.execute("DELETE FROM positions WHERE code=?", (code,))
        return
    if not _positive(cost) or not _positive(qty) or int(qty) != qty:
        raise ValueError("持仓成本须为正数，数量须为正整数")
    db.execute(
        """INSERT INTO positions(code, cost, qty) VALUES (?, ?, ?)
           ON CONFLICT(code) DO UPDATE SET cost=excluded.cost, qty=excluded.qty""",
        (code, cost, qty),
    )


class StagedWrites:
    """Join the Store's opening transaction, including nested setup and demo writers.

    Used during setup and a selective import. No implicit commits from nested "with db"
    blocks, no executescript or commit API. Exceptions escape to Store.__init__.
    """

    def __init__(self, db):
        self.execute = db.execute
        self.executemany = db.executemany
        self._db = db

    @property
    def in_transaction(self):
        return self._db.in_transaction

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Store:
    def __init__(self, path, *, demo=False, initialize=None):
        Path(path).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, factory=waits66.factory(sqlite3.Connection))
        self._db.row_factory = sqlite3.Row
        # Styles on the same stock/day share one bounded price window. Quotes,
        # alerts and other symbols' scans cannot change these historical prices.
        self._windows = {}
        try:
            self._db.execute("PRAGMA foreign_keys=ON")
            # A failed first open can leave an empty SQLite file behind.
            fresh = (
                initialize is not None
                and not self._db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
            )
            with self._db:
                # executescript commits any prior transaction. Start inside the
                # script so both DDL and data repairs roll back on failure.
                self._db.executescript("BEGIN IMMEDIATE;\n" + _SCHEMA)
                self._migrate()
                self._db.execute(
                    "CREATE INDEX IF NOT EXISTS bars_for_review ON bars(code, date, finalized, close)"
                )
                self._bars32 = bars32.setup(self._db, check_clock=not demo)
                if not demo:
                    volume50.migrate(self._db)
                if initialize is not None:
                    staged = copy(self)
                    staged._db = StagedWrites(self._db)
                    initialize(staged, self._db, fresh)
                    if not self._db.in_transaction:
                        raise RuntimeError("初始化事务已提前结束")
        except BaseException:
            self._db.close()
            raise

    @property
    def connection(self) -> sqlite3.Connection:
        """Shared GUI-thread connection for the strategy and scan tables."""
        return self._db

    def _migrate(self):
        if "finalized" not in {r["name"] for r in self._db.execute("PRAGMA table_info(bars)")}:
            self._db.execute(f"ALTER TABLE bars ADD COLUMN {_FINALIZED}")
            # 1.0 saved whole daily series, including a possibly live last
            # candle. Its age alone cannot certify it, even after a restart.
            latest = self._db.execute(
                """SELECT b.code, b.date, b.close, q.data
                   FROM (SELECT code, MAX(date) AS date FROM bars GROUP BY code) AS last
                   JOIN bars AS b USING(code, date) LEFT JOIN quotes AS q USING(code)"""
            ).fetchall()
            for code, day, close, data in latest:
                quote = json.loads(data) if data else {}
                stamp = _time(quote)
                if not (
                    stamp
                    and stamp.date().isoformat() == day
                    and stamp.weekday() < 5
                    and stamp.hour >= 15
                    and quote.get("code") == code
                    and _trade_price(quote) == close
                ):
                    self._db.execute("UPDATE bars SET finalized=0 WHERE code=? AND date=?", (code, day))
        if self._db.execute("PRAGMA user_version").fetchone()[0] == 0:
            # 1.0 seeded these from undated or stale quotes. Never reset an
            # observed peak, or a fresh explicit seed from a later version.
            self._db.execute("UPDATE rules SET peak=NULL WHERE kind='drawdown' AND last_seen IS NULL")
            self._db.execute("PRAGMA user_version=1")

    def close(self):
        self._db.close()

    def save_quotes(self, quotes):
        return merge_quotes(self._db, quotes)

    def quotes(self):
        rows = self._db.execute("SELECT data FROM quotes ORDER BY code")
        return [json.loads(row[0]) for row in rows]

    def save_bars(self, code, bars, *, source=None):
        """A live price can advance an open candle but cannot undo a confirmed close."""
        with self._bars32.batch(self._db, source):
            changed = self._db.executemany(
                """INSERT INTO bars(code, date, close, data, finalized) VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(code, date) DO UPDATE SET close=excluded.close,
                   data=excluded.data, finalized=excluded.finalized
                   WHERE excluded.finalized > bars.finalized OR
                         (excluded.finalized = bars.finalized AND (excluded.data <> bars.data OR excluded.close <> bars.close))""",
                (
                    (code, b["date"], b["close"], _dump(b), b.get("finalized", True))
                    for b in bars
                    if _positive(b.get("close"))
                ),
            )
        if changed.rowcount:
            self._windows.pop(code, None)

    def history_codes(self):
        return {row[0] for row in self._db.execute("SELECT DISTINCT code FROM bars")}

    def history_info(self) -> dict[str, tuple[int, str]]:
        """Return count and latest date of confirmed sessions, or (0, '') for live-only symbols."""
        rows = self._db.execute(
            """SELECT code, SUM(finalized), MAX(CASE WHEN finalized THEN date END)
               FROM bars GROUP BY code"""
        )
        return {code: (count, day or "") for code, count, day in rows}

    def bars(self, code, limit=None):
        """Return the latest candles, including provisional ones, oldest first."""
        if limit is not None and (type(limit) is not int or not 0 <= limit < 2**63):
            raise ValueError("日线条数须为非负整数")
        rows = self._db.execute(
            "SELECT date, data, finalized FROM bars WHERE code=? ORDER BY date DESC LIMIT ?",
            (code, -1 if limit is None else limit),
        )
        result = []
        for day, data, finalized in rows:
            try:
                bar = json.loads(data)
                if date.fromisoformat(day).isoformat() != day:
                    continue
            except (ValueError, TypeError, RecursionError):
                # Keep the raw row available for the integrity check and repair.
                continue
            if not isinstance(bar, dict) or bar.get("date") != day or not _positive(bar.get("close")):
                continue
            if not finalized or "finalized" in bar:
                bar["finalized"] = bool(finalized)
            result.append(bar)
        result.reverse()
        return result

    def watch(self, code, group, note=""):
        with self._db:
            write_watch(self._db, code, group, note)

    def position(self, code, cost, qty, *, stamp=None):
        with self._db:
            write_position(self._db, code, cost, qty, stamp=stamp)

    def rule(
        self,
        code,
        kind,
        value,
        cooldown=30,
        *,
        rule_id=None,
        initial_price=None,
        initial_time=None,
        create_only=False,
    ):
        if not isinstance(kind, str) or kind not in _KINDS or not _positive(value):
            raise ValueError("预警类型无效或阈值不是正数")
        if type(cooldown) is not int or not 0 <= cooldown < 2**63:
            raise ValueError("冷却时间须为非负整数分钟")
        # Only the caller can attest that a quote was fresh at creation.
        peak = _positive(initial_price) if kind == "drawdown" else None
        with self._db:
            if create_only:
                if rule_id is not None or kind not in ("above", "below"):
                    raise ValueError("请重新确认新股价提醒的方向")
                inserted = self._db.execute(
                    "INSERT INTO rules(code,kind,value,cooldown) VALUES(?,?,?,?) "
                    "ON CONFLICT(code,kind) DO NOTHING",
                    (code, kind, value, cooldown),
                )
                if not inserted.rowcount:
                    raise ValueError("这只股票已有同类提醒，请编辑原监测规则")
                return
            if rule_id is not None:
                if type(rule_id) is not int or not 0 < rule_id < 2**63:
                    raise ValueError("监测规则编号无效")
                current = self._db.execute(
                    "SELECT kind FROM rules WHERE id=? AND code=?", (rule_id, code)
                ).fetchone()
                try:
                    changed = self._db.execute(
                        """UPDATE rules SET kind=:kind, value=:value, cooldown=:cooldown,
                           peak=CASE WHEN kind=:kind THEN peak ELSE :peak END,
                           last_seen=CASE WHEN kind=:kind THEN last_seen END,
                           last_alert=CASE WHEN kind=:kind THEN last_alert END
                           WHERE id=:id AND code=:code""",
                        dict(
                            id=rule_id, code=code, kind=kind, value=value, cooldown=cooldown, peak=peak
                        ),
                    )
                except sqlite3.IntegrityError as exc:
                    raise ValueError("该股票已有同类型监测规则，请编辑已有规则") from exc
                if not changed.rowcount:
                    raise ValueError("监测规则不存在或股票代码不匹配")
                if current and current[0] != kind:
                    self._db.execute("DELETE FROM peak_days42 WHERE owner=?", ("rule:" + str(rule_id),))
                    if peak and initial_time:
                        self._db.execute(
                            "INSERT OR IGNORE INTO peak_days42 VALUES(?,?)",
                            ("rule:" + str(rule_id), initial_time[:10]),
                        )
                return
            # Legacy saves by code and kind keep the existing peak and cursor.
            self._db.execute(
                """INSERT INTO rules(code, kind, value, cooldown, peak) VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(code, kind) DO UPDATE SET
                   value=excluded.value, cooldown=excluded.cooldown, enabled=1""",
                (code, kind, value, cooldown, peak),
            )

            if peak and initial_time:
                self._db.execute(
                    """INSERT OR IGNORE INTO peak_days42 SELECT 'rule:'||id,? FROM rules
                                  WHERE code=? AND kind='drawdown' AND last_seen IS NULL""",
                    (initial_time[:10], code),
                )

    def toggle(self, rule_id, enabled):
        with self._db:
            self._db.execute("UPDATE rules SET enabled=? WHERE id=?", (bool(enabled), rule_id))

    def delete_rule(self, rule_id):
        with self._db:
            self._db.execute("DELETE FROM rules WHERE id=?", (rule_id,))
            self._db.execute("DELETE FROM peak_days42 WHERE owner=?", ("rule:" + str(rule_id),))

    def evaluate(self, quotes):
        """Process fresh quotes in feed order, using tick times even during replay."""
        return evaluate_rules(self._db, quotes)

    def read_all(self):
        with self._db:
            self._db.execute("UPDATE alerts SET read=1 WHERE read=0")

    def record(self, quote, signal):
        now, price = _time(quote), _trade_price(quote)
        if now is None or price is None:
            return
        with self._db:
            self._db.execute(
                """INSERT INTO records(code, date, style, name, price, signal)
                   VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(code, date, style) DO NOTHING""",
                (
                    quote["code"],
                    now.date().isoformat(),
                    signal["style"],
                    quote["name"],
                    price,
                    _dump(signal),
                ),
            )

    def quote_codes(self, subscriptions):
        """Read only symbol columns, in the same priority order as a desktop snapshot."""
        held = [code for (code,) in self._db.execute("SELECT code FROM positions ORDER BY rowid")]
        active = [s["code"] for s in subscriptions if s.get("enabled", True) and s.get("group") != "黑名单"]
        alerts = [code for (code,) in self._db.execute("SELECT code FROM rules WHERE enabled ORDER BY id")]
        watch, excluded = [], set()
        for code, group in self._db.execute("SELECT code,group_name FROM watch ORDER BY rowid"):
            if group == "黑名单":
                excluded.add(code)
            else:
                watch.append(code)
        return list(dict.fromkeys([*held, *active, *alerts, *watch])), excluded

    def pending_reviews(self):
        """Find incomplete 20-session returns without parsing any archived signal JSON."""
        # LIMIT before filtering: an intervening provisional close occupies a real slot.
        horizon = _HORIZONS[-1]
        rows = self._db.execute(
            """SELECT r.code FROM records r
               WHERE (SELECT count(*) FROM (
                   SELECT finalized FROM bars
                   WHERE code=r.code AND date>r.date ORDER BY date LIMIT ?
               ) WHERE finalized=1) < ?
               ORDER BY r.date DESC,r.rowid DESC""",
            (horizon, horizon),
        )
        return list(dict.fromkeys(code for (code,) in rows))

    def _records(self):
        rows = self._db.execute("SELECT * FROM records ORDER BY date DESC, rowid DESC")
        for row in rows:
            signal = json.loads(row["signal"])
            windows = self._windows.setdefault(row["code"], {})
            if row["date"] not in windows:
                prices = self._db.execute(
                    """SELECT close, finalized FROM bars WHERE code=? AND date>?
                       ORDER BY date LIMIT ?""",
                    (row["code"], row["date"], _HORIZONS[-1]),
                )
                windows[row["date"]] = tuple(close if final else None for close, final in prices)
            closes = windows[row["date"]]
            # Keep a provisional session in its slot. A later confirmed day
            # must never be silently substituted for a missing close.
            returns = dict.fromkeys(map(str, _HORIZONS))
            pending = []
            for n in _HORIZONS:
                if n > len(closes):
                    break
                if None in closes[:n]:
                    pending.append(str(n))
                else:
                    returns[str(n)] = round(100 * (closes[n - 1] / row["price"] - 1), 2)
            yield {
                **row,
                "strategy": signal["strategy"],
                "score": signal["score"],
                "signal": signal,
                "returns": returns,
                **({"pending": pending} if pending else {}),
            }

    def snapshot(self):
        def rows(sql):
            return [dict(row) for row in self._db.execute(sql)]

        rules = rows("SELECT id, code, kind, value, cooldown, enabled FROM rules ORDER BY id")
        alerts = rows("SELECT * FROM alerts ORDER BY id DESC LIMIT 200")
        for rule in rules:
            rule["enabled"] = bool(rule["enabled"])
        for alert in alerts:
            alert["read"] = bool(alert["read"])
        return {
            "watch": rows('SELECT code, group_name AS "group", note FROM watch ORDER BY rowid'),
            "positions": rows("SELECT * FROM positions ORDER BY rowid"),
            "rules": rules,
            "alerts": alerts,
            "records": list(self._records()),
        }

    def settings(self):
        return {
            key: json.loads(data) for key, data in self._db.execute("SELECT key, value FROM settings")
        }

    def configure(self, values):
        with self._db:
            self._db.executemany(
                """INSERT INTO settings(key, value) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                ((key, _dump(value)) for key, value in values.items()),
            )


def evaluate_rules(db, quotes):
    """Lock before reading the cooldown cursor shared with the optional worker."""
    if not quotes:
        return []
    by_code = {}
    alerts = []
    with db:
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
        # Muting a drawdown rule pauses alerts while retaining its lifetime peak.
        for row in db.execute("SELECT * FROM rules WHERE enabled=1 OR kind='drawdown'"):
            by_code.setdefault(row["code"], []).append(dict(row))
        if not by_code:
            return []
        for quote in quotes:
            code = quote.get("code")
            if code not in by_code:
                continue
            price, now = _trade_price(quote), _time(quote)
            prev = _positive(quote.get("prev"))
            if price is None or now is None or prev is None:
                continue
            stamp = quote["time"]
            for rule in by_code[code]:
                if rule["last_seen"] and stamp <= rule["last_seen"]:
                    continue
                if rule["kind"] == "drawdown":
                    peak = rights42.peak(
                        db, "rule:" + str(rule["id"]), quote, rule["peak"], rule["last_seen"] or ""
                    )
                    rule["peak"] = max(peak or price, price)
                rule["last_seen"] = stamp
                last = rule["last_alert"]
                ready = (
                    not last
                    or (now - datetime.fromisoformat(last)).total_seconds() >= 60 * rule["cooldown"]
                )
                condition = _message(rule, price, prev) if rule["enabled"] and ready else None
                if condition:
                    message = f"{quote.get('name') or code} · {condition}，现价 {price:.2f} 元"
                    cursor = db.execute(
                        "INSERT INTO alerts(code, time, message) VALUES (?, ?, ?)",
                        (code, stamp, message),
                    )
                    db.execute("INSERT OR IGNORE INTO price_ids43 VALUES(?)", (cursor.lastrowid,))
                    alerts.append(
                        dict(
                            id=cursor.lastrowid,
                            code=code,
                            time=stamp,
                            message=message,
                            read=False,
                        )
                    )
                    rule["last_alert"] = stamp
                # Commit cursor, peak and cooldown atomically with any alerts.
                db.execute(
                    """UPDATE rules SET last_seen=:last_seen, peak=:peak,
                       last_alert=:last_alert WHERE id=:id""",
                    rule,
                )
    return alerts
