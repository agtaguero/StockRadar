"""逐交易日回放收盘信号。组合按分记账，所有撮合均委托给 execution16。"""

from collections import Counter
from dataclasses import dataclass
from datetime import date
from math import fsum, isfinite, sqrt
from statistics import stdev

from radar.base import price_rules
from radar.base import sessions as trading
from radar.market import execution as execution16
from radar.market.bar_inputs import valid_bar
from radar.market.execution import amount_fen as _fen
from radar.strategy import multi_strategy as multi15

_INDEX = "sh000300"
_YEAR = 250
_REGIMES = ("上涨", "震荡", "下跌", "样本不足")
_STRATEGIES = {name: i for i, name in enumerate(multi15.STRATEGIES)}
_COSTS = ("fees", "commission", "stamp", "transfer", "slippage")


def _pct(change, base):
    return round(100 * change / base, 6) or 0.0


def _check(cancel):
    if cancel is not None and cancel.is_set():
        raise InterruptedError("组合回测已取消")


def _validate(days, capital, limit, duration, loss, profit):
    if type(capital) not in (int, float) or not 0.01 <= capital <= 10**13:
        raise ValueError("初始资金须为正数且在撮合金额范围内")
    if round(capital, 2) != capital:
        raise ValueError("初始资金最多保留两位小数")
    if any(type(v) is not int or v < 1 for v in (limit, duration)):
        raise ValueError("持仓上限和持有交易日数须为正整数")
    if any(type(v) not in (int, float) or not isfinite(v) or v < 0 for v in (loss, profit)):
        raise ValueError("止损和止盈须为非负百分数")
    if not days:
        raise ValueError("回测区间没有交易日")
    previous = None
    for day in days:
        current = date.fromisoformat(day)
        if (
            day != current.isoformat()
            or not trading.is_session(current)
            or (previous and trading.previous_session(current) != previous)
        ):
            raise ValueError("回测日期须按交易日历连续递增，日线缺失时也要保留该日期")
        previous = current


def _close(series, code, day):
    bar = series.get(day)
    if (
        isinstance(bar, dict)
        and bar.get("date") == day
        and bar.get("finalized", True) is True
        and not bar.get("adjusted")
        and not bar.get("exRight")
        and valid_bar(bar, code)
        and (code == _INDEX or price_rules.price_fen(bar["close"]))
    ):
        return bar["close"]
    return None


def _regime(index, day):
    """只允许信号当日及其之前连续 20 个交易日的指数收盘。"""
    session = date.fromisoformat(day)
    current = _close(index, _INDEX, day)
    if current is None:
        return "样本不足"
    for _ in range(20):
        session = trading.previous_session(session)
        start = _close(index, _INDEX, session.isoformat())
        if start is None:
            return "样本不足"
    change = _pct(current - start, start)
    return "上涨" if change >= 5 else "下跌" if change <= -5 else "震荡"


def _rank(signal):
    strategy = signal["strategy"]
    return -signal["score"], signal["code"], _STRATEGIES.get(strategy, len(_STRATEGIES)), strategy


@dataclass
class _Lot:
    entry: dict
    price: float
    price_date: str
    days: int = 0
    pending: str = ""
    pending_date: str = ""
    basis: float = 0
    dividends: int = 0
    bonus: int = 0
    frozen: int = 0

    @property
    def quantity(self):
        return self.entry["qty"] + self.bonus

    @property
    def value(self):
        return _fen(self.price) * self.quantity

    def mark(self, day, close, loss, profit, duration):
        self.days += 1
        if close is not None:
            self.price, self.price_date = close, day
        if self.pending:
            return
        # 缺行情仍计持有天数，沿用的估值不触发新价格信号。
        if close is not None:
            price = _fen(self.basis or self.entry["price"])
            change = 100 * (_fen(close) - price) / price
            if loss and change <= -loss:
                self.pending = "止损"
            elif profit and change >= profit:
                self.pending = "止盈"
        if not self.pending and self.days >= duration:
            self.pending = "持有期满"
        if self.pending:
            self.pending_date = day

    def report(self, sale=None):
        entry = self.entry
        cost = -_fen(entry["cashFlow"])
        pnl = (_fen(sale["cashFlow"]) if sale else self.value) + self.dividends - cost
        row = {k: entry[k] for k in ("code", "name", "strategy", "score", "signalDate", "qty", "regime")}
        if self.basis:
            row.update(
                entryQty=entry["qty"],
                qty=self.quantity,
                frozen=self.frozen,
                dividends=self.dividends / 100,
                adjustedBasis=self.basis,
                unitCost=round((cost - self.dividends) / self.quantity / 100, 4),
            )
        row.update(
            entryDate=entry["date"],
            entryPrice=entry["price"],
            holdingDays=self.days,
            cost=cost / 100,
            pnl=pnl / 100,
            returnPct=_pct(pnl, cost),
        )
        for key in _COSTS:
            row[key] = (_fen(entry[key]) + (_fen(sale[key]) if sale else 0)) / 100
        if sale:
            row.update(
                exitSignalDate=self.pending_date,
                exitDate=sale["date"],
                exitPrice=sale["price"],
                reason=self.pending,
            )
        else:
            row.update(
                price=self.price,
                priceDate=self.price_date,
                marketValue=self.value / 100,
                pendingReason=self.pending,
                pendingDate=self.pending_date,
            )
        return row


