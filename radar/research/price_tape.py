"""Compact, session-indexed storage for the recommendation audit.

Trading days, not wall-clock observations, index the columns. An empty slot
never implies a halt. A later correction must be resolved before insertion.
"""

import math
from array import array
from collections import Counter

from radar.base import price_rules
from radar.market import reference_adjustments, snapshots
from radar.market.bar_inputs import valid_bar

# The base sample predates every reconstructed signal allowed to use this
# estimate. Only these aggregate statistics ship. See docs/checks-6.6.md.
CALIBRATION = dict(through="2022-12-31", n=34297, median=0.179952, p95=0.811823, crossed=24)
MISSING, PRICE, HALTED, INVALID = range(4)
INDEX = snapshots.INDEX


def acceptable(sample):
    return sample["n"] >= 100 and 0 <= sample["median"] <= 2 and 0 <= sample["p95"] <= 5


def estimate(row):
    return row["volume"] * (row["high"] + row["low"] + row["close"]) / 3


def calibrate(rows):
    """Nearest-rank quantiles of absolute percentage errors. Never fit the estimator."""
    errors = []
    crossed = 0
    for r in rows:
        truth = r.get("amount")
        if not truth or truth <= 0 or not r["volume"] or r["volume"] <= 0:
            continue
        approx = estimate(r)
        errors.append(abs(approx / truth - 1) * 100)
        crossed += (truth >= 1e8) != (approx >= 1e8)
    errors.sort()

    def quantile(p):
        return round(errors[math.ceil(p * len(errors)) - 1], 6) if errors else None

    return dict(n=len(errors), median=quantile(0.5), p95=quantile(0.95), crossed=crossed)


def check(token):
    if token is not None and token.is_set():
        raise InterruptedError("已停止检验，未替换上次完整结果")


class Book:
    def __init__(self, days):
        self.days = days
        self.stocks = {}
        self.benchmark = Tape(INDEX, days)
        self.blocked = set()
        self.cfg = dict(tech=False, growth=False)
        self.calibration = CALIBRATION
        self.scopes = {}
        self.publications = {}
        self.issues = Counter()
        self.basis = "rebuild"
        self.start = 0

    def release(self):
        # One large mapping teardown holds the GIL across millions of releases.
        # A bytecode boundary per tape gives the Qt thread time to run even
        # when the allocator needs to return many pages to the system.
        for data in (self.publications, self.scopes, self.stocks):
            while data:
                data.popitem()

    def add(self, code):
        if code == INDEX:
            return self.benchmark
        if not snapshots.stock(code):
            raise ValueError("请核对沪深股票代码")
        if code not in self.stocks:
            self.stocks[code] = Tape(code, self.days)
        return self.stocks[code]


class Tape:
    """One security, without a retained Python object per trading day."""

    def __init__(self, code, days):
        self.code = code
        self.days = days
        size = len(days)
        self.state = bytearray(size)
        self.special = bytearray(size)
        self.names = [""] * size
        self.open, self.high, self.low, self.close, self.volume, self.amount, self.prev = (
            array("d", [0.0]) * size for _ in range(7)
        )
        self.prior = array("i", [-1]) * size
        self.events = {}
        self.uncertain = set()
        self.changes = []

    def put(self, i, row, name=""):
        if (
            not valid_bar(row, self.code)
            or self.days[i] != row["date"]
            or row.get("finalized", True) is not True
            or row.get("adjusted")
            or (
                self.code != INDEX
                and not all(price_rules.price_fen(row[k]) for k in ("open", "high", "low", "close"))
            )
        ):
            self.state[i] = INVALID
            return
        self.state[i] = PRICE
        label = row.get("name") or name
        # Keep the historical spelling on each date without retaining millions
        # of duplicate strings when bars originate in separate JSON documents.
        if i and label == self.names[i - 1]:
            label = self.names[i - 1]
        self.names[i] = label if isinstance(label, str) else ""
        self.special[i] = bool(
            row.get("exRight") or price_rules.name_warning(self.names[i]) == "除权除息"
        )
        self.open[i], self.high[i], self.low[i], self.close[i] = (
            row[k] for k in ("open", "high", "low", "close")
        )
        self.volume[i], self.amount[i] = row["volume"], row.get("amount", 0)
        self.prev[i] = (
            0 if "prev" not in row else row["prev"] if price_rules.price_fen(row["prev"]) else -1
        )

    def halt(self, i):
        self.state[i] = HALTED

    def bar(self, i):
        if self.state[i] != PRICE:
            return None
        row = dict(
            date=self.days[i],
            open=self.open[i],
            high=self.high[i],
            low=self.low[i],
            close=self.close[i],
            volume=self.volume[i],
            amount=self.amount[i],
        )
        if self.prev[i]:
            row["prev"] = self.prev[i]
        return row

    def prepare(self, events=None, suspect=()):
        """Check an overnight transition once, regardless of the holding periods.

        A verified suspension carries the last real reference for the reopening.
        Missing or invalid data interrupts continuity. No interpolated bars.
        """
        self.events = events or {}
        self.uncertain = set(suspect)
        self.changes = []
        last = -1
        for i, state in enumerate(self.state):
            self.prior[i] = last
            event = self.events.get(i)
            if state == HALTED and not event and i not in self.uncertain:
                continue
            if state != PRICE:
                self.changes.append(i)
                last = -1
                continue
            if (self.special[i] and not event) or (
                last >= 0
                and not reference_adjustments.comparable(self.code, self.bar(i), self.bar(last), event)
            ):
                self.uncertain.add(i)
            if event or i in self.uncertain:
                self.changes.append(i)
            last = i
