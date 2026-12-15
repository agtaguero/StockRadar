"""离线中文条件解析。只接受完整短句，未识别部分使整份草稿暂停执行。"""

import re
from decimal import Decimal
from unicodedata import normalize

from . import formula26, indicators26

FUNDS = {
    "main": ("主力净流入", "元"),
    "big": ("大单净流入", "元"),
    "super": ("超大单净流入", "元"),
    "streak": ("主力连续净流入", "日"),
}
EXTRA = {
    **FUNDS,
    "industry": ("行业", ""),
    "pe": ("市盈率 PE", "倍"),
    "pb": ("市净率 PB", "倍"),
    "roe": ("净资产收益率 ROE", "%"),
    "profitGrowth": ("净利润同比", "%"),
    "revenueGrowth": ("营收同比", "%"),
    "debt": ("资产负债率", "%"),
    "cashflow": ("经营现金流", "元"),
    "margin": ("毛利率", "%"),
    "holders": ("股东户数", "户"),
    "holderChange": ("股东户数变化率", "%"),
    "institution": ("机构持股占流通股", "%"),
}
_INDUSTRIES = set(
    "银行 医药生物 医药 半导体 电力设备 房地产 食品饮料 非银金融 电子元件 软件服务 汽车整车 通信设备 有色金属 公用事业 白酒 电子 传媒 航天航空 电力 煤炭 计算机 钢铁 机械设备 保险 证券".split()
)
_NAMES = {
    "市盈率|PE": "pe",
    "市净率|PB": "pb",
    "净资产收益率|ROE": "roe",
    "(?:营业收入|营收)同比(?:增长率|增速|增长)?": "revenueGrowth",
    "净利润同比(?:增长率|增速|增长)?": "profitGrowth",
    "资产负债率": "debt",
    "经营现金流": "cashflow",
    "毛利率": "margin",
    "股东户数变化率": "holderChange",
    "股东户数": "holders",
    "机构持股占流通股(?:比例)?": "institution",
    "主力(?:资金)?净流入(?:额)?": "main",
    "超大单净流入(?:额)?": "super",
    "大单净流入(?:额)?": "big",
    "涨跌幅|涨幅|涨了?|上涨": "change",
    "量比": "volumeRatio",
    "均线乖离(?:率)?|乖离率": "bias",
    "股价|收盘价|价格|现价": "close",
    "振幅": "amplitude",
    "成交(?:金)?额": "amount",
    "开盘缺口|高开": "gap",
    "移动均价|均线|MA": "ma",
    "RSI|相对强弱指标": "rsi",
    "KDJ的?K值?": "kdjK",
    "KDJ的?D值?": "kdjD",
    "KDJ的?J值?": "kdjJ",
    "CCI": "cci",
    "ADX": "adx",
    "ATR": "atr",
    "WR": "wr",
    "OBV": "obv",
    "布林带位置|BOLL位置": "bollPercent",
    "筹码获利占比": "chipProfit",
    "筹码平均成本": "chipCost",
}
_COMPARISONS = {
    ">=": "大于等于|不低于|不少于|不小于|至少|达到|>=|≥",
    "<=": "小于等于|不高于|不超过|不大于|至多|最多|<=|≤",
    ">": "大于|超过|高于|多于|高过|超|>",
    "<": "小于|低于|少于|不足|不到|<",
    "=": "等于|为|=",
}
_OPS = {word: op for op, words in _COMPARISONS.items() for word in words.split("|")}
_COMPARE = "|".join(sorted(_OPS, key=len, reverse=True))
_NUM = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
_VALUE = re.compile(
    rf"(?P<op>{_COMPARE})?(?P<num>{_NUM})(?P<unit>万亿|亿|万|千)?(?P<suffix>元|%|倍|户|日|天|股)?(?P<end>以上|以下)?"
)
_MA = r"(?:(\d+)([日天周月])?均线|MA(\d+)|MA\((\d+)\))"
_LINE = {"日": "D", "天": "D", "周": "W", "月": "M"}
_MONEY = {"万亿": 10**12, "亿": 10**8, "万": 10**4, "千": 1000}
_INVERSE = {">": "<", "<": ">", ">=": "<=", "<=": ">=", "=": "="}
_SPLIT = re.compile(
    r"(?:[,、;。!？?\n]+|同时满足|并且|以及|而且|同时|且|并|和|及|&+|或者|或是|或|\|+|\bAND\b|\bOR\b)"
)
_OR = {"或者", "或是", "或", "|", "||", "OR"}
_RISK = {"止盈": "takeProfit", "止损": "stopLoss"}
_NEG = re.compile(
    r"不要|不能|不得|不想|不含|不选|排除|除去|剔除|非(?!银)|未|没有|勿|不(?!低于|少于|小于|高于|超过|大于|足|到)"
)


