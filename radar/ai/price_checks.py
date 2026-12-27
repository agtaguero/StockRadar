"""Model-selected price checks within one continuous market session. Never put orders in the book."""

from datetime import datetime, timedelta

from radar.ai import decision_inputs as pilot50
from radar.ai import decision_protocol
from radar.backtest import five_sessions as session47
from radar.base import price_rules
from radar.base import usage as usage50
from radar.market.snapshots import stamp


def register(s, decision, rows, t):
    """The normal scheduled decision remains due even when an early review is not possible."""
    s.pop("watchLevels", None)
    levels = decision.get("levels")
    if not levels:
        return ""
    if not s["config"].get("priceReview"):
        raise ValueError("本轮未授权观察价位")
    if s["rescan"]:
        return "已安排重新初选，不提前复查"
    if not s["today"]["callsLeft"] or usage50.stop(s):
        return "无剩余用量，不提前复查"
    earliest = stamp(t + timedelta(minutes=decision_protocol.FREQUENCY[0]))
    stop = min(s["decisionDue"], stamp(pilot50.session_end(t)))
    if stop <= earliest:
        return "距复查或本段交易结束不足两分钟，不提前复查"
    items = []
    for level in levels:
        row = rows[level["code"]]
        items.append(
            dict(
                code=row["code"],
                price=level["price"],
                direction=level["direction"],
                base=row["price"],
                at=row["at"],
            )
        )
    s["watchLevels"] = dict(
        number=s["serial"], start=earliest, stop=stop, items=items, checks=0, attempts=0
    )
    return f"等待观察 {len(items)} 个价位，{earliest[11:]} 至 {stop[11:]}"


def active(s, t):
    w = s.get("watchLevels")
    return bool(
        w
        and s["config"].get("priceReview")
        and s["status"] == "running"
        and not s["pending"]
        and s["today"]["callsLeft"]
        and not usage50.stop(s)
        and w["number"] == s["serial"]
        and w["start"] <= stamp(t) < w["stop"]
        and stamp(t) >= s["clock"]
        and session47.window(t) == "live"
    )


def watching(s, t):
    return {r["code"] for r in s["watchLevels"]["items"]} if active(s, t) else set()


def requested(s, t):
    return active(s, t) and bool(s["watchLevels"].get("hits"))


def _crossed(item, price):
    actual, threshold = price_rules.price_fen(price), price_rules.price_fen(item["price"])
    return bool(
        actual
        and threshold
        and (actual >= threshold if item["direction"] == "above" else actual <= threshold)
    )


def _recent(at, t, seconds):
    return 0 <= (t - datetime.fromisoformat(at)).total_seconds() <= seconds


def check(s, t, valid, conflicts):
    """Inspect already validated quotes. Use a second, strictly newer observation for confirmation."""
    if not active(s, t):
        return None
    w = s["watchLevels"]
    hits = w.pop("hits", {})
    w["checks"] += 1
    w["updated"] = stamp(t)
    if hits:
        w["attempts"] += 1
    seen = {}
    matches = []
    for i, item in enumerate(w["items"]):
        code = item["code"]
        q = valid.get(code)
        prior = hits.get(str(i))
        item["fresh"] = False
        if (code, item["at"]) in conflicts:
            item["invalid"] = True
        if item.get("invalid") or not q or q["time"] < w["start"] or not _recent(q["time"], t, 45):
            continue
        item.update(fresh=True, last=q["price"], observed=q["time"], source=q["source"])
        if not _crossed(item, q["price"]):
            continue
        reading = dict(at=q["time"], value=q["price"], source=q["source"])
        if not hits:
            seen[str(i)] = reading
        elif (
            prior
            and q["time"] > prior["at"]
            and _recent(prior["at"], t, 90)
            and (code, prior["at"]) not in conflicts
        ):
            # Keep both sources in the local audit only, outside the outbound priceTrigger.
            w.setdefault("proof", {})[code] = dict(first=prior, confirmed=reading)
            matches.append(
                dict(
                    code=code,
                    direction=item["direction"],
                    price=item["price"],
                    sample=prior["at"],
                    first=prior["value"],
                    confirmed=q["time"],
                    current=q["price"],
                )
            )
    if seen:
        w["hits"] = seen
    if matches:
        return dict(number=w["number"], matches=matches)
    return None
