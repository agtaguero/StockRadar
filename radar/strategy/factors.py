"""Transparent close-of-day factor library.

Use the exact same observations, gates and percentile ranks for scans and replay.
There is no cross-day fit and no assumption that an absent value is neutral.
"""

import copy
import math
import operator
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from radar.market import corporate_actions as rights33
from radar.market import dataset as point52
from radar.strategy import indicators as indicators26

VERSION = "5.3.0"
# title, unit, group, minimum uninterrupted bar count, explanation
FIELDS = {
    "price": ("收盘价", "元", "量价", 1, "当日未复权收盘"),
    "pe": ("市盈率 PE", "倍", "价值", 1, "当日估值，非正数不可比"),
    "pb": ("市净率 PB", "倍", "价值", 1, "当日估值，非正数不可比"),
    "industryPE": ("相对同行估值", "%", "价值", 1, "PE 相对当日同行中位数的溢价，至少 2 只"),
    "roe": ("净资产收益率 ROE", "%", "质量", 1, "可见财报累计口径，非年化"),
    "margin": ("毛利率", "%", "质量", 1, "可见财报毛利率"),
    "debt": ("资产负债率", "%", "质量", 1, "可见财报负债占资产的比例"),
    "cashflow": ("经营现金流", "元", "质量", 1, "可见财报经营活动净现金流"),
    "revenueGrowth": ("营收增长", "%", "成长", 1, "可见财报营业收入同比"),
    "profitGrowth": ("利润增长", "%", "成长", 1, "可见财报净利润同比"),
    **{
        f"ret{i}": (f"{i} 日涨幅", "%", "动量", i + 1, f"与 {i} 个交易日前收盘相比")
        for i in (1, 3, 5, 10, 20, 60, 120, 250)
    },
    **{
        f"ma{i}": (f"{i} 日均线乖离", "%", "量价", i, f"收盘相对 {i} 日收盘均值偏离")
        for i in (5, 10, 20, 60, 120, 250)
    },
    **{
        f"cross{i}": (f"穿越 {i} 日均线", "", "量价", i + 1, "上穿为 1，跌破为 −1，未穿越为 0")
        for i in (5, 10, 20, 30, 60, 120, 250)
    },
    "reversal": ("短期反转", "%", "反转", 6, "过去 5 日涨幅取反"),
    "peak": ("突破前高", "%", "量价", 21, "收盘相对之前 20 日最高价"),
    "draw": ("距近期高点", "%", "反转", 20, "收盘相对含当日 20 日最高收盘价"),
    "volume": ("成交量", "股", "量价", 1, "当日成交股数"),
    "volumeRatio": ("相对成交量", "倍", "量价", 6, "当日成交量除以此前 5 日均量"),
    "amount": ("成交额", "元", "流动性", 1, "当日成交额"),
    "liquidity": ("20 日平均成交额", "元", "流动性", 20, "含当日的平均成交额"),
    "main": ("主力净流入", "元", "资金", 1, "当日资金快照，分类因来源而异"),
    "big": ("大单净流入", "元", "资金", 1, "当日资金快照"),
    "super": ("超大单净流入", "元", "资金", 1, "当日资金快照"),
    "inflow": ("主力净额占比", "%", "资金", 1, "当日主力净流入除以成交额"),
    "streak": ("连续流入", "日", "资金", 1, "已观测连续净流入天数，下限受缺档影响"),
    "net5": ("5 日净流入", "元", "资金", 1, "至少连续 5 个交易日的主力净流入之和"),
    "volatility": ("20 日波动率", "%", "风险", 21, "20 个日收益率的总体标准差，非年化"),
    "industry": ("行业强度", "%", "行业", 6, "池内同行 5 日涨幅中位数，至少 2 只"),
    "relative": ("跑赢同行", "百分点", "行业", 6, "5 日涨幅减同行中位数"),
    "breadth": ("池内上涨比例", "%", "环境", 2, "池内当日上涨的比例，至少 2 只"),
    "dividend": (
        "已知股息率",
        "%",
        "事件",
        1,
        "过去 365 天已知税前现金分红，按送转摊薄后除以收盘价，仅作下限",
    ),
    "age": ("财报披露距今", "天", "事件", 1, "距本次可见财报公告的自然天数"),
}
OPS = {
    ">": operator.gt,
    "<": operator.lt,
    ">=": operator.ge,
    "<=": operator.le,
    "=": operator.eq,
    "!=": operator.ne,
}
TEMPLATES = {}


