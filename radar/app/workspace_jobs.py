"""Read and prepare quote snapshots and compute closing reviews in cancellable jobs."""

from radar.base import timing
from radar.market import industry_groups as sector50
from radar.market import inputs as research50
from radar.market import snapshots as market50
from radar.market.snapshots import check, dump, stock
from radar.research import close_downloads as expand50
from radar.research import close_review as daily50

CACHE, WIDE, CLOSE, DETAIL, DEEP = "cache50", "wide50", "close50", "detail50", "reports50"
VIEW = "viewport50"
TRACK = "track50"
BARS = "studyBars50"
EXTRA = expand50.JOB
POOL = "checkPool50"
BULK = {WIDE, CLOSE, DEEP, BARS, EXTRA, POOL}


def _catalogue(directory, frame):
    return market50.index(directory, frame.get("quotes", {}))


def cached(path, token, post):
    with research50.read(path) as db:
        directory = market50.stored(db, "directory")
        frame = market50.stored(db, "snapshot")
    check(token)
    return (
        directory,
        frame,
        _catalogue(directory, frame),
        "",
        market50.overview(frame),
        sector50.Snapshot(directory, frame),
    )


def prepare(directory, frame, token):
    check(token)
    indexed = _catalogue(directory, frame)
    check(token)
    return (
        directory,
        frame,
        indexed,
        dump(frame),
        market50.overview(frame),
        sector50.Snapshot(directory, frame),
    )


def load(previous, local, prior, token, post, *, names_only=False):
    directory = market50.for_quotes(previous, local, token, lambda msg: post("progress", msg))
    check(token)
    if directory is not previous or not prior:
        post("listing", (directory, market50.index(directory, prior), dump(directory)))
    check(token)
    if names_only:
        return None
    frame = market50.fetch(
        directory,
        token,
        lambda msg: post("progress", msg),
        lambda phase, rows: post("previews", (phase, rows)),
    )
    return prepare(directory, frame, token)


def calculate(path, frame, cfg, simulate, online, token, post, *, expansion=None):
    t = timing.now()
    if not simulate and frame.get("phase") not in (timing.CLOSED, timing.PREVIOUS):
        with research50.read(path) as db:
            frame = market50.stored(db, "closing")
    result = daily50.calculate(
        path,
        frame,
        cfg,
        t,
        simulate,
        online,
        token,
        lambda msg: post("progress", msg),
        lambda c, rows: post("bars", (c, rows)),
    )
    if expansion and expansion["day"] == result[0]["day"]:
        result[0]["expanded"] = {k: expansion[k] for k in ("start", "end", "saved", "needed", "status")}
    return result


def latest_price(available, q):
    if not isinstance(available.get("time", ""), str):
        available = {}
    if isinstance(q.get("time"), str) and q["time"] and q["time"] >= (available.get("time") or ""):
        return q
    return available


def names(core):
    return {c: dict(name=q.get("name", "")) for c, q in core.q.items() if stock(c)}
