"""Read documented listing and trading status without requesting market data."""

import json
from collections import defaultdict
from datetime import date

STATES = ("停牌", "复牌", "退市", "上市")
_CHUNK = 400


def source_text(value):
    return value.strip()[:100] if isinstance(value, str) and value.isprintable() else ""


def event_date(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.year >= 1990 and parsed.isoformat() == value:
            return parsed
    except (TypeError, ValueError):
        pass
    return None


def events_by_code(db, codes):
    """Read only trading status events, skipping adjustment factors and dividends."""
    result = defaultdict(list)
    marks = ",".join("?" for _ in codes)

    def add(code, day, kind, source):
        if kind in STATES and event_date(day):
            result[code].append((day, kind, source_text(source)))

    for code, raw in db.execute(
        f"""SELECT code,data FROM actions17 WHERE code IN ({marks}) AND kind IN ('上市','停牌')
        UNION ALL SELECT code,data FROM adjust_online17 WHERE code IN ({marks}) AND kind='listing'""",
        (*codes, *codes),
    ):
        try:
            data = json.loads(raw)
        except (ValueError, TypeError, RecursionError):
            continue
        for r in data if isinstance(data, list) else [data]:
            if isinstance(r, dict):
                add(code, r.get("date"), r.get("kind"), r.get("source"))
                if r.get("resume"):
                    add(code, r["resume"], "复牌", r.get("source"))
    for row in db.execute(f"SELECT code,day,kind,source FROM states25 WHERE code IN ({marks})", codes):
        add(*row)
    return result


def documented(events, days):
    listed = min((d for d, k, _ in events if k == "上市"), default="")
    ordered = sorted(events, key=lambda e: e[0])
    excluded = {}
    for day in days:
        if day < listed:
            excluded[day] = "上市前"
            continue
        current = next((e for e in reversed(ordered) if e[0] <= day), None)
        if current and current[1] in ("停牌", "退市"):
            excluded[day] = " · ".join(filter(None, (current[1], current[2])))
    return excluded


def trading_halts(db, codes, clock):
    """Only report locally documented halts. Missing quotes alone prove nothing."""
    day = str(clock.date())
    result = {}
    for offset in range(0, len(codes), _CHUNK):
        for code, events in events_by_code(db, codes[offset : offset + _CHUNK]).items():
            rule = documented(events, [day]).get(day, "")
            if rule.startswith(("停牌", "退市")):
                result[code] = rule
    return result