def _add(key, name, horizon, description, risk, weights, required, gates=(), coverage=70, score=55):
    TEMPLATES[key] = dict(
        key=key,
        name=name,
        horizon=horizon,
        description=description,
        risk=risk,
        version=VERSION,
        factors=[
            dict(
                key=k,
                weight=abs(v),
                direction="high" if v > 0 else "low",
                required=k in required.split(),
            )
            for k, v in weights.items()
        ],
        filters=[dict(key=k, op=o, value=v) for k, o, v in gates],
        minCoverage=coverage,
        minScore=score,
        limit=10,
    )


_add(
    "balance",
    "多因子均衡",
    "波段",
    "同时考察盈利、估值、趋势、资金和波动，避免单个指标主导。",
    "风格切换或部分财务资料缺失时可能落后。",
    dict(roe=20, pe=-20, ret20=20, inflow=15, volatility=-15, amount=10),
    "ret20",
    coverage=65,
)
_add(
    "breakout",
    "强势突破",
    "短线",
    "收盘突破前 20 日高点，量能同步放大。",
    "跳空高开、涨停或假突破会影响次日执行。",
    dict(peak=35, volumeRatio=30, ret5=15, inflow=10, amount=10),
    "peak volumeRatio",
    [("peak", ">", 0), ("volumeRatio", ">", 1)],
)
_add(
    "leader",
    "龙头回调",
    "短线",
    "关注中期领先、短期回落且仍站在 20 日均线上方的股票。",
    "回调可能演变成趋势反转。",
    dict(ret20=30, relative=15, reversal=25, volumeRatio=-15, amount=15),
    "ret20 reversal",
    [("ret20", ">", 0), ("ret5", "<", 0), ("ma20", ">", 0)],
)
_add(
    "flow",
    "资金持续流入",
    "短线",
    "至少连续两日主力净流入，并核对资金量与成交额。",
    "主力分类取决于数据源，大额成交不等于机构主动买入。",
    dict(streak=30, inflow=30, net5=25, amount=15),
    "streak inflow",
    [("streak", ">=", 2), ("main", ">", 0)],
)
_add(
    "rebound",
    "超跌反弹",
    "短线",
    "近五日有明显回撤，今天收涨，结合交易量观察企稳。",
    "弱势股可能继续下跌，注意流动性。",
    dict(reversal=35, ret1=20, volumeRatio=20, volatility=-15, amount=10),
    "reversal ret1",
    [("reversal", ">=", 3), ("ret1", ">", 0)],
)
_add(
    "rotation",
    "行业轮动",
    "波段",
    "先识别同行整体走强，再挑选跑赢同行的股票。",
    "样本稀少或行业划分变化可能造成偏差。",
    dict(industry=35, relative=25, ret20=20, inflow=10, amount=10),
    "industry relative",
    [("industry", ">", 0), ("relative", ">", 0)],
)
_add(
    "trend",
    "趋势跟随",
    "波段",
    "中长期涨幅配合均线和波动，要求收盘在 20 日均线上方。",
    "横盘期容易出现反复交易。",
    dict(ret20=30, ret60=25, ma20=15, volatility=-20, liquidity=10),
    "ret20 ma20",
    [("ma20", ">", 0), ("ret20", ">", 0)],
)
_add(
    "value",
    "高质量低估值",
    "长线",
    "关注持续盈利能力、财务负担和同行估值折价。",
    "低估值可能反映经营风险。跨行业负债率口径有差异。",
    dict(roe=25, pe=-25, pb=-15, industryPE=-10, debt=-15, margin=10),
    "roe pe",
    [("roe", ">", 0)],
)
_add(
    "growth",
    "成长与盈利改善",
    "长线",
    "要求营收、利润同比增长，兼顾盈利能力和财报时效。",
    "低基数、非经常性损益可能放大增速。",
    dict(revenueGrowth=25, profitGrowth=30, roe=20, margin=10, debt=-10, age=-5),
    "revenueGrowth profitGrowth roe",
    [("revenueGrowth", ">", 0), ("profitGrowth", ">", 0), ("roe", ">", 0)],
)
_add(
    "dividend",
    "高股息低波动",
    "长线",
    "过去一年存在可核对的派息，兼顾波动率与负债。",
    "仅用留档的已知派息，分红不保证持续，也不代表预期收益。",
    dict(dividend=40, volatility=-30, debt=-15, roe=15),
    "dividend volatility",
    [("dividend", ">", 0)],
)


