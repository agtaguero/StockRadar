"""When no trading work is due, keep a wake time, never a mutable simulation book."""

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from radar.backtest import five_sessions as session47

QUOTE_INTERVAL = 45
FLOW_LEAD = 15
DIRECTORY_START = time(9, 10)


@dataclass(frozen=True)
class Wake:
    checked: datetime
    until: datetime
    period: str
    version: tuple

    def idle(self, t, version):
        return (
            version == self.version
            and self.checked <= t < self.until
            and t.date() == self.checked.date()
            and session47.window(t) == self.period
        )


def next_check(s, t, version, *, listed, last_tick):
    """Only called after a complete pass with no outstanding jobs.

    Never skip a pending order, an early price trigger, a closing opportunity or
    the start of a new session. Re-read at least once a minute even when paused.
    """
    if not version or s["pending"] or s.get("watchLevels") or t.time() >= time(15):
        return None
    period = session47.window(t)
    until = t + timedelta(minutes=1)
    if s["status"] == "running" and s["today"]["day"] == str(t.date()):
        if not listed:
            if t.time() >= DIRECTORY_START:
                return None
            until = min(until, datetime.combine(t.date(), DIRECTORY_START, t.tzinfo))
        if period == "live":
            if not last_tick or last_tick > t or session47.window(last_tick) != period:
                return None
            until = min(until, last_tick + timedelta(seconds=QUOTE_INTERVAL))
            wait = datetime.fromisoformat(s["serviceWait"]) if s.get("serviceWait") else None
            if wait and wait > t:
                until = min(until, wait)
            elif not s["today"].get("modelStop") and s["today"]["callsLeft"]:
                if not s["decisionDue"] or not s["scan"].get("completed") or s["rescan"]:
                    return None
                decision = datetime.fromisoformat(s["decisionDue"])
                if s["config"].get("liveFlow"):
                    decision -= timedelta(seconds=FLOW_LEAD)
                until = min(until, decision)
    return Wake(t, until, period, version) if t < until else None