class _Book:
    def __init__(self, data, params):
        self.bars = data["bars"]
        self.rights = data.get("rights")
        self.unavailable = data.get("unavailable", {})
        self.names = data.get("names", {})
        self.limit = params.get("maxPositions", 5)
        self.duration = params.get("holdingDays", 5)
        self.loss = params.get("stopLoss", 5)
        self.profit = params.get("takeProfit", 10)
        self.costs = execution16.validate_costs(params.get("costs"))
        capital = params.get("capital", 100_000)
        _validate(data["days"], capital, self.limit, self.duration, self.loss, self.profit)
        self.cash = self.equity = self.peak = _fen(capital)
        self.lots = {}
        self.trades = []
        self.orders = []
        self.skipped = Counter()
        self.stale = Counter()

    def order(self, day, previous, side, signal, signal_date, trigger, regime, **limits):
        code = signal["code"]
        name = signal.get("name") or self.names.get(code, "")
        series = self.bars.get(code, {})
        if self.rights:
            limits["reference"] = self.rights.price(code, day, series.get(previous))
        blocked = self.unavailable.get((code, day))
        fill = (
            execution16._reject(blocked)
            if blocked
            else execution16.match(
                code,
                side,
                day,
                series.get(day),
                series.get(previous),
                costs=self.costs,
                name=name,
                **limits,
            )
        )
        row = dict(
            fill,
            date=day,
            signalDate=signal_date,
            code=code,
            name=name,
            strategy=signal["strategy"],
            score=signal["score"],
            side=side,
            regime=regime,
            trigger=trigger,
            reason=trigger if fill["ok"] else fill["reason"],
        )
        self.orders.append(row)
        if fill["ok"]:
            # cashFlow 已含全部费用及滑点，不再扣费。
            self.cash += _fen(fill["cashFlow"])
            return row
        return None

    def opening(self, day, previous, candidates, cancel):
        sold = set()
        for code, lot in sorted(self.lots.items()):
            if not lot.pending:
                continue
            qty = lot.quantity
            sale = self.order(
                day,
                previous,
                "sell",
                lot.entry,
                lot.pending_date,
                lot.pending,
                lot.entry["regime"],
                qty=qty,
                available=qty - lot.frozen if lot.entry["date"] < day else 0,
            )
            if not sale and lot.frozen:
                self.orders[-1]["reason"] = "送转股份尚未可卖，整笔卖出顺延"
            if sale:
                self.trades.append(lot.report(sale))
                del self.lots[code]
                sold.add(code)

        # 开盘卖出可用资金回笼，但本日每份预算始终由昨日收盘资产决定。
        allocation = self.equity // self.limit
        seen = set()
        regime = None
        for n, signal in enumerate(sorted(candidates, key=_rank)):
            if n % 256 == 0:
                _check(cancel)
            code = signal["code"]
            if signal.get("date", previous) != previous:
                raise ValueError("买入信号与决策日期不符")
            if code in seen:
                self.skipped["重复信号"] += 1
                continue
            seen.add(code)
            if code in sold:
                self.skipped["同开盘已卖出"] += 1
            elif code in self.lots:
                self.skipped["已持仓"] += 1
            elif len(self.lots) >= self.limit:
                self.skipped["已满仓"] += 1
            else:
                if regime is None:
                    regime = _regime(self.bars.get(_INDEX, {}), previous)
                buy = self.order(
                    day,
                    previous,
                    "buy",
                    signal,
                    previous,
                    "入场信号",
                    regime,
                    budget=min(allocation, self.cash) / 100,
                )
                if buy:
                    self.lots[code] = _Lot(buy, buy["price"], day)

    def closing(self, day, initial, benchmark):
        value = 0
        for code, lot in self.lots.items():
            close = _close(self.bars[code], code, day)
            if close is None:
                self.stale[code] += 1
            lot.mark(day, close, self.loss, self.profit, self.duration)
            value += lot.value
        self.equity = self.cash + value + (self.rights.receivable if self.rights else 0)
        self.peak = max(self.peak, self.equity)
        return dict(
            date=day,
            equity=self.equity / 100,
            cash=self.cash / 100,
            marketValue=value / 100,
            drawdown=_pct(self.peak - self.equity, self.peak),
            returnPct=_pct(self.equity - initial, initial),
            benchmarkPct=benchmark,
            positions=len(self.lots),
        )


