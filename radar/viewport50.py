"""Refresh the foreground page separately from the full watchlist and cloud budget."""

from datetime import timedelta

from . import center17, timing, trading
from .market50 import stamp

KEY = "visibleQuoteSeconds50"
CHOICES = (0, 5, 10)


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
