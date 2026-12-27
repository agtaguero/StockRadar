"""Three explicitly different, interpretable closing research screens. Scores are not probabilities."""

import math
from collections import Counter
from datetime import date

from radar.base import price_rules
from radar.market import snapshots as market50
from radar.market import watchlist_quality as quality30
from radar.market.inputs import number
from radar.research.screen_inputs import features

VERSION = 2
ORIGINAL = {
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
METHODS = {
    **ORIGINAL,
    "short": dict(
        ORIGINAL["short"],
        needs="成交额至少 1 亿元，涨幅 0.5%–7.5%，收盘位置至少 55%，振幅不超 12%，避开涨跌停。",
    ),
    "swing": dict(
        ORIGINAL["swing"],
        needs="连续 21 根收盘日线。20 日上涨 1%–30%，5 日涨幅 -8% 至 12%，距 20 日均线 -2% 至 9%，5 日均线不低于 20 日均线。",
    ),
    "long": dict(
        ORIGINAL["long"],
        needs="最近应披露期或更新的财报。加权 ROE 每季度累计至少 1.5%，营收和归母利润同比不降，经营现金流为正。PE 在 0 到 60 倍之间、PB 在 0 到 12 倍之间，均需为正。",
        logic="加权 ROE 30 分、利润增速 20 分、营收增速 10 分、PE 25 分、PB 15 分。增速越高，继续增长能加的分越少。",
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


def _breakdown(parts):
    """Allocate tenths by largest remainder. Displayed earned points always add up."""
    scores = [weight * _unit(ratio) for _, weight, ratio, _ in parts]
    grade = round(min(sum(scores), 100), 1)
    tenths = [math.floor(x * 10) for x in scores]
    remainder = round(grade * 10) - sum(tenths)
    for i in sorted(range(len(parts)), key=lambda k: tenths[k] - 10 * scores[k])[:remainder]:
        tenths[i] += 1
    return grade, [
        dict(label=label, weight=weight, earned=tenths[i] / 10, basis=basis)
        for i, (label, weight, _, basis) in enumerate(parts)
    ]


def _liquidity(q, weight):
    return (
        "成交额",
        weight,
        _liq(q),
        f"{q['amount'] / 1e8:.3f} 亿元 · 以 10 为底取金额加 1 的对数，再除以 1.45",
    )


def _base(q, kind, parts, points, risk, watch, **data):
    grade, breakdown = _breakdown(parts)
    return dict(
        code=q["code"],
        name=q["name"],
        kind=kind,
        grade=grade,
        breakdown=breakdown,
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


def universe(quotes, cfg, blocked, halted, *, declined=None):
    selected = {}
    reasons = Counter()
    for c, q in quotes.items():
        if not market50.stock(c):
            continue
        reason = price_rules.name_warning(q["name"])
        if c in blocked:
            reason = "黑名单"
        elif c in halted:
            reason = "已知停牌或退市"
        elif (not cfg["growth"] and c.startswith("30")) or (not cfg["tech"] and c.startswith("68")):
            reason = "已关闭的板块"
        elif q.get("exRight") or q.get("adjusted"):
            reason = "除权或特殊报价"
        elif not reason:
            prev = price_rules.price_fen(q["prev"])
            price = price_rules.price_fen(q["price"])
            upper, lower = (
                price_rules.bounds(prev, 20 if c.startswith(("30", "68")) else 10) if prev else (0, 0)
            )
            if not (price and prev and price_rules.valid_range(q, price, upper, lower)):
                reason = "量价异常"
            elif price in (upper, lower):
                reason = "触及涨跌停"
            elif q["amount"] < 1e8:
                reason = "成交额低于一亿"
        if reason:
            reasons[reason] += 1
            if declined is not None:
                declined[c] = reason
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


def _reject(trace, why, *, missing=False):
    if trace is not None:
        trace.append(("missing" if missing else "rule", why))


def short(q, trace=None):
    f = features(q)
    ch, loc, spread = f["pct"], f["location"], f["rangePct"]
    if not 0.5 <= ch <= 7.5:
        return _reject(trace, f"当日涨幅 {ch:+.2f}%，需要 0.5% 至 7.5%")
    if loc is None:
        return _reject(trace, "当日高低价相同，无法比较收盘位置", missing=True)
    if loc < 55:
        return _reject(trace, f"收盘位置 {loc:.1f}%，低于当日区间的 55%")
    if spread > 12:
        return _reject(trace, f"日内振幅 {spread:.2f}%，超过 12%")
    parts = [
        ("收盘位置", 35, loc / 100, f"{loc:.2f}% · 在当日最低与最高之间的位置"),
        ("收盘涨幅", 25, ch / 5, f"{ch:+.2f}% · 达到 5% 得满分"),
        _liquidity(q, 25),
        ("振幅", 15, (12 - spread) / 10, f"{spread:.2f}% · 2% 以内满分，至 12% 降为零"),
    ]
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
        parts,
        points,
        "涨幅较高，次日跳空与冲高回落风险较大" if ch >= 5 else "单日走强，次日缩量或低开可能打断延续",
        f"观察次日能否守住当日中位价 {(q['high'] + q['low']) / 2:.2f} 元",
        threshold=round((q["high"] + q["low"]) / 2, 2),
    )


def swing(q, b, trace=None):
    if (
        b.get("seriesDay") != q["time"][:10]
        or not all(number(b.get(k)) for k in ("pct20", "pct5", "ma5", "ma20"))
        or b["ma20"] <= 0
    ):
        return _reject(trace, "缺少与收盘价一致的 21 根连续有效日线", missing=True)
    p20, p5 = b["pct20"], b["pct5"]
    diff = (q["price"] / b["ma20"] - 1) * 100
    if not 1 <= p20 <= 30:
        return _reject(trace, f"20 日涨幅 {p20:+.2f}%，需要 1% 至 30%")
    if not -2 <= diff <= 9:
        return _reject(trace, f"与 20 日均线相距 {diff:+.2f}%，需要 −2% 至 9%")
    if b["ma5"] < b["ma20"]:
        return _reject(trace, f"5 日均线 {b['ma5']:.3f} 低于 20 日均线 {b['ma20']:.3f}")
    if not -8 <= p5 <= 12:
        return _reject(trace, f"5 日涨幅 {p5:+.2f}%，需要 −8% 至 12%")
    parts = [
        ("20 日涨幅", 30, p20 / 15, f"{p20:+.2f}% · 达到 15% 得满分"),
        (
            "与 20 日线距离",
            30,
            1 - abs(diff - 1) / 11,
            f"{diff:+.2f}% · 高于均线 1% 满分，两侧每偏离 1 个百分点扣该项的 1/11",
        ),
        (
            "5 日涨幅",
            20,
            1 - abs(p5 - 1) / 15,
            f"{p5:+.2f}% · 上涨 1% 满分，两侧每偏离 1 个百分点扣该项的 1/15",
        ),
        _liquidity(q, 20),
    ]
    return _base(
        q,
        "swing",
        parts,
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


def long(q, finance, trace=None):
    pe, pb, source = valuation(q, finance)
    r = finance.get("report", {})
    period = r.get("period", "")
    day = q["time"][:10]
    target = quality30.report_target(date.fromisoformat(day))
    if not target <= period <= day:
        return _reject(trace, f"缺少 {target} 或更新的有效财报", missing=True)
    if not r.get("notice") or r["notice"] > day:
        return _reject(trace, "截至该日没有可核实的披露日期", missing=True)
    if not number(pe) or not number(pb):
        return _reject(trace, "没有同日 PE 和 PB 估值对", missing=True)
    if not (0 < pe <= 60 and 0 < pb <= 12):
        return _reject(trace, f"PE {pe:.2f}、PB {pb:.2f}，均须为正且分别不超过 60、12")
    if not all(number(r.get(k)) for k in ("roe", "profitGrowth", "revenueGrowth", "cashflow")):
        return _reject(trace, "财报缺少收益率、营收或利润同比、经营现金流", missing=True)
    roe, profit, revenue, flow = r["roe"], r["profitGrowth"], r["revenueGrowth"], r["cashflow"]
    quarter = int(period[5:7]) // 3
    if not 1 <= quarter <= 4:
        return _reject(trace, "无法确认财报季度", missing=True)
    if roe < quarter * 1.5:
        return _reject(trace, f"加权 ROE {roe:.2f}%，低于本期 {quarter * 1.5:.1f}% 要求")
    if min(profit, revenue) < 0:
        return _reject(trace, f"营收同比 {revenue:+.2f}%、归母利润同比 {profit:+.2f}%，均须不下降")
    if flow <= 0:
        return _reject(trace, "本期经营现金流没有转正")

    def growth(label, value, mid, weight):
        return (label, weight, value / (value + mid), f"{value:.2f}% ÷（{value:.2f}% ＋ {mid:g}%）")

    parts = [
        growth("加权 ROE", roe, quarter * 1.5, 30),
        growth("归母利润同比", profit, 15, 20),
        growth("营业收入同比", revenue, 10, 10),
        ("PE", 25, 1 - pe / 60, f"1 − {pe:.2f} ÷ 60"),
        ("PB", 15, 1 - pb / 12, f"1 − {pb:.2f} ÷ 12"),
    ]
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
    if max(profit, revenue) >= 100:
        risk = "同比增幅达到或超过 100%，请核实上年基数和非经常性损益。" + risk
    return _base(
        q,
        "long",
        parts,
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


def select(quotes, series, finance, flows, *, trace=None):
    groups = {k: [] for k in METHODS}
    for c, q in quotes.items():
        group = finance.get(c, {})
        for kind, func, args in (
            ("short", short, (q,)),
            ("swing", swing, (q, series.get(c, {}))),
            ("long", long, (q, group)),
        ):
            reasons = [] if trace is not None else None
            pick = func(*args, trace=reasons)
            if not pick:
                if trace is not None:
                    trace[kind][c] = [*reasons[0], None, None]
                continue
            pick["industry"] = group.get("value", {}).get("industry") or q.get("sector", "")
            add_flow(pick, flows.get(c, {}))
            if pick["grade"] >= 55:
                groups[pick["kind"]].append(pick)
            elif trace is not None:
                trace[kind][c] = ["score", "评分低于 55 分", pick["grade"], None]
    output = {}
    for kind, items in groups.items():
        ordered = sorted(items, key=lambda x: (-x["grade"], x["code"]))
        leaders = ordered[:CAP]
        if trace is not None:
            for pos, item in enumerate(ordered, 1):
                state = "picked" if pos <= CAP else "reserve"
                reason = "达到入选条件" if pos <= CAP else f"已达标，按分数及代码排序仅取前 {CAP} 名"
                trace[kind][item["code"]] = [state, reason, item["grade"], pos]
        output[kind] = dict(total=len(items), picks=leaders)
    return output
