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

# The original unit of each field remains authoritative even when a label is abbreviated.
DATES = {
    **dict.fromkeys(("pct5", "pct20", "ma20", "volRatio", "drawdown60"), "seriesDay"),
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
    "scanPrice": "scanAt",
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
        "revenueGrowth",
    )
)
PERCENTS = frozenset(
    (
        "sinceScanPct",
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
        "revenueGrowth",
        "pnlPct",
        "sinceLastPct",
    )
)
MONEY = dict(
    price=1,
    scanPrice=1,
    ma20=1,
    vwap=1,
    amountYi=10**8,
    capYi=10**8,
    operatingCashYi=10**8,
    flowWan=10**4,
)
YUAN = {"元": 1, "万": 10**4, "万元": 10**4, "亿": 10**8, "亿元": 10**8}
SHARES = {"手": 100, "万手": 10**6, "亿手": 10**10, "股": 1, "万股": 10**4, "亿股": 10**8}
LABELS = {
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
    "roe": ("净资产收益率", "加权roe", "roe"),
    "margin": ("毛利率",),
    "debt": ("负债率", "资产负债率"),
    "profitGrowth": ("归母利润同比", "净利润同比", "归母净利润同比"),
    "revenueGrowth": ("营收同比", "营业收入同比"),
    "operatingCashYi": ("经营现金流净额",),
    "pnlPct": ("浮盈", "浮亏", "浮动盈亏率"),
    "pe": ("市盈率ttm", "pe(ttm)", "滚动市盈率"),
    "pb": ("市净率mrq", "pb(mrq)"),
}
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
    rf"(?<![a-z0-9])(?P<key>{LABEL})(?:为|是|约为|约|达|:|=|增长|下降)?"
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
CURRENT_FLOW = re.compile(r"(?:当前|今天|今日|当日|盘中|实时)(?:的)?主力(?:资金)?净(?:额|流入|流出)")
DIRECTION = re.compile(r"主力(?:资金)?净流(?P<side>入|出)(?!数据|情况|信息|方向|记录|证据|指标|与否|或)")


def _number(value):
    return type(value) in (int, float) and abs(value) < 10**18 and math.isfinite(value)


def _matches(key, row, number, unit):
    actual = Decimal(str(row[key]))
    if unit in SHARES:
        if key != "volumeShares":
            return False
        actual /= SHARES[unit]
    elif key == "volumeShares" and unit in ("亿", "万"):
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
    if actual * number <= 0 or key in ("price", "scanPrice", "ma20"):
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
    for match in CURRENT_FLOW.finditer(text):
        prefix = text[: match.start()]
        if (
            not OTHER.search(prefix)
            and not NEGATED.search(prefix)
            and row.get("flowDay") != row.get("at", "")[:10]
        ):
            raise ValueError(f"{code} 主力资金证据未覆盖当日")
    checked = set()
    for match in AMOUNT.finditer(text):
        key = match["key"]
        prefix = text[: match.start()]
        if (
            OTHER.search(prefix)
            or key in ("涨幅", "跌幅", "涨跌幅")
            and re.search(r"(?:\d+[日周月]|近[一两三十]日)$", prefix)
        ):
            continue
        checked.add(match.start())
        fields = KEYS[key]
        supplied = [field for field in fields if _number(row.get(field))]
        if not supplied:
            raise ValueError(f"{code} 个股理由缺少 {units[fields[0]]} 的数据证据")
        candidates = [field for field in supplied if field in basis] or supplied
        number = Decimal(match["value"].replace(",", ""))
        if key.endswith(("跌幅", "下跌", "净流出", "低开", "浮亏")) or "下降" in match[0]:
            number = -abs(number)
        if not any(_matches(field, row, number, match["unit"]) for field in candidates):
            raise ValueError(f"{code} 个股理由的 {units[candidates[0]]} 与本次数据证据不符")
    for match in SIGN.finditer(text):
        prefix = text[: match.start()]
        if OTHER.search(prefix) or NEGATED.search(prefix):
            continue
        fields = KEYS[match["key"]]
        supplied = [key for key in fields if _number(row.get(key))]
        candidates = [key for key in supplied if key in basis] or supplied
        sign = 1 if match["sign"] == "正" else -1
        if not any(sign * row[key] > 0 for key in candidates):
            raise ValueError(f"{code} 个股理由中 {units[fields[0]]} 的方向缺少相符证据")
    for match in DIRECTION.finditer(text):
        prefix = text[: match.start()]
        if match.start() in checked or OTHER.search(prefix) or NEGATED.search(prefix):
            continue
        value = row.get("flowWan")
        if not _number(value) or (value if match["side"] == "入" else -value) <= 0:
            raise ValueError(f"{code} 个股理由中的主力资金方向缺少相符证据")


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