def valid_number(v):
    return type(v) in (int, float) and -1e25 < v < 1e25 and math.isfinite(v)


def validate(spec, fields=FIELDS):
    if (
        not isinstance(spec, dict)
        or not isinstance(spec.get("factors"), list)
        or not 1 <= len(spec["factors"]) <= 20
    ):
        raise ValueError("请设置 1 至 20 个因子")
    seen = set()
    for f in spec["factors"]:
        if not isinstance(f, dict) or not isinstance(f.get("key"), str) or f["key"] not in fields:
            raise ValueError("未知评分因子")
        if f["key"] in seen:
            raise ValueError("同一因子不能重复计分")
        seen.add(f["key"])
        if (
            type(f.get("required")) is not bool
            or f.get("direction") not in ("high", "low")
            or not valid_number(f.get("weight"))
            or not 0 < f["weight"] <= 100
        ):
            raise ValueError("请核对因子方向、必需标记和正权重")
    if not math.isclose(sum(f["weight"] for f in spec["factors"]), 100, abs_tol=0.00001):
        raise ValueError("评分权重之和需要等于 100%")
    gates = spec.get("filters")
    if not isinstance(gates, list) or len(gates) > 20:
        raise ValueError("最多 20 个入选条件")
    for g in gates:
        if (
            not isinstance(g, dict)
            or not isinstance(g.get("key"), str)
            or g["key"] not in fields
            or not isinstance(g.get("op"), str)
            or g["op"] not in OPS
            or not valid_number(g.get("value"))
        ):
            raise ValueError("请核对入选条件")
    for k, lo, hi in (("minScore", 0, 100), ("minCoverage", 1, 100), ("limit", 1, 100)):
        if type(spec.get(k)) is not int or not lo <= spec[k] <= hi:
            raise ValueError("请核对最低分、有效权重或入选上限")
    return spec


def catalog():
    return dict(templates=TEMPLATES, fields=FIELDS, version=VERSION)


def template(key):
    if not isinstance(key, str) or key not in TEMPLATES:
        raise ValueError("请选择策略库中的版本")
    return validate(copy.deepcopy(TEMPLATES[key]))


def pct(a, b):
    if valid_number(a) and valid_number(b) and b > 0:
        return 100 * (a - b) / b


def adjusted(p, events):
    if not p.bars or not events or not any(p.bars[0]["date"] <= d <= p.day for d in events):
        return p.bars
    window = rights33.project({b["date"]: dict(bar=b) for b in p.bars}, events, p.day)
    return [window[d]["bar"] for d in sorted(window)]


def cash_yield(events, day, price):
    if not events or not price or price <= 0:
        return
    after = str(date.fromisoformat(day) - timedelta(days=365))
    cash = 0.0
    for d in sorted(events):
        if after < d <= day:
            x = events[d]
            cash = (cash + x["cash"] / 10) / (1 + float(rights33.ratio(x)))
    # No cash events means unknown coverage, not a zero yield.
    if cash > 0:
        return cash / price * 100


@dataclass(slots=True)
class Sample:
    code: str
    day: str
    name: str
    industry: str
    reason: str
    member: bool
    features: dict
    bar: dict
    previous: dict
    status: str
    proof: dict | None
    opening: str = ""


