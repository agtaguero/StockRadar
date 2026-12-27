"""Price ticks, daily bands and instrument names shared across market and trading logic."""

from datetime import date
from functools import lru_cache
from math import isfinite
from unicodedata import normalize

from radar.base.sessions import previous_session


def positive(value):
    if not isinstance(value, (float, int)) or isinstance(value, bool):
        return None
    return value if 0 < value <= 1e16 and isfinite(value) else None


def price_fen(value):
    """Quotes must be on the RMB 0.01 tick. Tolerate only float representation noise."""
    if not positive(value):
        return None
    exact = value * 100
    cents = round(exact)
    return cents if cents > 0 and abs(cents - exact) < 1e-6 else None


def bounds(prev, rate):
    # Round half up on the final price, not on the move (especially for the lower band).
    upper = max(prev + 1, (prev * (100 + rate) + 50) // 100)
    lower = min(prev - 1, (prev * (100 - rate) + 50) // 100)
    return upper, lower


def valid_range(bar, close, upper, lower):
    low, high = price_fen(bar.get("low")), price_fen(bar.get("high"))
    opening = price_fen(bar.get("open"))
    return low and high and opening and lower <= low <= close <= high <= upper and low <= opening <= high


def name_warning(name):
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
def previous_session_iso(day):
    return previous_session(date.fromisoformat(day)).isoformat()
