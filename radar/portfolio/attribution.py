"""交易日志的只读成交还原和归因。输入和累计用整数分，最后展示为元。"""

import json
from bisect import bisect_left
from collections import defaultdict
from datetime import date

HOLDING = ("1天", "2–5天", "6–20天", "21天以上")
_MONEY = (
    "buyPrice",
    "sellPrice",
    "buyFees",
    "sellFees",
    "cost",
    "proceeds",
    "pnl",
    "fees",
    "paidFees",
    "commission",
    "stamp",
    "transfer",
    "slippage",
)


def _pct(pnl, cost):
    return round(100 * pnl / cost, 4) if cost else None


def _entry(trade):
    start, end = trade["buyDate"], trade["sellDate"]
    sell = end is not None
    days = (date.fromisoformat(end) - date.fromisoformat(start)).days if sell else None
    holding = HOLDING[bisect_left((1, 5, 20), days)] if sell else ""
    fees = trade["buyFees"] + trade["sellFees"]
    plan = trade.get("plan")
    pnl = trade["proceeds"] - trade["cost"] if sell else None
    return dict(
        trade,
        side="sell" if sell else "buy",
        days=days,
        holding=holding,
        month=(end or start)[:7],
        plan=plan,
        planId=plan["id"] if plan else None,
        deviation=trade.get("deviation", ""),
        tags=trade.get("tags", []),
        note=trade.get("note", ""),
        pnl=pnl,
        fees=fees,
        paidFees=trade["sellFees"] if sell and trade["source"] == "paper" else fees,
        returnPct=_pct(pnl, trade["cost"]) if sell else None,
    )


def display(row):
    result = row.copy()
    for key in _MONEY:
        value = row.get(key)
        result[key] = value / 100 if value is not None else None
    if row["source"] == "paper" and row["side"] == "sell":
        # 只有展示时才计算均价，绝不按展示价乘股数反算成本。
        result["buyPrice"] = round((row["cost"] - row["buyFees"]) / (100 * row["qty"]), 8)
    return result


def manual(db, mode):
    rows = []
    for key, raw in db.execute("SELECT id,data FROM diary20_manual WHERE mode=?", (mode,)):
        trade = json.loads(raw)
        cost = trade["qty"] * trade["buyPrice"] + trade["buyFees"]
        proceeds = trade["qty"] * trade["sellPrice"] - trade["sellFees"]
        rows.append(_entry(dict(trade, id=key, source="manual", cost=cost, proceeds=proceeds)))
    # 手工没有日内时间；同日按登记序号，修改已有记录不改变其序号。
    return sorted(rows, key=lambda r: (r["sellDate"], r["id"]))


