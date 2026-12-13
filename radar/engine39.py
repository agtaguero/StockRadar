"""Single-stock minute replay. Decisions see closed candles only. IOC entries, persistent risk exits."""

from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal

from . import execution16 as market
from . import metric18, mood, rights33

RULES = {
    "opening": ("早盘突破", "09:45 后至 10:45，收盘首次向上突破当日首 15 分钟高点。"),
    "pullback": ("盘中回踩", "前一根收在均价线上，本根低点触及均价线后重新收在均价线上。"),
    "surge": ("午后拉升", "13:15 至 14:30，较午间收盘涨幅至少 0.75%，收在日内均价线上。"),
    "late": ("尾盘强势", "14:30 至 14:56，收盘高于午间收盘和日内均价线，最近一根收涨。"),
    "cross": ("均价线突破", "前一根收盘不高于当时均价，本根收盘上穿日内成交均价。"),
    "volume": ("分时放量", "本根成交量不低于前 5 根均值的 1.8 倍，收盘价高于上一根。"),
}


def slot(r):
    return metric18.slot(r["time"])


def grade(day, rows, period, prev):
    slots = {slot(r) for r in rows}
    missing = sorted(set(range(1, 241)) - slots)
    auction = 237 in slots and 240 in slots and {238, 239}.isdisjoint(slots)
    if auction:
        missing = [s for s in missing if s not in (238, 239)]
    return dict(
        day=day,
        raw=len(rows),
        first=rows[0]["time"][11:16] if rows else "",
        last=rows[-1]["time"][11:16] if rows else "",
        missing=len(missing),
        gaps=[clock(s) for s in missing[:8]],
        noAmount=sum(r["amount"] is None for r in rows),
        prev=prev,
        complete=sum(b["complete"] for _, b in metric18.candles(rows, period)),
        auction=auction,
    )


def clock(s):
    m = s + 570 if s <= 120 else s + 660
    return f"{m // 60:02d}:{m % 60:02d}"


def decide(rule, bar, window, opening, noon):
    """All auxiliary levels must already be known to the streaming caller."""
    k = slot(bar)
    if k >= 237 or bar["volume"] <= 0 or not window:
        return ""
    prior = window[-1]
    close = bar["close"]
    mid = bar.get("vwap")
    old = prior.get("vwap")
    if rule == "opening" and 15 < k <= 75 and opening and prior["close"] <= opening < close:
        return f"收盘 {close:.2f} 突破首 15 分钟高点 {opening:.2f}"
    if rule == "pullback" and old and mid and prior["close"] > old and bar["low"] <= mid < close:
        return f"低点 {bar['low']:.2f} 触及均价 {mid:.3f}，收盘回到线上"
    if rule == "surge" and 135 <= k <= 210 and noon and mid and close > mid and close >= noon * 1.0075:
        return f"午后相对午间收盘 {100 * (close / noon - 1):+.2f}%，高于均价 {mid:.3f}"
    if rule == "late" and 210 <= k <= 236 and noon and mid and close > max(noon, mid, prior["close"]):
        return f"尾盘收涨，超过午间 {noon:.2f} 和均价 {mid:.3f}"
    if rule == "cross" and mid and old and prior["close"] <= old and close > mid:
        return f"由 {prior['close']:.2f} 上穿日内均价 {mid:.3f}"
    if rule == "volume" and len(window) >= 5:
        mean = sum(b["volume"] for b in window[-5:]) / 5
        if mean > 0 and bar["volume"] >= mean * 1.8 and close > prior["close"]:
            return f"量比 {bar['volume'] / mean:.2f}，收盘高于前一根"
    return ""


