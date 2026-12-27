"""Evidence limits for a single five-session experiment. No model calls or retrospective trading."""

from math import fsum

from radar.market.snapshots import INDEX


def benchmark_issue(s, day):
    idx = s["index"]
    if not idx or idx["since"][:10] != s["dates"][0]:
        return "首日缺少沪深 300 盘中起点"
    trades = s["book"]["trades"]
    if trades and trades[0]["time"] < idx["since"]:
        return "沪深 300 起点晚于第一笔成交"
    if idx["asof"][:10] != day or idx["asof"][11:] < "15:00:00":
        return "缺少期末沪深 300 确认收盘"
    return ""


def holding_issue(s, day):
    missing = sorted(
        c
        for c, p in s["book"]["holdings"].items()
        if p.get("confirmed", {}).get("day") != day
        or p["confirmed"]["price"] != p["mark"]
        or c in s["frozen"]
    )
    return ("缺少可比期末估值 " + "、".join(missing)) if missing else ""


def qualified(s, result, day):
    """The account may still be estimated when the index comparison cannot be verified."""
    if s["status"] == "ended":
        return dict(result, benchmark=None, excess=None, comparisonIssue="提前结束，无法比较完整五日")
    index = benchmark_issue(s, day)
    holdings = holding_issue(s, day)
    issues = "。".join(x for x in (index, holdings) if x)
    return dict(
        result,
        benchmark=None if index else result["benchmark"],
        excess=None if issues else result["excess"],
        comparisonIssue=issues,
    )


def observed(d):
    return bool(
        d.get("frames")
        and not d["gaps"]
        and d["first"][11:] <= "09:35:00"
        and d["last"][11:] >= "14:50:00"
    )


def checks(s, result, totals, attribution):
    """Separate the measured outcomes, their denominators and gaps. No score for predictability."""
    days = s["daily"]
    n = len(s["dates"])
    active = sum(bool(d["decisions"]) for d in days)
    live = sum(observed(d) for d in days)
    screened = sum(d["scans"] > 0 for d in days)
    prices = sum(INDEX in d["closes"] and set(d["holdings"]) <= set(d["closes"]) for d in days)
    differences = [
        d["choice"]["difference"]
        for d in days
        if d.get("choice") and d["choice"]["difference"] is not None
    ]
    statements = []

    def add(title, answer, detail):
        statements.append(dict(title=title, answer=answer, detail=detail))

    add(
        "实际运行",
        f"{live} / {n} 日覆盖开收盘时段",
        f"全市场初选完成 {screened} 日，有判断 {active} 日，持仓与基准收盘齐全 {prices} 日。"
        "覆盖要求首末采样不晚于 09:35、不早于 14:50，盘中无超过 4 分钟的采样间断。",
    )
    if reason := result.get("comparisonIssue"):
        add("相对沪深 300", "暂不比较", reason + "。仍按最后有效报价记录账户估值。")
    else:
        idx = s["index"]
        add(
            "相对沪深 300",
            f"{result['excess']:+.2f} 个百分点",
            f"从 {idx['since']} 到 {idx['asof']}。按实际指数点位计算，不含指数分红或基金费率。",
        )
    if differences:
        mean = fsum(differences) / len(differences)
        add(
            "选股差异",
            f"可比 {len(differences)} 日，均差 {mean:+.2f} 个百分点",
            f"{sum(d > 0 for d in differences)} 日买入意向组较好。先比较首次判断的两组到收盘的等权涨跌，再对可比日取平均。未计成交与费用。",
        )
    else:
        add(
            "选股差异",
            "没有两组齐全的可比日",
            "需同日首次判断既有买入意向又有未选标的，且两组期末收盘均齐全。",
        )
    filled = result["count"]
    orders = totals["orders"]
    if orders:
        add(
            "委托执行",
            f"{filled} / {orders} 笔成交",
            f"{totals['rejected']} 笔未执行。按相同股数计算，费用与滑点合计 {(result['fees'] + result['slippage']) / 100:,.2f} 元，已计入盈亏。",
        )
    else:
        add(
            "委托执行",
            "没有模拟委托",
            "有判断但没有下单时可回看观望依据。缺少判断时请先核对授权、额度和行情。",
        )
    if attribution:
        top = max(attribution, key=lambda x: x["pnl"])
        if top["pnl"] > 0:
            rest = (result["pnl"] - top["pnl"]) / 100
            add(
                "收益集中度",
                f"其余股票合计 {rest:+,.2f} 元",
                f"最大正贡献来自 {top['code']}，贡献 {top['pnl'] / 100:+,.2f} 元。仅按已有账本拆分，不假设重新分配资金。",
            )
    return statements
