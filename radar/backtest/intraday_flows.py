"""Volatile intraday order-size estimates from a second public feed.

This feed never supplies the execution price or writes to the historical flow table.
Even well-formed records expire. Match again against the *current* independent price
when assembling a decision or updating a stock page.
"""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from radar.backtest import five_sessions as session47
from radar.base import price_rules, timing
from radar.market import flow_evidence as flow50
from radar.market import foreground_refresh as viewport50
from radar.market import quote_decoders
from radar.market import quotes as feeds
from radar.market import snapshots as market50

MAX_BATCH = 100
FRESH = 90
SKEW = 45
INTERVAL = 60


def open_now(t):
    return session47.window(t) == "live"


def _fresh(tick, now):
    return (
        open_now(now)
        and open_now(tick)
        and (tick.hour < 12) == (now.hour < 12)
        and 0 <= (now - tick).total_seconds() <= FRESH
    )


@dataclass(frozen=True)
class Reading:
    code: str
    name: str
    at: datetime
    cents: int
    amount: float
    main: float
    big: float
    largest: float

    def matches(self, q, t):
        if not (
            _fresh(self.at, t)
            and market50.current(q, t)
            and q["source"] in ("腾讯证券", "新浪财经")
            and not q.get("priceConflict")
            and q.get("quality") != "报价冲突"
            and q["code"] == self.code
            and q["name"].replace(" ", "") == self.name.replace(" ", "")
            and price_rules.price_fen(q["price"]) == self.cents
            and abs(q["amount"] - self.amount) <= max(10000, self.amount * 0.05)
        ):
            return False
        tick = datetime.fromisoformat(q["time"])
        return _fresh(tick, t) and abs((self.at - tick).total_seconds()) <= SKEW

    def evidence(self, q, t):
        if not self.matches(q, t):
            return {}
        return dict(
            liveFlowAt=market50.stamp(self.at),
            liveMainWan=round(self.main / 10000, 2),
            liveBigWan=round(self.big / 10000, 2),
            liveSuperWan=round(self.largest / 10000, 2),
        )


def parse(raw, codes, t):
    if not isinstance(raw, list) or not open_now(t):
        return {}
    duplicates = Counter(r["f12"] for r in raw if isinstance(r, dict) and isinstance(r.get("f12"), str))
    data = {}
    for row in raw:
        try:
            c = row["f12"]
            if (
                not market50.stock(c)
                or c not in codes
                or duplicates[c] != 1
                or type(row["f13"]) is not int
                or row["f13"] != int(c[0] == "6")
                or type(row["f124"]) is not int
                or not 0 < row["f124"] < 10**10
                or not isinstance(row["f14"], str)
                or not 0 < len(row["f14"].strip()) <= 32
                or str(row["f297"]) != t.strftime("%Y%m%d")
            ):
                continue
            tick = datetime.fromtimestamp(row["f124"], flow50._CHINA).replace(tzinfo=None)
            cents = price_rules.price_fen(row["f2"])
            amount = price_rules.positive(row["f6"])
            parts = dict(main=row["f62"], big=row["f72"], super=row["f66"])
            if (
                not _fresh(tick, t)
                or not cents
                or not amount
                or amount < 10000
                or not flow50._consistent(parts)
                or any(abs(v) > amount * 1.001 for v in parts.values())
            ):
                continue
            data[c] = Reading(c, row["f14"], tick, cents, amount, row["f62"], row["f72"], row["f66"])
        except (OSError, *quote_decoders.PARSE_ERRORS):
            continue
    return data


class _Unavailable(dict):
    """An empty read with a local diagnostic, never a security or a model input."""

    def __init__(self, exc):
        super().__init__()
        self.reason = "盘中资金源响应未通过校验"
        if isinstance(exc, feeds.FeedError):
            match = re.fullmatch(r"(?:push2\.eastmoney\.com )?HTTP ([45][0-9]{2})", str(exc))
            self.reason = "盘中资金源暂时不可用"
            if match:
                if match[1] == "429":
                    self.reason = "盘中资金查询受限"
                self.reason += f"（HTTP {match[1]}）"


