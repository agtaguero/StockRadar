"""Point-in-time adjustment of live references and per-share comparison baskets."""

from decimal import Decimal

from . import mood


def known(db, code, after, through, clock):
    """Only actions known by that opening auction. A late version cannot erase an earlier one."""
    if (
        through <= after
        or not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='rights33'"
        ).fetchone()
    ):
        return {}, set()
    from . import rights33

    if not db.execute(
        "SELECT 1 FROM rights33 WHERE code=? AND ex>? AND ex<=? LIMIT 1", (code, after, through)
    ).fetchone():
        return {}, set()
    selected, skipped = rights33.schedule(db, "live", {code}, after, through, clock, "known")
    actions = {d: a for d, a in selected.get(code, {}).items() if d > after}
    uncertain = {a["ex"] for a in skipped if a["ex"] > after and not a["void"]} - actions.keys()
    return actions, uncertain


def peak(db, key, q, prior, initial=""):
    """Advance exactly once across all ex dates since the last sample, even after a restart."""
    code, stamp = q["code"], q["time"]
    day = stamp[:10]
    saved = db.execute("SELECT day FROM peak_days42 WHERE owner=?", (key,)).fetchone()
    previous = saved[0] if saved else initial[:10]
    if previous and previous >= day:
        return prior
    db.execute("INSERT OR REPLACE INTO peak_days42 VALUES(?,?)", (key, day))
    if not prior:
        return None
    actions, uncertain = known(db, code, previous or day, day, stamp)
    special = q.get("exRight") or str(q.get("name", "")).upper().startswith(("XR", "XD", "DR"))
    if special and day not in actions:
        uncertain.add(day)
    adjusted = prior
    if actions:
        from .rights33 import reference

        for ex in sorted(actions):
            try:
                adjusted = reference(adjusted, actions[ex])
            except ValueError:
                uncertain.add(ex)
    if actions or uncertain:
        note = "权益资料待核，按当日重建峰值" if uncertain else "按除权日已知方案调整"
        db.execute(
            """INSERT OR REPLACE INTO adjustments42
            (owner,code,day,before,adjusted,note) VALUES (?,?,?,?,?,?)""",
            (key, code, day, prior, None if uncertain else adjusted, note),
        )
    return None if uncertain else adjusted


def comparable(code, current, previous, action):
    """Exclude obvious unexplained gaps. Do not price a split as a one-day loss."""
    from .rights33 import reference

    if not previous or not current or not current.get("volume"):
        return False
    if not action and (
        current.get("exRight") or str(current.get("name", "")).upper().startswith(("XR", "XD", "DR"))
    ):
        return False
    try:
        before = previous["close"]
        ex = reference(before, action) if action else before
        if "prev" in current and mood._fen(current["prev"]) not in (mood._fen(before), mood._fen(ex)):
            return False
        upper, lower = mood._bounds(mood._fen(ex), 20 if code.startswith(("30", "68")) else 10)
        return all(lower <= mood._fen(current[key]) <= upper for key in ("open", "close"))
    except (TypeError, ValueError, KeyError, ArithmeticError):
        return False


def peer_return(code, series, dates, h, actions, uncertain):
    """One opening notional per peer. Include later rights, even if cash has not settled."""
    from .rights33 import ratio

    first = series.get(dates[1])
    if not first or not first.get("volume") or not first.get("open"):
        return None
    shares, cash = Decimal(1), Decimal(0)
    last = first
    for day in dates[2 : h + 1]:
        bar = series.get(day)
        event = actions.get(day)
        if day in uncertain or not comparable(code, bar, last, event):
            return None
        if event:
            cash += shares * Decimal(str(event["cash"])) / 10
            shares *= 1 + ratio(event)
        last = bar
    value = shares * Decimal(str(last["close"])) + cash
    return round(float(100 * (value / Decimal(str(first["open"])) - 1)), 5)
