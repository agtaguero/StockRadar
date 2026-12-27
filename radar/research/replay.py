"""Replay current daily recommendations without fitting rules or sending orders.

All money carried between legs is in integer fen. The gross result uses the same
share count as the net result, so the difference is fees and execution slippage.
"""

from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from radar.base import price_rules
from radar.market import corporate_actions as rights33
from radar.market import execution as execution16
from radar.market import inputs as research50
from radar.research import price_tape as tape64
from radar.research import selection as recommend50
from radar.research.price_tape import HALTED, PRICE

BUDGET = 20_000
DELAY = 5
TERMS = {"short": (1, 3, 5), "swing": (10, 20, 30), "long": (120, 250)}


@dataclass(slots=True)
class Signal:
    eligible: list
    picks: dict
    estimated: int
    issues: dict
    revision: int = 0


def _series(line, i):
    # Use the same contiguity, price checks and rounding as the daily screen.
    # Only 21 observations enter its swing score.
    if i < 20:
        return {}
    rows = []
    for j in range(i - 20, i + 1):
        if line.state[j] != PRICE or (j > i - 20 and (j in line.events or j in line.uncertain)):
            return {}
        rows.append(dict(date=line.days[j], close=line.close[j], volume=line.volume[j]))
    return research50.chart_data(rows, line.days[i])


def signals(book, i, token):
    """Freeze the selection before reading the next opening price."""
    tape64.check(token)
    day = book.days[i]
    if book.basis in ("local", "market") and i not in book.scopes:
        return Signal([], {"short": [], "swing": []}, 0, {"缺当日股票池": 1})
    if book.basis == "published":
        return book.publications.get(i, Signal([], {}, 0, {}))
    quotes = {}
    estimated = 0
    issues = Counter()
    allowed = tape64.acceptable(book.calibration) and day > book.calibration["through"]
    if i == 0:
        return Signal([], {"short": [], "swing": []}, 0, {"缺前收盘": 1})
    codes, settings, blocked = book.scopes.get(i, (book.stocks, book.cfg, book.blocked))
    for pos, c in enumerate(codes):
        if not pos % 128:
            tape64.check(token)
        line = book.stocks[c]
        if line.state[i] == HALTED:
            issues["当日停牌"] += 1
            continue
        if line.state[i] != PRICE or line.state[i - 1] != PRICE:
            issues["缺当日或前一交易日行情"] += 1
            continue
        if i in line.uncertain or i in line.events:
            issues["当日除权或价格不可比"] += 1
            continue
        bar = line.bar(i)
        if not bar["amount"]:
            if not allowed:
                issues["无合格成交额校验"] += 1
                continue
            bar["amount"] = tape64.estimate(bar)
            estimated += 1
        name = line.names[i]
        if not name:
            issues["历史简称待核"] += 1
        quotes[c] = dict(
            bar,
            code=c,
            price=bar["close"],
            name=name or c,
            prev=line.close[i - 1],
            time=day + " 15:00:00",
            source="本机确认日线",
        )
    eligible, excluded = recommend50.universe(quotes, settings, blocked, set())
    # V2 ranks each stock independently, with a fixed cap and code tie-break.
    # A stock outside the top CAP of all preceding rows cannot enter a later
    # union's top CAP. Let the very same selector resolve both lists, including
    # ties, after each small batch. Keep *all* peers for the comparison.
    symbols = list(eligible)
    picks = {"short": [], "swing": []}
    for first in range(0, len(symbols), 384):
        tape64.check(token)
        candidates = dict.fromkeys(picks["short"] + picks["swing"] + symbols[first : first + 384])
        chunk = {c: eligible[c] for c in candidates}
        series = {c: _series(book.stocks[c], i) for c in candidates}
        # Do not supply today's reports, valuations or flows to a historical screen.
        groups = recommend50.select(chunk, series, {}, {})
        picks = {k: [r["code"] for r in groups[k]["picks"]] for k in picks}
    issues.update(excluded)
    return Signal(sorted(eligible), picks, estimated, dict(issues))


@dataclass(slots=True)
class Outcome:
    state: str
    end: int
    reason: str = ""
    qty: int = 0
    gross: int | None = None
    net: int | None = None
    buy: dict | None = None
    sell: dict | None = None

    @property
    def valued(self):
        return self.net is not None


