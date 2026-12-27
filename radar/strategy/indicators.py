"""策略工坊的指标。输入限单股连续、已完成的同周期 K 线，按时序单向计算。"""

from math import fsum, isfinite, sqrt

from radar.strategy import rules as rules21

_metric = rules21._metric
METRICS = [
    *rules21.METRICS,
    _metric(
        "rsi",
        "RSI 相对强弱",
        "",
        "N 期涨幅均值占绝对变动均值的百分比，Wilder 平滑，横盘取 50",
        14,
        2,
        60,
    ),
    _metric("kdjK", "KDJ · K", "", "N 期随机值 RSV 的 1/3 平滑，初始 K=50", 9, 2, 60),
    _metric("kdjD", "KDJ · D", "", "对 K 再做 1/3 平滑，初始 D=50", 9, 2, 60),
    _metric("kdjJ", "KDJ · J", "", "3 × K − 2 × D，可超出 0 至 100", 9, 2, 60),
    _metric("bollUpper", "BOLL 上轨", "元", "N 期均价加两倍收盘价总体标准差", 20, 2, 60),
    _metric("bollMiddle", "BOLL 中轨", "元", "N 期收盘价均值", 20, 2, 60),
    _metric("bollLower", "BOLL 下轨", "元", "N 期均价减两倍收盘价总体标准差", 20, 2, 60),
    _metric(
        "bollPercent", "BOLL 位置", "%", "下轨为 0，上轨为 100，可超出区间。上下轨重合时缺项", 20, 2, 60
    ),
    _metric("cci", "CCI 顺势指标", "", "典型价偏离 N 期均值的幅度除以 0.015 倍平均绝对偏差", 14, 2, 60),
    _metric("plusDI", "DMI · +DI", "", "上升方向运动与真实波幅的平滑比，乘 100", 14, 2, 60),
    _metric("minusDI", "DMI · −DI", "", "下降方向运动与真实波幅的平滑比，乘 100", 14, 2, 60),
    _metric("adx", "DMI · ADX", "", "方向指数 DX 的 Wilder 平滑值，需 2N 根，反映趋势强度", 14, 2, 30),
    _metric(
        "atr",
        "ATR 真实波幅",
        "元",
        "最高最低价差、最高或最低价距昨收的最大值，按 N 期 Wilder 平滑",
        14,
        2,
        60,
    ),
    _metric("obv", "OBV 能量潮", "万股", "连续区间首根记 0，此后收涨加量、收跌减量、平盘不变"),
    _metric(
        "wr",
        "WR 威廉指标",
        "",
        "距 N 期最高价的幅度占区间高低差的百分比，0 在顶部，100 在底部",
        14,
        2,
        60,
    ),
    _metric("macdGold", "MACD 金叉", "", "DIF 从不高于 DEA 转为高于时为 1，否则 0。参数 12、26、9"),
    _metric("macdDeath", "MACD 死叉", "", "DIF 从不低于 DEA 转为低于时为 1，否则 0。参数 12、26、9"),
    _metric(
        "priceCross",
        "收盘穿越均线",
        "",
        "从均线或其下方上穿 N 期均线记 1，从均线或其上方跌破记 −1，未穿越记 0",
        10,
        2,
        60,
    ),
    _metric("maBull", "均线多头排列", "", "5、10、20、60 期收盘均线依次严格递减时为 1，否则 0"),
    _metric(
        "divergence",
        "量价背离",
        "",
        "较 N 期前价涨且缩量为 −1，价跌且放量为 1，其余为 0。量与前 N 期均量比较",
        5,
        1,
        59,
    ),
    _metric(
        "chipProfit",
        "筹码获利占比（估算）",
        "%",
        "筹码分布代理估计，非真实持仓。N 期典型价不高于当前收盘价的成交量占比",
        20,
        2,
        60,
    ),
    _metric(
        "chipCost",
        "筹码平均成本（估算）",
        "元",
        "筹码分布代理估计，非真实持仓。N 期典型价以成交量加权的均价",
        20,
        2,
        60,
    ),
]
BY_KEY = {m["key"]: m for m in METRICS}
RECURSIVE = {
    "rsi",
    "kdjK",
    "kdjD",
    "kdjJ",
    "plusDI",
    "minusDI",
    "adx",
    "atr",
    "obv",
    "macdGold",
    "macdDeath",
}


def required(key, n):
    """第一个有效数值至少需要的根数。"""
    if key in rules21._METRICS:
        return rules21._required({"metric": key, "days": n})
    if key in ("macdGold", "macdDeath"):
        return 35
    if key == "maBull":
        return 60
    if key == "adx":
        return 2 * n
    if key in ("rsi", "plusDI", "minusDI", "atr", "divergence", "priceCross"):
        return n + 1
    return max(1, n)


def _typical(bar):
    return (bar["high"] + bar["low"] + bar["close"]) / 3


