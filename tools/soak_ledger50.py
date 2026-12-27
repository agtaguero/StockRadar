"""Repeatable, offline cross-check of the five-session account, including refused instructions.

Run python -m tools.soak_ledger50 --count 100, or reproduce a case
with --start SEED --count 1. All prices, instructions and identities are synthetic.
No model service, clock change or user profile is involved.
"""

import argparse
import random
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from radar.ai import audit as audit50
from radar.ai import cloud_engine as paper50
from radar.ai import decision_inputs as pilot50
from radar.ai import decision_protocol
from radar.ai import selection_exercise as picklesson50
from radar.market.snapshots import INDEX, dump
from tests.unit.test_cloud50 import decision, quote

# Independently specified sessions include the Spring Festival and three other closures.
SESSIONS = (
    ("12-14", "12-15", "12-16", "12-17", "12-18"),
    ("02-11", "02-12", "02-13", "02-24", "02-25"),
    ("04-29", "04-30", "05-06", "05-07", "05-08"),
    ("09-23", "09-24", "09-28", "09-29", "09-30"),
    ("09-29", "09-30", "10-08", "10-09", "10-12"),
)
NAMES = ("000001", "600002", "300003", "688004", "002005", "603006", "301007", "688008")
# Integer fen. Same fee schedule, with decimal arithmetic independent of the engine.
RATES = tuple(map(Decimal, ("0.00025", "0.0005", "0.00001")))


def half(value):
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def charges(value, selling):
    commission, stamp, transfer = (half(value * k) for k in RATES)
    return max(500, commission), stamp if selling else 0, transfer


def limits(code, previous):
    step = Decimal("0.20") if code.startswith(("68", "30")) else Decimal("0.10")
    return half(previous * (1 - step)), half(previous * (1 + step))


def quantity(lots, before=None):
    return sum(lot["qty"] for lot in lots if not before or lot["opened"][:10] < before)


def cost(lots):
    return sum(lot["cost"] for lot in lots)


def check(actual, **expected):
    for field, value in expected.items():
        assert actual[field] == value, (field, actual[field], value)


