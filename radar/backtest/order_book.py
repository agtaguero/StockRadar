"""Summarize one displayed, two-sided five-level book. Never used to determine a fill."""

from datetime import datetime

from radar.backtest import five_sessions as session47
from radar.base import price_rules, symbols
from radar.market import feed_policy as sources17

MAX_AGE = 30
UNITS = {
    "bid1": "买一价（元）",
    "ask1": "卖一价（元）",
    "spreadYuan": "买卖价差（元）",
    "bidShares5": "五档买量（股）",
    "askShares5": "五档卖量（股）",
    "imbalance5": "五档委比（%）",
}


def _side(rows, lower, upper, reverse):
    if not isinstance(rows, list) or len(rows) != 5:
        return None
    total, prices = 0, []
    for r in rows:
        if not isinstance(r, dict):
            return None
        price, qty = price_rules.price_fen(r.get("price")), r.get("qty")
        if not price or not lower <= price <= upper or type(qty) is not int or not 0 < qty <= 10**12:
            return None
        total += qty
        prices.append(price)
    if prices != sorted(set(prices), reverse=reverse):
        return None
    return prices[0], total


def snapshot(q):
    """Only the same provider's complete book can support an imbalance or spread."""
    if not isinstance(q, dict):
        return {}
    code, sides = q.get("code"), q.get("depth")
    prev, last = price_rules.price_fen(q.get("prev")), price_rules.price_fen(q.get("price"))
    if (
        not isinstance(code, str)
        or not symbols.STOCK.fullmatch(code)
        or not isinstance(sides, dict)
        or q.get("source") not in sources17.NAMES[:2]
        or any(q.get(k) for k in ("suspended", "noTrade", "adjusted", "priceConflict", "exRight"))
        or not prev
        or not last
    ):
        return {}
    high, low = price_rules.bounds(prev, 20 if code.startswith(("30", "68")) else 10)
    for field in ("limitDown", "limitUp"):
        if field not in q:
            continue
        n = price_rules.price_fen(q[field])
        if not n:
            return {}
        if field == "limitDown":
            low = max(low, n)
        else:
            high = min(high, n)
    if not low <= last <= high:
        return {}
    bid = _side(sides.get("bids"), low, high, True)
    ask = _side(sides.get("asks"), low, high, False)
    if not bid or not ask or bid[0] >= ask[0]:
        return {}
    return dict(
        bid1=bid[0] / 100,
        ask1=ask[0] / 100,
        spreadYuan=(ask[0] - bid[0]) / 100,
        bidShares5=bid[1],
        askShares5=ask[1],
        imbalance5=round(100 * (bid[1] - ask[1]) / (bid[1] + ask[1]), 3),
    )


def current(q, now):
    if not isinstance(q, dict) or not q.get("depth") or session47.window(now) != "live":
        return {}
    try:
        tick = datetime.fromisoformat(q["time"])
        if session47.window(tick) != "live" or not 0 <= (now - tick).total_seconds() <= MAX_AGE:
            return {}
    except (KeyError, TypeError, ValueError):
        return {}
    return snapshot(q)
