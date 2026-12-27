"""Cooperative warm-up for the original classic screen on very large personal libraries."""

import time
from collections import deque

THRESHOLD = 80
SLICE = 0.005
LIMIT = 48
INTERVAL_MS = 1


class Warmup:
    """Operate only on the same Qt thread as Core, never share live cursors or partial rankings."""

    def __init__(self, bridge, timer):
        self.b = bridge
        self.timer = timer
        timer.setSingleShot(True)
        timer.timeout.connect(self._advance)
        self.pending = deque()
        self.total = 0
        self.changed = 0
        self.owner = None
        self.problem = ""

    def cancel(self):
        self.timer.stop()
        self.pending.clear()
        self.total = 0
        self.changed = 0
        self.owner = None
        self.problem = ""

    def _info(self):
        return dict(total=self.total, remaining=len(self.pending), issue=self.problem)

    def prepare(self, eligible, record=False):
        core = self.b.core
        # Recording must see the complete, contemporaneous ranking. It may not borrow a partial
        # result, or silently move a close to another day after suspension or a library switch.
        if core.mode != "live" or record or len(eligible) < THRESHOLD:
            self.cancel()
            return None
        unknown = [c for c in eligible if c not in core.cache]
        if len(unknown) < THRESHOLD and not (unknown and self.pending):
            self.cancel()
            return None
        if self.owner is not core.db or not self.pending:
            self.cancel()
            self.owner = core.db
            self.changed = time.monotonic()
        self.total = len(eligible)
        self.pending = deque(unknown)
        if not self.timer.isActive():
            self.timer.start(INTERVAL_MS)
        return self._info()

    def _advance(self):
        b = self.b
        core = b.core
        if core.db is not self.owner or not b.ready or not self.pending:
            self.cancel()
            return
        if b.sensitive or getattr(getattr(b.window, "guard", None), "locked", False) is True:
            self.timer.start(1000)
            return
        try:
            start = time.monotonic()
            for _ in range(LIMIT):
                c = self.pending.popleft()
                # Re-read the current quote. Updates invalidate Core.cache in the normal way.
                if c in core.q and c in core.bars_available and c not in core.cache:
                    core.analyze(c)
                if not self.pending or time.monotonic() - start >= SLICE:
                    break
            if self.pending:
                if start - self.changed >= 0.4:
                    self.changed = start
                    b.send(scoreProgress50=self._info())
                self.timer.start(INTERVAL_MS)
                return
            self.cancel()
            # Re-evaluate eligibility, clock, blacklists, and any new invalidations before display.
            b.send(state=b.snapshot())
        except Exception:
            self.cancel()
            self.problem = "经典评分准备失败，请检查日线完整性后刷新"
            b.services.record_error(self.problem)
            b.send(scoreProgress50=self._info(), message=self.problem)
