"""V1.5 波段规则。输入为内核校验、合并快照后的升序日线，口径见 docs/ref-strategy.md#swing15。"""

from datetime import date, timedelta
from functools import lru_cache
from math import fsum, isfinite

from radar.base.sessions import previous_session

_TRIGGERS = {
    "MA20 回踩": (
        "MA20 高于 MA60 和 5 日前，近 3 日回撤≥1%、距线≤2%、量≤前 5 日均量，"
        "现价在线上 0～4% 且上涨、居上半区"
    ),
    "多头排列": "现价>MA5>MA10>MA20>MA60，MA20 高于 5 日前，近 5 日均量≥此前 20 日的 0.8 倍",
    "平台突破": "前 20 日高低差≤低点的 10%，现价突破平台顶、居日内上半区，当日量≥前 20 日均量的 1.5 倍",
    "趋势反转": "5 日前 MA5 低于 MA20 至少 2%，今日 MA5 上行且股价上涨并上穿 MA20，量≥前 5 日均量的 1.1 倍",
    "周线趋势": "最近完整周收盘价>5 周线>10 周线，5 周线上行，该周日均量≥此前 5 周日均量的 0.8 倍",
    "相对强度": "20 日涨幅为正且领先沪深300 至少 3 个百分点，现价>MA20，近 5 日均量≥此前 20 日的 0.8 倍",
}


def _pending(name, missing):
    return dict(
        strategy=name,
        technical=None,
        volumeScore=None,
        matched=False,
        available=False,
        trigger=_TRIGGERS[name],
        reasons=[],
        risks=[],
        anchor=None,
        stop=None,
        missing=missing,
    )


def _signal(name, technical, volume, matched, reasons, risks, anchor, stop):
    anchor = round(anchor, 2)
    return dict(
        strategy=name,
        technical=technical,
        volumeScore=volume,
        matched=matched,
        available=True,
        trigger=_TRIGGERS[name],
        reasons=reasons,
        risks=risks,
        anchor=anchor,
        stop=max(0.01, round(min(anchor - 0.01, stop), 2)),
        missing="",
    )


def _pct(value, base):
    return round((value / base - 1) * 100, 6)


def _mean(values):
    return round(fsum(values) / len(values), 8)


def _volume_score(ratio):
    """正常量能在 1 倍时得 75 分，达到 1.5 倍得满分。"""
    return min(100, round(75 * min(1, ratio) + 50 * max(0, ratio - 1)))


def _pullback_volume(ratio):
    for maximum, score in ((0.8, 100), (1, 85), (1.2, 65), (1.5, 40)):
        if ratio <= maximum:
            return score
    return 10


@lru_cache(maxsize=512)
def _calendar(day, closed):
    """只缓存市场日历，预计算 20 日前的基准日和最近 10 个完整交易周。"""
    start = day
    for _ in range(20):
        start = previous_session(start)
    monday = day - timedelta(days=day.weekday())
    week_end = previous_session(monday + timedelta(days=7))
    if week_end > day or not closed:
        week_end = previous_session(monday)
    weeks = []
    while len(weeks) < 10:
        monday = week_end - timedelta(days=week_end.weekday())
        dates = []
        while week_end >= monday:
            dates.append(week_end.isoformat())
            week_end = previous_session(week_end)
        weeks.append(tuple(dates))
    return start.isoformat(), tuple(weeks)


def _weekly(bars, weeks):
    by_date = {bar["date"]: bar for bar in bars if bar.get("finalized", True)}
    # 每周末和整周均按交易所日历检查，不能拿停牌前一日代替周末收盘。
    for week in weeks:
        for day in week:
            if day not in by_date:
                return _pending("周线趋势", f"最近 10 个已完成交易周缺少 {day} 的确认日线")
    closes = [by_date[week[0]]["close"] for week in weeks]
    price = closes[0]
    ma5, ma10, old5 = _mean(closes[:5]), _mean(closes), _mean(closes[1:6])
    recent = _mean([by_date[d]["volume"] for d in weeks[0]])
    prior = _mean([by_date[d]["volume"] for week in weeks[1:6] for d in week])
    ratio = recent / prior
    slope = _pct(ma5, old5)
    score = 25 * (price > ma5) + 30 * (ma5 > ma10) + 20 * (ma5 > old5) + 10 * (price > closes[1])
    score += min(15, max(0, round(5 * slope)))
    matched = price > ma5 > ma10 and ma5 > old5 and ratio >= 0.8
    risks = []
    if price <= ma5 or ma5 <= ma10 or ma5 <= old5:
        risks.append("已完成周线未形成上升排列")
    if ratio < 0.8:
        risks.append("最新完整周的日均量不足此前 5 周的 0.8 倍")
    return _signal(
        "周线趋势",
        score,
        _volume_score(ratio),
        matched,
        [
            f"{weeks[0][0]} 周收盘 {price:.2f} 元，前周 {closes[1]:.2f} 元",
            f"5 周线 {ma5:.2f} 元，较前周 {slope:+.2f}%，10 周线 {ma10:.2f} 元",
            f"该周共 {len(weeks[0])} 个交易日，日均量为此前 5 周的 {ratio:.2f} 倍",
        ],
        risks,
        ma5,
        min(ma5, ma10) * 0.98,
    )


