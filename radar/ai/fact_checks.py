"""Narrow factual checks, never an NLP verifier or ranking model.

Only unambiguous, labelled amounts in a per-security observation are compared.
Hypotheses, forecasts, index commentary and free-form risk text are not facts.
The comparison set is the actual request, before pagination or execution.
"""

import math
import re
import unicodedata
from decimal import Decimal
from statistics import median

from radar.backtest import order_book as depth50
from radar.market import inputs as research50

# The original unit of each field remains authoritative even when a label is abbreviated.
DATES = {
    **dict.fromkeys(("pct5", "pct20", "ma20", "volRatio", "drawdown60"), "seriesDay"),
    **dict.fromkeys(research50.DISCLOSURE_UNITS, "reportDay"),
    **dict.fromkeys(("notices7", "earnings7", "caution7"), "noticeAt"),
    **dict.fromkeys(
        ("roe", "margin", "debt", "profitGrowth", "revenueGrowth", "operatingCashYi"), "reportDay"
    ),
    **dict.fromkeys(
        (
            "pe",
            "pb",
            "pePeerCount",
            "pePeerMedian",
            "pePercentile",
            "pbPeerCount",
            "pbPeerMedian",
            "pbPercentile",
        ),
        "valuationDay",
    ),
    "flowWan": "flowDay",
    **dict.fromkeys(("liveMainWan", "liveBigWan", "liveSuperWan"), "liveFlowAt"),
    "scanPrice": "scanAt",
    "heldPeak": "heldPeakAt",
    "heldTrough": "heldTroughAt",
}
COMPARABLE = frozenset(
    (
        "pct",
        "openPct",
        "vwapGapPct",
        "rangePct",
        "location",
        "amountYi",
        "turnoverPct",
        "pct5",
        "pct20",
        "volRatio",
        "drawdown60",
        "flowWan",
        "roe",
        "margin",
        "debt",
        "profitGrowth",
        "coreGrowth",
        "revenueGrowth",
    )
)
PERCENTS = frozenset(
    (
        "sinceScanPct",
        "imbalance5",
        "fromHeldPeakPct",
        "pct",
        "openPct",
        "vwapGapPct",
        "rangePct",
        "location",
        "turnoverPct",
        "pct5",
        "pct20",
        "drawdown60",
        "roe",
        "margin",
        "debt",
        "profitGrowth",
        "coreGrowth",
        "revenueGrowth",
        "pnlPct",
        "sinceLastPct",
    )
)
MONEY = dict(
    price=1,
    heldPeak=1,
    heldTrough=1,
    bid1=1,
    ask1=1,
    spreadYuan=1,
    scanPrice=1,
    ma20=1,
    vwap=1,
    amountYi=10**8,
    capYi=10**8,
    operatingCashYi=10**8,
    revenueYi=10**8,
    parentProfitYi=10**8,
    coreProfitYi=10**8,
    basicEps=1,
    bookPerShare=1,
    flowWan=10**4,
    liveMainWan=10**4,
    liveBigWan=10**4,
    liveSuperWan=10**4,
)
YUAN = {"元": 1, "万": 10**4, "万元": 10**4, "亿": 10**8, "亿元": 10**8}
SHARES = {"手": 100, "万手": 10**6, "亿手": 10**10, "股": 1, "万股": 10**4, "亿股": 10**8}
SHARE_FIELDS = {"volumeShares", "bidShares5", "askShares5"}
LABELS = {
    "fromHeldPeakPct": ("现价较持仓采样高点", "较持仓采样高点"),
    "heldPeak": ("持仓采样高点", "持仓采样最高价"),
    "heldTrough": ("持仓采样低点", "持仓采样最低价"),
    "bid1": ("买一价", "买一报价"),
    "ask1": ("卖一价", "卖一报价"),
    "spreadYuan": ("买卖价差", "一档价差"),
    "bidShares5": ("五档买量", "五档买盘量", "五档委买量"),
    "askShares5": ("五档卖量", "五档卖盘量", "五档委卖量"),
    "imbalance5": ("五档委比", "委比"),
    "vwap": ("当日成交均价估算", "当日成交均价", "日内成交均价", "分时均价", "当日均价"),
    "vwapGapPct": (
        "较当日成交均价",
        "较当日均价",
        "较均价偏离",
        "均价偏离率",
        "现价较均价上涨",
        "现价较均价下跌",
    ),
    "volumeShares": ("累计成交量", "今日成交股数", "当日成交量"),
    "scanPrice": ("入围快照价", "入围价", "初选报价"),
    "sinceScanPct": (
        "入围以来涨跌幅",
        "入围后涨幅",
        "入围后跌幅",
        "较入围价上涨",
        "较入围价下跌",
        "较入围价",
    ),
    "industryGap": ("同行差值", "同行涨幅差", "行业涨幅差"),
    "price": ("现价", "最新价", "当前价", "当前股价", "股价", "最新报价"),
    "pct": ("涨跌幅", "涨幅", "跌幅", "较昨收上涨", "较昨收下跌", "较昨收", "今日上涨", "今日下跌"),
    "openPct": ("开盘涨幅", "开盘跌幅", "开盘涨跌幅", "高开", "低开"),
    "rangePct": ("振幅",),
    "location": ("日内位置",),
    "amountYi": ("成交额", "成交金额"),
    "turnoverPct": ("换手率", "换手"),
    "capYi": ("总市值",),
    "pct5": ("5日涨幅", "5日跌幅", "5日涨跌幅", "五日涨幅", "五日跌幅"),
    "pct20": ("20日涨幅", "20日跌幅", "20日涨跌幅"),
    "ma20": ("20日均价", "20日均线", "ma20"),
    "volRatio": ("量比",),
    "flowWan": (
        "主力净额",
        "主力资金净额",
        "主力净流入",
        "主力净流出",
        "主力资金净流入",
        "主力资金净流出",
    ),
    "liveMainWan": ("盘中主力净额",),
    "liveBigWan": (
        "大单净额",
        "大单净流入",
        "大单净流出",
        "大单资金净额",
        "大单资金净流入",
        "大单资金净流出",
    ),
    "liveSuperWan": (
        "超大单净额",
        "超大单净流入",
        "超大单净流出",
        "超大单资金净额",
        "超大单资金净流入",
        "超大单资金净流出",
    ),
    "roe": ("净资产收益率", "加权roe", "roe"),
    "margin": ("毛利率",),
    "debt": ("负债率", "资产负债率"),
    "profitGrowth": (
        "归母利润同比",
        "净利润同比",
        "归母净利润同比",
        "归母净利润增长率",
        "归母净利同比",
        "归母净利增长率",
    ),
    "revenueGrowth": ("营收同比", "营业收入同比", "营业总收入同比", "营收增长率", "营业总收入增长率"),
    "revenueYi": ("营收", "营业总收入"),
    "parentProfitYi": ("归母净利润", "归母净利", "归母利润"),
    "coreProfitYi": ("扣非归母净利润", "扣非净利润", "扣非归母净利", "扣非净利"),
    "coreGrowth": (
        "扣非归母净利润同比",
        "扣非净利润同比",
        "扣非净利同比",
        "扣非归母净利同比",
        "扣非归母净利润增长率",
        "扣非净利润增长率",
    ),
    "basicEps": ("基本每股收益", "基本eps"),
    "bookPerShare": ("每股净资产",),
    "operatingCashYi": ("经营现金流净额",),
    "pnlPct": ("浮盈", "浮亏", "浮动盈亏率"),
    "pe": ("市盈率ttm", "pe(ttm)", "滚动市盈率"),
    "pb": ("市净率mrq", "pb(mrq)"),
}
GROWTH = {"parentProfitYi": "profitGrowth", "coreProfitYi": "coreGrowth", "revenueYi": "revenueGrowth"}
KEYS = {alias: (key,) for key, names in LABELS.items() for alias in names}
KEYS.update({key.lower(): (key,) for key in LABELS})
KEYS.update(
    {
        "市盈率": ("pe", "peHint"),
        "市净率": ("pb", "pbHint"),
        "pe": ("pe", "peHint"),
        "pb": ("pb", "pbHint"),
    }
)
LABEL = "|".join(re.escape(key) for key in sorted(KEYS, key=len, reverse=True))
AMOUNT = re.compile(
    rf"(?<![a-z0-9])(?P<key>{LABEL})(?P<verb>为|是|约为|约|达|:|=|增长|下降|下滑|减少)?"
    r"(?P<value>[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    r"(?P<unit>亿元|万元|元|万股|亿股|股|万手|亿手|手|亿|万|%|倍|个百分点)?(?![\d.])"
)
OTHER = re.compile(
    r"(?:假如|如果|若|预计|假设|未来|一旦|[昨前]日|明[日天]|目标|指数|沪深300|大盘|同行|行业|板块|上次|竞品)[^,。;!?]{0,14}$"
)
UNAVAILABLE = re.compile(
    r"(?:公告(?:原文|正文)?|新闻|龙虎榜|研报)(?:显示|披露(?!日|时)|证实|指出|确认)|北向资金(?:净流入|净流出)"
)
NEGATED = re.compile(r"(?:并非|不|未|没有|无|待|缺|可能|关注|缺少|留意|未知)[^,。;!?]{0,5}$")
SIGN = re.compile(rf"(?<![a-z0-9])(?P<key>{LABEL})(?:为|仍为|呈)(?P<sign>正|负)(?!常)")
CURRENT = re.compile(r"(?:当前|今天|今日|当日|盘中|日内|实时|截至目前)(?:的)?(?:累计)?$")
PREVIOUS = re.compile(r"(?:上次收盘|上一交易日|上个交易日|昨日|昨天|昨收)(?:的)?(?:累计)?$")
DIRECTION = re.compile(
    r"(?P<key>(?:主力|超大单|大单)(?:资金)?净流(?P<side>入|出))(?!数据|情况|信息|方向|记录|证据|指标|与否|或)"
)
LIVE_FIELDS = {"liveMainWan", "liveSuperWan", "liveBigWan"}