class ControlBook:
    """Only submitted instructions and generated market ticks enter this reference book."""

    def __init__(self, config):
        self.start = self.cash = self.peak = config["capital"] * 100
        self.cap = self.start * config["maxPct"] // 100
        self.slots = config["slots"]
        self.staged = bool(config["rebalance"])
        self.assets = {}
        self.balance = Counter()
        self.maximum_loss = 0
        self.realized = self.fees = self.slippage = self.count = 0
        self.events = Counter(weeks=1, staged=int(self.staged))
        self.exited = set()

    def apply(self, order, req, sample, tick, blocked):
        code = order["code"]
        sell = order["side"] == "sell"
        day = tick["time"][:10]
        lots = self.assets.get(code, [])
        held = quantity(lots)
        free = quantity(lots, day)
        star = code.startswith("68")
        minimum, step = (200, 1) if star else (100, 100)
        current = round(tick["price"] * 100)
        lower, upper = limits(code, round(tick["prev"] * 100))
        if abs(current - sample) * 40 > sample:
            return "moved"
        if current == (lower if sell else upper):
            return "limit"
        direction = -1 if sell else 1
        price = max(lower, min(upper, current + direction * half(current * Decimal("0.0005"))))
        if sell:
            qty = order["sellQty"] if self.staged else held
            if not free or free < qty:
                return "T+1" if held else "empty"
            if qty != free and (qty < minimum or qty % step):
                return "unit"
        else:
            if blocked:
                return "blocked"
            if lots and not self.staged:
                return "duplicate"
            if not lots and len(self.assets) >= self.slots:
                return "slots"
            budget = order["amount"] * 100
            if budget + max(cost(lots), held * max(sample, current)) > self.cap:
                return "cap"
            if budget > self.cash:
                return "cash"
            # Start at the fee-free maximum. Reduce one legal increment until affordable.
            qty = (budget // price // step) * step
            while qty >= minimum and price * qty + sum(charges(price * qty, False)) > budget:
                qty -= step
            if qty < minimum:
                return "small"
        if qty * 100 > tick["volume"]:
            return "volume"
        amount = price * qty
        commission, stamp, transfer = charges(amount, sell)
        fees = commission + stamp + transfer
        flow = -direction * amount - fees
        if sell and flow <= 0:
            return "too_few"
        used = []
        detail = {}
        pnl = None
        if sell:
            left = qty
            assigned = 0
            while left:
                original = lots[0]
                assert original["opened"][:10] < day
                n = min(left, original["qty"])
                basis = half(Decimal(original["cost"]) * n / original["qty"])
                left -= n
                due = half(Decimal(fees) * (qty - left) / qty)
                used.append(
                    dict(
                        decision=original["decision"],
                        qty=n,
                        cost=basis,
                        fees=due - assigned,
                        opened=original["opened"],
                        pnl=price * n - (due - assigned) - basis,
                    )
                )
                assigned = due
                original["qty"] -= n
                original["cost"] -= basis
                if original["qty"] == 0:
                    assert not original["cost"]
                    lots.pop(0)
            basis = sum(v["cost"] for v in used)
            pnl = flow - basis
            self.realized += pnl
            detail.update(invested=basis, entryTime=used[0]["opened"])
            if not lots:
                self.assets.pop(code)
                self.exited.add(code)
            self.events["partial"] += qty < held
            self.events["combined"] += len(used) > 1
            self.events["odd_exit"] += qty < minimum
        else:
            self.events["added"] += bool(held)
            self.events["reentered"] += not lots and code in self.exited
            lots.append(dict(qty=qty, cost=-flow, opened=tick["time"], decision=req))
            self.assets[code] = lots
        if self.staged:
            detail.update(beforeQty=held, afterQty=quantity(lots), sellableAfter=quantity(lots, day))
        slip = abs(current - price) * qty
        self.cash += flow
        self.fees += fees
        self.slippage += slip
        self.count += 1
        self.balance[code] += flow
        self.events["sells" if sell else "buys"] += 1
        self.events[
            "star"
            if star
            else "growth"
            if code.startswith("30")
            else "sh"
            if code.startswith("60")
            else "sz"
        ] += 1
        expected = dict(
            time=tick["time"],
            code=code,
            side="卖出" if sell else "买入",
            decision=req,
            price=price,
            quote=current,
            qty=qty,
            amount=amount,
            commission=commission,
            stamp=stamp,
            transfer=transfer,
            fees=fees,
            cashFlow=flow,
            slippage=slip,
            pnl=pnl,
            cash=self.cash,
            **detail,
        )
        return expected, used

    def execution(self, batch, seq, sample, ticks, blocked):
        expected = []
        for order in sorted(batch, key=lambda r: r["side"] == "buy"):
            code = order["code"]
            response = self.apply(order, seq, sample[code], ticks[code], code in blocked)
            if isinstance(response, str):
                self.events["rejected"] += 1
                self.events["reject_" + response] += 1
            else:
                expected.append(response)
        self.events["orders"] += len(batch)
        return expected

    def mark(self, s, prices):
        actual = s["book"]
        assert actual["holdings"].keys() == self.assets.keys()
        total = market = 0
        for c, lots in self.assets.items():
            p = actual["holdings"][c]
            check(p, qty=quantity(lots), opened=lots[0]["opened"], cost=cost(lots), mark=prices[c])
            if self.staged:
                for stored, reference in zip(p["lots"], lots, strict=True):
                    check(stored, **reference)
            total += cost(lots)
            market += quantity(lots) * prices[c]
        equity = self.cash + market
        self.peak = max(self.peak, equity)
        self.maximum_loss = max(self.maximum_loss, 100 * (self.peak - equity) / self.peak)
        assert self.cash >= 0 and self.cash == self.start + sum(self.balance.values())
        check(actual, peak=self.peak, cash=self.cash)
        live = paper50.summary(s)
        assert abs(live["drawdown"] - self.maximum_loss) < 0.00005001
        check(
            live,
            cash=self.cash,
            market=market,
            equity=equity,
            pnl=equity - self.start,
            realized=self.realized,
            floating=market - total,
            fees=self.fees,
            slippage=self.slippage,
            count=self.count,
        )
        self.events["marks"] += 1
        return equity


TIMES = ("09:32", "09:47", "10:12", "10:47", "11:23", "13:02", "13:45", "14:35", "14:54")


class Session:
    def __init__(self, rng, day, prev):
        self.rng = rng
        self.day = day
        self.prev = prev
        self.high = prev.copy()
        self.low = prev.copy()
        self.thin = rng.choice(NAMES)
        self.step = 0
        self.net_shares = Counter()
        self.movement = self.wait = self.slippage = self.expenses = 0
        self.buys = self.sells = self.orders_today = 0

    def prices(self, sample=None):
        rng = self.rng
        result = {}
        for c, n in self.prev.items():
            lo, hi = limits(c, n)
            r = rng.random()
            if sample is None:
                change = n // 22
                v = n + rng.randint(-change, change)
                if r < 0.1:
                    v = (lo + 1) if r < 0.05 else (hi - 1)
            else:
                change = n // (22 if r < 0.17 else 65)
                v = sample[c] + rng.randint(-change, change)
            result[c] = max(lo, min(hi, v))
        return result

    def ticks(self, t, prices):
        self.step += 1
        out = {INDEX: quote(t, INDEX)}
        for c, n in prices.items():
            self.low[c] = min(self.low[c], n)
            self.high[c] = max(self.high[c], n)
            previous = self.prev[c] / 100
            volume = 5000 + 1000 * self.step if c == self.thin else self.step * 1_000_000
            out[c] = quote(
                t,
                c,
                n / 100,
                previous,
                volume=volume,
                amount=volume * previous,
                low=self.low[c] / 100,
                high=self.high[c] / 100,
            )
        return out

    def orders(self, book):
        rng = self.rng
        orders = []
        for c in rng.sample(NAMES, rng.randint(1, 5)):
            lots = book.assets.get(c, [])
            free = quantity(lots, self.day)
            sell = rng.random() < (0.6 if free else 0.23 if lots else 0.08)
            amount = 0 if sell else rng.choice((100, 5000, 9000, 14000, 22000, 30500, 55000))
            order = decision(c, "sell" if sell else "buy", amount)["orders"][0]
            if book.staged:
                qty = 0
                if sell:
                    qty = free
                    if not free or rng.random() < 0.14:
                        qty = rng.choice((1, 100, 200, 5800))
                    elif rng.random() < 0.60:
                        if c.startswith("68") and free > 200:
                            qty = rng.choice((free - 1, rng.randint(200, free)))
                        elif free >= 200:
                            qty = (free // 200) * 100
                order["sellQty"] = qty
            orders.append(order)
        return orders

    def turn(self, s, book, tm):
        t = datetime.fromisoformat(self.day + " " + tm)
        prices = self.prices()
        q = self.ticks(t, prices)
        assert paper50.mark(s, t, list(q.values())).keys() == q.keys()
        book.mark(s, prices)
        packet = pilot50.decision_message(s, {c: q[c] for c in NAMES}, t, {})
        orders = self.orders(book)
        self.orders_today += len(orders)
        if tm == TIMES[0]:
            wanted = {r["code"] for r in orders if r["side"] == "buy"}
            self.first = {c: (prices[c] / 100, c in wanted) for c in NAMES if c not in book.assets}
        parsed = decision_protocol.parse(dump(decision(orders=orders)), "decide", packet)
        s["serial"] += 1
        today = s["today"]
        today["calls"] += 1
        today["callsLeft"] -= 1
        prior = today["rejected"]
        paper50.accept(
            s, parsed, packet, t + timedelta(seconds=3), sources={c: q[c]["source"] for c in NAMES}
        )

        now = t + timedelta(seconds=16)
        fresh = self.prices(prices)
        ticks = self.ticks(now, fresh)
        blocked = {self.rng.choice(NAMES)} if self.rng.random() < 0.33 else set()
        start = len(s["book"]["trades"])
        fills = book.execution(orders, s["serial"], prices, ticks, blocked)
        assert paper50.mark(s, now, list(ticks.values()), blocked=blocked).keys() == ticks.keys()
        assert not s["pending"]
        trades = s["book"]["trades"][start:]
        assert len(trades) == len(fills), (
            t,
            orders,
            trades,
            fills,
            [r["text"] for r in s["_events"] if r["kind"] == "reject"][-5:],
        )
        assert today["rejected"] - prior == len(orders) - len(fills)
        for trade, (wanted, used) in zip(trades, fills, strict=True):
            check(trade, **wanted)
            c = wanted["code"]
            buy = wanted["side"] == "买入"
            signed = wanted["qty"] if buy else -wanted["qty"]
            self.net_shares[c] += signed
            self.movement -= signed * prices[c]
            self.wait += signed * (prices[c] - fresh[c])
            self.slippage -= wanted["slippage"]
            self.expenses -= wanted["fees"]
            self.buys += buy
            self.sells += not buy
            assert trade["sample"] < trade["decided"] < trade["time"]
            if book.staged and used:
                for real, expected in zip(trade["allocations"], used, strict=True):
                    check(real, **expected)
        book.mark(s, fresh)

    def play(self, s, book):
        morning = book.cash
        shares = {c: quantity(lots) for c, lots in book.assets.items()}
        book.exited.clear()
        for tm in TIMES:
            self.turn(s, book, tm)
        end = datetime.fromisoformat(self.day + " 15:00:08")
        prices = self.prices()
        ticks = self.ticks(end, prices)
        assert paper50.mark(s, end, list(ticks.values())).keys() == ticks.keys()
        equity = book.mark(s, prices)
        paper50.roll(s, end, confirmed=True)
        report = s["daily"][-1]
        check(
            report, day=self.day, equity=equity, fees=book.fees, realized=book.realized, cash=book.cash
        )
        check(
            report,
            decisions=len(TIMES),
            orders=self.orders_today,
            buys=self.buys,
            sells=self.sells,
            rejected=self.orders_today - self.buys - self.sells,
            costs=-self.expenses,
        )
        impact = report["impact"]
        self.movement += sum(n * prices[c] for c, n in self.net_shares.items())
        check(
            impact, direction=self.movement, wait=self.wait, expenses=self.expenses, slip=self.slippage
        )
        baseline = morning + sum(q * prices[c] for c, q in shares.items())
        check(
            impact,
            baseline=baseline,
            net=equity - baseline,
            carry=sum(q * (prices[c] - self.prev[c]) for c, q in shares.items()),
        )
        assert sum(impact[k] for k in ("direction", "wait", "slip", "expenses")) == equity - baseline
        book.events["closes"] += 1
        return prices


def replay(db, key, cases):
    lesson = picklesson50.Lesson()
    task = lesson.request(db, dict(id=key))
    check(task, total=5, skipped=0)
    for i, (day, first, closes) in enumerate(cases):
        if i:
            task = lesson.request(db, dict(ticket=task["ticket"], next=True))
        assert len(task["rows"]) == len(first)
        assert all(not (row.keys() & {"name", "code", "buy", "close", "rate"}) for row in task["rows"])
        answer = lesson.request(db, dict(ticket=task["ticket"], selected=[0], skip=False))
        check(answer, day=day)
        assert {row["code"] for row in answer["rows"]} == first.keys()
        for j, row in enumerate(answer["rows"]):
            c = row["code"]
            at, buy = first[c]
            close = closes[c] / 100
            check(
                row,
                chosen=j == 0,
                buy=buy,
                close=close,
                rate=round(100 * (close / at - 1), 6),
                given=task["rows"][j],
            )
            check(row["given"], price=at)


def run(seed):
    rng = random.Random(seed)
    days = ["2026-" + d for d in SESSIONS[(seed // 2) % len(SESSIONS)]]
    config = dict(
        capital=100000,
        slots=rng.choice((2, 3, 5)),
        maxPct=rng.choice((20, 30, 50, 80)),
        rebalance=seed % 2,
    )
    s = paper50.new(config, {}, datetime.fromisoformat(days[0] + " 09:30:00"))
    assert s["dates"] == days, (s["dates"], days)
    book = ControlBook(config)
    values = [502, 1000, 2001, 1137, 2230, 5512, 9653, 2147]
    rng.shuffle(values)
    prices = dict(zip(NAMES, values, strict=True))
    with closing(sqlite3.connect(":memory:")) as db:
        audit50.setup(db)
        cases = []
        for day in days:
            session = Session(rng, day, prices)
            prices = session.play(s, book)
            cases.append((day, session.first, prices))
            audit50.save(db, s)
            saved = audit50.read(db, s["id"])
            check(saved, book=s["book"], daily=s["daily"])
            s = saved
        assert s["status"] == "finished"
        result = s["weekly"]
        pnl = {
            c: value + prices[c] * quantity(book.assets.get(c, [])) for c, value in book.balance.items()
        }
        assert {row["code"]: row["pnl"] for row in result["attribution"]} == pnl
        check(
            result["result"],
            pnl=sum(pnl.values()),
            equity=book.start + sum(pnl.values()),
            fees=book.fees,
            slippage=book.slippage,
            cash=book.cash,
            realized=book.realized,
        )
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        stored = dict(db.execute("SELECT kind,count(*) FROM evidence50 GROUP BY kind"))
        check(
            stored,
            fill=book.count,
            decision=5 * len(TIMES),
            reject=book.events["rejected"],
            close=5,
            compare=5,
            finish=1,
        )
        replay(db, s["id"], cases)
    counts = book.events
    assert counts["orders"] == counts["rejected"] + counts["buys"] + counts["sells"]
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--count", type=int, default=10)
    args = parser.parse_args()
    if args.count < 1 or not __debug__:
        parser.error("use a positive number of trials and enable assertions")
    totals = Counter()
    for i in range(args.count):
        seed = i + args.start
        try:
            totals.update(run(seed))
        except Exception as exc:
            raise AssertionError(f"Repeat with --start {seed} --count 1") from exc
        if (i + 1) % 100 == 0:
            print(i + 1, "of", args.count, dict(totals), flush=True)
    print("PASS", dict(totals))


if __name__ == "__main__":
    main()
