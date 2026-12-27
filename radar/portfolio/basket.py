"""Blind multi-stock practice with one cash balance. No network or model requests."""

from radar.market import execution as execution16
from radar.portfolio import settlement_review as lessons50

fen = lessons50.cents
LIMIT = 5
LOCAL = 30


class Common:
    """Collect only valid endpoints. A common endpoint implies identical trading sessions."""

    def __init__(self, size, length, rng):
        self.size = size
        self.length = length
        self.rng = rng
        self.days = {}

    def add(self, stock, windows):
        bars, ends = windows
        ready = []
        for i in ends:
            day = bars[i - 1]["date"]
            group = self.days.setdefault(day, [])
            group.append((stock, bars, i))
            if len(group) == self.size:
                ready.append(day)
        if ready:
            chosen = self.days[self.rng.choice(ready)]
            self.rng.shuffle(chosen)
            return dict(
                basket=[dict(s, bars=series[i - self.length : i]) for s, series, i in chosen],
                costs=execution16.validate_costs(),
            )


def opening(size):
    return dict(size=size, positions=[0] * size, gains=[0.0] * size)


def restore(info, last):
    for k in (
        "step",
        "cash",
        "equity",
        "positions",
        "gains",
        "fees",
        "slippage",
        "returnPct",
        "benchmarkPct",
    ):
        info[k] = last[k]
    info.update(
        pnl=(fen(last["equity"]) - fen(info["initial"])) / 100,
        excessPct=round(last["returnPct"] - last["benchmarkPct"], 6),
    )


def branch(key, snap, decisions, day, warmup):
    # Keep only the comparison inputs and only the portion that has already been revealed.
    return dict(
        snap,
        basket=[dict(asset, bars=asset["bars"][: warmup + len(decisions)]) for asset in snap["basket"]],
        reference=dict(
            id=key,
            day=day,
            path=[
                dict(
                    orders=[{k: o[k] for k in ("slot", "action", "qty")} for o in d["orders"]],
                    equity=d["equity"],
                )
                for d in decisions
            ],
        ),
    )


def _orders(items, size):
    if not isinstance(items, list) or len(items) > size:
        raise ValueError("请提交本日委托列表，每只最多一笔，也可全部观望")
    used = set()
    for item in items:
        if not isinstance(item, dict) or set(item) != {"slot", "action", "qty"}:
            raise ValueError("组合委托字段无效")
        i = item["slot"]
        if type(i) is not int or not 0 <= i < size or i in used:
            raise ValueError("请核对匿名标号，每只股票每天限一笔委托")
        if (
            item["action"] not in ("buy", "sell")
            or type(item["qty"]) is not int
            or not 1 <= item["qty"] <= 10**9
        ):
            raise ValueError("请选择买入或卖出，股数须为正整数且不超过十亿")
        used.add(i)
    return sorted(items, key=lambda item: (item["action"] != "sell", item["slot"]))


def step(items, reason, info, snap, decisions, warmup):
    basket = snap["basket"]
    orders = _orders(items, len(basket))
    at = warmup + info["step"]
    cash = fen(info["cash"])
    amounts = list(info["positions"])
    fees, slip = fen(info["fees"]), fen(info["slippage"])
    gains = list(map(fen, info["gains"]))
    fills = []
    for item in orders:
        i, qty, side = item["slot"], item["qty"], item["action"]
        asset = basket[i]
        current, previous = asset["bars"][at], asset["bars"][at - 1]
        fill = execution16.match(
            asset["code"],
            side,
            current["date"],
            current,
            previous,
            costs=snap["costs"],
            name=asset["name"],
            qty=qty,
            budget=cash / 100,
            available=amounts[i],
        )
        fills.append(dict(item, fill=fill))
        if fill["ok"]:
            cash += fen(fill["cashFlow"])
            gains[i] += fen(fill["cashFlow"])
            amounts[i] += qty if side == "buy" else -qty
            fees += fen(fill["fees"])
            slip += fen(fill["slippage"])
    equity = cash
    rates = []
    for i, asset in enumerate(basket):
        bars = asset["bars"]
        last = bars[at]
        value = amounts[i] * fen(last["close"])
        gains[i] += value - info["positions"][i] * fen(bars[at - 1]["close"])
        equity += value
        rates.append(last["close"] / bars[warmup]["open"] - 1)
    initial = fen(info["initial"])
    if cash < 0 or any(v < 0 for v in amounts) or sum(gains) != equity - initial:
        raise ValueError("持仓与账户余额无法对平，本日未保存")
    point = dict(
        step=info["step"] + 1,
        cash=cash / 100,
        equity=equity / 100,
        positions=amounts,
        gains=[v / 100 for v in gains],
        fees=fees / 100,
        slippage=slip / 100,
        orders=fills,
        reason=reason,
        returnPct=round((equity - initial) * 100 / initial, 6),
        benchmarkPct=round(100 * sum(rates) / len(rates), 6),
    )
    restore(info, point)
    decisions.append(point)


