"""What changed because of today's executions? A frozen, local-only, one-day comparison."""

from radar.base import price_rules

RULE = (
    "以当天第一笔操作前的现金和原持仓一直不动到收盘为对照。"
    "买入按日终市值减实际支出，卖出按实际净收入减继续持有的市值。"
    "差额包含已发生的滑点和费用，不假设期末卖出。"
    "逐日差额只衡量当日操作，相加不代表连续五天持币或不动的收益。"
)
TERMS = ("direction", "wait", "slip", "expenses", "net")


def freeze(book, previous=""):
    return dict(
        cash=book["cash"],
        shares={c: p["qty"] for c, p in book["holdings"].items()},
        estimate=any(p.get("confirmed", {}).get("day") != previous for p in book["holdings"].values()),
        issues={},
    )


def trades(s):
    return [r for r in s["book"]["trades"] if r["time"][:10] == s["today"]["day"]]


def needs(s):
    """Exited positions still need a closing price. Never add symbols to intraday requests."""
    return {r["code"] for r in trades(s)}


def watch(s, conflicts, missing):
    baseline = s.get("morning")
    if not baseline:
        return
    relevant = set(baseline["shares"]) | needs(s)
    for c in relevant:
        issue = missing.get(c, "")
        if issue in ("同秒价格冲突", "逆序或同秒报价冲突", "昨收不连续", "除权除息"):
            baseline["issues"][c] = issue
        if (c, s["observations"].get(c, {}).get("time")) in conflicts:
            baseline["issues"][c] = "收盘价格冲突"
    for r in trades(s):
        c = r["code"]
        if (c, r["sample"]) in conflicts or (c, r["time"]) in conflicts:
            baseline["issues"][c] = "决策或成交报价冲突"


def _execution(r, price, issue):
    side = 1 if r["side"] == "买入" else -1
    qty = r["qty"]
    sample = price_rules.price_fen(r.get("proposal"))
    result = dict(
        **{
            k: r[k]
            for k in (
                "decision",
                "code",
                "name",
                "time",
                "side",
                "qty",
                "sample",
                "decided",
                "price",
                "quote",
                "pnl",
                "source",
            )
        },
        sampleSource=r.get("sampleSource", ""),
        proposal=sample,
        issue=issue,
        net=None,
    )
    if issue or not price or not sample:
        result["issue"] = issue or "缺可比报价"
        return result
    # The signed quote-to-fill cost is checked against both the recorded cash and slippage.
    direction = side * qty * (price["price"] - sample)
    wait = side * qty * (sample - r["quote"])
    slip = -r["slippage"]
    expenses = -r["fees"]
    net = direction + wait + slip + expenses
    if net != side * qty * price["price"] + r["cashFlow"]:
        result["issue"] = "成交现金流与分项不符"
        return result
    return dict(
        result, direction=direction, wait=wait, slip=slip, expenses=expenses, net=net, close=price
    )


def compare(s, result):
    """Do not modify the book. Incomplete marks must never look like a measured zero."""
    base = s.get("morning")
    if not base:
        return None
    day = s["today"]["day"]
    items = trades(s)
    ready = set(s["today"]["closes"])
    issues = base["issues"].copy()
    prices = {}
    positions = s["book"]["holdings"]
    for c in sorted(set(base["shares"]) | set(positions) | {r["code"] for r in items}):
        q = s["observations"].get(c, {})
        p = price_rules.price_fen(q.get("price"))
        if c in s["frozen"]:
            issues[c] = "持仓估值已冻结"
        elif not (c in ready and p and q["time"][:10] == day and q["time"][11:] >= "15:00:00"):
            issues.setdefault(c, "缺当日确认收盘")
        elif c in positions and (
            positions[c]["mark"] != p or positions[c].get("confirmed", {}).get("day") != day
        ):
            issues[c] = "持仓未按本日收盘核实"
        else:
            prices[c] = dict(time=q["time"], source=q["source"], price=p)
    rows = []
    for trade in items:
        code = trade["code"]
        row = _execution(trade, prices.get(code), issues.get(code, ""))
        if row["issue"]:
            issues[code] = row["issue"]
        rows.append(row)
    data = dict(
        count=len(items),
        rows=rows,
        issue="；".join(c + " " + reason for c, reason in sorted(issues.items())),
        baseline=None,
        carry=None,
        estimate=base["estimate"],
        net=None,
    )
    if issues:
        return data
    # Reconcile cash and securities separately. This also covers selling a T+1 position and
    # buying the same security later in the day at another size.
    shares = base["shares"].copy()
    for r in items:
        c = r["code"]
        shares[c] = shares.get(c, 0) + (r["qty"] if r["side"] == "买入" else -r["qty"])
    marked = {c: p["qty"] for c, p in positions.items()}
    baseline = base["cash"] + sum(prices[c]["price"] * n for c, n in base["shares"].items())
    totals = {k: sum(r[k] for r in rows) for k in TERMS}
    if (
        {c: n for c, n in shares.items() if n} != marked
        or base["cash"] + sum(r["cashFlow"] for r in items) != result["cash"]
        or baseline + totals["net"] != result["equity"]
    ):
        return dict(
            data,
            issue="期初与期末账本未对平",
            rows=[dict(row, issue="账本未对平", net=None) for row in rows],
        )
    return dict(data, baseline=baseline, carry=result["change"] - totals["net"], **totals)


def summarize(days):
    valid = [x["impact"] for x in days if (x.get("impact") or {}).get("net") is not None]
    count = sum(v["count"] for v in valid)
    active = sum(bool(v["count"]) for v in valid)
    complete = len(days) == len(valid) and count > 0
    return dict(
        days=len(days),
        valid=len(valid),
        active=active,
        count=count,
        improved=sum(v["net"] > 0 for v in valid),
        **{key: sum(v[key] for v in valid) if complete else None for key in TERMS},
    )