def _other(prefix, key):
    # A specific previous close is a checkable flow observation, not a generic comparison.
    if KEYS[key][0] in LIVE_FIELDS | {"flowWan"}:
        prefix = PREVIOUS.sub("", prefix)
    return OTHER.search(prefix)


def _fields(key, prefix, row, basis):
    fields = KEYS[key]
    k = fields[0]
    if k in depth50.UNITS and k not in basis:
        raise ValueError(f"{row['code']} 个股理由中的盘口数据须列入证据")
    if k == "flowWan" and not PREVIOUS.search(prefix):
        if CURRENT.search(prefix):
            k = "liveMainWan"
        elif "liveMainWan" in row and key != "flowwan":
            if "flowWan" in row and ("liveMainWan" in basis) == ("flowWan" in basis):
                raise ValueError(f"{row['code']} 主力资金证据请区分盘中和上次收盘")
            if "liveMainWan" in basis or "flowWan" not in row:
                k = "liveMainWan"
    if k not in LIVE_FIELDS:
        return fields
    at = row.get("liveFlowAt")
    if (
        PREVIOUS.search(prefix)
        or k not in basis
        or not isinstance(at, str)
        or not at
        or at[:10] != row.get("at", "")[:10]
    ):
        raise ValueError(f"{row['code']} 盘中资金方向须引用当日本项的数据证据")
    return (k,)