def _number(match, metric, *, default=None):
    op, n, scale, suffix, end = match.groups()
    if op and end:
        raise ValueError("一个阈值请只用一个比较符")
    op = _OPS.get(op) or {"以上": ">=", "以下": "<="}.get(end, default)
    if not op:
        raise ValueError("请写明大于、小于或等于")
    unit = EXTRA[metric][1] if metric in EXTRA else indicators26.BY_KEY[metric]["unit"]
    if suffix and not (
        suffix == unit
        or unit == "亿元"
        and suffix == "元"
        or unit == "万股"
        and suffix == "股"
        or unit == "日"
        and suffix == "天"
    ):
        raise ValueError(f"单位应为{unit or '纯数值'}")
    if scale and unit not in ("元", "亿元", "户", "万股"):
        raise ValueError("该指标不使用金额单位")
    value = Decimal(n)
    if scale or suffix in ("元", "股"):
        value = value * _MONEY.get(scale, 1) / {"亿元": 10**8, "万股": 10000}.get(unit, 1)
    if abs(value) > 10**16 or value and abs(value) < Decimal("1e-12"):
        raise ValueError("数值超出范围")
    return op, float(value)


def _atom(s, industries):
    """一个原子条件或一个必须同时成立的区间。"""
    period = None
    streak = 1

    def period_of(unit):
        nonlocal period
        if unit:
            target = _LINE[unit]
            if period is not None and target != period:
                raise ValueError("请核对日、周、月周期")
            period = target

    def cond(key, op, value, n=None):
        if key in EXTRA:
            if period is not None or streak != 1 or n is not None:
                raise ValueError("快照指标不支持历史周期")
            return dict(metric=key, op=op, value=value)
        if n is None:
            n = indicators26.BY_KEY[key]["days"]
        return formula26._leaf(
            dict(metric=key, days=n, op=op, value=value, period=period or "D", streak=streak)
        )

    s = re.sub(r"^(?:今天|今日|当日|最新)(?:的)?", "", s)
    m = re.fullmatch(
        r"(?:主力(?:资金)?)?连续(\d+)[日天](?:主力(?:资金)?)?净流入|主力(?:资金)?(?:连续)?净流入(?:连续)?(\d+)[天日]",
        s,
    )
    if m and "主力" in s:
        count = int(m[1] or m[2])
        if not 1 <= count <= 9999:
            raise ValueError("主力连续净流入天数应为 1 至 9999")
        return [cond("streak", ">=", count)]
    s = re.sub(r"^(?:最近|近)?(\d+)([日天周月])连续", r"连续\1\2", s)
    m = re.match(r"([日周月])线(?:的)?", s)
    if m:
        period_of(m[1])
        s = s[m.end() :]
    m = re.match(r"连续(\d+)([日天周月])", s)
    if m:
        streak = int(m[1])
        period_of(m[2])
        s = s[m.end() :]
    if s in (
        "MACD金叉",
        "MACD出现金叉",
        "MACD死叉",
        "MACD出现死叉",
        "均线多头",
        "均线多头排列",
        "多头排列",
    ):
        return [cond("macdGold" if "金叉" in s else "macdDeath" if "死叉" in s else "maBull", "=", 1)]
    if s in ("涨", "上涨", "收涨", "下跌", "跌", "收跌"):
        return [cond("change", ">" if "涨" in s else "<", 0)]
    if s in ("价涨量缩", "价跌量增"):
        return [cond("divergence", "=", -1 if s == "价涨量缩" else 1)]
    m = re.fullmatch(
        r"(?:收盘价?|股价|价格|现价)?(?:在|位于)?(站上|站稳|高于|大于|>|>=|≥|跌破|下穿|向下跌破|上穿|向上突破|突破|低于|小于|<|<=|≤|回踩|靠近)?"
        + _MA
        + r"(以上|之上|上方|以下|之下|下方)?",
        s,
    )
    if m and bool(m[1]) != bool(m[6]):
        n = int(m[2] or m[4] or m[5])
        period_of(m[3])
        if m[1] in ("回踩", "靠近"):
            return [cond("bias", ">=", -2, n), cond("bias", "<=", 2, n)]
        if m[1] in ("跌破", "下穿", "向下跌破", "上穿", "向上突破", "突破"):
            return [cond("priceCross", "<" if m[1] in ("跌破", "下穿", "向下跌破") else ">", 0, n)]
        op = _OPS.get(m[1]) or ("<" if m[6] in ("以下", "之下", "下方") else ">")
        if m[6] in ("以上", "以下"):
            op += "="
        return [cond("bias", op, 0, n)]
    m = re.fullmatch(
        r"(?:收盘价?|股价)?(?:突破|创|创新高)(?:近|前)?(\d+)([日天周月])(?:新高|前高|最高价|高点)", s
    )
    if m:
        period_of(m[2])
        return [cond("breakout", ">", 0, int(m[1]))]
    m = re.fullmatch(r"(?:收盘价?|股价)?(站上|突破|跌破|低于)(?:布林带?|BOLL)(上轨|中轨|下轨)", s)
    if m:
        return [
            cond(
                "bollPercent",
                "<" if m[1] in ("跌破", "低于") else ">",
                {"上轨": 100, "中轨": 50, "下轨": 0}[m[2]],
            )
        ]
    if s == "主力净流出" or s == "主力资金净流出":
        return [cond("main", "<", 0)]
    m = re.fullmatch(
        rf"成交量(?:是|为|比)?({_COMPARE})(?:此前|过去|前|近)?(\d+)([天日周月])(?:平均成交量|均量)(?:的?({_NUM})倍)?",
        s,
    )
    if m:
        period_of(m[3])
        return [cond("volumeRatio", _OPS[m[1]], float(m[4] or "1"), int(m[2]))]
    if s in ("放量", "缩量", "成交量放大", "成交量萎缩"):
        return [cond("volumeRatio", ">" if s in ("放量", "成交量放大") else "<", 1)]
    if s.startswith(("放量", "缩量")):
        if s[2:].startswith(("放量", "缩量")):
            raise ValueError("请分别设置量比条件")
        rest = _atom(s[2:], industries)
        for c in rest:
            if "period" in c and (period or streak != 1):
                if c["period"] != "D" or c["streak"] != 1:
                    raise ValueError("请分别设置周期与连续天数")
                c.update(period=period or "D", streak=streak)
        return [cond("volumeRatio", ">" if s.startswith("放量") else "<", 1), *rest]
    m = re.fullmatch(
        r"(?:(?:所属)?(?:行业|板块)(?:是|为|=|:)?)?([\u4e00-\u9fffA-Z0-9]{2,20}?)(?:行业|板块)?", s
    )
    if m and m[1] in industries:
        return [cond("industry", "=", m[1])]
    m = re.match(r"(?:最近|近|前)?(\d+)([日天周月])(?:的|累计)?", s)
    n = None
    if m:
        period_of(m[2])
        n = int(m[1])
        s = s[m.end() :]
    m = re.fullmatch(r"(回撤|跌幅|下跌|主力(?:资金)?净流出)(.+)", s)
    if m and (threshold := _VALUE.fullmatch(m[2])):
        metric = {"回撤": "drawdown", "跌幅": "change", "下跌": "change"}.get(m[1], "main")
        op, value = _number(threshold, metric)
        if value < 0:
            raise ValueError("请用正数表示跌幅、回撤或净流出")
        result = [cond(metric, _INVERSE[op], -value, n)]
        if metric != "drawdown" and op in ("<", "<="):
            result.append(cond(metric, "<", 0, n))
        return result
    for pattern, metric in _NAMES.items():
        m = re.match(pattern, s)
        if not m:
            continue
        rest = s[m.end() :]
        if not rest and metric in FUNDS:
            return [cond(metric, ">", 0, n)]
        if metric not in EXTRA and indicators26.BY_KEY[metric]["days"]:
            parm = re.match(r"\((\d+)\)|([0-9]+)(?=[<>=≥≤]|大于|小于|低于|高于)", rest)
            if parm:
                if n is not None:
                    raise ValueError("指标参数重复")
                n = int(parm[1] or parm[2])
                rest = rest[parm.end() :]
        a = _VALUE.fullmatch(rest)
        if a:
            op, value = _number(a, metric)
            return [cond(metric, op, value, n)]
        span = re.fullmatch(r"(?:在|介于|为)?(.+?)(?:至|到|~|-|—)(.+?)(?:之间)?", rest)
        if span and (a := _VALUE.fullmatch(span[1])) and (b := _VALUE.fullmatch(span[2])):
            if a["op"] or b["op"] or a["end"] or b["end"]:
                raise ValueError("区间无需额外比较符")
            if not a["unit"] and not a["suffix"] and b["unit"]:
                a = _VALUE.fullmatch(span[1] + b["unit"] + (b["suffix"] or ""))
            _, lo = _number(a, metric, default=">=")
            _, hi = _number(b, metric, default="<=")
            if lo > hi:
                raise ValueError("区间下限比上限大")
            return [cond(metric, ">=", lo, n), cond(metric, "<=", hi, n)]
    if _NEG.search(s):
        raise ValueError("无法确定否定范围，请改用明确的比较符")
    raise ValueError("未识别完整条件，请用逗号分隔并核对指标、比较符和数值")


