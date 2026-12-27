"""Market breadth and price-limit estimates from dated local quotes, without network I/O."""

from collections import Counter, defaultdict
from datetime import date, datetime
from functools import lru_cache
from math import floor, fsum, isfinite
from unicodedata import normalize

from .symbols import STOCK as _STOCK
from .timing import STALE, UNDATED
from .trading import is_session, previous_session, verified


def _positive(value):
    if not isinstance(value, (float, int)) or isinstance(value, bool):
        return None
    return value if 0 < value <= 1e16 and isfinite(value) else None


def _fen(value):
    """Quotes must be on the RMB 0.01 tick. Tolerate only float representation noise."""
    if not _positive(value):
        return None
    exact = value * 100
    cents = round(exact)
    return cents if cents > 0 and abs(cents - exact) < 1e-6 else None


def _bounds(prev, rate):
    # Round half up on the final price, not on the move (especially for the lower band).
    upper = max(prev + 1, (prev * (100 + rate) + 50) // 100)
    lower = min(prev - 1, (prev * (100 - rate) + 50) // 100)
    return upper, lower


def _range_ok(bar, close, upper, lower):
    low, high = _fen(bar.get("low")), _fen(bar.get("high"))
    opening = _fen(bar.get("open"))
    return low and high and opening and lower <= low <= close <= high <= upper and low <= opening <= high


def _exception(name):
    text = "".join(normalize("NFKC", name).upper().split())
    if not text:
        return "简称缺失"
    if "ST" in text or "退" in text:
        return "风险警示或退市"
    if text.startswith(("N", "C")):
        return "疑似新股"
    if text.startswith(("XD", "XR", "DR")):
        return "除权除息"
    return ""


@lru_cache(maxsize=256)
def _previous(day):
    return previous_session(date.fromisoformat(day)).isoformat()


def _closed(bar):
    if (
        not bar
        or not bar.get("finalized", True)
        or bar.get("suspended")
        or not _positive(bar.get("volume"))
    ):
        return None
    return _fen(bar.get("close"))


def _past(row, bars, previous_day, rate):
    """Only join adjacent market sessions. A gap is unknown, never a confirmed break."""
    day = previous_day
    while True:
        before = _previous(day)
        bar = bars.get(day)
        close = _closed(bar)
        prev = _closed(bars.get(before))
        if not close or not prev or ("prev" in bar and _fen(bar["prev"]) != prev):
            break
        if bar.get("name") and _exception(str(bar["name"])):
            break
        upper, lower = _bounds(prev, rate)
        if lower <= 0 or not _range_ok(bar, close, upper, lower):
            break
        if day == previous_day:
            row["yesterday"] = close == upper
        if close != upper or not row["streak"]:
            return
        row["streak"] += 1
        day = before
    row["floor"] = bool(row["streak"])


def _estimate(q, row, previous_day, history):
    reason = _exception(row["name"])
    if reason:
        return reason
    rate = 20 if row["code"].startswith(("30", "68")) else 10
    prev, price = _fen(q["prev"]), _fen(q["price"])
    upper, lower = _bounds(prev, rate)
    if lower <= 0 or not _range_ok(q, price, upper, lower):
        return "价格缺失或越界"
    # Neither today's incomplete candle nor any later bars may affect these statistics.
    bars = {}
    for bar in history(row["code"]):
        day = bar.get("date") if isinstance(bar, dict) else None
        if isinstance(day, str) and day <= previous_day:
            # Duplicate candles for one session cannot certify its close.
            bars[day] = bar if day not in bars else None
    last = _closed(bars.get(previous_day))
    if last and last != prev:
        return "昨收与日线不符"
    if not last and row["source"] == "本地 CSV":
        # CSV imports use the previous *row*, possibly many sessions back, as prev.
        return "CSV 昨收待核"
    touched = _fen(q["high"]) == upper
    row.update(
        upper=upper / 100,
        lower=lower / 100,
        limitUp=price == upper,
        limitDown=price == lower,
        broken=touched and price != upper,
        streak=int(price == upper),
    )
    _past(row, bars, previous_day, rate)
    return ""


def _sample(quotes):
    """Caller supplies fresh quotes. Defend against undated, mixed-day and duplicate inputs."""
    by_code = {}
    for q in quotes:
        code, stamp = q.get("code"), q.get("time")
        if not isinstance(code, str) or not _STOCK.fullmatch(code):
            continue
        if not isinstance(stamp, str) or len(stamp) != 19:
            continue
        try:
            tick = datetime.fromisoformat(stamp)
        except ValueError:
            continue
        if (
            tick.isoformat(" ") != stamp
            or not is_session(tick.date())
            or q.get("quality") in (STALE, UNDATED)
            or q.get("suspended")
            or not _positive(q.get("volume"))
            or not _fen(q.get("prev"))
            or not _fen(q.get("price"))
        ):
            continue
        if code not in by_code or stamp >= by_code[code]["time"]:
            by_code[code] = q
    day = max((q["time"][:10] for q in by_code.values()), default="")
    return day, [q for q in by_code.values() if q["time"][:10] == day]


def _ratio(n, d):
    return 100 * n / d if d else None


def _strength(rows):
    # Map each return between -5% and +5% linearly to 0..100. Cap outliers before averaging.
    if not rows:
        return None
    return fsum(max(0, min(100, 50 + 10 * r["change"])) for r in rows) / len(rows)


def _score(rows, up, flat, upper, lower, touched, yesterday):
    factors = [
        ("涨跌广度", 50, _ratio(up + flat / 2, len(rows))),
        ("涨幅强度", 30, _strength(rows)),
        ("涨停占比", 10, _ratio(upper, upper + lower)),
        ("封板率", 5, _ratio(upper, touched)),
        ("昨板强度", 5, _strength(yesterday)),
    ]
    weight = sum(w for _, w, value in factors if value is not None)
    total = fsum(w * value for _, w, value in factors if value is not None)
    score = floor(total / weight + 0.5) if weight else None
    return score, [dict(name=k, weight=w, value=v) for k, w, v in factors]


def summarize(quotes, history):
    """Summarize one local Shanghai/Shenzhen A-share snapshot. No coverage extrapolation.

    'history(code)' returns recent, ascending unadjusted daily bars. Times are CST,
    amounts in RMB, rates in percent. 'None' means unavailable, distinct from zero.
    """
    day, sample = _sample(quotes)
    previous_day = _previous(day) if day else ""
    rows = []
    for q in sample:
        prev, price = _fen(q["prev"]), _fen(q["price"])
        row = dict(
            code=q["code"],
            name=str(q.get("name") or ""),
            source=str(q.get("source") or "来源未知"),
            time=q["time"][11:],
            price=q["price"],
            change=100 * (price - prev) / prev,
            amount=_positive(q.get("amount")),
            high=_positive(q.get("high")),
            upper=None,
            lower=None,
            limitUp=None,
            limitDown=None,
            broken=None,
            streak=None,
            floor=False,
            yesterday=None,
        )
        row["exclude"] = _estimate(q, row, previous_day, history)
        rows.append(row)

    rows.sort(key=lambda r: (-r["change"], r["code"]))
    up = sum(r["change"] > 0 for r in rows)
    down = sum(r["change"] < 0 for r in rows)
    flat = len(rows) - up - down
    valid = [r for r in rows if not r["exclude"]]
    upper = sum(r["limitUp"] for r in valid)
    lower = sum(r["limitDown"] for r in valid)
    broken = sum(r["broken"] for r in valid)
    touched = upper + broken
    checked = sum(r["yesterday"] is not None for r in rows)
    yesterday = [r for r in rows if r["yesterday"]]
    amounts = [r["amount"] for r in rows if r["amount"] is not None]
    score, parts = _score(rows, up, flat, upper, lower, touched, yesterday)

    return dict(
        date=day,
        count=len(rows),
        skipped=len(quotes) - len(rows),
        calendarVerified=bool(
            day and verified(date.fromisoformat(day)) and verified(date.fromisoformat(previous_day))
        ),
        sources=dict(Counter(r["source"] for r in rows)),
        up=up,
        flat=flat,
        down=down,
        amount=fsum(amounts) if amounts else None,
        amountCount=len(amounts),
        limitCount=len(valid),
        limitUp=upper if valid else None,
        limitDown=lower if valid else None,
        broken=broken if valid else None,
        touched=touched if valid else None,
        breakRate=_ratio(broken, touched),
        height=max((r["streak"] for r in valid), default=None),
        heightFloor=any(r["floor"] for r in valid),
        yesterday=dict(
            date=previous_day,
            checked=checked,
            count=len(yesterday) if checked else None,
            average=fsum(r["change"] for r in yesterday) / len(yesterday) if yesterday else None,
            up=sum(r["change"] > 0 for r in yesterday) if yesterday else None,
        ),
        score=score,
        parts=parts,
        rows=rows,
    )


def breadth(quotes):
    stocks = [
        q
        for q in quotes
        if q.get("quality") not in (STALE, UNDATED)
        and q.get("prev", 0) > 0
        and q.get("volume", 0) > 0
        and len(q["code"]) == 6
    ]
    groups = defaultdict(list)
    ups = downs = 0
    for q in stocks:
        pct = 100 * (q["price"] / q["prev"] - 1)
        ups += pct > 0
        downs += pct < 0
        if q.get("sector"):
            groups[q["sector"]].append(pct)
    hot = sorted(
        (dict(name=k, pct=round(sum(v) / len(v), 2), count=len(v)) for k, v in groups.items()),
        key=lambda r: (-r["pct"], r["name"]),
    )
    ratio = 100 * ups / len(stocks) if stocks else None
    state = (
        "样本不足" if len(stocks) < 5 else "偏强" if ratio >= 60 else "偏弱" if ratio <= 40 else "分化"
    )
    return dict(total=len(stocks), up=ups, down=downs, ratio=ratio, state=state, hot=hot[:4])
