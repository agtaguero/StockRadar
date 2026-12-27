"""Read-only marks for the working portfolio. Do not advance rules or fill virtual orders here."""

from decimal import ROUND_HALF_UP, Decimal
from itertools import chain

from radar.base import price_rules, timing
from radar.base import sessions as trading
from radar.market import demo, feed_policy, snapshots

_CENT = Decimal("0.01")
_TIMELY = {timing.LIVE, timing.NOON, timing.PREVIOUS, timing.CLOSED, timing.DEMO}


def mark(q, cost, qty, changed):
    """The quantity at the previous close is unknown after a manual edit."""
    price = Decimal(str(q["price"]))
    quantity = Decimal(str(qty))

    def total(diff):
        return float((quantity * diff).quantize(_CENT, rounding=ROUND_HALF_UP))

    ex = q.get("exRight") or price_rules.name_warning(q["name"]) == "除权除息"
    return dict(
        value=total(price),
        floating=None if ex else total(price - Decimal(str(cost))),
        dayPnl=None if ex or changed else total(price - Decimal(str(q["prev"]))),
        status="除权待核对" if ex else "当日持仓变动" if changed else "",
    )


def _quality(q, t, mode, labels):
    """Only positive-volume quotes share labels, and only within one clock sample."""
    tick = q.get("time")
    if tick not in labels:
        labels[tick] = timing.quality(q, t, mode)
    return labels[tick]


def _status(q, t, mode, conflicts, labels):
    if not q:
        return "待补行情"
    if q.get("priceConflict") or (q["code"], q.get("time")) in conflicts:
        return "报价冲突"
    if q.get("suspended"):
        return "停牌待核对"
    if not snapshots.valid(q) or q.get("adjusted"):
        return "报价待核对"
    quality = _quality(q, t, mode, labels)
    if quality not in _TIMELY:
        return quality
    if mode == "demo":
        return "" if q.get("source") == demo.SOURCE else "来源待核对"
    if q.get("source") == "本地 CSV" and quality in (timing.CLOSED, timing.PREVIOUS):
        return ""
    if q.get("source") not in feed_policy.NAMES:
        return "来源待核对"
    return ""


def view(desk, t):
    """Use finished snapshots only. Send compact overrides for newer / disputed quotes."""
    db, core = desk.db, desk.b.core
    mode = core.mode
    if mode == "demo":
        day = demo.AS_OF[:10]
    else:
        day = str(trading.previous_session(t.date()) if timing.phase(t) == timing.PREVIOUS else t.date())
    positions = {c: (cost, qty) for c, cost, qty in db.execute("SELECT code,cost,qty FROM positions")}
    watches = [c for (c,) in db.execute("SELECT code FROM watch") if c not in positions]
    output = dict(mode=mode, day=day, positions={}, quotes={})
    if not positions and not watches:
        return output
    changes = (
        dict(db.execute("SELECT code,MAX(time) FROM change35 WHERE time>=? GROUP BY code", (day,)))
        if positions
        else {}
    )
    conflicts = {
        (c, tick)
        for c, tick in db.execute(
            "SELECT code,stamp FROM conflicts42 WHERE stamp BETWEEN ? AND ?", (day, day + " 23:59:59")
        )
    }
    market = desk.frame.get("quotes", {})
    overrides = output["quotes"]
    labels = {}
    direct = desk.section_quote.get("code")
    for c in chain(positions, watches):
        old = core.q.get(c, {})
        q = None
        if (
            c not in positions
            and c not in desk.prices
            and c != direct
            and not old.get("priceConflict")
            and (c, old.get("time")) not in conflicts
        ):
            new = market.get(c)
            if not old or not new:
                continue
            tick, local = new.get("time") or "", old.get("time") or ""
            if tick < local or (
                tick == local and old.get("price") == new.get("price") and not new.get("priceConflict")
            ):
                continue
            # Only a newer, undisputed quote can override the local price here.
            # Price conflicts still need to be shown even after the quote expires.
            if (
                tick > local
                and new.get("code") == c
                and not new.get("priceConflict")
                and (c, tick) not in conflicts
            ):
                if tick[:10] != day or not price_rules.positive(new.get("volume")):
                    continue
                quality = _quality(new, t, mode, labels)
                if quality not in _TIMELY:
                    continue
                cached = desk.personal_cache.get(c)
                if (
                    cached
                    and cached[0] is new
                    and cached[1] == old.get("initials")
                    and cached[2]["quality"] == quality
                ):
                    overrides[c] = cached[2]
                    continue
                q = new
        if q is None:
            q = desk.quote(c) if old else {}
        issue = _status(q, t, mode, conflicts, labels)
        if not issue and (q.get("time") or "")[:10] != day:
            issue = timing.STALE
        if c in positions:
            cost, qty = positions[c]
            if (
                not price_rules.positive(cost)
                or not price_rules.positive(qty)
                or cost > 1e9
                or qty > 1e9
            ):
                issue = "成本或股数待核对"
            if issue:
                output["positions"][c] = {"status": issue}
            else:
                item = mark(q, cost, qty, c in changes)
                if item["status"] and item["floating"] is not None and changes[c] > day + " 15:00:00":
                    item["status"] = "收盘后有调整"
                output["positions"][c] = item
        if not old:
            continue
        if not issue and q.get("time") != old.get("time"):
            overrides[c] = dict(
                code=c,
                name=q["name"],
                price=q["price"],
                prev=q["prev"],
                time=q["time"],
                quality=_quality(q, t, mode, labels),
                source=q["source"],
                initials=q.get("initials") or old.get("initials", ""),
            )
            if q is market.get(c) and c not in positions:
                desk.personal_cache[c] = (q, old.get("initials"), overrides[c])
        elif issue and (q.get("time") == old.get("time") or issue == "报价冲突"):
            overrides[c] = {"quality": issue}
    return output
