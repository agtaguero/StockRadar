"""Per-symbol missing quote episodes. Only actual trading-session polls count."""

import json
from datetime import datetime

from radar.base import sessions as trading
from radar.market import security_status, watchlist_quality

LIMIT = 60


def session(t):
    hm = t.hour * 60 + t.minute
    if trading.worker_session(t.date()):
        if 570 <= hm < 690:
            return str(t.date()) + " AM"
        if 780 <= hm < 900:
            return str(t.date()) + " PM"
    return ""


def exclusions(db, codes, t):
    """Known non-trading names are not connection failures. Do not infer a halt from zero volume."""

    if not codes:
        return {}
    day, stamp = str(t.date()), str(t)[:19]
    events = watchlist_quality._events(db, codes)
    out = {}
    for code in codes:
        facts = security_status.active(
            security_status.records(db, "live", code, stamp, execution=True), day, stamp
        )
        listing = facts.get("listed", {}).get("value")
        if listing in ("未上市", "退市"):
            out[code] = listing
            continue
        if "trade" in facts:
            events[code].append((facts["trade"]["day"], facts["trade"]["value"], ""))
        cause = watchlist_quality._excluded(events[code], [day], {}, t, code, False).get(day)
        if cause:
            out[code] = cause.split(" · ")[0]
            continue
        row = db.execute(
            "SELECT data FROM quotes WHERE code=? AND time>=? AND time<=?", (code, day, stamp)
        ).fetchone()
        if row and json.loads(row[0]).get("suspended") is True:
            out[code] = "报价提示停牌"
    return out


def observe(book, codes, found, skip, t):
    """Do not bridge lunch, a sleeping computer, clock reversals, or multiple polls at the same time."""
    t = t.replace(microsecond=0)
    phase = session(t)
    now = str(t)[:19]
    prev = book.get("gaps", {}) if phase and phase == book.get("gapSession") else {}
    result, events = {}, []
    book.update(gapSession=phase, gaps=result)
    if not phase:
        return events
    for c in codes:
        old = prev.get(c, {})
        if old and (elapsed := (t - datetime.fromisoformat(old["at"])).total_seconds()) == 0:
            result[c] = old
            continue
        if old and not 0 < elapsed <= 200:
            old = {}
        row = result[c] = dict(at=now, misses=0, seconds=0, notified=False, skip=skip.get(c, ""))
        if c in skip:
            continue
        if c in found:
            if old.get("notified"):
                events.append((c, "恢复", f"{c} 行情已恢复，重新取得盘中有效报价"))
            continue
        since = old.get("since", now)
        gap = max(0, int((t - datetime.fromisoformat(since)).total_seconds()))
        row.update(
            misses=old.get("misses", 0) + 1,
            since=since,
            seconds=gap,
            notified=old.get("notified", False),
        )
        # A total outage already has a single service-wide notification.
        if found and gap >= LIMIT and row["misses"] >= 2 and not row["notified"]:
            row["notified"] = True
            events.append((c, "断报", f"{c} 连续 {gap} 秒未收到有效报价，其他证券仍正常"))
    return events