def paper(db, mode, account):
    """还原整个账户再筛选。与 daily_account._execute 一致，同日先卖后买。"""
    trades = db.execute(
        """SELECT o.code,o.name,o.target AS day,o.side,o.qty,o.strategy,t.*,n.data
           FROM paper16_orders o JOIN paper16_trades t ON t.id=o.id
           LEFT JOIN diary20_notes n ON n.trade=t.id AND n.account=o.account AND n.mode=?
           WHERE o.account=? AND o.status='filled' AND o.target<=?
           ORDER BY o.target,o.side='buy',o.id""",
        (mode, account["id"], account["day"]),
    )
    rows, positions = [], {}
    cash, fees, realized = account["capital"], 0, 0
    for t in trades:
        code, qty, day = t["code"], t["qty"], t["day"]
        cash += t["cashFlow"]
        fees += t["fees"]
        realized += t["realized"]
        trade = dict(
            json.loads(t["data"]) if t["data"] else {},
            id=t["id"],
            code=code,
            name=t["name"],
            source="paper",
            qty=qty,
            strategy=t["strategy"],
            orderStrategy=t["strategy"],
            commission=t["commission"],
            stamp=t["stamp"],
            transfer=t["transfer"],
            slippage=t["slippage"],
        )
        if t["side"] == "buy":
            p = positions.setdefault(code, dict(start=day, qty=0, basis=0, fees=0, strategies=set()))
            p["qty"] += qty
            p["basis"] -= t["cashFlow"]
            p["fees"] += t["fees"]
            p["strategies"].add(t["strategy"])
            trade.update(
                buyDate=day,
                buyPrice=t["price"],
                buyFees=t["fees"],
                cost=-t["cashFlow"],
                sellDate=None,
                sellPrice=None,
                sellFees=0,
                proceeds=None,
            )
        else:
            p = positions.get(code)
            if not p or qty > p["qty"]:
                raise ValueError("模拟成交与持仓数量不一致，请核对原账户")
            # 以账本净流入、已实现损益反推实际结转成本，避免均价显示精度造成分差。
            cost = t["cashFlow"] - t["realized"]
            if cost != (p["basis"] * qty + p["qty"] // 2) // p["qty"]:
                raise ValueError("模拟成交与结转成本不一致，请核对原账户")
            buy_fees = (p["fees"] * qty + p["qty"] // 2) // p["qty"]
            if not t["strategy"]:
                labels = p["strategies"]
                trade["strategy"] = next(iter(labels)) if len(labels) == 1 else "多策略"
            trade.update(
                buyDate=p["start"],
                buyFees=buy_fees,
                cost=cost,
                sellDate=day,
                sellPrice=t["price"],
                sellFees=t["fees"],
                proceeds=t["cashFlow"],
            )
            p["qty"] -= qty
            p["fees"] -= buy_fees
            p["basis"] -= cost
            if not p["qty"]:
                del positions[code]
        rows.append(_entry(trade))
    book = db.execute(
        "SELECT cash,fees,realized FROM paper16_daily WHERE account=? AND day=?",
        (account["id"], account["day"]),
    ).fetchone()
    if not book or tuple(book) != (cash, fees, realized):
        raise ValueError("模拟成交与日终资金、累计费用或已实现盈亏不一致，请核对原账户")
    return rows


def _stats(closed):
    wins = losses = profit = loss = streak = longest = 0
    fees = cost = proceeds = 0
    for row in closed:
        pnl = row["pnl"]
        fees += row["fees"]
        cost += row["cost"]
        proceeds += row["proceeds"]
        if pnl < 0:
            loss += pnl
            losses += 1
            streak += 1
            longest = max(longest, streak)
        else:
            streak = 0
            if pnl > 0:
                profit += pnl
                wins += 1
    count = len(closed)
    return dict(
        count=count,
        wins=wins,
        losses=losses,
        flat=count - wins - losses,
        winRate=_pct(wins, count),
        pnl=(profit + loss) / 100,
        fees=fees / 100,
        cost=cost / 100,
        proceeds=proceeds / 100,
        avgWin=((profit + wins // 2) // wins) / 100 if wins else None,
        avgLoss=-((-loss + losses // 2) // losses) / 100 if losses else None,
        ratio=round(profit * losses / (-loss * wins), 4) if wins and losses else None,
        maxLosses=longest,
        streak=streak,
        returnPct=_pct(profit + loss, cost),
    )


def _group(closed, key):
    buckets = defaultdict(list)
    for row in closed:
        labels = (
            row[key] if key == "tags" else [row[key] or ("未分类" if key == "strategy" else "未标注")]
        )
        for label in labels:
            buckets[label].append(row)
    groups = [dict(label=k, **_stats(v)) for k, v in buckets.items()]
    if key == "month":
        return sorted(groups, key=lambda g: g["label"], reverse=True)
    if key == "holding":
        return sorted(groups, key=lambda g: HOLDING.index(g["label"]))
    return sorted(groups, key=lambda g: (-g["count"], g["pnl"], g["label"]))


def analyze(rows, *, details=True):
    """顺序为成交日升序。买单费用只进实际发生额，已实现统计只取卖单。"""
    closed = [r for r in rows if r["side"] == "sell"]
    groups = {"deviation": _group(closed, "deviation")}
    mistakes = [
        dict(label=g["label"], count=g["count"], pnl=g["pnl"])
        for g in groups["deviation"]
        if g["label"] not in ("未标注", "按计划执行")
    ]
    summary = dict(
        _stats(closed), paidFees=sum(r["paidFees"] for r in rows) / 100, topMistakes=mistakes[:3]
    )
    if details:
        for key in ("month", "holding", "strategy", "tags"):
            groups[key] = _group(closed, key)
    return summary, groups
