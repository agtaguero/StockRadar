"""多策略评分内核。实时筛选与按日重算共用相同的规则和风险门槛。"""

from datetime import date
from functools import lru_cache
from math import fsum, isfinite

from radar.base import sessions as trading
from radar.strategy import short_term as short15
from radar.strategy import swing as swing15
from radar.strategy.classic import _day, _excluded, _risk

VERSION = "sr-1.5"
DEFAULT_WEIGHTS = {"技术形态": 28, "量价关系": 22, "趋势强度": 22, "板块强度": 17, "市场情绪": 11}
STRATEGIES = (
    "放量突破",
    "首板突破",
    "强势股回调",
    "缩量洗盘",
    "板块龙头",
    "竞价异动",
    "MA20 回踩",
    "多头排列",
    "平台突破",
    "趋势反转",
    "周线趋势",
    "相对强度",
)


def validated(weights):
    if weights is None:
        return DEFAULT_WEIGHTS.copy()
    if (
        not isinstance(weights, dict)
        or weights.keys() != DEFAULT_WEIGHTS.keys()
        or any(type(v) is not int or v < 0 for v in weights.values())
        or sum(weights.values()) != 100
        or not sum(weights[k] for k in list(DEFAULT_WEIGHTS)[:3])
    ):
        raise ValueError("五项权重须为非负整数，合计 100，前三项至少一项大于 0")
    return {k: weights[k] for k in DEFAULT_WEIGHTS}


@lru_cache(maxsize=1024)
def _dates(end):
    d = date.fromisoformat(end)
    if not trading.is_session(d):
        return ()
    days = [end]
    for _ in range(59):
        d = trading.previous_session(d)
        days.append(d.isoformat())
    return tuple(reversed(days))


def _window(q, bars):
    stamp = q.get("time") or ""
    day = stamp[:10]
    if not day or _excluded(q) or q.get("suspended"):
        return [], "行情无日期、停牌或特殊处理股票"
    window = [b for b in bars if b.get("date", "") < day][-59:]
    if len(window) != 59:
        return [], "缺少截至报价日的 60 根日线"
    try:
        if tuple(b["date"] for b in window) + (day,) != _dates(day):
            return [], "近 60 个交易日日线不连续，请检查停牌或缺口"
    except (KeyError, ValueError):
        return [], "日线日期无效"
    window.append(dict(q, date=day, close=q.get("price"), finalized=stamp[11:16] >= "15:00"))
    result = []
    for b in window:
        d = _day(b)
        if not d or b.get("suspended") or (d.date < day and not b.get("finalized", True)):
            return [], "日线无效或此前日线尚未确认"
        result.append(
            dict(
                {k: b[k] for k in ("prev", "name") if k in b},
                date=d.date,
                open=float(b["open"]),
                high=d.high,
                low=d.low,
                close=d.close,
                volume=d.volume,
                amount=d.amount,
                finalized=b.get("finalized", True),
            )
        )
    return result, ""


def _features(bars, change):
    def ma(n, end=0):
        return round(fsum(b["close"] for b in bars[end - n : end or None]) / n, 8)

    p = bars[-1]["close"]
    m5, m20, m60 = ma(5), ma(20), ma(60)
    rising = m20 > ma(20, -5)
    trends = (
        30 * (p > m5) + 30 * (m5 > m20) + 20 * rising + 20 * (m20 > m60),
        15 * (p > m5) + 25 * (m5 > m20) + 30 * rising + 30 * (m20 > m60),
    )
    atr = (
        fsum(
            max(b["high"], a["close"]) - min(b["low"], a["close"])
            for a, b in zip(bars[-15:-1], bars[-14:])
        )
        / 14
    )
    vol = bars[-1]["volume"] * 5 / fsum(b["volume"] for b in bars[-6:-1])
    amount = fsum(b["amount"] for b in bars[-6:-1]) / 5
    risk, risks = _risk(change, round((p / m20 - 1) * 100, 6), vol, amount, round(atr / p * 100, 6))
    atr = max(atr, 0.02)
    levels = [m5, m20, min(b["low"] for b in bars[-11:-1])]
    support = round(max(0.01, max((x for x in levels if round(x, 2) < p), default=p - atr)), 2)
    peaks = [max(b["high"] for b in bars[-n - 1 : -1]) for n in (20, 59)]
    above = [x for x in peaks if round(x, 2) > p]
    resistance = round(min(above) if above else p + atr, 2)
    source = "上方最近的前 20 日或 59 日高点" if above else "无更高前高，以现价加 1 倍 ATR14 估算"
    return trends, atr, risk, risks, support, resistance, source


