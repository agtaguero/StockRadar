"""Three explicitly different, interpretable closing research screens. Scores are not probabilities."""

import math
from collections import Counter
from datetime import date

from . import market50, mood, quality30
from .pilot50 import features
from .research50 import number

METHODS = {
    "short": dict(
        name="短线",
        horizon="1–5 个交易日",
        idea="日内强度与流动性",
        needs="成交额至少 1 亿元，涨幅 0.5%–7.5%，收在日内区间上方 45%，避开涨停与极端振幅。",
        logic="收盘位置 35 分、当日涨幅 25 分、成交额 25 分、振幅控制 15 分。次日观察量价延续。",
    ),
    "swing": dict(
        name="波段",
        horizon="2–6 周",
        idea="上行趋势中的承接",
        needs="至少 21 根连续收盘日线。20 日上涨 1%–30%，收盘靠近 20 日均线，5 日线不低于 20 日线。",
        logic="中期强度 30 分、离均线距离 30 分、近期涨幅 20 分、成交额 20 分。关注趋势能否守住。",
    ),
    "long": dict(
        name="长线",
        horizon="6–12 个月",
        idea="业绩、现金流与估值",
        needs="最近应披露期或更新的财报。加权 ROE 每季度累计至少 1.5%，营收和归母利润同比不降，经营现金流为正，PE 与 PB 为正。",
        logic="加权 ROE 30 分、利润增长 20 分、营收增长 10 分、PE 25 分、PB 15 分。下一期财报再验证。",
    ),
}
CAP = 5


def _unit(r):
    return max(0, min(1, r))


def _liq(q):
    return _unit(math.log10(q["amount"] / 1e8 + 1) / 1.45)


def valuation(q, f):
    """Use a same-day valuation or explicitly label indicative PE and PB from the quote."""
    cached = f.get("value", {})
    if cached.get("period") == q["time"][:10] and number(cached.get("pe")) and number(cached.get("pb")):
        return cached["pe"], cached["pb"], cached["source"] + " · PE(TTM) / PB(MRQ)"
    return q.get("peHint"), q.get("pbHint"), q["source"] + " · 行情估值参考"


def _base(q, kind, score, points, risk, watch, **data):
    return dict(
        code=q["code"],
        name=q["name"],
        kind=kind,
        grade=round(min(score, 100), 1),
        price=q["price"],
        change=market50.pct(q),
        time=q["time"],
        source=q["source"],
        points=points,
        risk=risk,
        watch=watch,
        board=market50.classify(q["code"]),
        **data,
    )


def universe(quotes, cfg, blocked, halted):
    selected = {}
    reasons = Counter()
    for c, q in quotes.items():
        if not market50.stock(c):
            continue
        reason = mood._exception(q["name"])
        if c in blocked:
            reason = "黑名单"
        elif c in halted:
            reason = "已知停牌或退市"
        elif (not cfg["growth"] and c.startswith("30")) or (not cfg["tech"] and c.startswith("68")):
            reason = "已关闭的板块"
        elif q.get("exRight") or q.get("adjusted"):
            reason = "除权或特殊报价"
        elif not reason:
            prev = mood._fen(q["prev"])
            price = mood._fen(q["price"])
            upper, lower = (
                mood._bounds(prev, 20 if c.startswith(("30", "68")) else 10) if prev else (0, 0)
            )
            if not (price and prev and mood._range_ok(q, price, upper, lower)):
                reason = "量价异常"
            elif price in (upper, lower):
                reason = "触及涨跌停"
            elif q["amount"] < 1e8:
                reason = "成交额低于一亿"
        if reason:
            reasons[reason] += 1
        else:
            selected[c] = q
    return selected, dict(reasons)


def shortlist(quotes, finance, day, limit=80):
    """Bound cold-start report requests by transparent liquidity and valuation criteria."""
    names = []
    for c, q in quotes.items():
        group = finance.get(c, {})
        if group.get("report", {}).get("period", "") >= quality30.report_target(day):
            continue
        pe, pb, _ = valuation(q, group)
        if number(pe) and number(pb) and 0 < pe <= 60 and 0 < pb <= 12:
            score = 0.45 * _liq(q) + 0.35 * _unit((45 - pe) / 35) + 0.2 * _unit((6 - pb) / 5)
            names.append((-score, c))
    return [c for _, c in sorted(names)[:limit]]


def short(q):
    f = features(q)
    ch, loc, spread = f["pct"], f["location"], f["rangePct"]
    if not 0.5 <= ch <= 7.5 or loc is None or loc < 55 or spread > 12:
        return None
    score = 35 * loc / 100 + 25 * _unit(ch / 5) + 25 * _liq(q) + 15 * _unit((12 - spread) / 10)
    points = [
        f"收涨 {ch:.2f}%",
        f"收盘位置 {loc:.0f}%",
        f"成交 {f['amountYi']:.2f} 亿",
        f"振幅 {spread:.2f}%",
    ]
    if number(f["turnoverPct"]):
        points.append(f"换手 {f['turnoverPct']:.2f}%")
    return _base(
        q,
        "short",
        score,
        points,
        "涨幅较高，次日跳空与冲高回落风险较大" if ch >= 5 else "单日走强，次日缩量或低开可能打断延续",
        f"观察次日能否守住当日中位价 {(q['high'] + q['low']) / 2:.2f} 元",
        threshold=round((q["high"] + q["low"]) / 2, 2),
    )


