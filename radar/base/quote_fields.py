"""Quote fields shared by importers, workers and the interactive quote cache."""

import re

from radar.base.symbols import INDICES

# A small, local classification for the startup universe. No price data here.
SECTORS = {
    code: sector
    for sector, items in {
        "食品饮料": "600519 000858",
        "银行": "600036 000001",
        "医药生物": "600276 603259",
        "非银金融": "601318 600030",
        "通信设备": "300308 000063",
        "电子元件": "002463 002475",
        "汽车整车": "002594",
        "有色金属": "601899 600547",
        "电力设备": "300750 600580",
        "公用事业": "600900",
    }.items()
    for code in items.split()
}


def tick_bar(q):
    return dict(
        date=q["time"][:10],
        close=q["price"],
        **{k: q.get(k, 0) for k in ("open", "high", "low", "volume", "amount")},
    )


class FeedError(RuntimeError):
    """A provider is unavailable or has supplied unusable data."""


def symbol(code: str) -> str:
    value = str(code).strip().lower()
    if value in INDICES:
        return value
    match = re.fullmatch(r"(sh|sz|bj)?([0-9]{6})", value)
    if match:
        prefix, digits = match.groups()
        for market, starts in (("sh", ("60", "68")), ("sz", ("00", "30")), ("bj", ("4", "8", "92"))):
            if prefix in (None, market) and digits.startswith(starts):
                return market + digits
    raise ValueError(f"不支持的 A 股代码或指数：{code}")


def number(value) -> float:
    n = float(value)
    # Reject nonfinite values and quantities outside the storage range.
    if isinstance(value, bool) or not 0 <= n <= 1e16:
        raise ValueError("数值无效")
    return n


def ohlc(op, high, low, close):
    op, high, low, close = map(number, (op, high, low, close))
    if not (0 < low <= min(op, close) <= max(op, close) <= high):
        raise ValueError("开高低收价格异常")
    return op, high, low, close


def quote(symbol, name, price, prev, op, high, low, volume, amount, stamp, source):
    op, high, low, price = ohlc(op, high, low, price)
    prev = number(prev)
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 32 or not prev:
        raise ValueError("缺少名称或昨收")
    return dict(
        code=symbol if symbol in INDICES else symbol[2:],
        name=name.strip(),
        price=price,
        prev=prev,
        open=op,
        high=high,
        low=low,
        volume=int(number(volume)),
        amount=number(amount),
        time=stamp,
        source=source,
    )
