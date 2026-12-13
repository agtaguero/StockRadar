"""按联合回测的逐股判定序列，区分全股、部分与无覆盖的交易日。"""

from itertools import groupby


def _runs(daily, test):
    # daily 含区间内全部交易日。周末和休市不打断连续性，缺项交易日必须保留。
    return [list(rows) for accepted, rows in groupby(daily, key=test) if accepted]


def _span(rows):
    return dict(start=rows[0]["date"], end=rows[-1]["date"], days=len(rows))


def _longest(runs):
    if not runs:
        return None
    return _span(max(runs, key=lambda rows: (len(rows), rows[-1]["date"])))


def summarize(params, info, coverage, days, states):
    """未入选和入选都能判定，只有缺项 X 不计入覆盖。"""
    codes = params["codes"]
    total = len(codes)
    daily, first_missing = [], {}
    for day, flags in zip(days, zip(*states, strict=True), strict=True):
        missing = flags.count("X")
        if missing:
            first_missing[day] = codes[flags.index("X")]
        daily.append(dict(date=day, available=total - missing, total=total))
    usable = _runs(daily, lambda row: row["available"] > 0)
    full = _runs(daily, lambda row: row["available"] == total)
    full_days = sum(map(len, full))
    usable_days = sum(map(len, usable))
    longest = _longest(full)
    suggested = longest if longest and longest["days"] >= 2 else None
    gaps = [
        dict(
            _span(rows),
            code=first_missing[rows[0]["date"]],
            missing=sum(total - row["available"] for row in rows),
        )
        for rows in _runs(daily, lambda row: row["available"] < total)
    ]
    if not usable:
        message = "没有可判定的联合样本，请核对日线预热、条件缺项和首次采集时间。"
    elif not suggested:
        message = "没有连续两个交易日能判定全部股票，暂时无法建议完整覆盖区间。"
    elif gaps:
        message = "建议取全部股票均可判定的最长连续区间，等长时取最近一段。"
    else:
        message = "所选区间每天均可判定全部股票。覆盖完整不保证满足条件或成交。"
    return dict(
        params=params,
        info=info,
        coverage=coverage,
        daily=daily,
        first=usable[0][0]["date"] if usable else "",
        last=usable[-1][-1]["date"] if usable else "",
        fullDays=full_days,
        partialDays=usable_days - full_days,
        emptyDays=len(days) - usable_days,
        longestFull=longest,
        longestAny=_longest(usable),
        suggested=suggested,
        gaps=gaps,
        message=message,
    )