def _group(parts, links):
    if not parts:
        return None
    if len(links) > 1:
        raise ValueError("同一侧同时出现「且」和「或」，请在策略工坊明确分组")
    if "any" in links:
        return dict(
            logic="any",
            conditions=[x[0] if len(x) == 1 else dict(logic="all", conditions=x) for x in parts],
        )
    return dict(logic="all", conditions=[item for x in parts for item in x])


def parse(text, industries=()):
    if not isinstance(text, str) or not text.strip() or len(text) > 600:
        raise ValueError("请输入 1 至 600 字的选股条件")
    s = normalize("NFKC", text).strip().upper().replace("−", "-")
    s = re.sub(r"\s+(AND|OR)\s+", lambda m: "且" if m[1] == "AND" else "或", s)
    s = re.sub(
        r"(?<=[\d%倍元线叉])\s+(?=PE|PB|ROE|RSI|MACD|量比|涨幅|站上|跌破|上穿|下穿|成交额|主力|买入|卖出|止盈|止损)",
        ",",
        s,
    )
    s = re.sub(r"(?<=[\d%元倍])(?=止盈|止损)", ",", s)
    s = re.sub(r"(?<=\d)\s+(?=\d)", ",", s)
    s = re.sub(r"[ \t\r]+", "", s)
    s = re.sub(
        r"^(?:请)?(?:帮我|给我)?(?:筛选出?|选出|找出|寻找|查找|选股|找|挑选|筛出|选择)(?:所有|符合)?(?:的)?[:：]?",
        "",
        s,
    )
    s = re.sub(r"(?:的)?(?:股票|个股|A股|标的|公司|(?<![万亿\d])股)(?:[。?])?$", "", s)
    s = re.sub(r"(?:短线|波段)(?:策略|选股)?:", "", s, count=1) if s.startswith(("短线", "波段")) else s
    all_industries = _INDUSTRIES | {k.upper() for k in industries if k}
    for industry in sorted(all_industries, key=len, reverse=True):
        if s.endswith("的" + industry):
            s = s[: -len(industry) - 1] + "," + industry
            break
        if s.startswith(industry):
            tail = re.sub(r"^(?:板块|行业)?(?:中|里)?的?", "", s[len(industry) :])
            if tail and re.match(r"(?:PE|PB|ROE|主力|量比|近\d|股价|涨幅|市盈率|市净率|成交额)", tail):
                s = industry + "," + tail
            break
    parts = {"buy": [], "sell": []}
    links = {"buy": set(), "sell": set()}
    notes = []
    issues = []
    extra = []
    risk = {}
    side = "buy"
    tokens = re.split("(" + _SPLIT.pattern + ")", s)
    for i in range(0, len(tokens), 2):
        raw = tokens[i]
        link = "any" if i and tokens[i - 1] in _OR else "all"
        if not raw:
            if link == "any" or i + 1 < len(tokens) and tokens[i + 1] in _OR:
                issues.append("「或」的两侧须有明确条件")
            continue
        try:
            item = raw
            m = re.match(r"(买入|买点|入场|卖出|卖点|出场|退出)(?:条件|信号)?(?:为|:)?", item)
            if m:
                side = "buy" if m[1] in ("买入", "买点", "入场") else "sell"
                item = item[m.end() :]
                if not item:
                    raise ValueError("请在买卖标记后写出条件")
            end = re.search(r"(?:时|就|则|后)?(买入|入场|卖出|离场|退出|出场)$", item)
            if end:
                side = "buy" if end[1] in ("买入", "入场") else "sell"
                item = item[: end.start()]
            if re.fullmatch(r"(?:非|剔除|排除|不要|不含|去掉|过滤)ST(?:股|股票)?", item):
                if link == "any":
                    raise ValueError("股票池限制不能用于「或」")
                notes.append("股票池默认剔除名称含 ST 或「退」的股票，名称缺失的代码无法核实。")
                continue
            m = re.fullmatch(rf"(止盈|止损)(?:设为|为|:|=)?({_NUM})%?", item)
            if m:
                if link == "any" or _RISK[m[1]] in risk:
                    raise ValueError("请分别设置一个止盈与一个止损")
                limit = 100 if m[1] == "止损" else 1000
                if not 0 <= float(m[2]) <= limit:
                    raise ValueError(f"幅度须为 0 至 {limit}%")
                risk[_RISK[m[1]]] = float(m[2])
                continue
            terms = _atom(item, all_industries)
            if link == "any" and not parts[side]:
                raise ValueError("「或」只适用于同一侧的技术条件")
            if any(t["metric"] in EXTRA for t in terms):
                if side == "sell" or link == "any" or any(t["metric"] not in EXTRA for t in terms):
                    raise ValueError("快照仅支持用「且」连接的选股条件")
                extra.extend(terms)
            else:
                if parts[side]:
                    links[side].add(link)
                parts[side].append(terms)
            if re.search("回踩|靠近", item):
                notes.append("回踩按收盘价在均线上下 2% 内计算。")
            if any(t["metric"] == "priceCross" for t in terms):
                notes.append("穿越需比较前后两次收盘与各自均线。上穿记 1，跌破记 −1，未穿越记 0。")
            elif re.search("站上|跌破|站稳|突破|创.*高", item):
                notes.append("按收盘相对位置判断，不要求首次穿越。前高取此前 N 根的最高价。")
            if re.search("量比|放量|缩量|成交量", item):
                notes.append("量比用本期量除以前 N 期均量，默认 N=5。放量大于 1，缩量小于 1。")
            if "回撤" in item:
                notes.append("回撤按收盘价相对含当期的 N 期最高收盘价跌幅计算，默认 N=20。")
            if re.search("主力.*连续|连续.*主力", item):
                notes.append("主力连续净流入按最近可核实的连续交易日数计算，历史记录有限时可能低估。")
            if re.search("今日|今天|当日|最新", item):
                notes.append("技术指标采用本地最近已确认的收盘日，请核对筛选日期。")
        except ValueError as exc:
            issues.append(f"「{raw}」{exc}")
    rule = None
    try:
        if len(extra) > 20:
            raise ValueError("快照筛选最多 20 条")
        if extra and any("any" in logic for logic in links.values()):
            raise ValueError("快照与技术条件组合时仅支持「且」")
        if parts["buy"]:
            rule = formula26.normalize(
                dict(
                    name="中文选股策略",
                    buy=_group(parts["buy"], links["buy"]),
                    sell=_group(parts["sell"], links["sell"]),
                    **risk,
                )
            )
        elif parts["sell"] or risk or not extra:
            raise ValueError("请至少提供一条买入条件。")
    except ValueError as exc:
        issues.append(str(exc))
    return dict(
        rule=rule,
        extra=extra,
        issues=issues,
        notes=list(dict.fromkeys(notes)),
        canTest=bool(rule and not issues and not extra),
    )
