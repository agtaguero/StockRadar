"""Fixed, fictional A-share session for offline use. All times are in China Standard Time."""

from datetime import date, timedelta
from functools import lru_cache
from math import exp, sin
from random import Random
from typing import NamedTuple

SOURCE = "模拟行情"
AS_OF = "2025-12-17 15:00:00"


class _Instrument(NamedTuple):
    code: str
    name: str
    initials: str
    sector: str
    prev: float
    change: float  # session return in percent
    turnover: float  # typical daily turnover, 100 million yuan
    pattern: str = ""


_UNIVERSE = [
    _Instrument("sh000001", "上证指数", "SZZS", "指数", 3852.64, 1.08, 8400),
    _Instrument("sz399001", "深证成指", "SZCZ", "指数", 13062.56, 1.46, 11400),
    _Instrument("sz399006", "创业板指", "CYBZ", "指数", 3140.72, -0.57, 5100),
    _Instrument("sh000300", "沪深300", "HS300", "指数", 4513.16, 0.82, 6480),
    _Instrument("300308", "中际旭创", "ZJXC", "通信设备", 556.72, 5.68, 89, "breakout"),
    _Instrument("300502", "新易盛", "XYS", "通信设备", 418.85, 3.11, 104),
    _Instrument("300394", "天孚通信", "TFTX", "通信设备", 211.36, 1.37, 45),
    _Instrument("000063", "中兴通讯", "ZXTX", "通信设备", 39.89, -1.74, 48),
    _Instrument("002463", "沪电股份", "HDGF", "电子元件", 72.51, 4.26, 26, "breakout"),
    _Instrument("002475", "立讯精密", "LXJM", "电子元件", 58.46, 1.46, 55, "pullback"),
    _Instrument("002916", "深南电路", "SNDL", "电子元件", 186.32, -0.43, 21),
    _Instrument("601138", "工业富联", "GYFL", "电子元件", 57.86, 1.21, 83),
    _Instrument("688981", "中芯国际", "ZXGJ", "半导体", 115.74, 3.28, 76),
    _Instrument("603986", "兆易创新", "ZYCX", "半导体", 186.42, -1.21, 47),
    _Instrument("002371", "北方华创", "BFHC", "半导体", 422.63, 2.86, 32),
    _Instrument("688256", "寒武纪", "HWJ", "半导体", 1238.15, -3.12, 94),
    _Instrument("600580", "卧龙电驱", "WLDQ", "电力设备", 45.37, 5.26, 17, "breakout"),
    _Instrument("300750", "宁德时代", "NDSD", "电力设备", 372.14, -2.41, 92),
    _Instrument("601012", "隆基绿能", "LJLN", "电力设备", 17.82, -0.91, 28),
    _Instrument("300274", "阳光电源", "YGDY", "电力设备", 169.24, 2.13, 63),
    _Instrument("002594", "比亚迪", "BYD", "汽车整车", 94.16, -1.22, 57),
    _Instrument("600104", "上汽集团", "SQJT", "汽车整车", 15.62, -0.48, 8),
    _Instrument("000625", "长安汽车", "CAQC", "汽车整车", 11.84, 0.72, 22),
    _Instrument("601633", "长城汽车", "CCQC", "汽车整车", 23.54, -1.36, 11),
    _Instrument("601899", "紫金矿业", "ZJKY", "有色金属", 30.43, 3.67, 52, "breakout"),
    _Instrument("603993", "洛阳钼业", "LYMY", "有色金属", 14.71, 7.26, 39),
    _Instrument("600547", "山东黄金", "SDHJ", "有色金属", 41.62, 1.43, 17, "pullback"),
    _Instrument("601600", "中国铝业", "ZGLY", "有色金属", 10.21, 2.61, 31),
    _Instrument("600276", "恒瑞医药", "HRYY", "医药生物", 59.82, 4.38, 31, "breakout"),
    _Instrument("603259", "药明康德", "YMKD", "医药生物", 93.97, 1.65, 54, "pullback"),
    _Instrument("300760", "迈瑞医疗", "MRYL", "医药生物", 189.23, -1.41, 15),
    _Instrument("000538", "云南白药", "YNBY", "医药生物", 53.04, -0.45, 6),
    _Instrument("600519", "贵州茅台", "GZMT", "食品饮料", 1418.80, 1.23, 51, "pullback"),
    _Instrument("000858", "五粮液", "WLY", "食品饮料", 106.42, 0.86, 27),
    _Instrument("000568", "泸州老窖", "LZLJ", "食品饮料", 117.86, -0.67, 11),
    _Instrument("600887", "伊利股份", "YLGF", "食品饮料", 28.14, 0, 12),
    _Instrument("000001", "平安银行", "PAYH", "银行", 11.89, -0.31, 14),
    _Instrument("600036", "招商银行", "ZSYH", "银行", 42.96, 1.14, 26, "pullback"),
    _Instrument("601398", "工商银行", "GSYH", "银行", 7.81, 0.43, 19),
    _Instrument("600000", "浦发银行", "PFYH", "银行", 12.64, -0.83, 8),
    _Instrument("601318", "中国平安", "ZGPA", "非银金融", 58.94, 1.84, 39, "pullback"),
    _Instrument("600030", "中信证券", "ZXZQ", "非银金融", 27.44, 2.74, 28),
    _Instrument("300059", "东方财富", "DFCF", "非银金融", 23.84, -0.86, 68),
    _Instrument("601688", "华泰证券", "HTZQ", "非银金融", 21.72, 1.32, 13),
    _Instrument("002230", "科大讯飞", "KDXF", "软件服务", 52.36, -5.57, 26),
    _Instrument("300033", "同花顺", "THS", "软件服务", 329.18, 2.63, 37),
    _Instrument("688111", "金山办公", "JSBG", "软件服务", 291.45, -3.22, 16),
    _Instrument("600570", "恒生电子", "HSDZ", "软件服务", 31.54, -0.93, 12),
    _Instrument("600900", "长江电力", "CJDL", "公用事业", 29.36, 0.93, 27, "pullback"),
    _Instrument("600011", "华能国际", "HNGJ", "公用事业", 8.04, -1.27, 6),
    _Instrument("601985", "中国核电", "ZGHD", "公用事业", 9.68, -0.88, 11),
    _Instrument("003816", "中国广核", "ZGGH", "公用事业", 3.84, -0.62, 5),
]
_BY_CODE = {instrument.code: instrument for instrument in _UNIVERSE}