def _summary(trades):
    count = len(trades)
    profits = [_fen(t["pnl"]) for t in trades]
    wins, losses = sum(p > 0 for p in profits), sum(p < 0 for p in profits)
    return dict(
        trades=count,
        wins=wins,
        losses=losses,
        flat=count - wins - losses,
        winRate=_pct(wins, count) if count else None,
        avgReturn=round(fsum(t["returnPct"] for t in trades) / count, 6) if count else None,
        pnl=sum(profits) / 100,
    )


def _metrics(book, curve, returns):
    first, last = curve[0], curve[-1]
    benchmark = last["benchmarkPct"]
    daily_std = stdev(returns) if len(returns) >= 2 else None
    annual = None
    if returns:
        # 极短区间的异常跳价可能导致复合年化溢出，仍可核对实际损益。
        try:
            rate = 100 * ((last["equity"] / first["equity"]) ** (_YEAR / len(returns)) - 1)
            annual = round(rate, 6) if isfinite(rate) else None
        except OverflowError:
            annual = None
    stats = _summary(book.trades)
    gross_win = sum(_fen(t["pnl"]) for t in book.trades if t["pnl"] > 0)
    gross_loss = sum(-_fen(t["pnl"]) for t in book.trades if t["pnl"] < 0)
    realized = stats.pop("pnl")
    fills = [r for r in book.orders if r["ok"]]
    stats.update(
        initial=first["equity"],
        final=last["equity"],
        totalReturn=last["returnPct"],
        maxDrawdown=max(r["drawdown"] for r in curve),
        benchmarkReturn=benchmark,
        excessReturn=round(last["returnPct"] - benchmark, 6) if benchmark is not None else None,
        annualized=annual,
        sharpe=round(sqrt(_YEAR) * fsum(returns) / len(returns) / daily_std, 6) if daily_std else None,
        realizedPnl=realized,
        unrealizedPnl=(book.equity - _fen(first["equity"]) - _fen(realized)) / 100,
        profitFactor=round(gross_win / gross_loss, 6) if gross_loss else None,
        payoffRatio=round(gross_win * stats["losses"] / (gross_loss * stats["wins"]), 6)
        if gross_win and gross_loss
        else None,
        orders=len(book.orders),
        filled=len(fills),
        rejected=len(book.orders) - len(fills),
        skipped=sum(book.skipped.values()),
    )
    for key in _COSTS:
        stats[key] = sum(_fen(r[key]) for r in fills) / 100
    return stats


def run(data, signals, params, *, cancel=None, sell_signals=None):
    """按交易日历回放收盘信号。可选的 sell_signals 按日期列出触发卖出的代码。"""
    _check(cancel)
    days = data["days"]
    book = _Book(data, params)
    initial = book.equity
    index = book.bars.get(_INDEX, {})
    base = _close(index, _INDEX, days[0])
    curve, returns, warnings = [], [], []
    missing = 0
    for n, day in enumerate(days):
        _check(cancel)
        before = book.equity
        if n:
            previous = days[n - 1]
            if book.rights:
                book.rights.apply(book, day)
            book.opening(day, previous, signals.get(previous, ()), cancel)
        close = _close(index, _INDEX, day)
        missing += close is None
        benchmark = _pct(close - base, base) if base and close else None
        curve.append(book.closing(day, initial, benchmark))
        if book.rights:
            curve[-1].update(
                receivable=book.rights.receivable / 100,
                frozen=sum(lot.frozen for lot in book.lots.values()),
            )
        # 当日收盘才可判定。优先保留已触发的止损、止盈或等待重试的卖单。
        if sell_signals:
            for code in sell_signals.get(day, ()):
                lot = book.lots.get(code)
                if lot and not lot.pending:
                    lot.pending, lot.pending_date = "卖出条件", day
        if n:
            returns.append((book.equity - before) / before)

    _check(cancel)
    if last := signals.get(days[-1]):
        book.skipped["期末信号"] = len(last)
    positions = [lot.report() for lot in book.lots.values()]
    if missing:
        warnings.append(f"沪深300 有 {missing} 个交易日缺少有效收盘，无法对齐的基准收益留空。")
    if book.stale:
        codes = "、".join(list(book.stale)[:5])
        warnings.append(
            f"{codes} 等 {len(book.stale)} 只持仓缺少有效收盘，合计 {sum(book.stale.values())} 次沿用最近收盘估值。"
        )
    if any(p["pendingReason"] for p in positions):
        warnings.append("期末仍有已触发卖出条件的持仓，按最近有效收盘估值，未计作平仓。")
    regimes = [
        dict(label=label, **_summary([t for t in book.trades if t["regime"] == label]))
        for label in _REGIMES
    ]
    if regimes[-1]["trades"]:
        warnings.append("部分入场信号缺少连续的沪深300收盘，相关平仓计入“样本不足”组。")
    return dict(
        metrics=_metrics(book, curve, returns),
        curve=curve,
        orders=book.orders,
        trades=book.trades,
        positions=positions,
        regimes=regimes,
        skipped=dict(book.skipped),
        warnings=warnings,
    )
