"""Validate stored day bars and build completed trading windows for local replay."""

import json
from datetime import date, datetime
from functools import lru_cache

from radar.base import price_rules, timing
from radar.base import sessions as trading

INDEX = "sh000300"
WINDOW = 60


@lru_cache(maxsize=2048)
def session(day):
    try:
        value = date.fromisoformat(day)
        if value.isoformat() == day and trading.is_session(value):
            return value
    except ValueError:
        pass
    return None


def close_day(quote, clock):
    """收盘时间需为规范的北京时间，成交状态由调用方另验。"""
    try:
        raw = quote["time"]
        stamp = datetime.fromisoformat(raw)
        if (
            len(raw) == 19
            and stamp.isoformat(" ") == raw
            and stamp.tzinfo is None
            and stamp.hour >= 15
            and stamp <= clock
        ):
            return session(raw[:10])
    except (KeyError, ValueError, TypeError):
        pass
    return None


def valid_bar(bar, code):
    """检验日期、证券、量价。历史源可能没有成交额，0 表示未知。"""
    if not isinstance(bar, dict) or bar.get("code", code) != code or bar.get("suspended"):
        return False
    day = bar.get("date")
    if not isinstance(day, str) or not session(day):
        return False
    try:
        op, high, low, close = bar["open"], bar["high"], bar["low"], bar["close"]
        volume, amount = bar["volume"], bar.get("amount", 0)
        for value in (op, high, low, close, volume, amount):
            if type(value) not in (int, float) or not 0 <= value <= 1e16:
                return False
        return low > 0 and low <= op <= high and low <= close <= high and volume > 0
    except KeyError:
        return False


def json_object(data):
    try:
        obj = json.loads(data)
        if isinstance(obj, dict):
            return obj
    except (TypeError, ValueError, RecursionError):
        pass
    return {}


def calendar(start, end):
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
        if first.isoformat() != start or last.isoformat() != end or first > last:
            raise ValueError()
    except (ValueError, TypeError) as exc:
        raise ValueError("请按 YYYY-MM-DD 填写起止日期，开始日期不能晚于结束日期") from exc
    days = []
    try:
        d = first if trading.is_session(first) else trading.next_session(first)
        while d <= last:
            days.append(d.isoformat())
            if len(days) > 650:
                raise ValueError("回测区间最多 650 个交易日，请缩短日期范围")
            d = trading.next_session(d)
        if not days:
            raise ValueError("回测区间内没有交易日")
        if days[-1] + " 15:00:00" > timing.now().isoformat(" "):
            raise ValueError("回测区间包含尚未收盘或未来的交易日")
        before = []
        d = date.fromisoformat(days[0])
        for _ in range(WINDOW - 1):
            d = trading.previous_session(d)
            before.append(d.isoformat())
        return before[::-1], days
    except OverflowError as exc:
        raise ValueError("回测日期超出交易日历可计算范围") from exc


def signal_bar(code, day, close, raw):
    try:
        b = json.loads(raw)
    except (TypeError, ValueError, RecursionError):
        return None
    if (
        not valid_bar(b, code)
        or b["date"] != day
        or b["close"] != close
        or b.get("finalized", True) is not True
        or b.get("adjusted")
        or b.get("exRight")
        or (
            code != INDEX
            and not all(price_rules.price_fen(b[k]) for k in ("open", "high", "low", "close"))
        )
    ):
        return None
    # 共享日期字符串和固定键，避免在大批日线中常驻重复的 JSON 字段名。
    result = dict(
        date=day,
        open=b["open"],
        high=b["high"],
        low=b["low"],
        close=close,
        volume=b["volume"],
        amount=b.get("amount", 0),
        finalized=True,
    )
    for key in ("name", "prev"):
        if key in b:
            result[key] = b[key]
    return result


def paper_bar(row):
    code, day = row["code"], row["date"]
    bar = json_object(row["data"])
    if (
        bar.get("date") == day
        and bar.get("close") == row["close"]
        and bar.get("finalized", True) is True
        and not bar.get("adjusted")
        and valid_bar(bar, code)
        and all(price_rules.price_fen(bar[k]) for k in ("open", "high", "low", "close"))
    ):
        return bar
    return None