def fetch(codes, token):
    """One public request. Never retry or block unrelated work on errors."""
    market50.check(token)
    wanted = sorted({c for c in codes if market50.stock(c)})
    if not 0 < len(wanted) <= MAX_BATCH or not open_now(timing.now()):
        return {}, False
    try:
        raw = flow50._batch(wanted)
    except (feeds.FeedError, *quote_decoders.PARSE_ERRORS) as exc:
        market50.check(token)
        return _Unavailable(exc), any(s in str(exc) for s in ("401", "403", "429", "503", "限流"))
    market50.check(token)
    return parse(raw, wanted, timing.now()), False


class Cache:
    """One cache per consumer. Clearing observations does not reset throttling."""

    def __init__(self):
        self.next = None
        self.failures = 0
        self.clear()

    def clear(self):
        self.rows = {}
        self.reason = ""

    def issue(self, t):
        if self.reason and self.failed_at <= t < self.next and open_now(t):
            return self.reason
        return ""

    def start(self, t):
        if not open_now(t) or self.next and t < self.next:
            return False
        self.reason = ""
        self.next = t + timedelta(seconds=INTERVAL)
        return True

    def receive(self, result, t):
        rows, limited = result
        self.rows = {c: r for c, r in rows.items() if c == r.code and _fresh(r.at, t)}
        if self.rows:
            self.failures = 0
            self.reason = ""
        else:
            self.failed_at = t
            self.reason = (
                rows.reason if isinstance(rows, _Unavailable) else "暂无通过时间与数值核对的资金记录"
            )
            self.failures = min(3, self.failures + 1)
            wait = 600 if limited else INTERVAL * 2**self.failures
            self.next = t + timedelta(seconds=wait)

    def get(self, c, q, t):
        r = self.rows.get(c)
        return r.evidence(q, t) if r else {}


JOB = "profileFlow50"


class Panel:
    """Only a visible security's funds tab can subscribe to intraday estimates."""

    def __init__(self, desk):
        self.d = desk
        self.cache = Cache()
        self.focused = ""
        self.manual = False
        self.shown = ""

    def _cancel(self):
        if JOB in self.d.b.jobs:
            self.d.cancel(JOB)
            self.d.b.send(jobs=list(self.d.b.jobs), viewportChanged50=True)

    def focus(self, c):
        if c != self.focused:
            self._cancel()
            self.cache.clear()
            self.shown = ""
            self.focused = c

    def _showing(self):
        return (
            self.focused
            and self.d.attached
            and not self.d.simulated
            and self.d.visible()[1] == self.focused
            and viewport50.foreground(self.d.b)
        )

    def poll(self, t, *, manual=False):
        c = self.focused
        if not self._showing():
            self._cancel()
            return
        if self.shown and self.shown != (
            self.cache.get(c, self.d.quote(c), t).get("liveFlowAt") or self.cache.issue(t)
        ):
            self.shown = ""
            self.d.b.send(viewportChanged50=True)
        if not open_now(t):
            self._cancel()
            self.cache.clear()
            return
        if JOB in self.d.b.jobs:
            if manual:
                self.manual = True
            if not self.manual and not self.d.b.core.config["auto"]:
                self._cancel()
            return
        if (manual or self.d.b.core.config["auto"]) and self.cache.start(t):
            self.manual = manual
            self.d.b.hub.run(JOB, lambda token, post: fetch([c], token))
            self.d.b.send(viewportChanged50=True)

    def receive(self, event, result):
        if event not in ("done", "error"):
            return
        self.d.b.jobs.pop(JOB, None)
        t = timing.now()
        if (self.manual or self.d.b.core.config["auto"]) and self._showing() and open_now(t):
            self.cache.receive(result if event == "done" else ({}, False), t)
        self.d.b.send(jobs=list(self.d.b.jobs), viewportChanged50=True)

    def apply(self, row, t):
        if self.d.simulated or not open_now(t):
            return
        c = row["code"]
        active = self.focused == c
        values = self.cache.get(c, row["quote"], t) if active and not row.get("noTrade") else {}
        issue = self.cache.issue(t) if active and not values else ""
        if active:
            self.shown = values.get("liveFlowAt") or issue
        retry = self.cache.next
        row["liveFlow"] = dict(
            **values,
            issue=issue,
            pending=active and JOB in self.d.b.jobs,
            auto=bool(self.d.b.core.config["auto"]),
            mismatch=active and c in self.cache.rows and not values,
            retry=market50.stamp(retry) if retry and retry > t and open_now(retry) else "",
        )
