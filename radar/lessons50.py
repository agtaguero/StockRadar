"""Post-settlement attribution for a blind replay. This module only sees revealed bars."""

from radar.market import execution as execution16


def cents(value):
    return round(value * 100)


def _passive(snap, bars, initial):
    """A feasible alternative to the frictionless open-to-close benchmark."""
    first = bars[1]
    fill = execution16.match(
        snap["code"],
        "buy",
        first["date"],
        first,
        bars[0],
        name=snap["name"],
        costs=snap["costs"],
        budget=initial,
    )
    if not fill["ok"]:
        return dict(ok=False, reason=fill["reason"])
    gain = cents(fill["cashFlow"]) + fill["qty"] * cents(bars[-1]["close"])
    return dict(
        ok=True,
        qty=fill["qty"],
        price=fill["price"],
        cost=round(fill["fees"] + fill["slippage"], 2),
        pnl=gain / 100,
        rate=round(gain / initial, 4),
    )


def _alternative(snap, decisions):
    original = snap.get("reference")
    if not original:
        return None
    at = len(decisions) - 1
    reference = original["path"][at]
    delta = cents(decisions[at]["equity"]) - cents(reference["equity"])
    return dict(
        id=original["id"],
        day=original["day"],
        equity=reference["equity"],
        difference=delta / 100,
        changes=sum(
            any(x[k] != y[k] for k in ("action", "qty"))
            for x, y in zip(decisions, original["path"][: at + 1], strict=True)
        ),
        steps=original["path"][: at + 1],
    )


def review(snap, info, decisions, bars):
    """Decompose equity from prior close to execution open, then open to close, in integer fen."""
    if not info["finished"] or not decisions or len(bars) != len(decisions) + 1:
        raise ValueError("只能对已结算、可见的行情进行复盘")
    initial = info["initial"]
    peak = equity = cents(initial)
    shares = overnight = intraday = friction = invested_days = filled = 0
    drawdown = 0
    daily, idle = [], []
    for i, item in enumerate(decisions, 1):
        b = bars[i]
        opening = cents(b["open"])
        gap = shares * (opening - cents(bars[i - 1]["close"]))
        move = item["shares"] * (cents(b["close"]) - opening)
        fill = item.get("fill") or {}
        cost = cents(fill.get("fees", 0)) + cents(fill.get("slippage", 0))
        change = gap + move - cost
        if change != cents(item["equity"]) - equity:
            raise ValueError("历史操作与原始权益无法对平，请核对训练记录")
        shares = item["shares"]
        equity += change
        peak = max(peak, equity)
        drawdown = max(drawdown, 100 * (peak - equity) / peak)
        filled += bool(fill.get("ok"))
        invested_days += bool(shares)
        overnight += gap
        intraday += move
        friction += cost
        if not shares and item["action"] == "hold":
            idle.append(dict(day=i, rate=round(100 * (cents(b["close"]) / opening - 1), 2)))
        daily.append(
            dict(
                day=i,
                date=b["date"],
                change=change / 100,
                overnight=gap / 100,
                intraday=move / 100,
                cost=cost / 100,
                exposure=round(100 * shares * cents(b["close"]) / equity, 2) if equity else 0,
            )
        )
    notes = []
    documented = sum(bool(d["reason"]) for d in decisions)
    attempts = sum(d["action"] != "hold" for d in decisions)
    covered = len(decisions)
    best = max(daily, key=lambda item: item["change"])
    worst = min(daily, key=lambda item: item["change"])
    if worst["change"] < 0:
        notes.append(
            f"第 {worst['day']} 天损失最大（{worst['change']:+,.2f} 元）。"
            f"隔夜 {worst['overnight']:+,.2f} 元，日内 {worst['intraday']:+,.2f} 元，"
            f"交易成本 {worst['cost']:,.2f} 元。可以重练这一天，比较仓位和退出时机。"
        )
    if best["change"] > 0 and covered >= 2:
        notes.append(
            f"第 {best['day']} 天获利最多（{best['change']:+,.2f} 元）。"
            f"去掉该日变动，其余日期合计 {info['pnl'] - best['change']:+,.2f} 元。"
        )
    if idle:
        notes.append(
            f"空仓观望 {len(idle)} 天，期间按开盘至收盘比较，"
            f"最高 {max(d['rate'] for d in idle):+.2f}%，最低 {min(d['rate'] for d in idle):+.2f}%。"
            "回看当时是否有足够的入场依据。该变化未考虑买入限制和交易成本。"
        )
    if attempts > filled:
        notes.append(f"有 {attempts - filled} 笔未成交，检查当天的涨跌停、可用资金与申报数量。")
    if overnight + intraday > 0 and info["pnl"] <= 0:
        notes.append("扣除费用和滑点后收益不再为正。可试着减少交易次数，核对效果。")
    if documented < covered:
        notes.append(f"有 {covered - documented} 天没有写决策理由。下次先写下判断依据和改变计划的条件。")
    return dict(
        daily=daily,
        overnight=overnight / 100,
        intraday=intraday / 100,
        friction=friction / 100,
        invested=invested_days,
        documented=documented,
        drawdown=round(drawdown, 2),
        best=best["day"],
        worst=worst["day"],
        passive=_passive(snap, bars, initial),
        comparison=_alternative(snap, decisions),
        notes=notes,
    )
