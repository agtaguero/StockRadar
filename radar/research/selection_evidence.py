"""Local evidence summaries for a security and a specific edition of the daily screen.

Only source records already present at the relevant clock are used. These
read-only explanations never become an input to ranking or a cloud prompt.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta

from radar.market import announcements as notice50
from radar.market import peer_valuation as value50
from radar.market import snapshots as market50
from radar.market import watchlist_quality as quality30
from radar.market.inputs import number
from radar.research import selection as recommend50


def _num(value, suffix="", scale=1, sign=False):
    if not number(value):
        return "缺项"
    number_value = value / scale
    return (f"{number_value:+,.2f}" if sign else f"{number_value:,.2f}") + suffix


def _limit(text, n=115):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n] + "…"


def _noticed(v, day, clock, known):
    d = v.get("period") or ""
    return bool(
        d
        and d <= day
        and v.get("notice")
        and d <= v["notice"] <= clock[:10]
        and (v.get("noticeAt") or "") <= clock
        and (v.get("observed") or "") <= known
    )


def _provenance(v):
    return " · ".join(
        x
        for x in (
            v.get("source"),
            v.get("period"),
            (v["notice"] + " 披露") if v.get("notice") else "",
            (v["observed"] + " 取得") if v.get("observed") else "",
        )
        if x
    )


def _events(news, c, t):
    when = news.get("time") or ""
    if news.get("code") != c or not when or when > market50.stamp(t):
        return [], ""
    try:
        fetched = datetime.fromisoformat(when)
        if fetched.tzinfo:
            return [], ""
    except (TypeError, ValueError):
        return [], ""
    known = []
    for r in news.get("rows", [])[:10]:
        if notice50.reference(c, r, fetched):
            known.append(r)
    known.sort(key=lambda x: x.get("at") or x.get("date", ""), reverse=True)
    return known, when


def summary(
    *,
    code,
    day,
    clock,
    company,
    report,
    valuation,
    peers,
    tech,
    bar_source,
    flow,
    news,
    flags=(),
    press=None,
    quote=None,
    scope="同源同行",
    issued=None,
):
    current = market50.stamp(clock)
    known = issued or current
    items = []
    support = []
    counter = []
    gaps = []

    def item(label, section, fact, source="", *, gap="", stale=False):
        status = "过往记录" if stale else "缺项" if gap and not fact else "部分可用" if gap else "已核对"
        if gap:
            gaps.append(label + " · " + gap)
        items.append(
            dict(
                label=label,
                section=section,
                fact=fact,
                source=_limit(source, 180),
                status=status,
                gap=gap,
            )
        )

    # Company and business data are never inferred from a ticker name.
    if (company.get("observed") or "") > current:
        company = {}
    business = _limit(company.get("business"))
    company_fact = " · ".join(str(x) for x in (company.get("industry"), business) if x)
    item(
        "公司做什么",
        "news",
        company_fact,
        _provenance(company),
        gap="" if business else "缺主营业务说明",
    )

    r = report if _noticed(report, day, current, known) else {}
    fresh = bool(r and r["period"] >= quality30.report_target(date.fromisoformat(day)))
    growth, profit, roe = (r.get(k) for k in ("revenueGrowth", "profitGrowth", "roe"))

    def filing_gap(values):
        if not r:
            return "缺少已披露且时间可核实的财报"
        if not fresh:
            return "最新应披露期尚未核实"
        return "" if all(number(v) for v in values) else "本期部分指标未披露"

    item(
        "收入和利润",
        "report",
        (
            "营收同比 "
            + _num(growth, "%", sign=True)
            + "，归母净利润同比 "
            + _num(profit, "%", sign=True)
            + "，加权 ROE "
            + _num(roe, "%")
        )
        if r
        else "",
        _provenance(r),
        gap=filing_gap((growth, profit, roe)),
        stale=bool(r and not fresh),
    )
    cash, debt = r.get("cashflow"), r.get("debt")
    item(
        "现金与负债",
        "report",
        "累计经营现金流 " + _num(cash, " 亿元", 1e8, True) + "，负债率 " + _num(debt, "%") if r else "",
        _provenance(r),
        gap=filing_gap((cash, debt)),
        stale=bool(r and not fresh),
    )
    if fresh:
        if number(profit) and profit < 0:
            counter.append("归母净利润同比下降 " + _num(-profit, "%"))
        elif number(profit) and profit > 0 and number(growth) and growth > 0:
            support.append("营业收入和归母净利润均同比增长")
        if number(growth) and growth < 0:
            counter.append("营收同比下降 " + _num(-growth, "%"))
        if number(cash) and cash < 0:
            counter.append("本期经营现金净流出 " + _num(-cash, " 亿元", 1e8))
        elif number(cash) and cash > 0:
            support.append("本期经营现金流为正")
        if number(debt) and debt >= 70:
            counter.append("资产负债率达到 " + _num(debt, "%") + "，需对照行业")
        if number(roe) and roe < 0:
            counter.append("本期净资产收益率为负")

    v = (
        valuation
        if (valuation.get("period") or "") <= day and (valuation.get("observed") or "") <= known
        else {}
    )
    pe, pb = v.get("pe"), v.get("pb")
    same = v.get("period") == day
    provenance = _provenance(v)
    hint = False
    if quote and (quote.get("time") or "")[:10] == day and not (same and number(pe) and number(pb)):
        a, b, source = recommend50.valuation(quote, {})
        if number(a) or number(b):
            pe, pb, provenance, same, hint = a, b, source + " · " + day, True, True
    rank = peers.get("rank", {}).get("pe") if not hint and same else None
    val = "PE " + _num(pe) + " 倍，PB " + _num(pb) + " 倍" if number(pe) or number(pb) else ""
    if number(rank):
        ref = peers["pe"]
        val += (
            "。"
            + scope
            + " "
            + str(ref["n"])
            + " 家，PE 中位 "
            + _num(ref["median"], " 倍")
            + "，分位 "
            + _num(rank, "%")
        )
        if rank >= 80:
            counter.append("市盈率位于同行较高的 20% 区间")
        elif rank <= 20:
            support.append("市盈率位于同行较低的 20% 区间，仍需核对盈利质量")
    gap = (
        ""
        if number(rank) and number(pb)
        else "缺收盘日可比估值"
        if not same or not val
        else "行情参考值不参加同行排名"
        if hint
        else "缺估值、正市盈率或至少 3 家同源可比公司"
    )
    item("估值与同行", "report", val, provenance, gap=gap, stale=bool(val and not same))

    tech_day = tech.get("seriesDay", "")
    if tech_day > day:
        tech, tech_day = {}, ""
    price = tech.get("seriesClose")
    avg = tech.get("ma20")
    valid = tech_day == day and number(price) and number(avg) and avg > 0
    msg = ""
    if tech:
        msg = (
            "连续 "
            + str(tech.get("depth", 0))
            + " 日，20 日涨幅 "
            + _num(tech.get("pct20"), "%", sign=True)
        )
        msg += "，量比 " + _num(tech.get("volRatio"))
    if valid:
        diff = 100 * (price / avg - 1)
        msg += "，距 20 日均线 " + _num(diff, "%", sign=True)
        if diff < 0:
            counter.append("收盘价低于 20 日均线 " + _num(-diff, "%"))
        if diff > 0 and number(tech.get("pct20")) and tech["pct20"] > 0:
            support.append("20 日涨幅为正且收盘在 20 日均线上方")
    item(
        "价格与成交",
        "trend",
        msg,
        " · ".join(x for x in (bar_source, tech_day, "未复权") if x),
        gap=""
        if valid and number(tech.get("pct20")) and number(tech.get("volRatio"))
        else "缺收盘日连续量价数据",
        stale=bool(tech_day and tech_day != day),
    )

    stamp = flow.get("day") or ""
    valid = stamp == day and number(flow.get("main"))
    msg = ""
    if stamp and stamp <= day and number(flow.get("main")):
        amount = flow["main"]
        msg = "主力净额 " + _num(amount, " 万元", 10000, True)
        if number(flow.get("net5")):
            msg += "，5 日合计 " + _num(flow["net5"], " 万元", 10000, True)
        if valid and amount < 0:
            counter.append("当日主力资金估算净流出 " + _num(-amount, " 万元", 10000))
        if valid and amount > 0:
            support.append("当日主力资金估算净流入")
    item(
        "收盘资金",
        "funds",
        msg,
        " · ".join(x for x in (flow.get("source"), stamp) if x) if msg else "",
        gap="" if valid else "未取得当日净额",
        stale=bool(msg and not valid),
    )

    events, when = _events(news, code, clock)
    cutoff = str(clock.date() - timedelta(days=6))
    recent = [r for r in events if (r.get("at") or r["date"])[:10] >= cutoff]
    caution = next((r for r in recent if notice50.CAUTION.search(r["title"])), None)
    headline = caution or (events[0] if events else None)
    if caution:
        counter.append("近 7 日公告标题含风险词，请核对原文")
    stamp = (headline.get("at") or headline.get("date", "")) if headline else ""
    item(
        "公司公告",
        "news",
        _limit(headline["title"]) if headline else "",
        " · ".join([headline["source"], stamp, when + " 取得"]) if headline else "",
        gap="" if headline and recent else "近 7 日缺经核实的公告标题",
        stale=bool(headline and not recent),
    )
    if press is not None:
        press_rows = [
            r for r in press.get("rows", []) if r.get("mentions") and r.get("at") and r["at"] <= current
        ]
        first = next(iter(press_rows), {})
        item(
            "相关报道",
            "press",
            _limit(first.get("title")),
            " · ".join(x for x in (press.get("source"), first.get("at")) if x),
            gap="" if first else "暂无标题提及本股的已核实报道",
        )
    return dict(
        day=day,
        items=items,
        support=support,
        counter=counter,
        gaps=gaps,
        flags=list(dict.fromkeys(flags))[:6],
        ready=sum(i["status"] == "已核对" for i in items),
    )


def profile(data, clock):
    latest = data["finance"]["latest"]
    return summary(
        code=data["code"],
        day=data["day"],
        clock=clock,
        company=data["company"],
        report=latest["report"],
        valuation=latest["value"],
        peers=data["finance"]["peers"],
        tech=data["tech"],
        bar_source=data["barSource"],
        flow=next(iter(data["flows"]["stock"]), {}),
        news=data["news"],
        press=data["press"],
        flags=data["infoFlags"],
    )


def attach(db, closing, finance, series, flows, quotes, t):
    """Freeze opposing evidence on the shortlist only. Do not copy the user's private events."""
    day = closing["day"]
    # Supplementary reports may arrive after today's calculation began. Freeze
    # requests at the actual issue time, never include a disclosure on a later date.
    clock = min(t, datetime.fromisoformat(day + " 23:59:59"))
    sources = defaultdict(list)
    for c, group in finance.items():
        v = group.get("value", {})
        if (
            c in quotes
            and v.get("industry")
            and v.get("period") == day
            and v.get("code") == c
            and (v.get("observed") or "") <= market50.stamp(t)
        ):
            sources[(v["source"], v["industry"])].append(v)
    done = {}
    for group in closing["groups"].values():
        for pick in group["picks"]:
            c = pick["code"]
            if c not in done:
                q = quotes[c]
                info = finance.get(c, {})
                v = info.get("value", {})
                peers = (
                    value50.comparison(v, sources[(v["source"], v["industry"])])
                    if v.get("industry") and v.get("code") == c
                    else {}
                )
                company = market50.stored(db, "company:" + c)
                news = market50.stored(db, "news:" + c)
                done[c] = summary(
                    code=c,
                    day=day,
                    clock=clock,
                    company=company,
                    report=info.get("report", {}),
                    valuation=v,
                    peers=peers,
                    # This verified close already exists on the first run.
                    # Saving its observation must not create a second revision.
                    tech=series.get(c) or dict(seriesDay=day, seriesClose=q["price"], depth=1),
                    bar_source="本地日线与收盘档案",
                    flow=flows.get(c, {}),
                    news=news,
                    quote=q,
                    scope="同源同业入池样本",
                    issued=market50.stamp(t),
                )
            pick["evidence58"] = done[c]