def _trading_days():
    # Exchange holidays intersecting this fixed April–December 2025 window.
    holidays = {"05-01", "05-02", "05-05", "06-02", "10-01", "10-02", "10-03", "10-06", "10-07", "10-08"}
    day = date.fromisoformat(AS_OF[:10])
    days = []
    while len(days) < 160:
        if day.weekday() < 5 and day.isoformat()[5:] not in holidays:
            days.append(day.isoformat())
        day -= timedelta(days=1)
    return days[::-1]


_DAYS = _trading_days()
_INDEX_PATHS = {
    "sh000001": (0.12, 0.37, 0.19, 0.43, 0.49, 0.78, 0.72, 0.58, 0.73, 0.96, 0.87, 1.09, 1),
    "sz399001": (-0.04, 0.25, 0.55, 0.42, 0.69, 0.84, 0.63, 0.71, 0.67, 0.89, 0.75, 0.92, 1),
    "sz399006": (-0.28, -0.51, 0.19, 0.49, 0.33, 0.81, 0.97, 0.73, 1.19, 1.42, 1.02, 0.83, 1),
    "sh000300": (0.24, 0.01, 0.31, 0.29, 0.63, 0.54, 0.47, 0.83, 0.77, 1.09, 0.97, 0.81, 1),
}
# Index points aren't share prices. Estimate turnover using a constituent average.
_INDEX_AVERAGE = {"sh000001": 14, "sz399001": 24, "sz399006": 35, "sh000300": 25}


def _minute_time(i):
    minutes = 570 + i + (90 if i > 120 else 0)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


@lru_cache(maxsize=1)
def _session_grid():
    # Every instrument has the same 241 timestamps and volume shape. Keep the
    # simulated prices and random draws private to each instrument.
    times = tuple(_minute_time(i) for i in range(241))
    volume = tuple(1 + 4 * exp(-i / 14) + 2 * exp((i - 240) / 12) for i in range(240))
    return times, volume


def _base_volume(s):
    return s.turnover * 1e8 / _INDEX_AVERAGE.get(s.code, s.prev)


