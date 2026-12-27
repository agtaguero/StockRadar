"""Personal cash ledger. All amounts in fen until constructing the desktop model."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from itertools import groupby

from radar.base import sessions as trading
from radar.portfolio import broker_statements as broker

INFLOW = {"deposit", "opening"}
TRADES = {"buy", "sell"}


def _round(v):
    return int(Decimal(v).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def percent(a, b):
    return round(100 * (a / b - 1), 5) if b else None


def sort_key(r):
    # With no timestamp, opening balances precede trades, withdrawals follow them.
    rank = (
        0
        if not r["hasTime"] and r["side"] in INFLOW
        else 2
        if not r["hasTime"] and r["side"] == "withdraw"
        else 1
    )
    return r["date"], rank, r["time"], r.get("id", 0)


class Ledger:
    def __init__(self):
        self.cash = self.flows = self.fees = self.realized = self.unknown = 0
        self.open = {}
        self.day = ""
        self.entries = []

    def apply(self, r):
        if self.day != r["date"]:
            for h in self.open.values():
                h["available"] = h["qty"]
            self.day = r["date"]
        code, kind, qty, money, fee = [r[k] for k in ("code", "side", "qty", "gross", "fee")]
        change = flow = profit = 0
        h = self.open.get(code) or dict(
            qty=0, basis=0, available=0, code=code, name=r["name"] or code, source=r.get("strategy", "")
        )
        before = h["qty"]
        if kind == "deposit":
            change = flow = money
        elif kind == "withdraw":
            change = flow = -money
        elif kind in ("buy", "opening"):
            if kind == "opening":
                if h["qty"]:
                    raise ValueError("已有同股持仓，请核对期初持仓记录")
                flow = money
                h["available"] += qty
            else:
                change = -money - fee
            self.open[code] = h
            h["qty"] += qty
            h["basis"] += money + fee
            if r["name"]:
                h["name"] = r["name"]
        elif kind == "sell":
            if qty > h["qty"]:
                raise ValueError(code + " 超卖，请先导入完整买入记录或期初持仓")
            if qty > h["available"]:
                raise ValueError(code + " 违反 T+1，可卖 " + str(h["available"]) + " 股")
            basis = _round(Decimal(h["basis"]) * qty / h["qty"])
            change = money - fee
            profit = change - basis
            h["qty"] -= qty
            h["available"] -= qty
            h["basis"] -= basis
            if not h["qty"]:
                del self.open[code]
        elif kind == "bonus":
            if not before:
                raise ValueError("送转入股须有对应持仓，请核对期初持仓和实际入账日")
            h["qty"] += qty
            h["available"] += qty
        elif kind in ("interest", "dividend"):
            change = profit = money
        elif kind in ("tax", "charge"):
            change = profit = -money
        else:
            raise ValueError("未知账本业务")
        if self.cash + change < 0:
            raise ValueError("现金不足，请先补录期初资金或入金，再核对业务顺序")
        if max(abs(self.cash + change), h["basis"]) > 10**16:
            raise ValueError("金额超出账本上限")
        self.cash += change
        self.flows += flow
        self.fees += fee
        self.unknown += int(r["unknown"])
        self.realized += profit
        self.entries.append(
            dict(
                r,
                before=before,
                after=h["qty"],
                cost=round(h["basis"] / h["qty"] / 100, 6) if h["qty"] else None,
                paid=flow / 100,
                balance=self.cash / 100,
                change=change / 100,
                pnl=profit / 100,
                amount=money / 100,
                fees=fee / 100,
                breakdown={k: v / 100 for k, v in r["parts"].items()},
            )
        )
        return flow


def validate(rows):
    state = Ledger()
    for r in sorted(rows, key=sort_key):
        try:
            state.apply(r)
        except ValueError as err:
            where = f"第 {r['line']} 行" if r.get("pending") else f"原账本 #{r.get('id', '')}"
            raise ValueError(
                where + " · " + r["date"] + " " + broker.SIDES[r["side"]] + " · " + str(err)
            ) from None
    return state


def calendar(start, end, extra):
    current = date.fromisoformat(start)
    last = date.fromisoformat(end)
    while current <= last:
        if trading.is_session(current) or str(current) in extra:
            yield str(current)
        current += timedelta(days=1)


def periods(curve):
    out = {}
    for interval in ["month", "quarter", "year"]:

        def key(r):
            stamp = r["day"]
            if interval == "month":
                return stamp[:7]
            if interval == "quarter":
                return stamp[:4] + " Q" + str((int(stamp[5:7]) - 1) // 3 + 1)
            return stamp[:4]

        result = []
        start = 0
        for label, group in groupby(curve, key):
            days = list(group)
            end = days[-1]["equity"]
            gaps = sum(bool(d["missing"]) for d in days)
            flow = round(sum(d["flow"] for d in days), 2)
            net = round(end - start - flow, 2) if end is not None and start is not None else None
            result.append(
                dict(
                    label=label,
                    start=start,
                    end=end,
                    gaps=gaps,
                    flow=flow,
                    pnl=net,
                    turns=sum(d["trades"] for d in days),
                    fees=round(sum(d["fees"] for d in days), 2),
                    returnPct=None
                    if gaps or any(d["daily"] is None for d in days)
                    else round(100 * (_compound(days) - 1), 4),
                )
            )
            start = end
        out[interval] = result[::-1]
    return out


def _compound(days):
    f = 1
    for d in days:
        f *= 1 + d["daily"] / 100
    return f


def calculate(rows, until, prices):
    """Deposits treated as opening flows, withdrawals as end-of-day. Gaps are never filled with zero."""
    state = Ledger()
    groups = defaultdict(list)
    for r in sorted(rows, key=sort_key):
        groups[r["date"]].append(r)
    curve = []
    positions = []
    previous = 0
    unit = high = 1.0
    deepest = 0
    flow_in_gap = False
    lost = False
    breaks = 0
    for day in calendar(min(groups), until, groups) if groups else []:
        inside = outside = trades = fees = 0
        for row in groups[day]:
            transfer = state.apply(row)
            inside += max(0, transfer)
            outside -= min(0, transfer)
            trades += int(row["side"] in TRADES)
            fees += row["fee"]
        positions = []
        missing = []
        total = state.cash
        session = date.fromisoformat(day)
        valuation = day if trading.is_session(session) else str(trading.previous_session(session))
        for code, h in state.open.items():
            price = prices.get(code, {}).get(valuation)
            value = None if price is None else round(price * 100) * h["qty"]
            if value is None:
                missing.append(code)
            else:
                total += value
            positions.append(
                dict(
                    code=code,
                    name=h["name"],
                    qty=h["qty"],
                    basis=h["basis"] / 100,
                    cost=round(h["basis"] / h["qty"] / 100, 6),
                    price=price,
                    priceDay=valuation,
                    value=value / 100 if value is not None else None,
                    pnl=round((value - h["basis"]) / 100, 2) if value is not None else None,
                    pct=percent(value, h["basis"]) if value is not None else None,
                )
            )
        if missing:
            daily = dd = None
            lost = True
            flow_in_gap = flow_in_gap or bool(inside or outside)
            continue_nav = None
        else:
            base = previous + inside
            rate = (total + outside) / base if base > 0 else 1
            daily = None if lost else round((rate - 1) * 100, 7)
            if lost:
                breaks += 1
                if flow_in_gap or inside or outside:
                    # No way to break out the effect of flows during a missing valuation.
                    unit = high = 1
                    rate = 1
                flow_in_gap = False
                lost = False
            unit *= rate
            high = max(high, unit)
            continue_nav = round(unit, 7)
            dd = round(100 * (unit / high - 1), 5)
            deepest = min(deepest, dd)
            previous = total
        curve.append(
            dict(
                day=day,
                equity=None if missing else total / 100,
                cash=state.cash / 100,
                flow=(inside - outside) / 100,
                trades=trades,
                fees=fees / 100,
                daily=daily,
                net=None if missing else round((unit - 1) * 100, 5),
                nav=continue_nav,
                drawdown=dd,
                pnl=None if missing else (total - state.flows) / 100,
                missing=missing,
            )
        )
    last = curve[-1] if curve else {}
    equity = last.get("equity")
    for p in positions:
        p["weight"] = round(100 * p["value"] / equity, 3) if p["value"] is not None and equity else None
    whole = dict(
        cash=state.cash / 100,
        flow=state.flows / 100,
        fees=state.fees / 100,
        realized=state.realized / 100,
        unknown=state.unknown,
        equity=equity,
        net=last.get("net"),
        pnl=last.get("pnl"),
        drawdown=-deepest if any(r["nav"] is not None for r in curve) else None,
        gaps=sum(bool(r["missing"]) for r in curve),
        breaks=breaks,
        day=last.get("day", ""),
        count=len(rows),
    )
    return dict(
        summary=whole,
        curve=curve,
        positions=positions,
        entries=state.entries[::-1],
        reports=periods(curve),
    )