def _number(value):
    return type(value) in (int, float) and abs(value) < 10**18 and math.isfinite(value)


def _matches(key, row, number, unit):
    actual = Decimal(str(row[key]))
    if unit in SHARES:
        if key not in SHARE_FIELDS:
            return False
        actual /= SHARES[unit]
    elif key in SHARE_FIELDS and unit in ("亿", "万"):
        actual /= YUAN[unit]
    elif unit in YUAN:
        if key not in MONEY:
            return False
        actual = actual * MONEY[key] / YUAN[unit]
    if unit == "个百分点" and key != "industryGap":
        return False
    if unit == "%" and key not in PERCENTS:
        return False
    if unit == "倍" and key not in ("pe", "pb", "peHint", "pbHint", "volRatio"):
        return False
    if actual == number:
        return True
    if actual * number <= 0 or key in (
        "price",
        "scanPrice",
        "ma20",
        "bid1",
        "ask1",
        "spreadYuan",
        "heldPeak",
        "heldTrough",
    ):
        return False
    # Allow rounding at the last written place, but never flip zero/sign or infer a price.
    step = Decimal(1).scaleb(number.as_tuple().exponent)
    difference = abs(actual - number)
    return difference < step / 2 or (difference == step / 2 and abs(number) > abs(actual))


