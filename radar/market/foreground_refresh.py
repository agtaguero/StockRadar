"""Refresh the foreground page separately from the full watchlist and cloud budget."""

from datetime import timedelta
from time import monotonic

from radar.base import sessions as trading
from radar.base import timing
from radar.market import data_center as center17
from radar.market.snapshots import stamp

KEY = "visibleQuoteSeconds50"
CHOICES = (0, 5, 10)


def personal_codes(core, page, codes):
    """Limit an extra list refresh to still-owned, previously quoted symbols."""
    if not codes or not core.config["auto"]:
        return []
    slots = ",".join("?" for _ in codes)
    if page == "star":
        sql = f"SELECT code FROM watch WHERE code IN ({slots}) AND group_name!='黑名单'"
    elif page == "wallet":
        sql = (
            f"SELECT code FROM positions WHERE code IN ({slots}) "
            "AND NOT EXISTS (SELECT 1 FROM watch WHERE watch.code=positions.code AND group_name='黑名单')"
        )
    else:
        raise ValueError("请选择自选或持仓页")
    eligible = {c for (c,) in core.db.connection.execute(sql, codes)}
    return [c for c in codes if c in core.q and c in eligible]


def foreground(b):
    win = getattr(b, "window", None)
    if (
        getattr(b, "sensitive", False) is True
        or getattr(getattr(win, "guard", None), "locked", False) is True
    ):
        return False
    if win is not None and hasattr(win, "isVisible") and hasattr(win, "isMinimized"):
        return win.isVisible() and not win.isMinimized()
    return True


def active(b, t):
    return (
        b.core.config["auto"]
        and foreground(b)
        and trading.automatic(t.date())
        and timing.phase(t) == timing.LIVE
    )


class Rate:
    """Do not reset service backoff or the global request floor when the user changes pages."""

    def __init__(self):
        self.seconds = 0
        self.last = None
        self.changed = True
        self.errors = 0
        self.retry = None

    def load(self, db):
        value = center17.read(db, KEY, 0)
        if type(value) is int and value in CHOICES:
            self.seconds = value

    def set(self, db, seconds):
        if type(seconds) is not int or seconds not in CHOICES:
            raise ValueError("请选择跟随设置、5 秒或 10 秒")
        center17.write(db, KEY, seconds)
        self.seconds = seconds

    def due(self, t, interval):
        if self.retry and t < self.retry:
            return False
        if self.last:
            gap = 5 if self.changed else self.seconds or interval
            # A desktop timer requested at 5 s may fire slightly early.
            if (t - self.last).total_seconds() < gap - 0.35:
                return False
        self.started(t)
        return True

    def started(self, t):
        self.last = t
        self.changed = False

    def received(self, t, success, issue=""):
        if success:
            self.retry = None
            self.errors = 0
            return
        self.errors = min(4, self.errors + 1)
        gap = 15 * (2 ** (self.errors - 1))
        if any(term in issue for term in ("限流", "HTTP 429", "HTTP 403")):
            gap = max(60, gap)
        self.retry = t + timedelta(seconds=gap)

    def badge(self, t):
        return dict(
            seconds=self.seconds, retry=stamp(self.retry) if self.retry and self.retry > t else ""
        )


class OnOpen:
    """One opt-in public data check per visited stock and tab, separate from quote streaming."""

    key = "refreshOpenColumn50"
    columns = {"trend", "report", "funds", "news", "press"}
    # Coalesce repeated visits, including a return after a manual update.
    ttl = dict(quote=30, bars=1800, company=3600, finance=1800, news=120, press=120)

    def __init__(self):
        self.enabled = False
        self.target = None
        self.pending = False
        self.automatic = False
        self.earliest = self.pause = 0
        self.recent = {}

    def load(self, db):
        self.enabled = center17.read(db, self.key, False) is True

    def set(self, db, enabled):
        if type(enabled) is not bool:
            raise ValueError("请确认是否在打开个股时更新所看栏目")
        center17.write(db, self.key, enabled)
        if self.enabled != enabled:
            self.enabled = enabled
            self.arm()

    def arm(self):
        self.pending = bool(self.enabled and self.target)
        self.earliest = monotonic() + 0.5

    def visit(self, code, column):
        target = (code, column) if code and column else None
        if target == self.target:
            return False
        self.target = target
        self.arm()
        return True

    def delay_ms(self):
        if self.pending and self.enabled:
            delay = max(self.pause, self.earliest) - monotonic()
            if delay > 0:
                return int(delay * 1000) + 1
        return 0

    def missing(self, code, parts, day):
        self.pending = False
        now = monotonic()
        return tuple(k for k in parts if self.recent.get((code, k, day), 0) <= now)

    def started(self, code, automatic):
        self.automatic = automatic
        if automatic or self.target and self.target[0] == code:
            self.pending = False
        if automatic:
            self.pause = monotonic() + 3

    def received(self, code, key, day, issue=""):
        self.recent[code, key, day] = monotonic() + (60 if issue else self.ttl.get(key, 600))
        while len(self.recent) > 1200:
            self.recent.pop(next(iter(self.recent)))
        if any(term in issue for term in ("限流", "HTTP 429", "HTTP 403")):
            self.pause = monotonic() + 60
