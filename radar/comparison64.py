"""Paired recommendation, investable equal-weight group and CSI 300 returns."""

from collections import Counter
from dataclasses import dataclass, field

from . import execution16, replay64, tape64

# Integer fen converted to a percentage of the same notional, including cash.
_SCALE = 1 / replay64.BUDGET
LABELS = dict(
    ok="可比较",
    pending="未到期或仍在顺延",
    picks="候选交易资料未齐",
    peers="合格组资料未齐",
    benchmark="缺沪深 300 同期开盘",
)


@dataclass(slots=True)
class Basket:
    due: int
    end: int = 0
    orders: int = 0
    gross: int = 0
    net: int = 0
    filled: int = 0
    rejected: int = 0
    delayed: int = 0
    marked: int = 0
    rights: int = 0
    gap: int = 0
    pending: int = 0
    refused: Counter = field(default_factory=Counter)

    def add(self, item):
        self.orders += 1
        self.end = max(self.end, item.end)
        self.filled += item.buy is not None
        self.delayed += item.buy is not None and item.end > self.due
        if item.state != "closed":
            setattr(self, item.state, getattr(self, item.state) + 1)
            if item.state == "rejected":
                self.refused[item.reason] += 1
        if item.valued:
            self.net += item.net
            self.gross += item.gross

    def number(self, total):
        if not self.orders or self.gap or self.rights or self.pending:
            return None
        return total * _SCALE / self.orders

    def counts(self):
        return dict(
            orders=self.orders,
            filled=self.filled,
            rejected=self.rejected,
            delayed=self.delayed,
            marked=self.marked,
            rights=self.rights,
            gap=self.gap,
            pending=self.pending,
        )


def _order(days, code, item):
    return dict(
        code=code,
        state=item.state,
        qty=item.qty,
        reason=item.reason,
        buy=item.buy["price"] if item.buy else None,
        sale=item.sell["price"] if item.sell else None,
        exit=days[item.end] if item.state in ("marked", "closed") else "",
        gross=item.gross,
        net=item.net,
    )


def _benchmark(book, buy, due):
    index = book.benchmark
    if due >= len(book.days) or index.state[buy] != tape64.PRICE or index.state[due] != tape64.PRICE:
        return None
    return 100 * (index.open[due] / index.open[buy] - 1)


def _row(book, i, frozen, kind, h, basket, chosen):
    buy = i + 1
    due = buy + h
    days = book.days
    peers = basket.number(basket.net)
    index = _benchmark(book, buy, due)
    picks = Basket(due)
    orders = []
    for code in frozen.picks[kind]:
        if due < len(days):
            item = chosen[code][h]
            picks.add(item)
            orders.append(_order(days, code, item))
    gross, net = picks.number(picks.gross), picks.number(picks.net)
    if due >= len(days) or basket.pending:
        state = "pending"
    elif net is None:
        state = "picks"
    elif peers is None:
        state = "peers"
    elif index is None:
        state = "benchmark"
    else:
        state = "ok"
    end = max(due, basket.end)
    return dict(
        kind=kind,
        h=h,
        day=days[i],
        revision=frozen.revision,
        begin=buy,
        end=end,
        buyDay=days[buy] if buy < len(days) else "",
        due=days[due] if due < len(days) else "",
        settled=days[end] if end < len(days) else "",
        status=state,
        selected=picks.counts(),
        peers=basket.counts(),
        refused=dict(picks.refused),
        orders=orders,
        net=net,
        gross=gross,
        peer=peers,
        index=index,
        peerGross=basket.number(basket.gross),
        # Subtract in integer fen before division. Equal portfolios must
        # produce exactly zero even when one basket is many times larger.
        excess=(
            (picks.net * basket.orders - basket.net * picks.orders)
            * _SCALE
            / (picks.orders * basket.orders)
            if state == "ok"
            else None
        ),
    )


def compare(book, costs, token, post, issues=None):
    """Match once per D and eligible code. Never replace or rerank a rejected order.

    Keep only a running sum for all peers. Memory for trades is bounded by
    the number of selected names, even on a 5,000-name close.
    """
    issues = Counter() if issues is None else issues
    fees = execution16.validate_costs(costs)
    days = book.days
    for i in range(book.start, len(days)):
        tape64.check(token)
        post(f"逐日检验 · {i - book.start + 1} / {len(days) - book.start} · {days[i]}")
        frozen = replay64.signals(book, i, token)
        issues.update(frozen.issues)
        issues["估算成交额"] += frozen.estimated
        if not frozen.eligible:
            issues["无可核对合格股票的交易日"] += 1
            continue
        terms = {h: k for k, names in frozen.picks.items() if names for h in replay64.TERMS[k]}
        if not terms:
            issues["有合格股票但未入选的交易日"] += 1
            continue
        horizons = tuple(h for h in terms if i + 1 + h < len(days))
        baskets = {h: Basket(i + 1 + h) for h in terms}
        chosen = {code: None for names in frozen.picks.values() for code in names}
        if horizons:
            for j, code in enumerate(frozen.eligible):
                if not j % 32:
                    tape64.check(token)
                results = replay64.outcomes(book.stocks[code], i, horizons, fees)
                if code in chosen:
                    chosen[code] = results
                for h, t in results.items():
                    baskets[h].add(t)
        for h, kind in terms.items():
            yield _row(book, i, frozen, kind, h, baskets[h], chosen)
    tape64.check(token)