def _relative(bars, benchmark, start_day, ma20, rising, ratio):
    if type(benchmark) not in (int, float) or not isfinite(benchmark):
        return _pending("相对强度", f"缺少截至 {bars[-1]['date']} 的沪深300 同期 20 日涨幅")
    if bars[-21]["date"] != start_day:
        return _pending("相对强度", f"个股 20 日前的基准日与沪深300 未对齐，需从 {start_day} 起算")
    price = bars[-1]["close"]
    gain = _pct(price, bars[-21]["close"])
    lead = round(gain - benchmark, 6)
    score = min(60, max(0, round(28 + 2.5 * lead))) + 15 * (gain > 0) + 15 * (price > ma20) + 10 * rising
    matched = lead >= 3 and gain > 0 and price > ma20 and ratio >= 0.8
    risks = []
    if lead < 3:
        risks.append("20 日超额涨幅不足 3 个百分点")
    if gain <= 0 or price <= ma20:
        risks.append("个股 20 日涨幅非正或现价未站上 MA20")
    if ratio < 0.8:
        risks.append("近 5 日均量不足此前 20 日的 0.8 倍")
    return _signal(
        "相对强度",
        score,
        _volume_score(ratio),
        matched,
        [
            f"从 {start_day} 收盘起，个股 20 日 {gain:+.2f}%，沪深300 {benchmark:+.2f}%",
            f"超额涨幅 {lead:+.2f} 个百分点，现价 {price:.2f} 元",
            f"MA20 {ma20:.2f} 元，较 5 日前{'上行' if rising else '未上行'}",
            f"近 5 日均量为此前 20 日的 {ratio:.2f} 倍",
        ],
        risks,
        ma20,
        ma20 * 0.98,
    )


