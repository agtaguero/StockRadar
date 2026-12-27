"""Correct the pre-5.0 Tencent STAR share conversion, inside the Store upgrade transaction.

A legacy Tencent day row has no turnover amount. Identify it by its provenance and
the exact old parser shape. Where an amount exists it must independently support
the change. Current bars get a new version, never edits to past versions.
"""

import json
import math
import re
from datetime import date, datetime

from radar.base import sessions as trading
from radar.base import symbols, timing
from radar.market import feed_policy as sources17

_SOURCE = sources17.NAMES[0]
_STAR = re.compile(r"68[89][0-9]{3}")
_DAILY = frozenset(("date", "source", "open", "close", "high", "low", "volume", "finalized", "amount"))


def _reject_literal(_value):
    raise ValueError("invalid JSON number")


def _object(raw):
    try:
        item = json.loads(raw, parse_constant=_reject_literal)
    except (TypeError, ValueError, RecursionError):
        return {}
    return item if isinstance(item, dict) else {}


def _encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _positive(n):
    return type(n) in (int, float) and 0 < n <= 10**16 and math.isfinite(n)


def plausible(low, high, amount, shares):
    """Public amounts may round to the yuan. Never extrapolate through a wide mismatch."""
    if not all(_positive(x) for x in (low, high, amount, shares)) or low > high:
        return False
    return low - 0.005 <= amount / shares <= high + 0.005


def unit_conflict(q):
    """Do not guess a new conversion if a feed appears to have switched lots/shares."""
    amount, shares, low, high = (q.get(k) for k in ("amount", "volume", "low", "high"))
    if not _positive(shares) or plausible(low, high, amount, shares):
        return False
    return plausible(low, high, amount, shares / 100) or plausible(low, high, amount, shares * 100)


def average(q):
    """Estimate the session VWAP strictly from simultaneous, public stock turnover."""
    code = q.get("code")
    if (
        not isinstance(code, str)
        or not symbols.STOCK.fullmatch(code)
        or q.get("source") not in sources17.NAMES
        or any(q.get(k) for k in ("roundedAmount", "suspended", "adjusted", "priceConflict"))
    ):
        return {}
    amount, shares, price, low, high = (q.get(k) for k in ("amount", "volume", "price", "low", "high"))
    if not plausible(low, high, amount, shares) or not _positive(price) or not low <= price <= high:
        return {}
    if type(shares) is not int or shares < 100 or amount < 10_000 or high < 0.01:
        return {}
    raw = amount / shares
    return dict(vwap=round(raw, 4), vwapGapPct=round(100 * (price / raw - 1), 3))


def corrected(row, price, *, daily):
    if daily and (row.keys() - _DAILY or row.get("close") != price):
        return None
    if row.get("source") != _SOURCE or row.get("adjusted") or row.get("suspended"):
        return None
    shares = row.get("volume")
    if type(shares) is not int or not 0 < shares <= 10**16 or shares % 100:
        return None
    low, high, op = row.get("low"), row.get("high"), row.get("open")
    if not all(_positive(x) for x in (low, high, op, price)):
        return None
    if not low <= op <= high or not low <= price <= high:
        return None
    amount = row.get("amount")
    if not daily or "amount" in row:
        if plausible(low, high, amount, shares) or not plausible(low, high, amount, shares // 100):
            return None
    return dict(row, volume=shares // 100)


def status(db):
    if not db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='volume50'").fetchone():
        return {}
    item = db.execute("SELECT data FROM volume50 WHERE key='summary'").fetchone()
    return _object(item[0]) if item else {}


def _legacy_day(day):
    try:
        parsed = date.fromisoformat(day)
        return parsed.isoformat() == day and day >= "2019-07-22" and trading.is_session(parsed)
    except (ValueError, TypeError):
        return False


def _legacy_stamp(raw):
    try:
        return (
            _legacy_day(raw[:10])
            and datetime.fromisoformat(raw).isoformat(" ", timespec="seconds") == raw
        )
    except (ValueError, TypeError):
        return False


def _read_bars(db, code):
    return db.execute(
        """SELECT b.date,b.close,b.finalized,b.data,v.source,v.seen,v.data
           FROM bars b LEFT JOIN bars32 v ON v.code=b.code AND v.day=b.date
            AND v.version=(SELECT max(version) FROM bars32 WHERE code=b.code AND day=b.date)
           WHERE b.code=?""",
        (code,),
    ).fetchall()


def migrate(db):
    """Run only once per live database and only after bars32 has installed its revision triggers."""
    db.execute("CREATE TABLE IF NOT EXISTS volume50(key TEXT PRIMARY KEY,data TEXT NOT NULL)")
    if db.execute("SELECT 1 FROM volume50 WHERE key='summary'").fetchone():
        return
    clock = timing.now().isoformat(" ", timespec="microseconds")
    info = dict(time=clock[:19], quotes=0, bars=0, provisional=0, skipped=0, examples=[])

    def skip(code, day):
        info["skipped"] += 1
        if len(info["examples"]) < 10:
            info["examples"].append(code + (" · " + day if _legacy_day(day) else ""))

    conflicts = {
        tuple(r)
        for r in db.execute(
            "SELECT code,substr(stamp,1,10) FROM conflicts42 WHERE code BETWEEN '688000' AND '689999'"
        )
    }
    originals = []
    ticks = db.execute(
        "SELECT code,time,data FROM quotes WHERE code BETWEEN '688000' AND '689999'"
    ).fetchall()
    for code, stamp, raw in ticks:
        q = _object(raw)
        if not _STAR.fullmatch(code) or q.get("source") != _SOURCE:
            continue
        new = corrected(q, q.get("price"), daily=False)
        if (
            not new
            or q.get("time") != stamp
            or q.get("code") != code
            or not _legacy_stamp(stamp)
            or stamp > clock
            or (code, stamp[:10]) in conflicts
        ):
            skip(code, stamp[:10] if isinstance(stamp, str) else "")
            continue
        originals.append(("quote:" + code, raw))
        db.execute("UPDATE quotes SET data=? WHERE code=?", (_encode(new), code))
        info["quotes"] += 1
    codes = db.execute(
        "SELECT DISTINCT code FROM bars WHERE code BETWEEN '688000' AND '689999'"
    ).fetchall()
    for (code,) in codes:
        if not _STAR.fullmatch(code):
            continue
        changes = []
        for day, close, final, raw, source, seen, prior in _read_bars(db, code):
            row = _object(raw)
            if row.get("source") != _SOURCE:
                continue
            new = corrected(row, close, daily=True)
            if (
                not new
                or row.get("date") != day
                or not _legacy_day(day)
                or day > clock[:10]
                or (code, day) in conflicts
                or final
                and (
                    source != _SOURCE
                    or not isinstance(seen, str)
                    or not seen
                    or seen > clock
                    or prior != raw
                )
            ):
                skip(code, day)
                continue
            if not final:
                originals.append((f"bar:{code}:{day}", raw))
                info["provisional"] += 1
            else:
                info["bars"] += 1
            changes.append((_encode(new), code, day))
        db.executemany("UPDATE bars SET data=? WHERE code=? AND date=?", changes)
    db.executemany("INSERT INTO volume50 VALUES(?,?)", originals)
    db.execute("INSERT INTO volume50 VALUES('summary',?)", (_encode(info),))