def _comparison(snap, decisions):
    ref = snap.get("reference")
    if not ref:
        return
    path = ref["path"][: len(decisions)]
    equity = path[-1]["equity"]
    changes = 0
    for d, prior in zip(decisions, path, strict=True):
        orders = [{k: v[k] for k in ("slot", "action", "qty")} for v in d["orders"]]
        changes += orders != prior["orders"]
    return dict(
        id=ref["id"],
        day=ref["day"],
        equity=equity,
        changes=changes,
        difference=(fen(decisions[-1]["equity"]) - fen(equity)) / 100,
        steps=path,
    )


def review(info, snap, decisions, warmup):
    if not info["finished"] or not decisions or info["step"] != len(decisions):
        raise ValueError("请先完成组合训练")
    initial = fen(info["initial"])
    basket = snap["basket"]
    cash = initial // len(basket)
    passive = []
    parts = []
    for i, stock in enumerate(basket):
        bars = stock["bars"][warmup - 1 : warmup + info["step"]]
        test = lessons50._passive(dict(stock, costs=snap["costs"]), bars, cash / 100)
        passive.append(test)
        parts.append(
            dict(
                overnight=0,
                intraday=0,
                cost=0,
                fills=0,
                attempts=0,
                invested=0,
                rate=round(100 * (bars[-1]["close"] / bars[1]["open"] - 1), 6),
                passive=test,
            )
        )
    daily = []
    previous = [0] * len(basket)
    equity = initial
    for step, d in enumerate(decisions, 1):
        at = warmup - 1 + step
        gap = move = cost = 0
        for i, asset in enumerate(basket):
            bars = asset["bars"]
            opening = fen(bars[at]["open"])
            overnight = previous[i] * (opening - fen(bars[at - 1]["close"]))
            intraday = d["positions"][i] * (fen(bars[at]["close"]) - opening)
            part = parts[i]
            part["overnight"] += overnight
            part["intraday"] += intraday
            part["invested"] += bool(d["positions"][i])
            gap += overnight
            move += intraday
        for o in d["orders"]:
            f = o["fill"]
            part = parts[o["slot"]]
            part["attempts"] += 1
            if f["ok"]:
                friction = fen(f["fees"]) + fen(f["slippage"])
                part["cost"] += friction
                part["fills"] += 1
                cost += friction
        change = gap + move - cost
        equity += change
        if equity != fen(d["equity"]) or any(
            p["overnight"] + p["intraday"] - p["cost"] != fen(d["gains"][i]) for i, p in enumerate(parts)
        ):
            raise ValueError("组合成交与每日估值无法对平，请核对训练记录")
        previous = d["positions"]
        daily.append(
            dict(
                day=step,
                date=basket[0]["bars"][at]["date"],
                change=change / 100,
                overnight=gap / 100,
                intraday=move / 100,
                cost=cost / 100,
                exposure=round(100 * (equity - fen(d["cash"])) / equity, 2) if equity else 0,
            )
        )
    idle = sum(not any(d["positions"]) for d in decisions)
    filled = sum(p["fills"] for p in parts)
    missed = sum(p["attempts"] - p["fills"] for p in parts)
    totals = {k: sum(p[k] for p in parts) / 100 for k in ("overnight", "intraday", "cost")}
    for p in parts:
        for k in totals:
            p[k] /= 100
    passive_gain = sum(fen(v["pnl"]) for v in passive if v["ok"])
    count = sum(bool(v["ok"]) for v in passive)
    notes = []
    worst = min(daily, key=lambda d: d["change"])
    if worst["change"] < 0:
        notes.append(
            f"第 {worst['day']} 天亏损最多，共 {worst['change']:+,.2f} 元。可在这天重练，比较减仓与保留原组合的差别。"
        )
    if idle:
        notes.append(f"有 {idle} 天收盘空仓。可以对照同期等权组合，回看当时选择等待的依据。")
    if missed:
        notes.append(f"有 {missed} 笔委托未成交。回看涨跌停、申报单位及前序订单对可用资金的影响。")
    if totals["cost"] > 0 and totals["overnight"] + totals["intraday"] > 0 and info["pnl"] <= 0:
        notes.append("费用和滑点抵消了全部盈利。尝试减少换手，再比较相同区间的结果。")
    return dict(
        daily=daily,
        parts=parts,
        overnight=totals["overnight"],
        intraday=totals["intraday"],
        friction=totals["cost"],
        invested=len(daily) - idle,
        documented=sum(bool(d["reason"]) for d in decisions),
        worst=worst["day"],
        notes=notes,
        filled=filled,
        missed=missed,
        passive=dict(
            count=count,
            budget=cash / 100,
            pnl=passive_gain / 100,
            rate=round(100 * passive_gain / initial, 6),
        ),
        comparison=_comparison(snap, decisions),
    )
