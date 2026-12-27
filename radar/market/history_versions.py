"""Append financial and fund observations in the same transaction as their current values."""

import json
from contextlib import contextmanager
from datetime import date, timedelta

from radar.base import timing
from radar.market import flow_reports as flowfeeds28
from radar.market import statements as statements28
from radar.market.store import Store

KINDS = {**flowfeeds28.NAMES, **statements28.KINDS}
_SCHEMA = """CREATE TABLE history30(
    code TEXT NOT NULL, kind TEXT NOT NULL, period TEXT NOT NULL, reason TEXT NOT NULL,
    version INTEGER NOT NULL, seen TEXT NOT NULL, available TEXT, origin TEXT NOT NULL,
    data TEXT NOT NULL, PRIMARY KEY(code,kind,period,reason,version)) WITHOUT ROWID"""
_LAST = """SELECT version,seen,data FROM history30 WHERE code=? AND kind=? AND period=? AND reason=?
           ORDER BY version DESC LIMIT 1"""
_DAY = timedelta(days=1)


def _body(row):
    """Only changes to the observation itself advance its version."""
    body = {
        k: v
        for k, v in row.items()
        if k not in ("observed", "stamp", "seen", "available", "origin", "version")
    }
    body["period"] = row["day"] if row["kind"] in flowfeeds28.FIELDS else row["period"]
    body.setdefault("reason", "")
    notice, exact = statements28.disclosure(row.get("noticeAt") or row.get("notice"))
    if exact and row.get("notice") and row["notice"][:10] != notice:
        raise ValueError("公告日期与披露时间不符")
    if notice and row["kind"] != "forecast" and notice < body["period"]:
        raise ValueError("披露时间不能早于资料所属期")
    body.update(notice=notice, noticeAt=exact)
    return body


def _available(row, seen):
    kind, period = row["kind"], row["period"]
    if kind in flowfeeds28.FIELDS or kind == "value":
        # Closing flows and valuations are observations. The feed need not
        # publish an announcement, but a partial session is never eligible.
        start = max(seen, period + " 15:00:00")
    else:
        if not row["notice"]:
            return None
        start = seen
    if row["noticeAt"]:
        return max(start, row["noticeAt"])
    if row["notice"]:
        return max(start, str(date.fromisoformat(row["notice"]) + _DAY) + " 00:00:00")
    return start


def _key(row):
    return row["code"], row["kind"], row["period"], row["reason"]


def _encode(body):
    return json.dumps(body, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def append(db, row, seen, imported):
    """Called only for accepted updates, inside the current-cache transaction."""
    body = _body(row)
    key = _key(body)
    raw = _encode(body)
    old = db.execute(_LAST, key).fetchone()
    if (old and seen < old[1]) or (row["kind"] in statements28.KINDS and row["observed"][:19] > seen):
        raise ValueError("系统时间早于已有记录的采集时间，请核对时钟")
    if old and old[2] == raw:
        return
    version = old[0] + 1 if old else 1
    db.execute(
        "INSERT INTO history30 VALUES(?,?,?,?,?,?,?,?,?)",
        (*key, version, seen, _available(body, seen), "CSV 导入" if imported else "联网采集", raw),
    )


def _legacy(db, seen):
    """Only a V3 observation can prove a version existed. Never backdate a V2 cache."""
    for table, fields in (("funds28", "day,reason"), ("finance28", "period,''")):
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone():
            continue
        for code, kind, period, reason, raw in db.execute(
            f"SELECT code,kind,{fields},data FROM {table}"
        ):
            try:
                row = _body(json.loads(raw))
                if _key(row) != (code, kind, period, reason) or kind not in KINDS:
                    continue
                if not isinstance(row.get("source"), str) or not row["source"]:
                    continue
                statements28._day(period)
                if kind in flowfeeds28.FIELDS:
                    for field in flowfeeds28.FIELDS[kind]:
                        if type(row[field]) not in (int, float):
                            raise ValueError("损坏的资金记录")
                elif not any(row.get(field) is not None for field in statements28.FIELDS[kind]):
                    continue
                payload = (*_key(row), 1, seen, _available(row, seen), "升级存档", _encode(row))
            except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
                # Leave unreadable cache entries untouched. They cannot enter a replay.
                continue
            yield payload


@contextmanager
def write(db):
    """One atomic batch, including for callers already inside their own transaction."""
    db.execute("SAVEPOINT history30_batch")
    try:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='history30'"
        ).fetchone():
            db.execute(_SCHEMA)
            stamp = timing.now().isoformat(" ", timespec="seconds")
            db.executemany("INSERT INTO history30 VALUES(?,?,?,?,?,?,?,?,?)", _legacy(db, stamp))
        yield timing.now().isoformat(" ", timespec="seconds")
        db.execute("RELEASE history30_batch")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK TO history30_batch")
            db.execute("RELEASE history30_batch")
        raise


def save_batch(db, rows, upsert, values, *, is_imported):
    """Save each accepted cache row and its matching version under the same savepoint."""
    if isinstance(db, Store):
        db = db.connection
    count = 0
    with write(db) as stamp:
        for row in rows:
            if db.execute(upsert, values(row, stamp)).rowcount:
                append(db, row, stamp, is_imported(row))
                count += 1
    return count


def setup(db):
    with write(db):
        pass
