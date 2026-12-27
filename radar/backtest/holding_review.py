"""Observations during a held position. This module never issues an order."""

from radar.base import price_rules
from radar.market import execution as execution16


def _point(p, q):
    cents = price_rules.price_fen(q["price"])
    return dict(
        time=q["time"],
        source=q["source"],
        price=cents,
        change=round(
            100 * (cents * p.get("originalQty", p["qty"]) / p.get("originalCost", p["cost"]) - 1), 3
        ),
    )


def opening(p, q, number):
    first = _point(p, q)
    p["path"] = dict(
        start=first, low=first, high=first, last=first, n=1, available=0, best=None, number=number
    )


def observe(s, quotes, phase):
    """Ignore repeated ticks. Limit exit comparisons to observed T+1-tradable quotes."""
    for c, position in s["book"]["holdings"].items():
        q = quotes.get(c)
        if not q:
            continue
        for i, p in enumerate(position.get("lots") or [position]):
            path = p.get("path")
            if not path or q["time"] <= path["last"]["time"]:
                continue
            pt = _point(p, q)
            path.update(last=pt, n=path["n"] + 1)
            if pt["price"] > path["high"]["price"]:
                path["high"] = pt
            if pt["price"] < path["low"]["price"]:
                path["low"] = pt
            if (
                i != 0
                or p.get("split")
                or phase != "live"
                or p["opened"][:10] >= q["time"][:10]
                or c in s["frozen"]
                or p["qty"] * 100 > q["volume"]
                or q.get("limitDown")
                and q["price"] <= q["limitDown"]
            ):
                continue
            result = execution16.match_tick(q, sell_qty=p["qty"], costs=s["config"]["costs"])
            if not result["ok"]:
                continue
            after = round(result["cashFlow"] * 100) - p["cost"]
            path["available"] += 1
            if not path["best"] or after > path["best"]["pnl"]:
                path["best"] = dict(
                    pt, pnl=after, fees=round(100 * result["fees"]), fill=round(100 * result["price"])
                )


def summarize(s):
    rows = []
    for item in (*s["book"]["trades"], *s["book"]["holdings"].values()):
        sold = item.get("side") == "卖出"
        for lot in item.get("allocations") or item.get("lots") or [item]:
            path = lot.get("path")
            if not path:
                continue
            split = lot.get("split", False)
            if split:
                path = dict(path, best=None, available=0, split=True)
            net = lot["pnl"] if sold else lot["qty"] * item["mark"] - lot["cost"]
            diff = None
            if sold and path["best"] and path["last"]["time"] == item["time"]:
                diff = path["best"]["pnl"] - net
            rows.append(
                dict(
                    code=item["code"],
                    name=item["name"],
                    qty=lot["qty"],
                    net=net,
                    gap=diff,
                    exit=item["decision"] if sold else None,
                    **path,
                )
            )
    return sorted(rows, key=lambda row: row["start"]["time"], reverse=True)


def conclusion(rows):
    n = sum(r["exit"] is not None for r in rows)
    subset = [r for r in rows if r["gap"] is not None and r["available"] >= 2]
    if not subset:
        return f"已卖出 {n} 组持仓明细，缺少同一数量下多次可卖的采样，暂不能比较离场时机。"
    r = max(subset, key=lambda x: x["gap"])
    return (
        f"{len(subset)} 组卖出明细有至少两次可卖采样。"
        f"{r['name']} 实际卖出与持有期间最佳可卖采样相差 {r['gap'] / 100:,.2f} 元。"
        "仅供回看当时的离场理由，事前无法知道最优时点。"
    )