def inputs(spec):
    return {f["key"] for k in ("factors", "filters") for f in spec[k]}


def expand(fields):
    fields = set(fields)
    if fields.intersection(("industry", "relative")):
        fields.add("ret5")
    if "industryPE" in fields:
        fields.add("pe")
    fields.update(("ret1", "breadth"))
    return fields


def values(p, bars, events, fields):
    if not bars:
        return {}
    t = bars[-1]
    price = t["close"]
    q = p.info.get("value", {})
    report = p.info.get("report", {})
    flow = p.info.get("stock", {})
    f = dict(price=price, volume=t.get("volume"), amount=t.get("amount"))
    for k in ("pe", "pb"):
        if valid_number(q.get(k)) and q[k] > 0:
            f[k] = q[k]
    for k in ("roe", "debt", "margin", "cashflow", "profitGrowth", "revenueGrowth"):
        f[k] = report.get(k)
    if report.get("notice") and report["notice"] <= p.day:
        f["age"] = (date.fromisoformat(p.day) - date.fromisoformat(report["notice"])).days
    for k in ("main", "big", "super", "streak", "net5"):
        f[k] = flow.get(k)
    if valid_number(f["main"]) and f["amount"] and f["amount"] > 0:
        f["inflow"] = 100 * f["main"] / f["amount"]
    if "dividend" in fields:
        f["dividend"] = cash_yield(events, p.day, price)
    count = len(bars)
    for k in fields:
        if k not in FIELDS or FIELDS[k][3] > count:
            continue
        if k.startswith("ret"):
            f[k] = pct(price, bars[-int(k[3:]) - 1]["close"])
        elif k.startswith("ma") and k[2:].isdigit():
            n = int(k[2:])
            f[k] = pct(price, sum(b["close"] for b in bars[-n:]) / n)
        elif k.startswith("cross"):
            n = int(k[5:])
            f[k] = indicators26._rolling("priceCross", n, bars[-n - 1 :])
        elif k == "reversal":
            f[k] = -pct(price, bars[-6]["close"])
        elif k == "peak":
            f[k] = pct(price, max(b["high"] for b in bars[-21:-1]))
        elif k == "draw":
            f[k] = pct(price, max(b["close"] for b in bars[-20:]))
        elif k == "volumeRatio":
            total = sum(b["volume"] for b in bars[-6:-1])
            if total > 0:
                f[k] = 5 * t["volume"] / total
        elif k == "liquidity":
            amounts = [b.get("amount") for b in bars[-20:]]
            if all(valid_number(v) and v > 0 for v in amounts):
                f[k] = sum(amounts) / 20
        elif k == "volatility":
            changes = [pct(b["close"], a["close"]) for a, b in zip(bars[-21:-1], bars[-20:])]
            mean = sum(changes) / 20
            f[k] = math.sqrt(sum((x - mean) ** 2 for x in changes) / 20)
    return {k: f[k] for k in fields if valid_number(f.get(k))}


def observation(p, events, fields, detail):
    bars = adjusted(p, events)
    f = values(p, bars, events, fields)
    prev = p.bars[-2] if len(p.bars) >= 2 else {}
    proof = None
    if detail:
        proof = dict(
            p.evidence(),
            window=bars[0]["date"] if bars else "",
            contiguous=len(bars),
            dividends=[v for d, v in events.items() if d <= p.day],
            flows=p.info.get("stock", {}).get("window", [])[:5],
            disclosures={
                k: p.security[k] for k in ("industry", "trade", "listed", "st") if k in p.security
            },
        )
    reason = p.reason
    if not reason and ("ST" in p.name.upper() or "退" in p.name):
        reason = "名称含风险或退市标记"
    return Sample(
        p.code,
        p.day,
        p.name,
        p.industry,
        reason,
        p.member,
        f,
        p.price.get("bar") or {},
        prev,
        p.status,
        proof,
        p.opening,
    )