def evaluate(q, bars, ctx, weights=None):
    weights = validated(weights)
    window, problem = _window(q, bars)
    price, prev = q.get("price"), q.get("prev")
    change = (
        round((price / prev - 1) * 100, 6)
        if all(type(x) in (float, int) and isfinite(x) and x > 0 for x in (price, prev))
        else None
    )
    rules = short15.evaluate(q, window, ctx)
    if not problem and not any(r["available"] for r in rules):
        # 昨收、涨跌停等行情校验同时适用于波段。
        problem = rules[0]["missing"]
    if change is None:
        problem = "缺少有效现价或昨收"
    rules += swing15.evaluate(q, window if not problem else [], ctx)
    if not problem:
        trends, atr, risk, flags, support, resistance, source = _features(window, change)
    common = dict(
        code=q["code"],
        name=q.get("name", ""),
        price=price,
        change=change,
        time=q.get("time", ""),
        weights=weights,
        picked=False,
        threshold=75,
        sector=ctx.get("sector") or q.get("sector", ""),
        sectorCount=ctx.get("sectorCount", 0),
        sectorRank=ctx.get("sectorRank"),
        sectorChange=ctx.get("sectorChange"),
        moodCount=ctx.get("moodCount", 0),
        benchmark20=ctx.get("benchmark20"),
    )
    result = []
    for i, rule in enumerate(rules):
        group = i // 6
        row = dict(
            common,
            style=("短线", "波段")[group],
            strategy=rule["strategy"],
            trigger=rule["trigger"],
            matched=False,
            score=None,
            available=False,
            status="数据不足",
            risk="—",
            coverage=0,
            parts=dict.fromkeys(weights),
            missing=problem or rule["missing"],
            reasons=[],
            risks=[],
            support=None,
            resistance=None,
            stop=None,
            zoneLow=None,
            zoneHigh=None,
            rr=None,
            ratioSource="",
        )
        result.append(row)
        if problem or not rule["available"]:
            continue
        parts = dict(
            zip(
                weights,
                (
                    rule["technical"],
                    rule["volumeScore"],
                    trends[group],
                    ctx.get("sectorScore"),
                    ctx.get("moodScore"),
                ),
            )
        )
        coverage = sum(w for k, w in weights.items() if parts[k] is not None)
        score = (sum(w * (parts[k] or 0) for k, w in weights.items()) + coverage // 2) // coverage
        risks = flags + rule["risks"]
        stop, anchor = rule["stop"], rule["anchor"]
        rr = None
        grade = risk
        if price <= stop:
            grade = "高"
            risks.insert(0, "现价不高于该形态的失效参考")
        elif resistance > price:
            rr = round((resistance - price) / (price - stop), 2)
            if rr < 1:
                risks.append("至上方参考位的空间小于至失效参考的距离")
        if window[-1]["finalized"] is False:
            risks.append("盘中量价尚未收定，收盘后需重新核对")
        if grade == "高":
            status = "风险升高"
        elif rule["matched"] and score >= 75:
            status = "条件满足"
        elif score >= 60:
            status = "等待确认"
        else:
            status = "持续观察"
        width = min(0.25 * atr, 0.02 * anchor)
        row.update(
            available=True,
            matched=rule["matched"],
            score=score,
            status=status,
            risk=grade,
            parts=parts,
            coverage=coverage,
            reasons=rule["reasons"],
            risks=risks,
            support=support,
            resistance=resistance,
            stop=stop,
            zoneLow=round(max(0.01, anchor - width), 2),
            zoneHigh=round(anchor + width, 2),
            rr=rr,
            ratioSource=source,
        )
    return result
