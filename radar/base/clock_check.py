"""Estimate this computer's clock error from HTTPS response dates. Never changes a business time."""

import sys
import threading
import time
from email.utils import parsedate_to_datetime

SLOW = 5
FAST = 30
HOLD = 5
_WINDOW = 1800
_SPAN = 5
_lock = threading.Lock()
_hosts = {}


def _steady():
    """Include suspend, otherwise every resume would look like a clock running fast."""
    if sys.platform == "linux":
        return time.clock_gettime(time.CLOCK_BOOTTIME)
    return time.monotonic()


def begin():
    return _steady()


def observe(host, headers, started):
    """Keep the bounds of one server date relative to the steady clock.

    The date has whole seconds and was produced between sending and receiving. Storing
    it against the steady clock lets a corrected system clock clear the notice at once.
    """
    try:
        if headers is None or str(headers.get("Age") or "0").strip() != "0":
            return  # A cached reply repeats an old date.
        parsed = parsedate_to_datetime(headers.get("Date"))
        if parsed.tzinfo is None:
            return
        server = parsed.timestamp()
    except (AttributeError, TypeError, ValueError, OverflowError, IndexError):
        return
    ended = _steady()
    if not 0 <= ended - started <= _SPAN:
        return
    with _lock:
        _hosts[host] = (ended, server - ended, server + 1 - started)
        if len(_hosts) > 16:
            _hosts.pop(min(_hosts, key=lambda key: _hosts[key][0]))


def reset():
    with _lock:
        _hosts.clear()


def offset():
    """Seconds to add to the local clock. None if unknown, zero inside the tolerance.

    One wrong server must not raise a notice, so two hosts have to agree on the direction.
    Report the smaller of their errors.
    """
    steady = _steady()
    drift = steady - time.time()
    with _lock:
        rows = [
            (low + drift, high + drift) for at, low, high in _hosts.values() if steady - at <= _WINDOW
        ]
    if not rows:
        return None
    slow = sorted((low for low, _ in rows if low >= SLOW), reverse=True)
    fast = sorted(high for _, high in rows if high <= -FAST)
    if len(slow) >= 2:
        return round(slow[1])
    if len(fast) >= 2:
        return round(fast[1])
    return 0


def _length(seconds):
    if seconds < 120:
        return f"{seconds} 秒"
    if seconds < 7200:
        return f"{seconds // 60} 分钟"
    return f"{seconds // 3600} 小时"


def notice():
    value = offset()
    if not value:
        return {}
    size = _length(abs(value))
    if value > 0:
        return dict(
            label=f"本机时间约慢 {size}",
            text="本机时间落后于行情服务器。为避免误用未来数据，部分新报价会被跳过，开盘和收盘任务也会推迟。",
        )
    return dict(
        label=f"本机时间约快 {size}",
        text="本机时间超前于行情服务器。新报价可能被当成过期，开盘和收盘任务也会提前。",
    )


def settle(stamps, now, cancel=None):
    """Wait out a short lead so a valid tick is used after, never before, the local clock reaches it."""
    clock = now()
    ahead = [s for s in ((stamp - clock).total_seconds() for stamp in stamps) if 0 < s <= HOLD]
    if not ahead:
        return
    pause = max(ahead) + 0.05
    if cancel is None:
        time.sleep(pause)
    elif cancel.wait(pause):
        raise InterruptedError("行情请求已停止")
