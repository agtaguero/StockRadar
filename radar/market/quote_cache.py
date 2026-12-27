"""Shared quote and bar storage for interactive and background connections."""

from radar.base import name_initials as initials50
from radar.base.quote_fields import SECTORS
from radar.market.store import advances


class QuoteCache:
    """Update the owning connection's caches only after a successful write."""

    def save_bars(self, code, bars, *, source=None):
        if bars:
            self.db.save_bars(code, bars, source=source)
            self.revision15 += 1
            self.history.pop(code, None)
            self.cache.pop(code, None)
            self.bars_available.add(code)

    def bars(self, code):
        if code in self.history:
            return self.history[code]
        return self.db.bars(code)

    def merge_quotes(self, quotes, t, *, observe=None):
        selected = []
        candidates = []
        for q in quotes:
            code = q["code"]
            if q.get("time") and q["time"] > t.isoformat(" ", timespec="seconds"):
                continue
            seen = self.q.get(code, {})
            if seen.get("time") and q["time"] < seen["time"]:
                continue
            if not q.get("sector"):
                q["sector"] = seen.get("sector") or SECTORS.get(code, "")
            if not q.get("initials"):
                if q["name"] == seen.get("name") and seen.get("initials"):
                    q["initials"] = seen["initials"]
                else:
                    q["initials"] = initials50.letters(q["name"])
            candidates.append(q)
        for q in self.db.save_quotes(candidates) if candidates else []:
            code = q["code"]
            if not advances(q, self.q.get(code)):
                continue
            self.q[code] = q
            self.cache.pop(code, None)
            selected.append(q)
            if observe is not None:
                observe(q)
        if selected:
            self.revision15 += 1
        return selected
