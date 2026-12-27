"""Opening-session display data and retry policy. No indicative value becomes a tick."""

import json
import math
from datetime import datetime, time, timedelta

from radar.base import sessions as trading
from radar.base import timing
from radar.market.trading_events import trading_halts

BEFORE = "盘前"
CALL = "开盘集合竞价"
WAIT = "等待开盘"
BIDS = time(9, 15)
MATCH = time(9, 25)
OPEN = time(9, 30)


def stage(clock):
    """The display clock is independent of quote eligibility and the order clock."""
    instant = clock.time()
    if instant >= OPEN or not trading.is_session(clock.date()):
        return ""
    if instant < BIDS:
        return BEFORE
    return CALL if instant < MATCH else WAIT


def _price(value):
    try:
        value = float(value) if not isinstance(value, bool) else 0
    except (TypeError, ValueError, OverflowError):
        return None
    return value if 0 < value <= 1e16 and math.isfinite(value) else None


def reference(code, name, source, stamp, prev, bid=None, ask=None, *, trade=None):
    """Keep a separate, minimal display record. Never infer a match from the last-price field."""
    prev = _price(prev)
    if not prev or not isinstance(name, str) or not 1 <= len(name.strip()) <= 32:
        return None
    result = dict(code=code, name=name.strip(), source=source, time=str(stamp), prev=prev)
    if trade is not None:
        if (
            MATCH <= stamp.time() < OPEN
            and not trade.get("suspended")
            and trade["volume"] > 0
            and trade["amount"] > 0
            and trade["price"] == trade["open"] == trade["high"] == trade["low"]
        ):
            result["matched"] = trade["price"]
    elif BIDS <= stamp.time() < MATCH and code.isdigit():
        bid = _price(bid)
        if bid and bid == _price(ask):
            result["indicative"] = bid
    return result


def visible(record, clock):
    """Recheck after network delays, idle windows, date changes and clock corrections."""
    period = stage(clock)
    if not period or not record:
        return None
    stamp = datetime.fromisoformat(record["time"])
    if stamp.date() != clock.date() or stamp > clock:
        return None
    item = record.copy()
    if period != CALL or clock - stamp > timedelta(seconds=120):
        item.pop("indicative", None)
    if period != WAIT:
        item.pop("matched", None)
    return item


def merge(dest, item, clock):
    if item := visible(item, clock):
        code = item["code"]
        old = visible(dest.get(code), clock)
        # A later unchanged reference should not erase a confirmed opening match.
        if not old or (bool(item.get("matched")), item["time"], "indicative" in item) >= (
            bool(old.get("matched")),
            old["time"],
            "indicative" in old,
        ):
            dest[code] = item


def _closes(db, codes, day):
    """Indexed lookup of only the exact last session, even across long holidays."""
    result = {}
    for offset in range(0, len(codes), 400):
        batch = codes[offset : offset + 400]
        marks = ",".join("?" for _ in batch)
        rows = db.execute(
            f"SELECT code, close, data FROM bars WHERE date=? AND finalized=1 AND code IN ({marks})",
            (day, *batch),
        )
        for code, close, raw in rows:
            try:
                bar = json.loads(raw)
            except (TypeError, ValueError, RecursionError):
                continue
            if (
                isinstance(bar, dict)
                and bar.get("date") == day
                and _price(close)
                and _price(bar.get("close")) == close
                and _price(bar.get("volume"))
            ):
                result[code] = (close, bar.get("source") or "本地日线")
    return result


class Board:
    """Owned by the Qt thread. Keep only the current library's in-memory references."""

    def __init__(self, codes):
        self.defaults = tuple(codes)
        self.codes = list(self.defaults)
        self.rows = {}
        self.day = None
        self.halted = {}
        self.closes = {}
        self.dirty = True

    def prepare(self, core, clock, codes=None):
        if self.day != clock.date():
            self.day = clock.date()
            self.rows.clear()
            with core.db.reading() as db:
                tracked = [
                    r[0]
                    for r in db.execute(
                        "SELECT code FROM positions UNION SELECT code FROM watch WHERE group_name<>'黑名单'"
                    )
                ]
            self.codes = list(dict.fromkeys([*tracked, *self.defaults]))
            self.dirty = True
        if codes is not None:
            self.codes = list(dict.fromkeys(codes))
            self.dirty = True
        self.previous = str(trading.previous_session(self.day))
        if self.dirty:
            with core.db.reading() as db:
                self.halted = trading_halts(db, self.codes, clock)
                self.closes = _closes(db, self.codes, self.previous)
            self.dirty = False

    def receive(self, rows, clock):
        if stage(clock) and clock.date() == self.day:
            for item in rows.values():
                merge(self.rows, item, clock)

    def view(self, core, clock):
        label = stage(clock)
        if core.mode != "live" or not label:
            return None
        self.prepare(core, clock)
        result = []
        for code in self.codes:
            q = core.q.get(code, {})
            item = visible(self.rows.get(code), clock) or dict(code=code, name=q.get("name", ""))
            if code in self.halted:
                item.pop("indicative", None)
                item.pop("matched", None)
                item["halt"] = self.halted[code]
            if code in self.closes:
                item["close"], item["closeSource"] = self.closes[code]
            if (
                timing.confirmed(q, clock, today=False)
                and q["time"][:10] == self.previous
                and _price(q.get("price"))
            ):
                item.update(close=q["price"], closeSource=q.get("source") or "本地收盘报价")
                item["closeTime"] = q["time"]
            result.append(item)
        return dict(
            label=label,
            previous=self.previous,
            rows=result,
            auto=bool(core.config["auto"] and trading.automatic(clock.date())),
        )


class Schedule:
    """Only mark an opening boundary when a job actually starts. Busy jobs can defer it."""

    def __init__(self, clock):
        self.reset(clock)

    def reset(self, clock):
        self.day = clock.date()
        self.current = stage(clock)
        self.attempts = 0
        self.pending = set()
        self.next_at = None
        self.active = None

    def due(self, clock):
        if clock.date() != self.day:
            self.reset(clock)
            # A suspended app can first wake after a boundary or the opening bell.
            self.current = BEFORE
        period = stage(clock)
        if period in (CALL, WAIT) and period != self.current:
            return "tick"
        if timing.phase(clock) == timing.LIVE:
            if self.current:
                return "refresh"
            if self.next_at and clock >= self.next_at and clock.hour < 12:
                return "retry"
        return ""

    def begin(self, clock, job, codes, token, *, retry=False):
        if clock.date() != self.day:
            self.reset(clock)
        period = stage(clock)
        if period or job == "refresh":
            self.current = period
        if job != "refresh" or timing.phase(clock) != timing.LIVE or clock.hour >= 12:
            return
        self.attempts = self.attempts + 1 if retry else 1
        self.pending = set(codes)
        self.active = token
        self.next_at = None

    def received(self, token, code):
        if token is self.active:
            self.pending.discard(code)

    def finish(self, token, clock):
        if token is not self.active:
            return
        self.active = None
        if (
            self.pending
            and self.attempts in (1, 2)
            and not token.is_set()
            and clock.date() == self.day
            and clock.hour < 12
        ):
            self.next_at = clock + timedelta(seconds=60 if self.attempts == 1 else 300)

    def cancel(self):
        self.active = None
        self.pending.clear()
        self.next_at = None
