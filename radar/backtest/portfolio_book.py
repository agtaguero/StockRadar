"""Single-portfolio daily replay. Research, cloud and forward accounts share this ledger.

Signals can only queue an instruction for the next opening. All amounts inside
the book are integer fen. Commission and slippage go through execution16.match.
"""

import copy
import math
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

from radar.market import corporate_actions as rights33
from radar.market import dataset as point52
from radar.market import execution as execution16
from radar.market.execution import amount_fen as fen
from radar.strategy import expressions as expr54
from radar.strategy import factors as factors53
from radar.strategy import versions as strategy54


def percent(gain, base):
    return round(100 * gain / base, 6) if base else None


def events_for(data):
    first = str(date.fromisoformat(data.days[0]) - timedelta(days=420))
    return rights33.schedule(
        data.db,
        data.mode,
        data.codes,
        first,
        data.days[-1],
        data.clock,
        "known" if data.strict else "published",
    )


def stream(data, fields, events, program=None, *, materialize=False):
    # Bound intermediate features on long windows without changing the target clock.
    # A learner retaining every row anyway should not repeatedly open the same
    # security histories and warm-up archives at every artificial batch boundary.
    size = len(data.days) if materialize else max(1, 48000 // max(1, len(data.codes)))
    for start in range(0, len(data.days), size):
        view = copy.copy(data)
        view.days = data.days[start : start + size]
        rows = factors53.observations(
            view, fields, events=events, custom=program.apply if program else None, execution=True
        )
        for day in view.days:
            point52.check(data.token)
            yield day, rows.pop(day)


@dataclass(slots=True)
class Holding:
    code: str
    name: str
    industry: str
    entry: dict
    price: float
    price_date: str
    basis: float
    base_qty: int
    cost: int
    age: int = 0
    frozen: int = 0
    bonus: int = 0
    dividends: int = 0
    pending: str = ""

    @property
    def quantity(self):
        return self.base_qty + self.bonus

    @property
    def value(self):
        return self.quantity * fen(self.price)

    def snapshot(self, day):
        return dict(
            code=self.code,
            name=self.name,
            industry=self.industry,
            entry=self.entry["date"],
            qty=self.quantity,
            available=self.quantity - self.frozen if self.entry["date"] < day else 0,
            price=self.price,
            priceDay=self.price_date,
            basis=self.basis,
            days=self.age,
            value=self.value / 100,
            pnl=(self.value + self.dividends - self.cost) / 100,
            pnlPct=percent(self.value + self.dividends - self.cost, self.cost),
            frozen=self.frozen,
            dividends=self.dividends / 100,
            pending=self.pending,
        )


def order(code, side, why, **kwargs):
    return dict(code=code, side=side, why=why, **kwargs)


class Book:
    """No implicit cash contributions, forced liquidations or intraday prices."""

    def __init__(self, spec, events=None):
        self.spec = spec
        self.initial = self.cash = self.equity = self.peak = fen(spec["capital"])
        self.lots = {}
        self.queue = []
        self.orders = []
        self.decisions = []
        self.curve = []
        self.trades = []
        self.stale = Counter()
        self.day = ""
        self.rights = rights33.Settlement(events or {})
        self.index_base = None
        self.previous = {}

    def _buy(self, code, industry):
        t = self.spec
        if code in self.lots:
            return 0, "已持仓，本账户不追加"
        if len(self.lots) >= t["maxPositions"]:
            return 0, "达到持仓数量上限"
        sector = sum(x.value for x in self.lots.values() if x.industry == industry)
        remaining = self.equity * t["industryCap"] // 100 - sector
        if remaining <= 0:
            return 0, "已达行业资金上限（行业未知时合并计算）"
        budget = min(self.cash, self.equity * t["maxWeight"] // 100, remaining)
        if budget <= 0:
            return 0, "可用资金不足"
        return budget, ""

    def _fill(self, day, s, req, sold):
        side, code = req["side"], req["code"]
        lot = self.lots.get(code)
        if side not in ("buy", "sell"):
            return execution16._reject("无效买卖方向")
        if not s or s.opening or not s.bar:
            return execution16._reject(s.opening if s and s.opening else "无可核对的开盘日线")
        prev = self.previous.get(code)
        if not prev or not prev.bar:
            return execution16._reject("缺决策日收盘记录")
        if side == "buy":
            if code in sold:
                return execution16._reject("同开盘已卖出")
            if prev.reason or not prev.member:
                return execution16._reject("买入决策时不在可交易范围")
            budget, reason = self._buy(code, prev.industry)
            if reason:
                return execution16._reject(reason)
            if "size" in req:
                target = req["size"]
                if type(target) is not int or not 1 <= target <= self.spec["maxWeight"]:
                    return execution16._reject("拟买仓位超出授权范围")
                budget = min(budget, self.equity * target // 100)
            limits = dict(budget=budget / 100, qty=req.get("qty"))
        else:
            if not lot:
                return execution16._reject("没有可卖持仓")
            available = lot.quantity - lot.frozen if lot.entry["date"] < day else 0
            qty = req.get("qty", lot.quantity)
            if lot.frozen and qty > available:
                return execution16._reject("送转股份尚未可卖")
            limits = dict(available=available, qty=qty)
        # Do not use a revision of yesterday's prices received after yesterday's decision.
        ref = self.rights.price(code, day, prev.bar)
        fill = execution16.match(
            code,
            side,
            day,
            s.bar,
            prev.bar,
            costs=self.spec["costs"],
            name=prev.name,
            reference=ref,
            **limits,
        )
        if not fill["ok"]:
            return fill
        flow = fen(fill["cashFlow"])
        self.cash += flow
        qty = fill["qty"]
        if side == "buy":
            self.lots[code] = Holding(
                code,
                prev.name,
                prev.industry,
                dict(fill, date=day),
                fill["price"],
                day,
                fill["price"],
                qty,
                -flow,
            )
        else:
            sold.add(code)
            basis = round(lot.cost * qty / lot.quantity)
            income = round(lot.dividends * qty / lot.quantity)
            profit = flow + income - basis
            self.trades.append(
                dict(
                    code=code,
                    entry=lot.entry["date"],
                    exit=day,
                    qty=qty,
                    pnl=profit / 100,
                    pnlPct=percent(profit, basis),
                    age=lot.age,
                    reason=req["why"],
                    partial=qty < lot.quantity,
                )
            )
            if qty == lot.quantity:
                del self.lots[code]
            else:
                lot.cost -= basis
                lot.dividends -= income
                lot.base_qty -= qty
                lot.entry["cashFlow"] = -lot.cost / 100
        return fill

    def open(self, day, rows):
        if self.day >= day:
            raise ValueError("模拟日期必须逐日递增")
        self.rights.apply(self, day)
        sold = set()
        for req in sorted(self.queue, key=lambda v: v["side"] != "sell"):
            code = req["code"]
            fill = self._fill(day, rows.get(code), req, sold)
            self.orders.append(
                dict(
                    fill,
                    side=req["side"],
                    code=code,
                    date=day,
                    signal=self.day,
                    why=req["why"],
                    requested=req.get("qty"),
                    cash=self.cash / 100,
                )
            )
        self.queue.clear()

    def close(self, day, rows, benchmark=None):
        value = 0
        missing = []
        for code, lot in sorted(self.lots.items()):
            s = rows.get(code)
            lot.age += 1
            if s and s.bar and s.bar.get("volume", 0) > 0 and not s.opening:
                lot.price, lot.price_date = s.bar["close"], day
            else:
                self.stale[code] += 1
                missing.append(code)
            value += lot.value
        self.equity = value + self.cash + self.rights.receivable
        self.peak = max(self.peak, self.equity)
        if not self.curve:
            self.index_base = benchmark
        base = self.index_base
        self.curve.append(
            dict(
                date=day,
                equity=self.equity / 100,
                cash=self.cash / 100,
                marketValue=value / 100,
                receivable=self.rights.receivable / 100,
                returnPct=percent(self.equity - self.initial, self.initial),
                drawdown=percent(self.peak - self.equity, self.peak),
                benchmarkPct=percent(benchmark - base, base) if base and benchmark else None,
                positions=len(self.lots),
                missing=missing,
            )
        )
        self.day = day
        self.previous = rows

    def place(self, orders, **context):
        seen = set()
        for req in orders:
            if not req.get("why") or req["code"] in seen:
                raise ValueError("每只股票每天最多一个方向且须有依据")
            seen.add(req["code"])
        self.queue = list(orders)
        self.decisions.append(dict(day=self.day, orders=list(orders), **context))

    def snapshot(self):
        return [lot.snapshot(self.day) for lot in self.lots.values()]

    def result(self):
        fills = [v for v in self.orders if v["ok"]]
        failed = len(self.orders) - len(fills)
        last = self.curve[-1]
        metrics = dict(
            capital=self.initial / 100,
            ending=self.equity / 100,
            pnl=(self.equity - self.initial) / 100,
            returnPct=last["returnPct"],
            maxDrawdown=max(q["drawdown"] for q in self.curve),
            benchmarkPct=last["benchmarkPct"],
            filled=len(fills),
            failed=failed,
            wins=sum(t["pnl"] > 0 for t in self.trades),
            closed=len(self.trades),
            fees=round(math.fsum(v["fees"] for v in fills), 2),
            slippage=round(math.fsum(v["slippage"] for v in fills), 2),
            turnoverPct=percent(sum(fen(v["amount"]) for v in fills), self.initial),
            stale=sum(self.stale.values()),
            pending=len(self.queue),
            held=len(self.lots),
        )
        return dict(
            metrics=metrics,
            curve=self.curve,
            orders=self.orders,
            decisions=self.decisions,
            trades=self.trades,
            holdings=self.snapshot(),
            actions=self.rights.events,
        )


def risk(lot, day, spec):
    if lot.pending:
        return lot.pending
    if lot.price_date == day:
        change = percent(fen(lot.price) - fen(lot.basis), fen(lot.basis))
        if spec["stopLoss"] and change <= -spec["stopLoss"]:
            return "收盘触发止损"
        if spec["takeProfit"] and change >= spec["takeProfit"]:
            return "收盘触发止盈"
    if spec["hold"] and lot.age >= spec["hold"]:
        return "达到持有期限"
    return ""


def fixed(book, rows, spec, ranked, *, complete=True, fields=factors53.FIELDS):
    rebalance = (len(book.curve) - 1) % spec["rebalance"] == 0
    selected = {v["code"]: v for v in ranked if v["picked"]}
    orders = []
    for c, lot in sorted(book.lots.items()):
        why = risk(lot, book.day, spec)
        obs = rows.get(c)
        if not why and obs and spec["exits"] and not obs.opening:
            checked = [(g, factors53.matches(g, obs.features.get(g["key"]))) for g in spec["exits"]]
            combine = all if spec["exitLogic"] == "all" else any
            if combine(ok for _, ok in checked):
                why = "退出 · " + "，".join(
                    fields[g["key"]][0] + g["op"] + str(g["value"]) for g, ok in checked if ok
                )
        if not why and complete and rebalance and spec["rotate"] and c not in selected:
            why = "调仓日不再入选"
        if why:
            lot.pending = why
            orders.append(order(c, "sell", why))
    if complete and rebalance:
        for c, r in selected.items():
            if c not in book.lots:
                orders.append(
                    order(
                        c,
                        "buy",
                        f"入选第 {r['rank']} · {r['score']:.2f} 分 · 有效权重 {r['coverage']:g}%",
                    )
                )
    note = "等待调仓" if not rebalance else "没有新的入选股票"
    if not complete:
        note = "无成员档案或可评分样本，未按名次调仓"
    book.place(
        orders,
        note="" if orders else note,
        rebalance=rebalance,
        ready=complete,
        picks=[{k: r[k] for k in ("code", "score", "rank", "coverage")} for r in selected.values()],
    )


def validate_run(data, x):
    if len(data.days) < 2 and not x.get("forward"):
        raise ValueError("验证至少需要两个交易日，信号次日才可尝试成交")
    spec = strategy54.validate(x["strategy"])
    program = expr54.Program(spec["custom"])
    fields = factors53.inputs(spec) | {v["key"] for v in spec["exits"]} | program.inputs
    events, _ = events_for(data)
    book = Book(spec, events)
    index = data.benchmark()
    ready = 0
    for i, (day, rows) in enumerate(stream(data, fields, events, program)):
        if i % 5 == 0 or i == len(data.days) - 1:
            data.progress(f"逐日核对并撮合 · {i + 1} / {len(data.days)} · {day}")
        book.open(day, rows)
        book.close(day, rows, index.get(day))
        ranked = factors53.rank(rows, spec, fields=program.fields, token=data.token)
        complete = day not in data.missing and any(
            r["score"] is not None and r["coverage"] >= spec["minCoverage"] for r in ranked
        )
        ready += complete
        fixed(book, rows, spec, ranked, complete=complete, fields=program.fields)
    if not ready:
        raise ValueError("没有满足评分覆盖的交易日，请先检查历史成员、同组样本和连续日线")
    if x.get("forward") and not book.decisions[-1]["ready"]:
        raise ValueError("等待本次收盘档案或足够的可评分样本")
    return dict(meta=data.metadata, spec=spec, identity=x["identity"], ready=ready, **book.result())
