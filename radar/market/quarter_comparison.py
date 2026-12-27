"""Compare cumulative reports for the same quarter without changing the selection or score."""

from collections import defaultdict
from datetime import datetime

from radar.base import timing
from radar.market import fundamentals as finance28
from radar.market import inputs as research50
from radar.market import quote_decoders
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.market import statements as statements28

KEYS = ("roe", "revenueGrowth", "profitGrowth", "cashflow", "margin", "debt")
MAX_QUERIES = 2


def _time(value):
    try:
        parsed = datetime.fromisoformat(value)
        return parsed.tzinfo is None and market50.stamp(parsed) == value
    except (TypeError, ValueError):
        return False


def _cut(p, day, now):
    if not isinstance(p, dict) or p.get("kind") != "report" or not market50.stock(p.get("code")):
        return None
    period = p.get("period")
    ann = p.get("notice")
    at = p.get("noticeAt") or ann
    observed = p.get("observed")
    if not (
        research50._day(period)
        and period[5:] in statements28.PERIOD_ENDS
        and research50._day(ann)
        and period <= ann <= day
        and isinstance(p.get("source"), str)
        and p["source"].strip()
        and _time(observed)
        and (at == ann or (_time(at) and at[:10] == ann))
        and at <= observed <= market50.stamp(now)
    ):
        return None
    evidence = dict(period=period, notice=ann, source=p["source"])
    for k in KEYS:
        if research50.number(p.get(k)):
            evidence[k] = p[k]
    evidence.update(statements28.supplement(p))
    return evidence if len(evidence) > 3 else None


def _prior(period):
    for i in (1, 2):
        yield f"{int(period[:4]) - i:04}" + period[4:]


def _local(path, wanted, t, simulated):
    if simulated:
        yield from finance28._samples()
        return
    with research50.read(path) as db:
        for c, p in wanted:
            row = db.execute(
                "SELECT data FROM finance28 WHERE code=? AND kind='report' AND period=? AND observed<=?",
                (c, p, market50.stamp(t)),
            ).fetchone()
            if row:
                r = research50.obj(row[0])
                if r.get("code") == c and r.get("period") == p:
                    yield r


def _public(missing, day, token, progress):
    batches = defaultdict(list)
    for c, p in missing:
        batches[p].append(c)
    periods = sorted(batches, key=lambda p: (len(batches[p]), p), reverse=True)[:MAX_QUERIES]
    for i, p in enumerate(periods):
        market50.check(token)
        if i and token.wait(0.65):
            raise InterruptedError
        progress(f"对照长线候选同期财报 · {p}")
        try:
            rows = research50.period_reports(sorted(batches[p]), p)
        except feeds.FeedError as exc:
            if any(x in str(exc) for x in ("HTTP 401", "HTTP 403", "HTTP 429", "HTTP 503")):
                break
            continue
        except (OSError, *quote_decoders.PARSE_ERRORS):
            continue
        market50.check(token)
        now = timing.now()
        selected = {}
        for r in rows:
            evidence = _cut(r, day, now)
            if (
                not evidence
                or r["period"] != p
                or r["source"] != "东方财富"
                or r["code"] not in batches[p]
            ):
                continue
            c = r["code"]
            if c not in selected or (r.get("noticeAt") or r["notice"]) > (
                selected[c][0].get("noticeAt") or selected[c][0]["notice"]
            ):
                selected[c] = r, evidence
        yield from selected.values()


def _summary(rows):
    def counts(k):
        values = [r[k] for r in rows if k in r]
        return dict(n=len(values), positive=sum(v > 0 for v in values))

    delta = {}
    for key in ("roe", "debt", "margin"):
        if key in rows[0] and key in rows[1]:
            delta[key] = round(rows[0][key] - rows[1][key], 2)
    return dict(
        rows=rows,
        n=sum("notice" in r for r in rows),
        delta=delta,
        profit=counts("profitGrowth"),
        cash=counts("cashflow"),
    )


def compare(path, groups, finance, t, day, simulated, online, token, progress, *, limited=False):
    """Return new cache rows. Only evidence on the already chosen long list is annotated."""
    market50.check(token)
    wanted = set()
    base = {}
    # The current period may have arrived after the opening read transaction.
    cutoff = max(t, timing.now()) if online and not simulated else t
    picks = groups["long"]["picks"]
    for pick in picks:
        c = pick["code"]
        report = finance[c]["report"]
        first = _cut(report, day, cutoff)
        if not first or report["code"] != c or first["period"] != pick["reportDay"]:
            continue
        base[c] = first
        wanted.update((c, p) for p in _prior(first["period"]))
    if not wanted:
        return []
    samples = {}
    for r in _local(path, wanted, t, simulated):
        key = (r.get("code"), r.get("period"))
        if key in wanted and (case := _cut(r, day, t)):
            samples[key] = case
    fresh = []
    if online and not simulated and not limited:
        for row, case in _public(wanted - samples.keys(), day, token, progress):
            fresh.append(row)
            samples[row["code"], row["period"]] = case
    market50.check(token)
    for pick in picks:
        c = pick["code"]
        if c in base:
            now = base[c]
            rows = [now, *(samples.get((c, p), dict(period=p)) for p in _prior(now["period"]))]
            pick["annual"] = _summary(rows)
    return fresh
