"""Check Eastmoney order-size estimates independently of quotes and trading eligibility."""

import json
from collections import Counter
from datetime import datetime, timedelta, timezone

from . import feeds, flowfeeds28, market50, mood, timing, trading

_CHINA = timezone(timedelta(hours=8))
FIELDS = "f12,f13,f14,f2,f6,f62,f66,f72,f124,f297"
CLOSE_LIMIT = 15


def _consistent(row):
    main, big, larger = (row.get(k) for k in ("main", "big", "super"))
    if any(type(v) not in (float, int) or not abs(v) <= 1e16 for v in (main, big, larger)):
        return False
    return abs(main - big - larger) <= max(2, (abs(big) + abs(larger)) * 1e-6)


def _batch(codes):
    secids = ",".join(str(int(c[0] == "6")) + "." + c for c in codes)
    data = json.loads(
        feeds._get(feeds._EAST + "ulist.np/get?fltt=2&secids=" + secids + "&fields=" + FIELDS)
    )
    if type(data.get("rc")) is not int or data["rc"] != 0 or not isinstance(data["data"]["diff"], list):
        raise ValueError("资金数据格式有误")
    return data["data"]["diff"]


def _parse(raw, wanted, day, now):
    """Reject incomplete or mismatched snapshots. Never infer a date from the request."""
    duplicates = Counter(r["f12"] for r in raw if isinstance(r, dict) and isinstance(r.get("f12"), str))
    matched = {}
    for row in raw:
        try:
            c = row["f12"]
            if c not in wanted or duplicates[c] != 1 or not market50.stock(c):
                continue
            if (
                type(row["f13"]) is not int
                or row["f13"] != int(c[0] == "6")
                or str(row["f297"]) != day.replace("-", "")
            ):
                continue
            if type(row["f124"]) is not int or not 0 < row["f124"] < 10**10:
                continue
            tick = datetime.fromtimestamp(row["f124"], _CHINA).replace(tzinfo=None)
            if (
                tick > now
                or str(tick.date()) != day
                or tick.hour < 15
                or not trading.is_session(tick.date())
            ):
                continue
            q = wanted[c]
            price = mood._fen(row["f2"])
            amount = mood._positive(row["f6"])
            if (
                not price
                or price != mood._fen(q.get("price"))
                or q.get("code") != c
                or not amount
                or (q.get("time") or "")[:10] != day
                or q.get("priceConflict")
                or not timing.confirmed(q, now, today=False)
            ):
                continue
            r = flowfeeds28.record(
                "stock", c, row["f14"], day, [row["f62"], row["f72"], row["f66"]], "东方财富"
            )
            if not _consistent(r) or any(abs(r[k]) > amount * 1.001 for k in ("main", "big", "super")):
                continue
            matched[c] = r
        except (OSError, *feeds._BAD_DATA):
            continue
    return matched


def candidates(groups):
    """Round robin between horizons. Order and score are frozen before requesting the data."""
    buckets = [group["picks"] for group in groups.values()]
    return list(
        dict.fromkeys(
            group[i]["code"]
            for i in range(max(map(len, buckets), default=0))
            for group in buckets
            if i < len(group)
        )
    )


def closing(groups, quotes, flows, day, token, progress):
    market50.check(token)
    wanted = {
        c: quotes[c] for c in candidates(groups) if c in quotes and market50.stock(c) and c not in flows
    }
    if not wanted:
        return {}
    codes = list(wanted)[:CLOSE_LIMIT]
    progress(f"核对 {len(codes)} 只候选的收盘资金")
    try:
        raw = _batch(codes)
        market50.check(token)
        now = timing.now()
        if day == market50.asof(now):
            return _parse(raw, {c: wanted[c] for c in codes}, day, now)
    except (feeds.FeedError, *feeds._BAD_DATA):
        market50.check(token)
    return {}