def match(p, side, m, previous, cash, available):
    """Use only the first subsequent 1m bar. Its volume caps participation, never the full signal bar."""
    code = p["code"]
    step = market.step(code)
    minimum = market.minimum(code)
    sell = side == "sell"
    try:
        if not mood._fen(previous):
            raise ValueError("缺少已确认的相邻昨收")
        if slot(m) > 237:
            raise ValueError("收盘集合竞价不模拟排队")
        if sell and not available:
            raise ValueError("T+1 或送转股份尚不可卖")
        if not m["volume"]:
            raise ValueError("该分钟无成交")
        cap = int(m["volume"] * p["participation"] / 100)
        op = mood._fen(m["open"])
        if not op:
            raise ValueError("分钟开盘价无效")
        price = market._price(code, sell, op, mood._fen(previous), p["costs"])
        wanted = (
            available
            if sell
            else market._affordable(price, step, cash * p["allocation"] // 100, p["costs"])
        )
        if not sell and wanted < minimum:
            raise ValueError("可用预算不足一手及费用")
        qty = wanted if wanted <= cap else cap // step * step
        if qty <= 0 or (qty < minimum and not (sell and qty == available)):
            raise ValueError("分钟量能上限不足最小申报股数")
        result = market._fill(
            code, sell, op, mood._fen(previous), p["costs"], qty, None if sell else cash / 100, available
        )
        return dict(result, wanted=wanted, capacity=cap, partial=qty < wanted)
    except ValueError as err:
        return dict(
            market._reject(str(err).replace("开盘", "分钟开盘")),
            wanted=available if sell else None,
            partial=False,
        )


def percent(a, b):
    return round(100 * (a / b - 1), 5) if b else None


class Engine:
    def __init__(self, p):
        self.p = p
        self.cash = round(p["capital"] * 100)
        self.start = self.cash
        self.high = self.cash
        self.qty = self.available = self.frozen = 0
        self.ref = self.peak = self.last = None
        self.pending = None
        self.entry = None
        self.entryDay = -1
        self.maximum = 0
        self.signals = []
        self.trades = []
        self.orders = []
        self.curve = []
        self.warnings = []
        self.dividends = defaultdict(int)
        self.releases = defaultdict(int)
        self.credit = 0
        self.roundPnl = 0
        self.attemptDay = ""

    def signal(self, m, side, why):
        key = len(self.signals) + 1
        self.pending = dict(signal=key, created=m["time"], side=side, why=why)
        self.signals.append(
            dict(
                self.pending,
                close=m["close"],
                vwap=m.get("vwap"),
                volume=m["volume"],
                high=m["high"],
                low=m["low"],
                deferred=side == "sell" and not self.available,
            )
        )

    def record(self, m, fill):
        self.orders.append(dict(self.pending, time=m["time"], volume=m["volume"], **fill))

    def order(self, m, index, previous):
        pending = self.pending
        if not pending:
            return
        sell = pending["side"] == "sell"
        if sell and not self.available:
            return
        if not sell and (
            pending["created"][:10] != m["time"][:10] or metric18.slot(pending["created"]) + 1 != slot(m)
        ):
            self.record(m, dict(market._reject("下一分钟缺失，当次信号失效"), partial=False))
            self.pending = None
            return
        if sell and self.orders and self.orders[-1]["time"] == m["time"]:
            return
        fill = match(self.p, pending["side"], m, previous, self.cash, self.available)
        self.record(m, fill)
        self.pending = None
        if not fill["ok"]:
            if sell:
                self.pending = pending
            return
        self.cash += round(fill["cashFlow"] * 100)
        self.roundPnl += round(fill["cashFlow"] * 100)
        if sell:
            self.available -= fill["qty"]
            self.qty -= fill["qty"]
            if self.qty:
                self.pending = pending
            else:
                self.trades.append(
                    dict(
                        entry=self.entry, exit=m["time"], pnl=self.roundPnl / 100, reason=pending["why"]
                    )
                )
                self.roundPnl = 0
                self.entry = None
                self.peak = self.ref = None
        else:
            self.entry = m["time"]
            self.entryDay = index
            self.ref = self.peak = fill["price"]
            self.qty = fill["qty"]

    def rights(self, day, prior, action):
        if action and not prior and self.qty:
            raise ValueError(day + " 缺少除权前一交易日有效收盘价，请先核对日线")
        if action and prior:
            prior = rights33.reference(prior, action)
            if self.qty:
                extra = int(self.qty * rights33.ratio(action))
                dividend = int(
                    (Decimal(self.qty) * Decimal(str(action["cash"])) * 10).to_integral_value(
                        rounding=ROUND_HALF_UP
                    )
                )
                self.ref = rights33.reference(self.ref, action, cost=True)
                self.peak = rights33.reference(self.peak, action, cost=True)
                if self.last:
                    self.last = rights33.reference(self.last, action)
                self.frozen += extra
                self.qty += extra
                if extra:
                    self.releases[action["listed"]] += extra
                if dividend:
                    self.dividends[action["paid"]] += dividend
                self.credit += dividend
                self.roundPnl += dividend
                self.warnings.append(f"{day} 除权，新增 {extra} 股，应收 {dividend / 100:.2f} 元")
        for d in sorted(k for k in self.releases if k <= day):
            self.frozen -= self.releases.pop(d)
        for d in sorted(k for k in self.dividends if k <= day):
            amount = self.dividends.pop(d)
            self.cash += amount
            self.credit -= amount
        return prior

    def mark(self, price):
        total = self.cash + round((price or 0) * 100) * self.qty + self.credit
        self.high = max(self.high, total)
        drawdown = percent(total, self.high)
        self.maximum = min(self.maximum, drawdown)
        return total, drawdown

    def exit_reason(self, bar, index):
        price = bar["close"]
        p = self.p
        if price <= self.ref * (1 - p["stop"] / 100):
            return "收盘跌至止损线"
        if price >= self.ref * (1 + p["take"] / 100):
            return "收盘达到止盈线"
        if price <= self.peak * (1 - p["trail"] / 100):
            return "从持仓高点回撤"
        if index - self.entryDay >= p["hold"] and slot(bar) >= 225:
            return "到达持有期"
        return ""

    def day(self, index, day, rows, prior, action=None):
        p = self.p
        prior = self.rights(day, prior, action)
        self.available = self.qty - self.frozen
        if not prior:
            self.warnings.append(day + " 缺少相邻昨收，当日不模拟成交")
        grade_row = grade(day, rows, p["period"], prior)
        if grade_row["missing"] and self.qty:
            self.warnings.append(day + " 持有期有分钟缺口，未推测缺失时段价格和止损触发")
        bars = metric18.chart(rows, p["period"])
        completed = {slot(b): b for b in bars if b["complete"]}
        first = []
        opening = noon = None
        prev = 0
        window = []
        for m in rows:
            k = slot(m)
            if prev + 1 != k and not (k == 240 and prev == 237):
                window = []
            prev = k
            if k <= 15:
                first.append(m["high"])
            if k == 15 and len(first) == 15:
                opening = max(first)
            if k == 120:
                noon = m["close"]
            self.order(m, index, prior)
            if self.qty:
                self.peak = max(self.peak, m["high"])
            self.last = m["close"]
            self.mark(self.last)
            b = completed.get(k)
            if not b:
                continue
            if self.qty and not self.pending:
                why = self.exit_reason(b, index)
                if why:
                    self.signal(b, "sell", why)
            elif not self.qty and not self.pending and day != self.attemptDay and prior:
                why = decide(p["rule"], b, window, opening, noon)
                if why:
                    self.attemptDay = day
                    self.signal(b, "buy", why)
            window.append(b)
        if self.pending and self.pending["side"] == "buy":
            self.orders.append(
                dict(self.pending, time="", volume=0, partial=False, **market._reject("当日无下一分钟"))
            )
            self.pending = None
        total, dd = self.mark(self.last)
        valid = not self.qty or (bool(rows) and slot(rows[-1]) == 240)
        if not valid:
            self.warnings.append(day + " 无完整收盘估值，日末权益留空")
        self.curve.append(
            dict(
                day=day,
                equity=total / 100 if valid else None,
                net=percent(total, self.start) if valid else None,
                drawdown=dd if valid else None,
                cash=self.cash / 100,
                qty=self.qty,
                credit=self.credit / 100,
            )
        )
        return grade_row

    def report(self):
        ok = [o for o in self.orders if o["ok"]]
        return dict(
            signals=self.signals,
            orders=self.orders,
            trades=self.trades,
            curve=self.curve,
            warnings=self.warnings,
            pending=self.pending,
            totals=dict(
                **self.curve[-1],
                maxDD=-self.maximum,
                winPct=round(sum(t["pnl"] > 0 for t in self.trades) * 100 / len(self.trades), 2)
                if self.trades
                else None,
                filled=len(ok),
                partial=sum(o["partial"] for o in ok),
                rejected=len(self.orders) - len(ok),
                fees=round(sum(o["fees"] for o in ok), 2),
                slippage=round(sum(o["slippage"] for o in ok), 2),
                reasons=dict(Counter(o["reason"] for o in self.orders if not o["ok"])),
            ),
        )