def _issue(line, i):
    if i in line.uncertain:
        return "rights", "除权或昨收待核"
    if line.state[i] not in (PRICE, HALTED):
        return "gap", "缺少有效日线"
    if line.state[i] == HALTED and i in line.events:
        return "rights", "停牌期间权益待核"
    return None


def _match(line, i, side, costs, **args):
    last = line.prior[i]
    action = line.events.get(i)
    ref = rights33.reference(line.close[last], action) if action else None
    return execution16.match(
        line.code,
        side,
        line.days[i],
        line.bar(i),
        line.bar(last),
        reference=ref,
        costs=costs,
        halted=tuple(line.days[last + 1 : i]),
        **args,
    )


def _value(entry, end, qty, cash, *, sale=None, mark=0):
    after = round(sale["cashFlow"] * 100) if sale else price_rules.price_fen(mark) * qty
    gross = (
        price_rules.price_fen(sale["open"] if sale else mark) * qty + cash - price_rules.price_fen(entry["open"]) * entry["qty"]
    )
    return Outcome(
        "closed" if sale else "marked",
        end,
        "" if sale else "顺延后仍未卖出，按最后收盘估值",
        qty,
        gross,
        after + cash + round(entry["cashFlow"] * 100),
        entry,
        sale,
    )


def _exit(line, due, entry, costs, first_change):
    qty = entry["qty"]
    cash = 0
    listed = ""
    event_pos = first_change
    for i in range(due, due + DELAY + 1):
        if i >= len(line.days):
            return Outcome("pending", i, "顺延期未结束", qty, buy=entry)
        while event_pos < len(line.changes) and line.changes[event_pos] <= i:
            j = line.changes[event_pos]
            event_pos += 1
            if issue := _issue(line, j):
                return Outcome(issue[0], j, issue[1], qty, buy=entry)
            event = line.events[j]
            cash += int(
                (Decimal(str(event["cash"])) * qty * 10).to_integral_value(rounding=ROUND_HALF_UP)
            )
            bonus = rights33.ratio(event) * qty
            if bonus != int(bonus):
                return Outcome("rights", j, "零碎股份待核", qty, buy=entry)
            if bonus:
                listed = max(listed, event["listed"])
                qty += int(bonus)
        if line.state[i] == HALTED or listed > line.days[i]:
            continue
        if price_rules.name_warning(line.names[i]) not in ("", "简称缺失", "除权除息"):
            return Outcome("gap", i, "卖出日证券状态待核", qty, buy=entry)
        sale = _match(line, i, "sell", costs, qty=qty, available=qty)
        if sale["ok"]:
            return _value(entry, i, qty, cash, sale=sale)
        if "开盘跌停" not in sale["reason"]:
            return Outcome("gap", i, sale["reason"], qty, buy=entry)
    end = due + DELAY
    last = end if line.state[end] == PRICE else line.prior[end]
    return _value(entry, end, qty, cash, mark=line.close[last])


def outcomes(line, i, horizons, costs):
    """One D+1 order reused across horizons. No substitute for rejected picks."""
    buy = i + 1
    results = {h: Outcome("pending", buy + h, "尚未到期") for h in horizons if buy + h >= len(line.days)}
    if len(results) == len(horizons):
        return results
    entry = None
    if line.state[i] != PRICE:
        state, reason = "gap", "信号日收盘待核"
    elif issue := _issue(line, buy):
        state, reason = issue
    elif line.state[buy] == HALTED:
        state, reason = "rejected", "开盘停牌"
    elif price_rules.name_warning(line.names[buy]) not in ("", "简称缺失", "除权除息"):
        state, reason = "rejected", "特殊股票暂停撮合"
    else:
        entry = _match(line, buy, "buy", costs, budget=BUDGET)
        reason = entry["reason"]
        state = "rejected" if "涨停" in reason or "预算不足" in reason else "gap"
    first = bisect_right(line.changes, buy)
    for h in horizons:
        if h in results:
            continue
        end = buy + h
        if entry and entry["ok"]:
            results[h] = _exit(line, end, entry, costs, first)
        elif state == "rejected":
            results[h] = Outcome(state, end, reason, 0, 0, 0)
        else:
            results[h] = Outcome(state, buy, reason)
    return {h: results[h] for h in horizons}