def swing(q, b):
    if (
        b.get("seriesDay") != q["time"][:10]
        or not all(number(b.get(k)) for k in ("pct20", "pct5", "ma5", "ma20"))
        or b["ma20"] <= 0
    ):
        return None
    p20, p5 = b["pct20"], b["pct5"]
    diff = (q["price"] / b["ma20"] - 1) * 100
    if not (1 <= p20 <= 30 and -2 <= diff <= 9 and b["ma5"] >= b["ma20"] and -8 <= p5 <= 12):
        return None
    score = (
        30 * _unit(p20 / 15)
        + 30 * _unit(1 - abs(diff - 1) / 11)
        + 20 * _unit(1 - abs(p5 - 1) / 15)
        + 20 * _liq(q)
    )
    return _base(
        q,
        "swing",
        score,
        [
            f"20 日 {p20:+.2f}%",
            f"5 日 {p5:+.2f}%",
            f"MA5 {b['ma5']:.2f}",
            f"MA20 {b['ma20']:.2f}",
            f"距 MA20 {diff:+.2f}%",
        ],
        "均线有滞后。未复权价格还会受分红送转影响",
        f"观察后续收盘能否维持在 20 日均线 {b['ma20']:.2f} 元附近",
        threshold=b["ma20"],
        seriesDay=b["seriesDay"],
        depth=b["depth"],
    )


def long(q, finance):
    pe, pb, source = valuation(q, finance)
    r = finance.get("report", {})
    period = r.get("period", "")
    day = q["time"][:10]
    if not (
        period >= quality30.report_target(date.fromisoformat(day))
        and period <= day
        and r.get("notice")
        and r["notice"] <= day
        and number(pe)
        and number(pb)
        and 0 < pe <= 60
        and 0 < pb <= 12
        and all(number(r.get(k)) for k in ("roe", "profitGrowth", "revenueGrowth", "cashflow"))
    ):
        return None
    roe, profit, revenue, flow = r["roe"], r["profitGrowth"], r["revenueGrowth"], r["cashflow"]
    quarter = int(period[5:7]) // 3
    if not 1 <= quarter <= 4 or roe < quarter * 1.5 or min(profit, revenue) < 0 or flow <= 0:
        return None
    score = (
        30 * _unit(roe / (quarter * 5))
        + 20 * _unit(profit / 25)
        + 10 * _unit(revenue / 20)
        + 25 * _unit((60 - pe) / 50)
        + 15 * _unit((12 - pb) / 10)
    )
    points = [
        f"加权 ROE {roe:.2f}%",
        f"营收同比 {revenue:+.2f}%",
        f"归母利润 {profit:+.2f}%",
        f"经营现金流 {flow / 1e8:.2f} 亿",
        f"PE {pe:.2f}",
        f"PB {pb:.2f}",
    ]
    debt = r.get("debt")
    risk = "估值受行业周期影响，过往增速未必延续"
    if number(debt):
        points.append(f"负债率 {debt:.2f}%")
        if debt >= 70:
            risk = "负债率较高，需结合行业、资产质量与偿债期限核对"
    return _base(
        q,
        "long",
        score,
        points,
        risk,
        "核实下一期利润增长、现金流与估值是否仍匹配",
        reportDay=period,
        notice=r["notice"],
        reportSource=r["source"],
        valuationSource=source,
    )


def add_flow(pick, f):
    if f.get("day") == pick["time"][:10] and f.get("code") == pick["code"] and number(f.get("main")):
        pick.update(
            flowWan=round(f["main"] / 10000, 2), flowSource=f.get("source", ""), flowDay=f["day"]
        )
        for attr in ("big", "super"):
            if number(f.get(attr)):
                pick[attr + "Wan"] = round(f[attr] / 10000, 2)


def select(quotes, series, finance, flows):
    groups = {k: [] for k in METHODS}
    for c, q in quotes.items():
        group = finance.get(c, {})
        for pick in (short(q), swing(q, series.get(c, {})), long(q, group)):
            if not pick:
                continue
            pick["industry"] = group.get("value", {}).get("industry") or q.get("sector", "")
            add_flow(pick, flows.get(c, {}))
            if pick["grade"] >= 55:
                groups[pick["kind"]].append(pick)
    output = {}
    for kind, items in groups.items():
        leaders = sorted(items, key=lambda x: (-x["grade"], x["code"]))[:CAP]
        output[kind] = dict(total=len(items), picks=leaders)
    return output
