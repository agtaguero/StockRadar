"""可解释的 A 股日线筛选及单标的历史信号统计。规则详见 docs/ref-strategy.md#strategy。"""

from dataclasses import dataclass
from math import fsum, isfinite
from unicodedata import normalize

_STYLES = ("短线", "波段")
_HORIZONS = (1, 3, 5, 10, 20)
_WINDOW = 60
_WEIGHTS = {"趋势": 25, "形态": 30, "量能": 20, "强度": 15, "流动性": 10}


@dataclass(frozen=True, slots=True)
class _Day:
    date: str
    high: float
    low: float
    close: float
    volume: float
    amount: float


def _day(bar: dict) -> _Day | None:
    try:
        date = bar["date"]
        opening, high, low, close, volume = (
            float(bar[k]) for k in ("open", "high", "low", "close", "volume")
        )
        amount = float(bar.get("amount") or 0)
        if amount <= 0:
            amount = volume * close
    except (KeyError, ValueError, TypeError, OverflowError):
        return None
    if (
        not isinstance(date, str)
        or not date
        or not all(isfinite(x) and x > 0 for x in (opening, high, low, close, volume, amount))
    ):
        return None
    if not (low <= opening <= high and low <= close <= high):
        return None
    return _Day(date, high, low, close, volume, amount)


def _excluded(quote: dict) -> bool:
    name = normalize("NFKC", str(quote.get("name", ""))).upper()
    return "ST" in name or "退" in name


