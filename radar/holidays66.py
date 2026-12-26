"""Local annual holiday period validation. No I/O or authority to verify an exchange notice."""

import re
from datetime import date, timedelta

_DAY = timedelta(days=1)
_NAMES = ["元旦", "春节", "清明节", "劳动节", "端午节"]
_MONTHS = {
    "元旦": (1,),
    "春节": (1, 2),
    "清明节": (4,),
    "劳动节": (4, 5),
    "端午节": (5, 6),
    "中秋节": (9, 10),
    "国庆节": (9, 10),
    "国庆节、中秋节": (9, 10),
    "中秋节、国庆节": (9, 10),
}
_WEEK = "一二三四五六日"
_ENTRY = re.compile(
    r"(?:(\d{4})-)?(\d{1,2})[-/](\d{1,2})(?:\s*(?:星期|周)([一二三四五六日]))?", re.ASCII
)
LABEL = "手动录入，未经官网核验"


def weekday(day):
    return "星期" + _WEEK[day.weekday()]


def _next(end):
    after = end + _DAY
    while after.weekday() >= 5:
        after += _DAY
    return after


def validate(year, records):
    """Common invariants for dated periods from the SSE parser and the offline editor."""
    names = [r[0] for r in records]
    if names[:5] != _NAMES or names[5:] not in (
        ["中秋节", "国庆节"],
        ["国庆节、中秋节"],
        ["中秋节、国庆节"],
    ):
        raise ValueError("请按顺序录入所有节日。中秋节与国庆节可合并。")
    previous = date(year, 1, 1) - _DAY
    ranges = []
    for name, start, end, resume in records:
        if start.year != year:
            # The official New Year interval can include the preceding weekend.
            if name != "元旦" or not 0 < (date(year, 1, 1) - start).days <= 2:
                raise ValueError(f"{name} 不在目标年份")
            while start.year != year:
                if start.weekday() < 5:
                    raise ValueError("元旦前跨年部分只能包含周末")
                start += _DAY
        if previous >= start or start > end or end.year != year or (end - start).days > 11:
            raise ValueError(f"{name} 日期顺序有误、与前段重叠或超过 12 天")
        if start.month not in _MONTHS[name]:
            raise ValueError(f"{name} 起始月份有误")
        for festival, month in (("元旦", 1), ("劳动节", 5), ("国庆节", 10)):
            if festival in name and not start <= date(year, month, 1) <= end:
                raise ValueError(f"{festival} 应包含 {month} 月 1 日")
        if resume != _next(end):
            raise ValueError(f"{name} 复市日与休市区间不符")
        ranges.append((name, start.strftime("%m-%d"), end.strftime("%m-%d")))
        previous = end
    return tuple(ranges)


def _input(year, text, name):
    match = _ENTRY.fullmatch(text.strip()) if isinstance(text, str) and len(text) <= 24 else None
    if not match:
        raise ValueError(f"{name} 请按 月-日 填写，可附星期")
    y, m, d, day = match.groups()
    try:
        result = date(int(y) if y else year, int(m), int(d))
    except ValueError:
        raise ValueError(f"{name} 日期不存在") from None
    if day and _WEEK[result.weekday()] != day:
        raise ValueError(f"{name} 星期不符，请核对日期")
    return result


def parse(year, rows):
    if not isinstance(rows, list) or len(rows) not in (6, 7):
        raise ValueError("请逐段录入全年节日")
    records = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"name", "start", "end"}:
            raise ValueError("请填写节日名称、开始日和结束日")
        name = row["name"]
        if type(name) is not str or name not in _MONTHS:
            raise ValueError("节日名称有误")
        first = _input(year, row["start"], name)
        last = _input(year, row["end"], name)
        if last.year != year:
            raise ValueError(f"{name} 结束日不在目标年份")
        records.append((name, first, last, _next(last)))
    return validate(year, records)


def rows(periods):
    return [dict(name=n, start=a, end=b) for n, a, b in periods]


def preview(year, periods):
    def label(d):
        return d.strftime("%m-%d ") + weekday(d)

    result = []
    for name, first, last in periods:
        start = date.fromisoformat(f"{year}-{first}")
        end = date.fromisoformat(f"{year}-{last}")
        result.append(dict(name=name, start=label(start), end=label(end), reopen=label(_next(end))))
    return result


def changes(old, new):
    def pairs(periods):
        return {name: start + (" 至 " + end if start != end else "") for name, start, end in periods}

    before, after = pairs(old), pairs(new)
    return [
        f"{name}　手动 {before.get(name, '无单列')}，官方 {after.get(name, '无单列')}"
        for name in dict.fromkeys([*before, *after])
        if before.get(name) != after.get(name)
    ]
