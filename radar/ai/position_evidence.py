"""Remember numbers from open virtual lots. Model prose and personal account records never enter here."""

from datetime import datetime

from radar.ai import fact_checks
from radar.backtest.intraday_flows import SKEW
from radar.base import price_rules
from radar.market.snapshots import asof, stamp, stock

UNITS = {
    "heldPeak": "持仓采样高点（元）",
    "heldTrough": "持仓采样低点（元）",
    "fromHeldPeakPct": "现价较持仓采样高点（%）",
}


def _when(value, end, *, day=False):
    if not isinstance(value, str):
        return False
    try:
        t = datetime.fromisoformat(value)
    except ValueError:
        return False
    return t.tzinfo is None and (value == stamp(t) or day and value == str(t.date())) and value <= end


def _positive(n):
    return type(n) is int and 0 < n < 10**14


def _range(lot, row):
    """Use only previously accepted samples of the oldest lot still held at this quote."""
    path = lot.get("path", {})
    if not isinstance(path, dict):
        return {}
    peak, trough, last = (path.get(k, {}) for k in ("high", "low", "last"))
    if not all(isinstance(item, dict) for item in (peak, trough, last)):
        return {}
    high, low, now = peak.get("price"), trough.get("price"), price_rules.price_fen(row.get("price"))
    if not (
        _positive(high)
        and _positive(low)
        and now
        and low <= now <= high
        and last.get("price") == now
        and last.get("time") == row["at"]
        and _when(lot.get("opened"), row["at"])
        and all(
            _when(pt.get("time"), row["at"]) and pt["time"] >= lot["opened"] for pt in (peak, trough)
        )
    ):
        return {}
    return dict(
        heldPeak=high / 100,
        heldPeakAt=peak["time"],
        heldTrough=low / 100,
        heldTroughAt=trough["time"],
        fromHeldPeakPct=round(100 * (now / high - 1), 3),
    )


def _matches_clock(k, when, trade):
    """Keep quote evidence tied to the purchase request, including its distinct reporting clocks."""
    key = fact_checks.DATES.get(k, "at")
    sample = trade["sample"]
    if key == "at":
        return when == sample
    if key in ("seriesDay", "valuationDay", "flowDay"):
        return when == asof(datetime.fromisoformat(sample))
    if key == "reportDay":
        return _when(when, trade["decided"], day=True) and len(when) == 10
    if not _when(when, trade["decided"]):
        return False
    if key in ("heldPeakAt", "heldTroughAt"):
        return when <= sample
    if when[:10] != sample[:10]:
        return False
    if key == "scanAt":
        return when <= sample
    if key == "liveFlowAt":
        distance = datetime.fromisoformat(when) - datetime.fromisoformat(sample)
        return abs(distance.total_seconds()) <= SKEW
    return key == "noticeAt"


def _basis(trade, units):
    values = trade.get("evidence")
    if not isinstance(values, list) or not 2 <= len(values) <= 4:
        return []
    result = {}
    for fact in values:
        if not isinstance(fact, dict):
            return []
        k, v, when = fact.get("field"), fact.get("value"), fact.get("asof")
        if (
            not isinstance(k, str)
            or k not in units
            or k in result
            or not fact_checks._number(v)
            or not _matches_clock(k, when, trade)
            or k == "price"
            and v != trade.get("proposal")
        ):
            return []
        result[k] = dict(field=k, value=v, asof=when)
        if k in fact_checks.DATES and fact_checks.DATES[k] == "reportDay":
            pub = fact.get("published")
            if not _when(pub, trade["decided"], day=True) or len(pub) != 10 or pub < when:
                return []
            result[k]["published"] = pub
    return list(result.values())


def _anchor(trades, lot, code, asof, units):
    path = lot.get("path")
    number = lot.get("decision", path.get("number") if isinstance(path, dict) else None)
    if not _positive(number) or not _positive(lot.get("qty")) or not _when(lot.get("opened"), asof):
        return None
    trade = trades.get((code, number))
    if not trade or not (
        trade.get("time") == lot["opened"]
        and _positive(trade.get("qty"))
        and trade["qty"] >= lot["qty"]
        and _positive(trade.get("price"))
        and trade["price"] == lot.get("price")
        and _when(trade.get("decided"), lot["opened"])
        and trade["decided"] < lot["opened"]
        and _when(trade.get("sample"), trade["decided"])
    ):
        return None
    if facts := _basis(trade, units):
        return dict(
            decision=number,
            opened=lot["opened"],
            remaining=lot["qty"],
            fillYuan=trade["price"] / 100,
            basis=facts,
        )
    return None


def attach(state, rows, units, now, max_age):
    """Decorate only a fresh decision copy. Never amend the book or its original evidence."""
    book = state["book"]
    if not book["holdings"]:
        return []
    trades = {
        (tr["code"], tr["decision"]): tr
        for tr in book["trades"]
        if tr.get("side") == "买入" and stock(tr.get("code")) and _positive(tr.get("decision"))
    }
    evidence = []
    for row in rows:
        code = row["code"]
        pos = book["holdings"].get(code)
        if not pos or code in state["frozen"] or not stock(code):
            continue
        lots = pos.get("lots") or [pos]
        if (
            len(evidence) >= 10
            or not isinstance(lots, list)
            or not all(isinstance(lot, dict) for lot in lots)
            or not _when(row["at"], stamp(now))
            or not 0 <= (now - datetime.fromisoformat(row["at"])).total_seconds() <= max_age
        ):
            continue
        row.update(_range(lots[0], row))
        samples = lots if len(lots) == 1 else (lots[0], lots[-1])
        anchors = [_anchor(trades, lot, code, row["at"], units) for lot in samples]
        if all(anchors):
            evidence.append(dict(code=code, lotCount=len(lots), anchors=anchors))
    return evidence


def compare(packet, units):
    """Human comparison calculated from the original, unpaginated decision packet, never today's DB."""
    if not packet.get("entryChecks") or packet.get("columns"):
        return []
    rows = {row["code"]: row for row in packet["rows"]}
    comparisons = []
    for item in packet["entryChecks"]:
        row = rows.get(item["code"])
        if row is None:
            continue
        for anchor in item["anchors"]:
            pairs = []
            for fact in anchor["basis"]:
                k = fact["field"]
                latest = row.get(k)
                if k not in units:
                    continue
                pair = dict(label=units[k], value=fact["value"], asof=fact["asof"])
                if fact.get("published"):
                    pair["published"] = fact["published"]
                if fact_checks._number(latest):
                    pair.update(current=latest, when=row.get(fact_checks.DATES.get(k, "at")))
                    if fact_checks.DATES.get(k) == "reportDay" and row.get("reportPublished"):
                        pair["publication"] = row["reportPublished"]
                pairs.append(pair)
            comparisons.append(
                dict(
                    code=row["code"],
                    name=row.get("name", ""),
                    lotCount=item["lotCount"],
                    opened=anchor["opened"],
                    remaining=anchor["remaining"],
                    fillYuan=anchor["fillYuan"],
                    decision=anchor["decision"],
                    pairs=pairs,
                    at=row["at"],
                    **{k: row[k] for k in (*UNITS, "heldPeakAt", "heldTroughAt") if k in row},
                )
            )
    return comparisons