def _rolling(key, n, window):
    if key in rules21._METRICS:
        return rules21._actual(key, n, window)
    close = window[-1]["close"]
    if key == "priceCross":
        # 比较两次收盘与各自的均线。固定小数精度以免在相等边界产生伪信号。
        prices = [round(b["close"] * 1_000_000) for b in window]
        total = sum(prices)
        prior = prices[-2] * n - (total - prices[-1])
        current = prices[-1] * n - (total - prices[0])
        return 1 if prior <= 0 < current else -1 if prior >= 0 > current else 0
    if key == "maBull":
        prices = [b["close"] for b in window]
        m5, m10, m20, m60 = (fsum(prices[-k:]) / k for k in (5, 10, 20, 60))
        return int(m5 > m10 > m20 > m60)
    if key == "divergence":
        delta = close - window[0]["close"]
        volume = window[-1]["volume"] - fsum(b["volume"] for b in window[:-1]) / n
        return 1 if delta < 0 < volume else -1 if volume < 0 < delta else 0
    if key.startswith("boll"):
        mean = fsum(b["close"] for b in window) / n
        width = 2 * sqrt(fsum((b["close"] - mean) ** 2 for b in window) / n)
        if key == "bollPercent":
            return 50 + 50 * (close - mean) / width if width > 1e-12 else None
        return mean + {"bollUpper": width, "bollMiddle": 0, "bollLower": -width}[key]
    if key == "cci":
        typical = list(map(_typical, window))
        mean = fsum(typical) / n
        deviation = fsum(abs(v - mean) for v in typical) / n
        return (typical[-1] - mean) / (0.015 * deviation) if deviation > 1e-12 else None
    if key == "wr":
        high, low = max(b["high"] for b in window), min(b["low"] for b in window)
        return (high - close) / (high - low) * 100 if high > low else None
    volume = fsum(b["volume"] for b in window)
    if key == "chipCost":
        return fsum(_typical(b) * b["volume"] for b in window) / volume
    if key == "chipProfit":
        return 100 * fsum(b["volume"] for b in window if _typical(b) <= close + 1e-10) / volume
    raise ValueError("指标无效")


def _smooth(previous, x, i, n):
    # 前 N 期累计算术平均，此后使用 Wilder 平滑。
    return previous + (x - previous) / min(i, n)


def _recursive(key, n, bars):
    k = d = 50
    up = down = atr = adx = obv = dea = 0
    short = long = bars[0]["close"]
    for i, bar in enumerate(bars):
        close = bar["close"]
        prev = bars[i - 1] if i else bar
        delta = close - prev["close"]
        if key == "obv":
            obv += bar["volume"] * (1 if delta > 0 else -1 if delta < 0 else 0)
            yield obv / 1e4
        elif key in ("macdGold", "macdDeath"):
            prior = short - long - dea
            short += (close - short) * 2 / 13
            long += (close - long) * 2 / 27
            dea += (short - long - dea) * 2 / 10
            today = short - long - dea
            yield int(prior <= 0 < today if key == "macdGold" else prior >= 0 > today)
        elif key.startswith("kdj"):
            if i + 1 >= n:
                window = bars[i + 1 - n : i + 1]
                high, low = max(b["high"] for b in window), min(b["low"] for b in window)
                rsv = 100 * (close - low) / (high - low) if high > low else 50
                k += (rsv - k) / 3
                d += (k - d) / 3
            yield k if key == "kdjK" else d if key == "kdjD" else 3 * k - 2 * d
        elif not i:
            yield None
        elif key == "rsi":
            up = _smooth(up, max(0, delta), i, n)
            down = _smooth(down, max(0, -delta), i, n)
            yield 100 * up / (up + down) if up + down else 50
        else:
            tr = max(bar["high"], prev["close"]) - min(bar["low"], prev["close"])
            atr = _smooth(atr, tr, i, n)
            # 分币报价相同幅度的双向扩张应同时记零，先消除浮点减法尾差。
            plus = round(bar["high"] - prev["high"], 2)
            minus = round(prev["low"] - bar["low"], 2)
            up = _smooth(up, plus if plus > max(0, minus) else 0, i, n)
            down = _smooth(down, minus if minus > max(0, plus) else 0, i, n)
            if key == "atr":
                yield atr
            elif key == "adx":
                if i >= n:
                    dx = 100 * abs(up - down) / (up + down) if up + down else 0
                    adx = _smooth(adx, dx, i - n + 1, n)
                yield adx
            else:
                yield 100 * (up if key == "plusDI" else down) / atr if atr else 0


def values(key, n, bars):
    need = required(key, n)
    if len(bars) < need:
        return [None] * len(bars)
    if key in RECURSIVE:
        series = _recursive(key, n, bars)
    else:
        series = (
            _rolling(key, n, bars[i + 1 - need : i + 1]) if i + 1 >= need else None
            for i in range(len(bars))
        )
    return [
        round(v, 8) if i + 1 >= need and v is not None and isfinite(v) else None
        for i, v in enumerate(series)
    ]
