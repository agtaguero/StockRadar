"""Bounded per-library counters for time spent in synchronous SQLite writes.

This is wall time, including SQL execution and I/O. It bounds, but does not
identify, lock time. The driver owns transaction handling and busy timeouts.
Never trace statements, retain arguments, or persist diagnostics here.
"""

import re
import sys
from functools import lru_cache
from threading import Lock
from time import perf_counter_ns as _now

from radar.base.data_access import WRITE_FRAMES
from radar.base.launch_paths import APP_ROOT, LAYERS, PACKAGE

_SITES = 12
_MS = 1_000_000


def _site():
    try:
        frame = sys._getframe(1)
    except (AttributeError, RuntimeError, ValueError):
        return "other:0"
    # Frozen files carry relative code locations even when __file__ is absolute.
    while frame and (
        frame.f_code.co_filename == _site.__code__.co_filename or frame.f_code in WRITE_FRAMES
    ):
        frame = frame.f_back
    if frame:
        source = APP_ROOT / frame.f_code.co_filename
        folder = source.parent
        known = folder == PACKAGE or (folder.parent == PACKAGE and folder.name in LAYERS)
        if (
            known and re.fullmatch("[a-z][a-z0-9_]*[.]py", source.name)
        ) or source == APP_ROOT / "main.py":
            return f"{source.name}:{frame.f_lineno}"
    return "other:0"


class Writes:
    def __init__(self):
        self._lock = Lock()
        self._calls = self._frame = self._slow = self._errors = self._longest = 0
        self._sites = {}

    def add(self, elapsed, busy, location):
        with self._lock:
            self._calls += 1
            self._longest = max(self._longest, elapsed)
            self._frame += elapsed > 16 * _MS
            self._slow += elapsed > 200 * _MS
            self._errors += busy
            if elapsed <= 16 * _MS and not busy:
                return
            site = location()
            self._sites[site] = max(elapsed, self._sites.get(site, 0))
            if len(self._sites) > _SITES:
                del self._sites[min(self._sites, key=self._sites.get)]

    def read(self):
        with self._lock:
            return dict(
                calls=self._calls,
                over16=self._frame,
                over200=self._slow,
                busyErrors=self._errors,
                maxMs=round(self._longest / _MS, 2),
                slow=[
                    dict(site=k, maxMs=round(v / _MS, 2))
                    for k, v in sorted(self._sites.items(), key=lambda item: -item[1])
                ],
            )


def snapshot(db):
    return db.write_waits66.read()


@lru_cache(maxsize=2)
def factory(base):
    """Keep native sqlite3/SQLCipher connections, return values, and context managers."""

    class Measured(base):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.write_waits66 = Writes()
            self._measuring66 = False

        def _measure66(self, method, *args, **kwargs):
            # SQLCipher calls self.commit() from __exit__, while sqlite3 can
            # commit in C. Count that wait exactly once on either driver.
            if self._measuring66:
                return method(*args, **kwargs)
            start = _now()
            self._measuring66 = True
            busy = False
            try:
                return method(*args, **kwargs)
            except Exception as exc:
                # SQLITE_BUSY / SQLITE_LOCKED, including extended result codes.
                code = getattr(exc, "sqlite_errorcode", None)
                busy = isinstance(code, int) and (code & 255) in (5, 6)
                raise
            finally:
                self._measuring66 = False
                self.write_waits66.add(_now() - start, busy, _site)

        def execute(self, sql, /, *args, **kwargs):
            if not isinstance(sql, str) or sql.lstrip()[:8].upper().startswith(
                ("SELECT", "PRAGMA", "EXPLAIN")
            ):
                return super().execute(sql, *args, **kwargs)
            return self._measure66(super().execute, sql, *args, **kwargs)

        def executemany(self, *args, **kwargs):
            return self._measure66(super().executemany, *args, **kwargs)

        def executescript(self, *args, **kwargs):
            return self._measure66(super().executescript, *args, **kwargs)

        def commit(self):
            if not self.in_transaction:
                return super().commit()
            return self._measure66(super().commit)

        def __exit__(self, *args):
            if not self.in_transaction:
                return super().__exit__(*args)
            return self._measure66(super().__exit__, *args)

    return Measured