def evaluate(q: dict, bars: list[dict], ctx: dict) -> list[dict]:
    """对同一行情截面返回固定顺序的六条波段记录，缺失项不补分、不移位。"""
    stamp = str(q.get("time") or "")
    if bars and stamp and bars[-1]["date"] > stamp[:10]:
        bars = [bar for bar in bars if bar["date"] <= stamp[:10]]
    if len(bars) < 60 or (stamp and bars[-1]["date"] != stamp[:10]):
        return [_pending(name, "缺少截至报价日的 60 根日线") for name in _TRIGGERS]
    bars = bars[-60:]
    today = bars[-1]
    prices = [b["close"] for b in bars]
    volumes = [b["volume"] for b in bars]

    def ma(n, ago=0):
        return _mean(prices[-n - ago : -ago or None])

    def vol(n, ago=0):
        return volumes[-1 - ago] * n / fsum(volumes[-n - ago - 1 : -ago - 1])

    price = prices[-1]
    ma5, ma10, ma20, ma60 = (ma(n) for n in (5, 10, 20, 60))
    old20 = ma(20, 5)
    rising = ma20 > old20
    change = _pct(price, q.get("prev") or prices[-2])
    extension = _pct(price, ma20)
    span = today["high"] - today["low"]
    position = round((price - today["low"]) / span, 8) if span else 0.5
    recent_volume = fsum(volumes[-5:]) * 4 / fsum(volumes[-25:-5])
    results = []

    # 沿用原有回踩判定，每天与当时的均线比较，取有符号偏离最小、并列最早的一天。
    depth, pivot = min((_pct(bars[i]["low"], ma(20, -i - 1)), i) for i in (-3, -2, -1))
    low = bars[pivot]["low"]
    retreat = -_pct(low, max(b["high"] for b in bars[pivot - 5 : pivot]))
    pull_vol = vol(5, -pivot - 1)
    in_range = 0 <= extension <= 4
    score = (
        15 * (ma20 > ma60)
        + 15 * rising
        + max(0, 25 - round(5 * abs(depth)))
        + 10 * (retreat >= 1)
        + 15 * in_range
        + 10 * (change > 0)
        + round(10 * position)
    )
    matched = (
        ma20 > ma60
        and rising
        and abs(depth) <= 2
        and retreat >= 1
        and in_range
        and pull_vol <= 1
        and change > 0
        and position >= 0.5
    )
    risks = []
    if ma20 <= ma60 or not rising:
        risks.append("MA20 尚未高于 MA60 并上行")
    if depth < -2 or extension < 0:
        risks.append("回踩过深或现价仍在线下")
    elif extension > 4:
        risks.append("现价高出 MA20 超过 4%，远离回踩区域")
    if pull_vol > 1:
        risks.append("回踩量超过此前 5 日均量，抛压可能仍在")
    results.append(
        _signal(
            "MA20 回踩",
            score,
            _pullback_volume(pull_vol),
            matched,
            [
                f"MA20 {ma20:.2f} 元，5 日前 {old20:.2f} 元，MA60 {ma60:.2f} 元",
                f"{bars[pivot]['date']} 低点 {low:.2f} 元，较前 5 日高点 {-retreat:+.2f}%，距当日 MA20 {depth:+.2f}%",
                f"回踩日成交量为此前 5 日均量的 {pull_vol:.2f} 倍",
                f"现价偏离 MA20 {extension:+.2f}%，当日 {change:+.2f}%，区间位置 {position:.0%}",
            ],
            risks,
            ma20,
            min(ma20, low) * 0.98,
        )
    )

    aligned = price > ma5 > ma10 > ma20 > ma60
    score = 15 * sum((price > ma5, ma5 > ma10, ma10 > ma20, ma20 > ma60)) + 20 * rising
    score += max(0, 20 - round(2 * abs(extension - 3)))
    risks = []
    if not aligned or not rising:
        risks.append("多头排列不完整或 MA20 未上行")
    if recent_volume < 0.8:
        risks.append("近 5 日均量不足此前 20 日的 0.8 倍")
    matched = aligned and rising and recent_volume >= 0.8
    results.append(
        _signal(
            "多头排列",
            score,
            _volume_score(recent_volume),
            matched,
            [
                f"现价 {price:.2f} 元，MA5 {ma5:.2f} 元，MA10 {ma10:.2f} 元",
                f"MA20 {ma20:.2f} 元，5 日前 {old20:.2f} 元，MA60 {ma60:.2f} 元",
                f"现价偏离 MA20 {extension:+.2f}%，近 5 日均量为此前 20 日的 {recent_volume:.2f} 倍",
            ],
            risks,
            ma10,
            min(ma10, ma20) * 0.98,
        )
    )

    platform = bars[-21:-1]
    top, bottom = max(b["high"] for b in platform), min(b["low"] for b in platform)
    width, gap, expansion = _pct(top, bottom), _pct(price, top), vol(20)
    breakout = 40 - round(2 * max(0, gap - 1)) if price > top else 25 + round(4 * gap)
    score = max(0, breakout) + max(0, 40 - round(2 * max(0, width - 4))) + round(20 * position)
    risks = []
    if width > 10:
        risks.append("前 20 日高低差超过低点的 10%，平台过宽")
    if expansion < 1.5 or position < 0.5:
        risks.append("量能或区间位置未确认，需防冲高回落")
    matched = width <= 10 and price > top and expansion >= 1.5 and position >= 0.5
    results.append(
        _signal(
            "平台突破",
            score,
            _volume_score(expansion),
            matched,
            [
                f"前 20 日平台 {bottom:.2f}～{top:.2f} 元，高低差占低点 {width:.2f}%",
                f"现价 {price:.2f} 元，距平台顶 {gap:+.2f}%，区间位置 {position:.0%}",
                f"当日成交量为前 20 日均量的 {expansion:.2f} 倍",
            ],
            risks,
            top,
            top * 0.97,
        )
    )

    previous5, previous20 = ma(5, 1), ma(20, 1)
    weakness = _pct(ma(5, 5), old20)
    recovery_volume = vol(5)
    crossed = prices[-2] <= previous20 and price > ma20
    score = (
        25 * (weakness <= -2)
        + 20 * (prices[-2] <= previous20)
        + 20 * (price > ma20)
        + 20 * (ma5 > previous5)
        + 10 * (price > ma5)
        + 5 * (change > 0)
    )
    matched = weakness <= -2 and crossed and change > 0 and ma5 > previous5 and recovery_volume >= 1.1
    risks = []
    if not rising:
        risks.append("MA20 尚未上行，短期反弹可能回落")
    if not crossed or change <= 0 or ma5 <= previous5:
        risks.append("未同时出现股价上涨上穿 MA20 与 MA5 上行")
    if recovery_volume < 1.1:
        risks.append("成交量不足前 5 日均量的 1.1 倍")
    results.append(
        _signal(
            "趋势反转",
            score,
            _volume_score(recovery_volume),
            matched,
            [
                f"5 日前 MA5 相对当时 MA20 {weakness:+.2f}%",
                f"前收 {prices[-2]:.2f} 元，昨日 MA20 {previous20:.2f} 元",
                f"现价 {price:.2f} 元，MA20 {ma20:.2f} 元，MA5 昨日 {previous5:.2f} 元、今日 {ma5:.2f} 元",
                f"当日成交量为前 5 日均量的 {recovery_volume:.2f} 倍",
            ],
            risks,
            ma20,
            ma20 * 0.97,
        )
    )

    closed = today.get("finalized", True) and stamp[11:16] >= "15:00"
    start_day, weeks = _calendar(date.fromisoformat(today["date"]), closed)
    results.append(_weekly(bars, weeks))
    results.append(_relative(bars, ctx.get("benchmark20"), start_day, ma20, rising, recent_volume))
    return results