def observations(data, fields, *, detail=False, events=None, custom=None, execution=False):
    fields = expand(fields)
    first = str(date.fromisoformat(data.days[0]) - timedelta(days=420))
    if events is None:
        events, _ = rights33.schedule(
            data.db,
            data.mode,
            data.codes,
            first,
            data.days[-1],
            data.clock,
            "known" if data.strict else "published",
        )
    warmup = max(FIELDS[k][3] for k in fields if k in FIELDS)
    rows = {day: {} for day in data.days}
    flows = bool(fields.intersection({"net5", "streak"}))
    for p in data.points(warmup, flow_window=flows, execution=execution):
        s = observation(p, events.get(p.code, {}), fields, detail)
        rows[p.day][p.code] = s
    for day, row in rows.items():
        point52.check(data.token)
        cross_section(row)
        if custom:
            for s in row.values():
                custom(s.features)
    return rows


def cross_section(rows):
    groups = defaultdict(lambda: defaultdict(list))
    returns = []
    for s in rows.values():
        if s.reason or not s.member:
            continue
        f = s.features
        if "ret1" in f:
            returns.append(f["ret1"])
        if s.industry and s.industry not in ("未知", "其他", "—"):
            for k in ("ret5", "pe"):
                if k in f:
                    groups[s.industry][k].append(f[k])
    medians = {
        (g, k): statistics.median(a) for g, v in groups.items() for k, a in v.items() if len(a) >= 2
    }
    breadth = 100 * sum(v > 0 for v in returns) / len(returns) if len(returns) >= 2 else None
    for s in rows.values():
        if s.reason or not s.member:
            continue
        f = s.features
        mid = medians.get((s.industry, "ret5"))
        if mid is not None:
            f["industry"] = mid
            if "ret5" in f:
                f["relative"] = f["ret5"] - mid
        pe = medians.get((s.industry, "pe"))
        if pe is not None and "pe" in f:
            f["industryPE"] = pct(f["pe"], pe)
        if breadth is not None:
            f["breadth"] = breadth


def ranks(values):
    """Ascending percentile (midrank on ties). Singletons have no valid comparator."""
    n = len(values)
    if n < 2:
        return {}
    pairs = sorted((value, code) for code, value in values.items())
    out = {}
    i = 0
    while i < n:
        j = i + 1
        while j < n and pairs[i][0] == pairs[j][0]:
            j += 1
        value = 50 * (i + j - 1) / (n - 1)
        for _, code in pairs[i:j]:
            out[code] = value
        i = j
    return out


def environment(rows):
    a = [v.features["ret1"] for v in rows.values() if not v.reason and v.member and "ret1" in v.features]
    breadth = 100 * sum(v > 0 for v in a) / len(a) if len(a) >= 2 else None
    label = (
        "样本不足"
        if breadth is None
        else "多数上涨"
        if breadth >= 60
        else "多数走弱"
        if breadth <= 40
        else "涨跌分化"
    )
    return dict(size=len(a), breadth=breadth, label=label, median=statistics.median(a) if a else None)


def matches(gate, value):
    return valid_number(value) and OPS[gate["op"]](value, gate["value"])


