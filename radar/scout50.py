"""Workers for the cloud desk. No application database writes or prompt expansion here."""

from statistics import median

from . import feeds, market50, model29, pilot50, research50, supplement50, timing
from .market50 import INDEX, check, dump, stock


def collect(previous, token, post):
    directory = market50.discover(previous, {}, token, lambda msg: post("progress", msg))
    if not directory["complete"] or directory["day"] != str(timing.now().date()):
        raise ValueError("无法核实今天的完整沪深清单。不会缩小为自选股或用过期清单选股")
    return directory


def sweep(directory, batch, token, post):
    frame = market50.fetch(directory, token, lambda msg: post("progress", msg))
    t = timing.now()
    check(token)
    rows, excluded = pilot50.population(frame, t)
    parts = pilot50.chunks(rows, batch)
    if not parts or len(parts) > pilot50.MAX_RESEARCH:
        raise ValueError("初选批次超出可用范围，已停止。请增大每批数量")
    stats = market50.compact(frame)
    scan = dict(
        day=frame["date"],
        listed=frame["listed"],
        quoted=stats["count"],
        valid=len(rows),
        missing=frame["listed"] - stats["count"],
        excluded=excluded,
        providers=stats["providers"],
        breadth=dict(
            up=sum(r["pct"] > 0 for r in rows),
            down=sum(r["pct"] < 0 for r in rows),
            flat=sum(r["pct"] == 0 for r in rows),
            medianPct=round(median(r["pct"] for r in rows), 3),
        ),
        parts=len(parts),
        index=0,
        seen=0,
        started=frame["started"],
        observed=frame["observed"],
        source=frame["source"],
        sent=0,
        completed="",
        attempts=0,
    )
    return frame, scan, parts


def supplement(path, codes, t, token, post):
    check(token)
    fields = research50.cloud_inputs(path, codes, t, token)
    missing = [c for c in codes if "reportDay" not in fields[c]]
    reports = research50.enrich(missing, t, token, progress=lambda m: post("progress", m))
    research50.merge_finance(fields, {c: {"report": r} for c, r in reports.items()}, t)
    check(token)
    return fields


def histories(codes, t, token, post):
    day = market50.asof(t)
    failed = 0
    for i, c in enumerate(codes):
        if token.is_set() or (i and token.wait(0.65)):
            return
        try:
            raw = feeds.fetch_history(c, 65, include_source=True)
            rows = supplement50.checked(c, raw, day, None)
        except (feeds.FeedError, OSError, ValueError):
            rows = []
        check(token)
        data = research50.chart_data(rows, day)
        if data:
            post("feature", (c, data))
            failed = 0
        else:
            failed += 1
        if failed >= 4:
            return


def quotes(codes, token, post):
    check(token)
    rows = feeds.fetch_quotes([INDEX, *sorted(set(c for c in codes if stock(c)))])
    check(token)
    return rows


def generate(auth, kind, packet, token):
    check(token)
    prompt = pilot50.SCOUT if kind == "scout" else pilot50.DECIDE
    usage = {}
    schema = pilot50.schema(auth.model, kind) if auth.provider == "openai" else None
    raw = ""
    try:
        raw = model29.generate(
            auth, prompt, dump(packet), token, json_object=True, schema=schema, usage=usage
        )
        check(token)
        return len(raw), pilot50.parse(raw, kind, packet), "", usage
    except (ValueError, RuntimeError) as exc:
        check(token)
        return len(raw), None, str(exc), usage
