"""Pure long-only paper books. All amounts in these books (including price) are integer fen."""

from radar.base import price_rules
from radar.market import execution as execution16

BOOKS = ("ai", "factor")
MONEY = ("price", "quote", "amount", "fees", "commission", "stamp", "transfer", "cashFlow", "slippage")


def new(capital):
    return dict(cash=capital, peak=capital, drawdown=0, holdings={}, trades=[], blocks={})


def summary(book, capital):
    trades = book["trades"]
    positions = book["holdings"].values()
    market = sum(p["mark"] * p["qty"] for p in positions)
    floating = market - sum(p["cost"] for p in positions)
    exits = [t for t in trades if t["side"] == "卖出"]
    realized = sum(t["pnl"] for t in exits)
    gains = [t["pnl"] for t in exits if t["pnl"] > 0]
    losses = [-t["pnl"] for t in exits if t["pnl"] < 0]
    equity = book["cash"] + market
    if book["cash"] < 0 or equity - capital != floating + realized:
        raise ValueError("虚拟账户未对平，已拒绝本次写入")
    return dict(
        equity=equity,
        cash=book["cash"],
        market=market,
        pnl=equity - capital,
        realized=realized,
        floating=floating,
        rate=round((equity / capital - 1) * 100, 4),
        fees=sum(t["fees"] for t in trades),
        slippage=sum(t["slippage"] for t in trades),
        wins=len(gains),
        losses=len(losses),
        positive=sum(gains),
        negative=-sum(losses),
        meanWin=(sum(gains) + len(gains) // 2) // len(gains) if gains else None,
        meanLoss=-((sum(losses) + len(losses) // 2) // len(losses)) if losses else None,
        worst=-max(losses) if losses else None,
        exits=len(exits),
        count=len(trades),
        winRate=round(100 * len(gains) / len(exits), 2) if exits else None,
        drawdown=book["drawdown"],
    )


def mark(book, quotes):
    for code, pos in book["holdings"].items():
        q = quotes.get(code)
        if q and q["time"] > pos["asof"]:
            pos.update(mark=price_rules.price_fen(q["price"]), asof=q["time"], source=q["source"])


def measure(book, capital):
    equity = summary(book, capital)["equity"]
    book["peak"] = max(book["peak"], equity)
    book["drawdown"] = max(book["drawdown"], round(100 * (1 - equity / book["peak"]), 4))


def _blocked(book, code, reason, stamp):
    # Keep the latest explanation per day and symbol, not a row for each polling interval.
    book["blocks"][stamp[:10] + code] = dict(time=stamp, code=code, reason=reason)


def record_trade(book, q, fill, reason, *, pnl=None, signal=None):
    """记入已撮合的盘中成交。卖出损益由调用方按该账本的持仓成本结转。"""
    amounts = execution16.fill_amounts_fen(fill, MONEY)
    book["cash"] += amounts["cashFlow"]
    trade = dict(
        time=q["time"],
        source=q["source"],
        code=q["code"],
        name=q["name"],
        side="买入" if pnl is None else "卖出",
        qty=fill["qty"],
        reason=reason,
        pnl=pnl,
        cash=book["cash"],
        signal=signal,
        **amounts,
    )
    book["trades"].append(trade)
    return trade


def new_holding(code, trade, session_number):
    """保留成交价、含费成本和报价估值，按实际成交时间起算持仓。"""
    return dict(
        code=code,
        name=trade["name"],
        qty=trade["qty"],
        price=trade["price"],
        cost=-trade["cashFlow"],
        entry=session_number,
        opened=trade["time"],
        mark=trade["quote"],
        asof=trade["time"],
        source=trade["source"],
    )


def _sells(book, cfg, number, quotes, liquidate):
    for code, pos in list(book["holdings"].items()):
        q = quotes.get(code)
        if not q:
            continue
        move = (pos["mark"] / pos["price"] - 1) * 100
        age = number - pos["entry"]
        if not pos.get("trigger"):
            reason = ""
            if move <= -cfg["stop"] + 1e-9:
                reason = f"止损 {move:+.2f}%"
            elif move >= cfg["take"] - 1e-9:
                reason = f"止盈 {move:+.2f}%"
            elif liquidate and q["time"][11:16] >= "14:50":
                reason = "第五日收盘前退出"
            elif age >= cfg["hold"]:
                reason = f"持有满 {cfg['hold']} 个交易日"
            if reason:
                pos["trigger"] = f"{reason} · 触发于 {q['time']}"
        if not pos.get("trigger"):
            continue
        if age <= 0:
            _blocked(book, code, "T+1 待卖 · " + pos["trigger"], q["time"])
            continue
        fill = execution16.match_tick(q, sell_qty=pos["qty"], costs=cfg["costs"])
        if not fill["ok"]:
            _blocked(book, code, fill["reason"] + " · " + pos["trigger"], q["time"])
            continue
        del book["holdings"][code]
        pnl = execution16.amount_fen(fill["cashFlow"]) - pos["cost"]
        trade = record_trade(book, q, fill, pos["trigger"], pnl=pnl)
        trade.update(entryTime=pos["opened"], invested=pos["cost"], age=age)


def _buys(book, cfg, number, quotes, model, blacklist, key):
    day = model["day"]
    traded = {t["code"] for t in book["trades"] if t["time"][:10] == day}
    signals = model["signals"]
    field = "score" if key == "ai" else "factor"
    ranked = sorted(signals, key=lambda code: (-signals[code][field], code))
    for rank, code in enumerate(ranked, 1):
        sig = signals[code]
        if len(book["holdings"]) >= cfg["slots"] or sig[field] <= 50:
            break
        if code not in quotes or code in book["holdings"] or code in traded:
            continue
        q = quotes[code]
        if code in blacklist:
            _blocked(book, code, "已列入黑名单", q["time"])
            continue
        if price_rules.price_fen(q["prev"]) != price_rules.price_fen(sig["prev"]):
            _blocked(book, code, "报价昨收与训练日线不一致，核查除权或数据源", q["time"])
            continue
        budget = min(book["cash"], cfg["capital"] * 100 // cfg["slots"])
        fill = execution16.match_tick(q, budget=budget / 100, costs=cfg["costs"])
        if not fill["ok"]:
            _blocked(book, code, fill["reason"], q["time"])
            continue
        if fill["qty"] * 100 > q["volume"]:
            _blocked(book, code, "计划股数超过当日累计成交量的 1%，等待放量", q["time"])
            continue
        detail = sig["why"] if key == "ai" else sig["factorWhy"]
        reason = f"第 {rank} 名 · {sig[field]:.2f} 分 · {detail} · 预算 {budget / 100:.2f} 元"
        trade = record_trade(book, q, fill, reason, signal=dict(day=day, rank=rank, score=sig[field]))
        book["holdings"][code] = new_holding(code, trade, number)


def transact(state, quotes, number, model, blacklist, *, buy, liquidate):
    cfg = state["config"]
    capital = cfg["capital"] * 100
    for key in BOOKS:
        book = state[key]
        mark(book, quotes)
        measure(book, capital)
        _sells(book, cfg, number, quotes, liquidate)
        if buy and number < 5 and model and len(model["signals"]) * 2 >= len(cfg["codes"]):
            _buys(book, cfg, number, quotes, model, blacklist, key)
        measure(book, capital)
