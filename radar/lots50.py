"""Optional staged paper orders. Shares and money in fen are integral throughout."""

from collections import deque

from . import execution16

EXCEEDS = "追加预算超过单股剩余额度"
UNAVAILABLE = "T+1 可卖股数不足"
INVALID = "卖出数量不符合最小股数或递增单位"
CORRUPT = "模拟持仓批次与数量或成本不符，暂停交易以便核对"


def _checked(position):
    lots = position.get("lots")
    if (
        not isinstance(lots, list)
        or not lots
        or any(
            not isinstance(p, dict)
            or not isinstance(p.get("opened"), str)
            or len(p["opened"]) != 19
            or not isinstance(p.get("path"), dict)
            for p in lots
        )
        or any(
            type(p.get(k)) is not int or p[k] <= 0
            for p in lots
            for k in ("qty", "cost", "entry", "decision", "price")
        )
        or any(a["opened"] > b["opened"] for a, b in zip(lots, lots[1:]))
        or any(sum(p[k] for p in lots) != position.get(k) for k in ("qty", "cost"))
    ):
        raise ValueError(CORRUPT)
    return lots


def available(position, day):
    return sum(lot["qty"] for lot in _checked(position) if lot["opened"][:10] < day)


def capacity(config, position, price):
    """Single-name cap includes established exposure at the higher of fee-inclusive cost and mark."""
    limit = config["capital"] * config["maxPct"]
    if position:
        limit -= max(position["qty"] * price, position["cost"])
    return max(0, limit)


def validate_sale(position, qty, day):
    allowed = available(position, day)
    if not allowed:
        return "当日买入，T+1 尚不可卖"
    if type(qty) is not int or qty <= 0:
        return INVALID
    if qty > allowed:
        return UNAVAILABLE
    code = position["code"]
    if qty != allowed and (qty < execution16.minimum(code) or qty % execution16.step(code)):
        return INVALID
    return ""


def _combine(latest, lots):
    qty = sum(p["qty"] for p in lots)
    raw = sum(p["price"] * p["qty"] for p in lots)
    return dict(
        latest,
        lots=lots,
        qty=qty,
        price=(raw + qty // 2) // qty,
        cost=sum(p["cost"] for p in lots),
        opened=lots[0]["opened"],
        entry=lots[0]["entry"],
    )


def add(position, fresh, decision):
    """Append one independently dated purchase without resetting T+1 on the previous shares."""
    batch = {k: fresh[k] for k in ("qty", "price", "cost", "entry", "opened", "path")}
    batch.update(decision=decision, originalCost=fresh["cost"], originalQty=fresh["qty"])
    updated = {k: v for k, v in fresh.items() if k != "path"}
    if position and position.get("confirmed"):
        updated["confirmed"] = position["confirmed"]
    return _combine(updated, [*(_checked(position) if position else []), batch])


def _fraction(total, qty, full):
    return (total * qty + full // 2) // full


def sell(position, qty, price, fees, day):
    """Return a new position and a reconciled FIFO breakdown. Never mutate older fills."""
    if reason := validate_sale(position, qty, day):
        raise ValueError(reason)
    left, used, allocated = [], [], 0
    remaining = qty
    for p in position["lots"]:
        if not remaining:
            left.append(p)
            continue
        take = min(remaining, p["qty"])
        cost = _fraction(p["cost"], take, p["qty"])
        remaining -= take
        # Allocate one order's fees by cumulative quantity. Every rounded cent is accounted for.
        fee = _fraction(fees, qty - remaining, qty) - allocated
        allocated += fee
        split = take != p["qty"] or take != qty or p.get("split", False)
        used.append(
            dict(
                decision=p["decision"],
                opened=p["opened"],
                qty=take,
                cost=cost,
                fees=fee,
                pnl=take * price - fee - cost,
                path=p["path"].copy(),
                split=split,
            )
        )
        if take < p["qty"]:
            left.append(dict(p, qty=p["qty"] - take, cost=p["cost"] - cost, split=True))
    basis = sum(p["cost"] for p in used)
    pnl = qty * price - fees - basis
    if (
        remaining
        or allocated != fees
        or any(p["opened"][:10] >= day for p in used)
        or sum(p["pnl"] for p in used) != pnl
        or basis + sum(p["cost"] for p in left) != position["cost"]
    ):
        raise ValueError(CORRUPT)
    return _combine(position, left) if left else None, used, basis, pnl


def _replay(book, capital):
    """Match every outstanding share and every allocated cent to its original execution."""
    cash, queues = capital, {}
    for trade in book["trades"]:
        symbol = trade["code"]
        queue = queues.setdefault(symbol, deque())
        qty, fees, price = trade["qty"], trade["fees"], trade["price"]
        buy = trade["side"] == "买入"
        flow = (-qty if buy else qty) * price - fees
        cash += flow
        if cash != trade["cash"] or cash < 0 or flow != trade["cashFlow"]:
            return False
        if buy:
            queue.append((trade, qty, -trade["cashFlow"]))
            continue
        moved = basis = charged = 0
        for part in trade["allocations"]:
            order, count, cost = queue[0]
            take = min(count, qty - moved)
            share = _fraction(cost, take, count)
            moved += take
            fee = _fraction(fees, moved, qty) - charged
            if (
                take < 1
                or order["time"][:10] >= trade["time"][:10]
                or part["decision"] != order["decision"]
                or part["opened"] != order["time"]
                or part["qty"] != take
                or part["cost"] != share
                or part["fees"] != fee
                or part["pnl"] != price * take - fee - share
            ):
                return False
            if count == take:
                queue.popleft()
            else:
                queue[0] = (order, count - take, cost - share)
            basis += share
            charged += fee
        if (
            moved != qty
            or basis != trade["invested"]
            or charged != fees
            or trade["pnl"] != trade["cashFlow"] - basis
        ):
            return False
    if cash != book["cash"] or {k for k, q in queues.items() if q} != book["holdings"].keys():
        return False
    for symbol, position in book["holdings"].items():
        for lot, (trade, qty, cost) in zip(_checked(position), queues[symbol], strict=True):
            if (
                lot["qty"] != qty
                or lot["cost"] != cost
                or lot["decision"] != trade["decision"]
                or lot["opened"] != trade["time"]
                or lot["price"] != trade["price"]
                or lot["originalQty"] != trade["qty"]
                or lot["originalCost"] != -trade["cashFlow"]
            ):
                return False
    return True


def reconcile(book, capital):
    try:
        if _replay(book, capital):
            return
    except (KeyError, IndexError, ValueError, TypeError, ArithmeticError):
        pass
    raise ValueError(CORRUPT)
