"""当日分钟 K 线合并与技术指标。所有时间均为北京时间、右端点。"""

from itertools import groupby
from math import fsum, sqrt

PERIODS = (1, 5, 15, 30, 60)


def slot(stamp):
    """09:31–11:30, 13:01–15:00 → 1–240。0 表示开盘集合竞价。"""
    minute = int(stamp[11:13]) * 60 + int(stamp[14:16])
    if 570 <= minute <= 690:
        return minute - 570
    if 780 < minute <= 900:
        return minute - 660
    return None


def combine(group):
    first, last = group[0], group[-1]
    amounts = [b["amount"] for b in group]
    return dict(
        time=last["time"],
        open=first["open"],
        high=max(b["high"] for b in group),
        low=min(b["low"] for b in group),
        close=last["close"],
        volume=sum(b["volume"] for b in group),
        amount=fsum(amounts) if None not in amounts else None,
    )


def contiguous(start, end, size, penultimate):
    # 收盘集合竞价可能仅在 15:00 撮合。14:58、14:59 无分笔不生成空 K。
    return size == end - start + 1 or (penultimate == 237 and end == 240 and size == end - start - 1)


def coverage(stamps):
    """Inspect a single trading day without inventing closing auction samples."""
    slots = {slot(stamp) for stamp in stamps}
    missing = set(range(1, 241)) - slots
    auction = 237 in slots and 240 in slots and {238, 239}.isdisjoint(slots)
    if auction:
        missing.difference_update((238, 239))
    return sorted(missing), auction


def candles(rows, period):
    """不会把半根 K 的结束时间推到未来，也不会把断档后的数据挪到前面的空槽。"""
    if type(period) is not int or period not in PERIODS:
        raise ValueError("分钟周期应为 1、5、15、30 或 60")
    for index, bars in groupby(rows, lambda b: (slot(b["time"]) - 1) // period):
        group = list(bars)
        bar = combine(group)
        start, end = index * period + 1, (index + 1) * period
        bar["complete"] = (
            slot(group[0]["time"]) == start
            and slot(bar["time"]) == end
            and contiguous(start, end, len(group), slot(group[-2]["time"]) if len(group) > 1 else None)
        )
        yield index, bar


def chart(rows, period):
    """只计算当日。需足量、连续 K 线，缺失值保留 None。"""
    result, window = [], []
    prior_index = -1
    obv = total_volume = total_amount = 0
    k = d = 50
    gain = loss = atr = 0
    for index, b in candles(rows, period):
        result.append(b)
        b.update(
            dict.fromkeys(
                ("ma5", "ma20", "k", "d", "j", "rsi", "upper", "mid", "lower", "atr", "obv", "vwap")
            )
        )
        # 单分钟收盘竞价允许从 14:57 直接到 15:00。其他缺口切断滚动窗口。
        gap = index != prior_index + 1 and not (period == 1 and prior_index == 236 and index == 239)
        prior_index = index
        if gap or not b["complete"]:
            window.clear()
            gain = loss = atr = 0
            k = d = 50
            total_amount = obv = None
        if not b["complete"]:
            continue
        if total_amount is not None:
            if b["amount"] is None:
                total_amount = None
            else:
                total_amount += b["amount"]
                total_volume += b["volume"]
                b["vwap"] = total_amount / total_volume if total_volume else None
        close = b["close"]
        prev = window[-1]["close"] if window else close
        delta = close - prev
        if obv is not None:
            obv += ((delta > 0) - (delta < 0)) * b["volume"]
            b["obv"] = obv
        window.append(b)
        size = len(window)
        if size >= 5:
            b["ma5"] = fsum(x["close"] for x in window[-5:]) / 5
        if size >= 9:
            low, high = min(x["low"] for x in window[-9:]), max(x["high"] for x in window[-9:])
            raw = 100 * (close - low) / (high - low) if high > low else 50
            k = (2 * k + raw) / 3
            d = (2 * d + k) / 3
            b.update(k=k, d=d, j=3 * k - 2 * d)
        if size >= 20:
            mid = fsum(x["close"] for x in window[-20:]) / 20
            sigma = sqrt(fsum((x["close"] - mid) ** 2 for x in window[-20:]) / 20)
            b.update(mid=mid, ma20=mid, upper=mid + 2 * sigma, lower=mid - 2 * sigma)
        # Wilder 初始化取算术平均。首根 TR 为高低差，RSI 需要 14 次价格变动。
        tr = max(b["high"], prev) - min(b["low"], prev)
        atr = atr + tr / 14 if size <= 14 else (13 * atr + tr) / 14
        if size >= 14:
            b["atr"] = atr
        up, down = max(0, delta), max(0, -delta)
        gain = gain + up / 14 if size <= 15 else (13 * gain + up) / 14
        loss = loss + down / 14 if size <= 15 else (13 * loss + down) / 14
        if size >= 15:
            b["rsi"] = 100 * gain / (gain + loss) if gain + loss else 50
    return result