def verify(why, row, basis, units):
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", why).lower()).replace("−", "-")
    code = row["code"]
    for match in UNAVAILABLE.finditer(text):
        prefix = text[: match.start()]
        if not OTHER.search(prefix) and not NEGATED.search(prefix):
            raise ValueError(f"{code} 个股理由引用本次未提供的消息或资金证据")
    checked = set()
    for match in AMOUNT.finditer(text):
        key = match["key"]
        prefix = text[: match.start()]
        if (
            _other(prefix, key)
            or key in ("涨幅", "跌幅", "涨跌幅")
            and re.search(r"(?:\d+[日周月]|近[一两三十]日)$", prefix)
        ):
            continue
        checked.add(match.start())
        fields = _fields(key, prefix, row, basis)
        # 营收增长7% refers to the growth field. A change in yuan isn't the reported total.
        if fields[0] in GROWTH and match["verb"] in ("增长", "下降", "下滑", "减少"):
            fields = (GROWTH[fields[0]],)
        supplied = [field for field in fields if _number(row.get(field))]
        if not supplied:
            raise ValueError(f"{code} 个股理由缺少 {units[fields[0]]} 的数据证据")
        candidates = [field for field in supplied if field in basis] or supplied
        number = Decimal(match["value"].replace(",", ""))
        if key.endswith(("跌幅", "下跌", "净流出", "低开", "浮亏")) or match["verb"] in (
            "下降",
            "下滑",
            "减少",
        ):
            number = -abs(number)
        if not any(_matches(field, row, number, match["unit"]) for field in candidates):
            raise ValueError(f"{code} 个股理由的 {units[candidates[0]]} 与本次数据证据不符")
    for match in SIGN.finditer(text):
        prefix = text[: match.start()]
        if _other(prefix, match["key"]) or NEGATED.search(prefix):
            continue
        fields = _fields(match["key"], prefix, row, basis)
        supplied = [key for key in fields if _number(row.get(key))]
        candidates = [key for key in supplied if key in basis] or supplied
        sign = 1 if match["sign"] == "正" else -1
        if not any(sign * row[key] > 0 for key in candidates):
            raise ValueError(f"{code} 个股理由中 {units[fields[0]]} 的方向缺少相符证据")
    for match in DIRECTION.finditer(text):
        prefix = text[: match.start()]
        if match.start() in checked or _other(prefix, match["key"]) or NEGATED.search(prefix):
            continue
        value = row.get(_fields(match["key"], prefix, row, basis)[0])
        if not _number(value) or (value if match["side"] == "入" else -value) <= 0:
            raise ValueError(f"{code} 个股理由中的资金净流方向缺少相符证据")


def describe(field, label, row, rows, stage, day):
    """After selection only. No lookahead, other batches, personal rankings or hindsight."""
    value = row[field]
    fact = dict(field=field, label=label, value=value)
    date_key = DATES.get(field, "at")
    at = row.get(date_key)
    if not at:
        return fact
    if date_key == "at" and len(at) == 8 and isinstance(day, str):
        at = day + " " + at
    fact["asof"] = at
    if field in depth50.UNITS and all(_number(row.get(k)) for k in depth50.UNITS):
        fact["reference"] = (
            f"买一 {row['bid1']:.2f} 元 · 卖一 {row['ask1']:.2f} 元 · 价差 {row['spreadYuan']:.2f} 元"
            f" · 五档买 {row['bidShares5']:,} 股 / 卖 {row['askShares5']:,} 股"
            f" · 委比 {row['imbalance5']:.3f}% · 挂单可撤，不表示成交或资金流向"
        )
    if (
        field in ("heldPeak", "heldTrough", "fromHeldPeakPct")
        and row.get("heldPeakAt")
        and row.get("heldTroughAt")
        and all(_number(row.get(k)) for k in ("price", "heldPeak", "heldTrough"))
    ):
        fact["reference"] = (
            f"从最早剩余批次买入起 · 采样高点 {row['heldPeak']:.2f} 元（{row['heldPeakAt']}）"
            f" · 低点 {row['heldTrough']:.2f} 元（{row['heldTroughAt']}） · 本次 {row['price']:.2f} 元"
            " · 仅反映采样，未必可成交"
        )
    if field in LIVE_FIELDS:
        fact["reference"] = "东方财富 · 盘中累计净额按成交单分类估算，与同一时段报价核对"
    if field == "sinceScanPct" and row.get("scanAt") and _number(row.get("scanPrice")):
        fact["reference"] = f"入围快照 {row['scanAt']} · {row['scanPrice']} 元 · 本次 {row['price']} 元"
    if field in ("vwap", "vwapGapPct", "volumeShares") and all(
        _number(row.get(k)) and row[k] > 0 for k in ("amountYi", "volumeShares", "vwap", "price")
    ):
        amount = Decimal(str(row["amountYi"])) * 10**8
        fact["reference"] = (
            f"同一报价 · 成交额 {amount:,.2f} 元 ÷ 成交量 {row['volumeShares']:,} 股"
            f" ≈ {row['vwap']:.4f} 元 · 现价 {row['price']:.2f} 元"
        )
    if date_key == "reportDay" and row.get("reportPublished"):
        fact["published"] = row["reportPublished"]
    if field not in COMPARABLE:
        return fact
    others = [
        other[field]
        for other in rows.values()
        if other["code"] != row["code"]
        and _number(other.get(field))
        and (date_key == "at" or other.get(date_key) == at)
    ]
    if len(others) >= 3:
        fact["comparison"] = dict(
            group="初选同批" if stage == "scout" else "判断名单",
            count=len(others),
            median=round(median(others), 6),
            below=sum(v < value for v in others),
            equal=sum(v == value for v in others),
        )
    return fact