@lru_cache(maxsize=None)
def _session(s):
    rng = Random(s.code + ":minutes")
    path = _INDEX_PATHS.get(s.code)
    if path:
        anchors = [x * s.change for x in path]
        noise = 0.046
    else:
        spread = {"breakout": 1.42, "pullback": 0.48}.get(s.pattern, 0.92)
        anchors = [s.change * i / 12 + rng.uniform(-spread, spread) for i in range(12)]
        anchors.append(s.change)
        noise = 0.12
    # Bridge each pair of 20-minute anchors with short-lived fluctuations.
    prices, weights = [], []
    jitter = 0
    times, volume = _session_grid()
    for i, weight in enumerate(volume):
        j, step = divmod(i, 20)
        t = step / 20
        jitter = (0.9 * jitter + rng.uniform(-noise, noise)) * (1 - 1 / (21 - step))
        move = anchors[j] * (1 - t) + anchors[j + 1] * t + jitter
        prices.append(round(s.prev * (1 + move / 100), 2))
        weights.append(weight * rng.uniform(0.6, 1.4))
    prices.append(round(s.prev * (1 + s.change / 100), 2))
    weights.append(7)
    if not path:  # closing call auction
        prices[238:240] = [prices[237]] * 2
        weights[238:240] = [0, 0]

    ratio = {"breakout": rng.uniform(1.7, 2.6), "pullback": rng.uniform(0.65, 0.8)}.get(
        s.pattern, rng.uniform(0.72, 1.33)
    )
    unit = ratio * _base_volume(s) / sum(weights)
    points = [
        dict(time=times[i], price=p, volume=round(unit * weights[i] / 100) * 100)
        for i, p in enumerate(prices)
    ]
    amount = sum(m["volume"] * _INDEX_AVERAGE.get(s.code, m["price"]) for m in points)
    bar = dict(
        date=_DAYS[-1],
        open=prices[0],
        high=max(prices),
        low=min(prices),
        close=prices[-1],
        volume=sum(m["volume"] for m in points),
        amount=round(amount, 2),
    )
    return points, bar


@lru_cache(maxsize=None)
def _history(s):
    rng = Random(s.code + ":daily")
    bars = [_session(s)[1]]
    # Reconstruct earlier bars backwards from the specified previous close.
    close = s.prev
    phase = rng.uniform(0, 6.28)
    scale = 0.38 if s.code in _INDEX_PATHS else 1
    base = _base_volume(s)
    for ago, day in enumerate(reversed(_DAYS[:-1]), 1):
        change = scale * (0.004 * sin(phase + ago / 9) + rng.uniform(-0.024, 0.024))
        volume_ratio = rng.uniform(0.77, 1.23)
        if s.pattern and 20 < ago <= 60:
            change = rng.uniform(-0.012, 0.018)
        elif s.pattern == "breakout" and ago <= 20:
            change = rng.uniform(-0.004, 0.009)
        elif s.pattern == "pullback" and ago <= 20:
            change = rng.uniform(-0.001, 0.007)
            if ago <= 4:
                change = -0.0065 + rng.uniform(-0.001, 0.001)
                volume_ratio = 0.74 + 0.06 * ago
        if abs(change) > 0.02:
            volume_ratio *= 1.9
        prev = round(close / (1 + change), 2)
        opening = round(prev * (1 + scale * rng.uniform(-0.005, 0.005)), 2)
        high = round(max(opening, close) * (1 + scale * rng.uniform(0.002, 0.011)), 2)
        low = round(min(opening, close) * (1 - scale * rng.uniform(0.002, 0.011)), 2)
        volume = round(volume_ratio * base / 100) * 100
        vwap = _INDEX_AVERAGE.get(s.code, (opening + high + low + close) / 4)
        bars.append(
            dict(
                date=day,
                open=opening,
                high=high,
                low=low,
                close=close,
                volume=volume,
                amount=round(volume * vwap, 2),
            )
        )
        close = prev
    return bars[::-1]


def quotes() -> list[dict]:
    result = []
    for s in _UNIVERSE:
        bar = _session(s)[1]
        result.append(
            dict(
                code=s.code,
                name=s.name,
                initials=s.initials,
                sector=s.sector,
                price=bar["close"],
                prev=s.prev,
                open=bar["open"],
                high=bar["high"],
                low=bar["low"],
                volume=bar["volume"],
                amount=bar["amount"],
                time=AS_OF,
                source=SOURCE,
            )
        )
    return result


def history(code: str) -> list[dict]:
    return [bar.copy() for bar in _history(_BY_CODE[code])] if code in _BY_CODE else []


def intraday(code: str) -> list[dict]:
    return [point.copy() for point in _session(_BY_CODE[code])[0]] if code in _BY_CODE else []
