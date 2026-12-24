"""Mainland A-share session dates in Beijing time. See docs/trading.md for notices."""

from datetime import date, timedelta
from functools import lru_cache

from . import history25

# Inclusive ranges from the SSE annual notices. Weekend make-up workdays stay closed.
_RANGES = {
    2024: (
        ("元旦", "01-01", "01-01"),
        ("春节", "02-09", "02-17"),
        ("清明节", "04-04", "04-06"),
        ("劳动节", "05-01", "05-05"),
        ("端午节", "06-10", "06-10"),
        ("中秋节", "09-15", "09-17"),
        ("国庆节", "10-01", "10-07"),
    ),
    2025: (
        ("元旦", "01-01", "01-01"),
        ("春节", "01-28", "02-04"),
        ("清明节", "04-04", "04-06"),
        ("劳动节", "05-01", "05-05"),
        ("端午节", "05-31", "06-02"),
        ("国庆节、中秋节", "10-01", "10-08"),
    ),
    2026: (
        ("元旦", "01-01", "01-03"),
        ("春节", "02-15", "02-23"),
        ("清明节", "04-04", "04-06"),
        ("劳动节", "05-01", "05-05"),
        ("端午节", "06-19", "06-21"),
        ("中秋节", "09-25", "09-27"),
        ("国庆节", "10-01", "10-07"),
    ),
    # Checked 2026-12-24 against press copies of the exchange notice and the State Council
    # schedule. docs/trading.md records the sources and the pending check of the original.
    2027: (
        ("元旦", "01-01", "01-03"),
        ("春节", "02-05", "02-13"),
        ("清明节", "04-03", "04-05"),
        ("劳动节", "05-01", "05-05"),
        ("端午节", "06-09", "06-09"),
        ("中秋节", "09-15", "09-15"),
        ("国庆节", "10-01", "10-07"),
    ),
}
_DAY = timedelta(days=1)


def _holidays(years):
    holidays = {}
    for year, ranges in years.items():
        for name, start, end in ranges:
            first = date.fromisoformat(f"{year}-{start}")
            last = date.fromisoformat(f"{year}-{end}")
            for day in range(first.toordinal(), last.toordinal() + 1):
                holidays[day] = name
    return holidays


class _Calendar:
    """A reader always sees an entire schedule, including its own adjacency cache."""

    def __init__(self, extensions):
        self.years = {**_RANGES, **extensions}
        self.closed = _holidays(self.years)
        # This inferred historical series can exclude closures, but does not
        # qualify a date as verified for trading-day notifications.
        for text in history25.CLOSED:
            d = date.fromisoformat(text)
            if d.year not in self.years:
                self.closed[d.toordinal()] = "两市指数无交易"

    def session(self, day):
        return day.weekday() < 5 and day.toordinal() not in self.closed

    @lru_cache(maxsize=2048)
    def adjacent(self, day, step):
        day += step
        while not self.session(day):
            day += step
        return day


_calendar = _Calendar({})
BUILTIN_END = max(_RANGES)


def _install(extensions):
    """Publish validated, consecutive years without invalidating in-flight readers."""
    global _calendar
    if sorted(extensions) != list(range(BUILTIN_END + 1, BUILTIN_END + 1 + len(extensions))):
        raise ValueError("扩展日历年度不连续")
    if _calendar.years != {**_RANGES, **extensions}:
        _calendar = _Calendar(extensions)
        _Calendar.adjacent.cache_clear()


def verified(day: date) -> bool:
    """Whether we have an exchange holiday schedule for this year."""
    return day.year in _calendar.years


def is_session(day: date) -> bool:
    """Fall back to a weekday estimate outside the verified years."""
    return _calendar.session(day)


def automatic(day: date) -> bool:
    """Only an exchange-confirmed calendar can start live automatic jobs."""
    current = _calendar
    return day.year in current.years and current.session(day)


def previous_session(day: date) -> date:
    """Most recent session strictly before day."""
    return _calendar.adjacent(day, -_DAY)


def next_session(day: date) -> date:
    """Earliest session strictly after day."""
    return _calendar.adjacent(day, _DAY)


def describe(day: date) -> dict:
    current = _calendar
    previous, following = current.adjacent(day, -_DAY), current.adjacent(day, _DAY)
    holiday = current.closed.get(day.toordinal())
    label = "交易日" if current.session(day) else f"{holiday or '周末'}休市"
    if day.year not in current.years:
        label += "（据两市历史指数推算）" if day.year in history25.YEARS else "（仅按周一至周五推算）"
    notice = ""
    if day.year not in current.years:
        notice = "本年度日历未核验，自动监测与积累暂停。请核验后续年度。"
    elif day.month == 12 and day.year + 1 not in current.years:
        notice = f"日历已核验至 {day.year} 年。请在交易所发布安排后核验 {day.year + 1} 年。"
    return dict(
        notice=notice,
        date=day.isoformat(),
        session=current.session(day),
        verified=day.year in current.years,
        label=label,
        previous=previous.isoformat(),
        next=following.isoformat(),
        previousVerified=previous.year in current.years,
        nextVerified=following.year in current.years,
        coverage=f"{min(current.years)}–{max(current.years)}",
    )
