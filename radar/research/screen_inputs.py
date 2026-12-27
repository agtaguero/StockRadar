"""Columns and sampling limits shared by live screens and historical comparisons."""

from radar.market import snapshots as market50

BATCH_SIZE = (200, 800)
BASE = ("price", "pct", "openPct", "rangePct", "location", "amountYi", "turnoverPct", "peHint", "pbHint")
COLUMNS = ("code", "name", "at", *BASE)
EXTENDED_COLUMNS = (*COLUMNS, "industry", "industryGap")
SHORTLIST = 5
MAX_RESEARCH = 72
STALE_SECONDS = 120


def features(q):
    hi, lo = q["high"], q["low"]
    return dict(
        price=q["price"],
        pct=market50.pct(q),
        openPct=round((q["open"] / q["prev"] - 1) * 100, 2),
        rangePct=round((hi - lo) / q["prev"] * 100, 2),
        location=round((q["price"] - lo) / (hi - lo) * 100, 1) if hi != lo else None,
        amountYi=round(q["amount"] / 1e8, 4),
        **{k: q.get(k) for k in ("turnoverPct", "peHint", "pbHint")},
    )