def rank(rows, spec, *, fields=FIELDS, detail=False, token=None):
    validate(spec, fields)
    peers = {s.code: s for s in rows.values() if not s.reason and s.member}
    distributions = {}
    for f in spec["factors"]:
        point52.check(token)
        k = f["key"]
        series = {c: s.features[k] for c, s in peers.items() if valid_number(s.features.get(k))}
        distributions[k] = (len(series), ranks(series))
    result = []
    for i, r in enumerate(rows.values()):
        if i % 128 == 0:
            point52.check(token)
        if not r.member:
            continue
        facts = r.features
        missing = []
        reasons = [r.reason] if r.reason else []
        if spec.get("industryName") and r.industry != spec["industryName"]:
            reasons.append("行业不匹配" if r.industry else "缺少行业")
        before = len(reasons)
        passed = False
        gates = []
        for g in spec["filters"]:
            k = g["key"]
            value = facts.get(k)
            ok = matches(g, value)
            passed |= ok
            if not ok:
                if value is None:
                    missing.append(k)
                    reasons.append("缺少" + fields[k][0])
                else:
                    reasons.append("未达" + fields[k][0] + g["op"] + str(g["value"]) + fields[k][1])
            if detail:
                gates.append(dict(g, actual=value, ok=ok))
        if spec.get("entryLogic") == "any" and passed:
            del reasons[before:]
        total = 0.0
        weight = 0
        parts = []
        for f in spec["factors"]:
            k = f["key"]
            n, p = distributions[k]
            ratio = p.get(r.code)
            if ratio is None:
                missing.append(k)
                if f["required"]:
                    why = "缺少" if facts.get(k) is None else "同组不足 2 只 · "
                    reasons.append(why + fields[k][0])
            else:
                if f["direction"] == "low":
                    ratio = 100 - ratio
                weight += f["weight"]
                total += ratio * f["weight"]
            if detail:
                parts.append(dict(f, value=facts.get(k), ratio=ratio, n=n))
        score = total / weight if weight else None
        if weight + 1e-7 < spec["minCoverage"]:
            reasons.append("可用权重不足")
        if score is not None and score + 1e-8 < spec["minScore"]:
            reasons.append("未达最低分")
        if detail:
            for part in parts:
                part["contribution"] = (
                    round(part["weight"] * part["ratio"] / weight, 4)
                    if part["ratio"] is not None
                    else None
                )
        item = dict(
            code=r.code,
            name=r.name,
            industry=r.industry,
            score=round(score, 6) if score is not None else None,
            coverage=round(weight, 5),
            eligible=not reasons,
            missing=bool(missing),
            picked=False,
            reason=reasons[0] if reasons else "",
            rank=None,
        )
        if detail:
            positives = [a for a in parts if a["ratio"] is not None]
            top = max(positives, key=lambda a: a["contribution"], default=None)
            risks = []
            if "缺少" in r.status:
                risks.append(r.status)
            if facts.get("age", 0) > 180:
                risks.append("最近可见财报披露已超过半年")
            if facts.get("ret1", 0) > 7:
                risks.append("当日涨幅较大，次日价格和成交存在不确定性")
            if missing and not r.reason:
                risks.append("部分数据或比较样本不足，按实际可用权重折算")
            item.update(
                parts=parts,
                gates=gates,
                proof=r.proof,
                risks=risks,
                reasons=list(dict.fromkeys(reasons)),
                top=fields[top["key"]][0] if top else "",
                gaps=list(dict.fromkeys(missing)),
            )
        result.append(item)
    result.sort(
        key=lambda v: (
            not v["eligible"],
            v["score"] is None,
            -(v["score"] or 0),
            -v["coverage"],
            v["code"],
        )
    )
    for i, r in enumerate(result):
        if r["eligible"]:
            r["rank"] = i + 1
            r["picked"] = i < spec["limit"]
            if not r["picked"]:
                r["reason"] = "符合条件，超出入选名额"
    return result


def report(data, spec, *, fields=FIELDS, custom=None, extra=()):
    if len(data.days) != 1:
        raise ValueError("选股请指定一个交易日")
    row = observations(data, inputs(spec) | set(extra) | {"age"}, detail=True, custom=custom)[
        data.days[-1]
    ]
    data.progress("核对门槛、同日排序及权重")
    ranks = rank(row, spec, fields=fields, detail=True, token=data.token)
    return summary(data, spec, row, ranks)


def summary(data, spec, row, ranks):
    reasons = Counter(v["reason"] for v in ranks if not v["eligible"])
    return dict(
        meta=data.metadata,
        spec=spec,
        engine=VERSION,
        environment=environment(row),
        rows=ranks,
        members=len(ranks),
        eligible=sum(v["eligible"] for v in ranks),
        picked=sum(v["picked"] for v in ranks),
        missing=sum(v["missing"] for v in ranks),
        exclusions=list(reasons.most_common(6)),
    )


def scan(data, params):
    return report(data, template(params.get("strategy", "balance")))
