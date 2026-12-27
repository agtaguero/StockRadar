"""China exchange wall-clock policy. Local clocks never turn an old tick into a live tick."""

import time
from datetime import date, datetime, timedelta, timezone

from radar.base.sessions import is_session, previous_session

CST = timezone(timedelta(hours=8))
LIVE = "盘中"
NOON = "午间快照"
CLOSED = "收盘快照"
PREVIOUS = "上次收盘"
DEMO = "模拟收盘"
STALE = "已过期"
UNDATED = "日期未知"


def market_date(value):
    try:
        day = date.fromisoformat(value)
        if str(day) == value and day.year >= 1990:
            return value
    except (TypeError, ValueError):
        pass
    raise ValueError("日期须为 YYYY-MM-DD")


def preview_window(seconds):
    """Bound a single-use consent on both awake time and real elapsed time."""
    return (time.monotonic(), time.time(), seconds)


def preview_expired(window):
    # CLOCK_MONOTONIC on Linux can stop while the machine is suspended.
    # Also fail closed if a large clock rollback makes elapsed time ambiguous.
    if not isinstance(window, tuple) or len(window) != 3:
        return True
    started, wall, ttl = window
    return not (0 <= time.monotonic() - started < ttl and -5 <= time.time() - wall < ttl)


def now():
    return datetime.now(CST).replace(tzinfo=None)


def phase(t):
    hm = (t.hour, t.minute)
    if not is_session(t.date()) or hm < (9, 30):
        return PREVIOUS
    if hm < (11, 31) or (13, 0) <= hm < (15, 0):
        return LIVE
    if hm < (13, 0):
        return NOON
    return CLOSED


def session(t):
    return phase(t) == LIVE or (is_session(t.date()) and (t.hour, t.minute) == (15, 0))


def fresh(q, clock):
    try:
        tick = datetime.fromisoformat(q["time"])
        return session(tick) and session(clock) and 0 <= (clock - tick).total_seconds() <= 120
    except (TypeError, KeyError, ValueError):
        return False


def confirmed(q, t, *, today=True):
    try:
        tick = datetime.fromisoformat(q["time"])
        return (
            tick <= t
            and tick.hour >= 15
            and is_session(tick.date())
            and (not today or tick.date() == t.date())
            and q.get("volume", 0) > 0
        )
    except (KeyError, ValueError, TypeError):
        return False


def quality(q, t, mode):
    if mode == "demo":
        return DEMO
    if not q.get("time"):
        return UNDATED
    period = phase(t)
    if period == LIVE:
        return LIVE if fresh(q, t) and q.get("volume", 0) > 0 else STALE
    if period == NOON:
        anchor = t.replace(hour=11, minute=30, second=59, microsecond=0)
        return NOON if fresh(q, anchor) else STALE
    if period == CLOSED:
        return CLOSED if confirmed(q, t) else STALE
    # Long holidays can put the actual previous close more than ten days back.
    if confirmed(q, t, today=False):
        if datetime.fromisoformat(q["time"]).date() == previous_session(t.date()):
            return PREVIOUS
    return STALE


def finalize_series(rows, q, t):
    """A fetched live last daily bar needs a matching dated closing quote.
    Fetches spanning the closing bell can contain yesterday or a partial bar.
    """
    today = t.date().isoformat()
    result = []
    for b in rows:
        if b["date"] > today or not is_session(date.fromisoformat(b["date"])):
            continue
        complete = b["date"] < today or (confirmed(q, t) and abs(q["price"] - b["close"]) < 0.0001)
        result.append(dict(b, finalized=complete))
    return result


class CloseSchedule:
    """Retry missing symbols only, once after a minute and once after five more."""

    delays = (60, 300)

    def __init__(self):
        self.clear()

    def clear(self):
        self.day = ""
        self.attempts = 0
        self.pending = set()
        self.next_at = None
        self.complete = False

    def due(self, t):
        if phase(t) != CLOSED:
            return False
        return self.day != str(t.date()) or (
            not self.complete and self.next_at is not None and t >= self.next_at
        )

    def begin(self, t, codes):
        if self.day != str(t.date()) or self.complete or self.attempts > len(self.delays):
            self.clear()
        self.day = str(t.date())
        self.complete = False
        self.attempts += 1
        self.pending = set(codes)
        self.next_at = None

    def received(self, code):
        self.pending.discard(code)

    def finish(self, t):
        self.complete = not self.pending and self.day == str(t.date())
        if not self.complete and 1 <= self.attempts <= len(self.delays):
            self.next_at = t + timedelta(seconds=self.delays[self.attempts - 1])
        else:
            self.next_at = None

    def summary(self):
        return dict(
            day=self.day,
            attempts=self.attempts,
            complete=self.complete,
            missing=sorted(self.pending),
            next=self.next_at.strftime("%H:%M:%S") if self.next_at else "",
        )
