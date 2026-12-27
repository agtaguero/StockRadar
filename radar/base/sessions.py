"""Mainland A-share session dates in Beijing time. See docs/trading.md for notices."""

from datetime import date, timedelta
from functools import lru_cache

from radar.base import historical_closures
from radar.base import holidays as holiday_calendar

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

    def __init__(self, extensions, manual=None):
        self.years = {**_RANGES, **extensions}
        self.manual = dict(manual or {})
        self.official = frozenset(self.years) - self.manual.keys()
        self.closed = _holidays(self.years)
        # This inferred historical series can exclude closures, but does not
        # qualify a date as verified for trading-day notifications.
        for text in historical_closures.CLOSED:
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


def _install(extensions, manual=None):
    """Publish validated, consecutive years without invalidating in-flight readers."""
    global _calendar
    if sorted(extensions) != list(range(BUILTIN_END + 1, BUILTIN_END + 1 + len(extensions))):
        raise ValueError("扩展日历年度不连续")
    manual = manual or {}
    if not manual.keys() <= extensions.keys() or any(
        type(value) is not bool for value in manual.values()
    ):
        raise ValueError("手动日历年度或许可有误")
    if _calendar.years != {**_RANGES, **extensions} or _calendar.manual != manual:
        _calendar = _Calendar(extensions, manual)
        _Calendar.adjacent.cache_clear()


def verified(day: date) -> bool:
    """Whether we have an exchange holiday schedule for this year."""
    return day.year in _calendar.official


def is_session(day: date) -> bool:
    """Local date lookup, including provisional schedules and weekday estimates."""
    return _calendar.session(day)


def automatic(day: date) -> bool:
    """Only an exchange-confirmed calendar can start live automatic jobs."""
    current = _calendar
    return day.year in current.official and current.session(day)


def worker_allowed(day: date) -> bool:
    """Only for already-enabled independent monitoring and archival workers."""
    current = _calendar
    return day.year in current.official or current.manual.get(day.year, False)


def worker_session(day: date) -> bool:
    current = _calendar
    return (day.year in current.official or current.manual.get(day.year, False)) and current.session(day)


def manual(day: date) -> bool:
    return day.year in _calendar.manual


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
        label += (
            "（据两市历史指数推算）"
            if day.year in historical_closures.YEARS
            else "（仅按周一至周五推算）"
        )
    notice = ""
    if day.year in current.manual:
        label += "（" + holiday_calendar.LABEL + "）"
        workers = (
            "已授权的独立监测与积累按录入日期运行。"
            if current.manual[day.year]
            else "独立监测与积累暂停。"
        )
        notice = f"本年日历{holiday_calendar.LABEL}。{workers}请继续核验交易所公告。"
    elif day.year not in current.years:
        notice = "本年度日历未核验，自动监测与积累暂停。请核验后续年度。"
    elif day.month == 12 and day.year + 1 in current.manual:
        notice = f"{day.year + 1} 年日历{holiday_calendar.LABEL}。请继续核验交易所公告。"
    elif day.month == 12 and day.year + 1 not in current.years:
        notice = f"日历已核验至 {day.year} 年。请在交易所发布安排后核验 {day.year + 1} 年。"
    return dict(
        notice=notice,
        date=day.isoformat(),
        session=current.session(day),
        verified=day.year in current.official,
        manual=day.year in current.manual,
        label=label,
        previous=previous.isoformat(),
        next=following.isoformat(),
        previousVerified=previous.year in current.official,
        nextVerified=following.year in current.official,
        previousManual=previous.year in current.manual,
        nextManual=following.year in current.manual,
        coverage=f"{min(current.official)}–{max(current.official)}",
    )
