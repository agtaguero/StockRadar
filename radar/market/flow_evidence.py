"""Check Eastmoney order-size estimates independently of quotes and trading eligibility."""

import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from radar.base import price_rules, timing
from radar.base import sessions as trading
from radar.market import flow_reports as flowfeeds28
from radar.market import quote_decoders
from radar.market import quotes as feeds
from radar.market import snapshots as market50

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
        feeds.get_text(feeds.EAST + "ulist.np/get?fltt=2&secids=" + secids + "&fields=" + FIELDS)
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
            price = price_rules.price_fen(row["f2"])
            amount = price_rules.positive(row["f6"])
            if (
                not price
                or price != price_rules.price_fen(q.get("price"))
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
        except (OSError, *quote_decoders.PARSE_ERRORS):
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


class Closing(dict):
    """Validated rows only. A provider gap never enters the score or trade evidence."""

    def __init__(self, rows=None, *, gap=""):
        super().__init__(rows or {})
        self.gap = gap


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
        if day != market50.asof(now):
            return Closing(gap="day")
        rows = _parse(raw, {c: wanted[c] for c in codes}, day, now)
        return Closing(rows, gap="unconfirmed" if len(rows) < len(codes) else "")
    except feeds.FeedError as exc:
        market50.check(token)
        # Never persist error messages, request URLs or other untrusted strings.
        match = re.search(r"\bHTTP ([45]\d\d)\b", str(exc), flags=re.ASCII)
        return Closing(gap="http" + match[1] if match else "network")
    except quote_decoders.PARSE_ERRORS:
        market50.check(token)
        return Closing(gap="format")


# A full five-day trial can accumulate dozens of candidates. These optional
# requests never delay the next price check, decision, or fill.
MAX_PUBLIC = 50


def evidence(r, c, day):
    if not isinstance(r, dict) or not (
        r.get("source") == "东方财富"
        and r.get("kind") == "stock"
        and r.get("code") == c
        and r.get("day") == day
        and not r.get("reason")
        and _consistent(r)
    ):
        return {}
    return dict(flowDay=day, flowWan=round(r["main"] / 10000, 2))


def previous(codes, day, token, post):
    missed = 0
    for i, c in enumerate(codes[:MAX_PUBLIC]):
        if token.is_set() or (i and token.wait(1.25)):
            return
        if not market50.stock(c):
            continue
        try:
            rows = flowfeeds28._series("stock", c)
            selected = [r for r in rows if r.get("code") == c and r.get("day") == day]
            market50.check(token)
            if len(selected) == 1 and evidence(selected[0], c, day):
                post("fund", (c, selected[0]))
                missed = 0
                continue
        except (feeds.FeedError, *quote_decoders.PARSE_ERRORS) as exc:
            if any(k in str(exc) for k in ("HTTP 401", "HTTP 403", "HTTP 429", "HTTP 503")):
                return False
        missed += 1
        if missed >= 2:
            return False
    return True