def _locked(code: str, today: _Day, previous: float) -> bool:
    if today.low != today.high:
        return False
    # 用整数分计算涨跌停，按最小报价单位四舍五入。
    limit = 30 if code.startswith(("4", "8", "92")) else 20 if code.startswith(("30", "68")) else 10
    prev, price = round(previous * 100), round(today.close * 100)
    upper = max(prev + 1, (prev * (100 + limit) + 50) // 100)
    lower = min(prev - 1, (prev * (100 - limit) + 50) // 100)
    return price >= upper or price <= lower


def _levels(days: list[_Day], ma5: float, ma20: float, atr: float, short: bool) -> tuple:
    price = days[-1].close
    levels = [
        ma20,
        min(b.low for b in days[-11:-1]),
        max(b.high for b in days[-21:-1]),
        max(b.high for b in days[:-1]),
    ]
    if short:
        levels.append(ma5)
    atr = max(0.02, atr)
    support = max((p for p in levels if round(p, 2) < price), default=price - atr)
    resistance = min((p for p in levels if round(p, 2) > price), default=price + atr)
    stop = support - atr * (0.5 if short else 1)
    return tuple(round(max(p, 0.01), 2) for p in (support, resistance, stop))


def _risk(change: float, extension: float, vol: float, amount: float, volatility: float) -> tuple:
    high, medium = [], []
    if abs(change) >= 5:
        (high if change >= 7 or change <= -5 else medium).append(f"当日涨跌幅 {change:+.2f}%，波动较大")
    if extension >= 8 or extension <= -4:
        (high if extension >= 12 or extension <= -8 else medium).append(f"偏离 MA20 {extension:+.2f}%")
    if vol >= 3:
        (high if vol >= 4 else medium).append(f"成交量为前 5 日均量的 {vol:.2f} 倍，放量异常")
    if amount < 1e8:
        (high if amount < 3e7 else medium).append(f"前 5 日均成交额 {amount / 1e4:.0f} 万元，流动性偏低")
    if volatility >= 4:
        (high if volatility >= 6 else medium).append(f"14 日平均真实波幅占现价 {volatility:.2f}%")
    return ("高" if high else "中" if medium else "低"), high + medium


def _tier(value: float, tiers: tuple, default: int) -> int:
    """按下限从高到低取第一个达标分数。"""
    return next((points for threshold, points in tiers if value >= threshold), default)


def _evaluate(code: str, window: list[_Day | None], previous: float | None = None) -> list[dict]:
    days = [d for d in window if d is not None]
    if len(days) != _WINDOW:
        return []
    if any(a.date >= b.date for a, b in zip(days, days[1:])):
        return []
    today = days[-1]
    prev = previous or days[-2].close
    if _locked(code, today, prev):
        return []

    def ma(n, end=0):
        return round(fsum(b.close for b in days[end - n : end or None]) / n, 8)

    def volume_ratio(index):
        return days[index].volume * 5 / sum(b.volume for b in days[index - 5 : index])

    price = today.close
    ma5, ma20, ma60 = ma(5), ma(20), ma(60)
    rising = ma20 > ma(20, -5)
    high20 = max(b.high for b in days[-21:-1])
    gap = round((price / high20 - 1) * 100, 6)
    extension = round((price / ma20 - 1) * 100, 6)
    change = round((price / prev - 1) * 100, 6)
    vol = volume_ratio(-1)
    amount = sum(b.amount for b in days[-6:-1]) / 5
    span = today.high - today.low
    position = round((price - today.low) / span, 8) if span else 0.5
    atr = sum(max(b.high, a.close) - min(b.low, a.close) for a, b in zip(days[-15:-1], days[-14:])) / 14
    risk, risks = _risk(change, extension, vol, amount, round(atr / price * 100, 6))
    liquidity = _tier(amount, ((5e8, 100), (1e8, 85), (5e7, 65), (3e7, 40)), 10)
    results = []

    def add(style, name, trend, shape, volume, strength, confirmed, reasons):
        parts = {"趋势": trend, "形态": shape, "量能": volume, "强度": strength, "流动性": liquidity}
        score = (sum(parts[k] * w for k, w in _WEIGHTS.items()) + 50) // 100
        if risk == "高":
            status = "风险升高"
        elif confirmed and score >= 75:
            status = "条件满足"
        elif score >= 60:
            status = "等待确认"
        else:
            status = "持续观察"
        support, resistance, stop = _levels(days, ma5, ma20, atr, style == "短线")
        results.append(
            dict(
                style=style,
                strategy=name,
                score=score,
                status=status,
                risk=risk,
                reasons=reasons,
                risks=risks.copy(),
                support=support,
                resistance=resistance,
                stop=stop,
                parts=parts,
            )
        )

    trend = 30 * (price > ma5) + 30 * (ma5 > ma20) + 20 * rising + 20 * (ma20 > ma60)
    if gap >= 0.5:
        # 突破后离前高越远，潜在回撤空间越大。
        shape = max(60, 100 - round(5 * max(0, gap - 2)))
    elif gap > 0:
        shape = 90
    else:
        shape = _tier(gap, ((-1, 80), (-3, 55), (-5, 25)), 0)
    volume = _tier(vol, ((2, 100), (1.5, 90), (1.2, 70), (1, 50), (0.8, 30)), 10)
    strength = round(position * 50) + _tier(change, ((2, 50), (1, 35)), 20 if change > 0 else 0)
    add(
        "短线",
        "放量突破",
        trend,
        shape,
        volume,
        strength,
        price > high20 and vol >= 1.5 and price > ma5 > ma20 and position >= 0.5,
        [
            f"较前 20 日高点 {high20:.2f} 元 {gap:+.2f}%",
            f"成交量为前 5 日均量的 {vol:.2f} 倍，{'达到' if vol >= 1.5 else '未达'} 1.50 倍门槛",
            f"MA5 {ma5:.2f} 元，MA20 {ma20:.2f} 元",
            f"当日 {change:+.2f}%，现价位于日内区间的 {position:.0%}",
        ],
    )

    # 三根日线各用截至当日的均线，取偏离率最低的一天衡量回踩深度。
    depth, pivot = min((round((days[i].low / ma(20, i + 1) - 1) * 100, 6), i) for i in (-3, -2, -1))
    high_before = max(b.high for b in days[pivot - 5 : pivot])
    retracement = round((1 - days[pivot].low / high_before) * 100, 6)
    pull_vol = volume_ratio(pivot)
    trend = 40 * (ma20 > ma60) + 40 * rising + 20 * (price >= ma20)
    distance = abs(depth)
    shape = _tier(-distance, ((-1, 100), (-2, 85), (-3, 55), (-5, 25)), 0)
    in_range = retracement >= 1 and 0 <= extension <= 4
    if not in_range:
        shape //= 2
    volume = _tier(-pull_vol, ((-0.8, 100), (-1, 85), (-1.2, 65), (-1.5, 40)), 10)
    strength = round(position * 50) + 50 * (change > 0)
    add(
        "波段",
        "MA20 回踩",
        trend,
        shape,
        volume,
        strength,
        rising
        and ma20 > ma60
        and distance <= 2
        and in_range
        and pull_vol <= 1
        and change > 0
        and position >= 0.5,
        [
            f"MA20 {ma20:.2f} 元，较 5 日前{'上行' if rising else '未上行'}，MA60 {ma60:.2f} 元",
            f"{days[pivot].date} 低点较前 5 日高点 {-retracement:+.2f}%，距当日 MA20 {depth:+.2f}%",
            f"回踩日成交量为此前 5 日均量的 {pull_vol:.2f} 倍，{'符合' if pull_vol <= 1 else '未满足'}量能条件",
            f"现价偏离 MA20 {extension:+.2f}%，当日 {change:+.2f}%，区间位置 {position:.0%}",
        ],
    )
    return results


def analyze(quote: dict, bars: list[dict]) -> list[dict]:
    """同步最新快照，返回短线、波段各一项。数据不适用时返回空列表。"""
    if not bars or _excluded(quote):
        return []
    recent = bars[-_WINDOW:]
    last_date = recent[-1].get("date")
    if not isinstance(last_date, str) or not last_date:
        return []
    date = str(quote.get("time") or "")[:10]
    if len(date) != 10 or date[4] != "-" or date[7] != "-":
        date = last_date
    if date < last_date:
        return []
    if date > last_date:
        recent = recent[1 - _WINDOW :] + [{"date": date}]
    current = recent[-1].copy()
    for key in ("open", "high", "low", "volume", "amount", "price"):
        if quote.get(key) is not None:
            current["close" if key == "price" else key] = quote[key]
    recent[-1] = current
    try:
        previous = float(quote.get("prev") or 0)
    except (TypeError, ValueError, OverflowError):
        return []
    prev = previous if isfinite(previous) and previous > 0 else None
    signals = _evaluate(str(quote.get("code", "")), [_day(b) for b in recent], prev)
    clock = str(quote.get("time") or "")[11:16]
    if clock and clock < "15:00":
        for signal in signals:
            signal["reasons"].append("盘中累计量与完整日量比较，收盘前信号可能变化")
    return signals


def study(quote: dict, bars: list[dict], style: str, min_score: int = 75) -> list[dict]:
    """保留达到评分门槛的各类状态，仅用已确认日线评分和计算后续涨跌幅（%）。"""
    if _excluded(quote) or style not in _STYLES:
        return []
    # 暂值占用原交易日的位置，不能把后面的收盘价提前到这个周期。
    pending_days = {
        i for i, bar in enumerate(bars) if isinstance(bar, dict) and not bar.get("finalized", True)
    }
    days = [None if i in pending_days else _day(bar) for i, bar in enumerate(bars)]
    code = str(quote.get("code", ""))
    selected = _STYLES.index(style)
    rows = []
    for index in range(_WINDOW - 1, len(days)):
        day = days[index]
        if day is None:
            continue
        signals = _evaluate(code, days[index + 1 - _WINDOW : index + 1])
        if not signals:
            continue
        signal = signals[selected]
        if signal["score"] < min_score:
            continue
        returns = {}
        pending = []
        for horizon in _HORIZONS:
            offset = index + horizon
            target = days[offset] if offset < len(days) else None
            if offset in pending_days:
                pending.append(str(horizon))
            returns[str(horizon)] = round((target.close / day.close - 1) * 100, 2) if target else None
        rows.append(
            dict(
                date=day.date,
                price=day.close,
                strategy=signal["strategy"],
                score=signal["score"],
                status=signal["status"],
                risk=signal["risk"],
                returns=returns,
                pending=pending,
            )
        )
    return rows


def candidates(signals, config):
    result = []
    for style in _STYLES:
        ranked = [
            s
            for s in signals
            if s["style"] == style
            and s["score"] >= config["minScore"]
            and s["status"] in ("条件满足", "等待确认")
        ]
        result += sorted(ranked, key=lambda s: (-s["score"], s["code"]))[:5]
    return sorted(result, key=lambda s: -s["score"])
