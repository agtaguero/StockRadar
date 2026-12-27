"""Workers for the cloud desk. No application database writes or prompt expansion here."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from statistics import median

from radar.ai import decision_inputs, decision_protocol, providers, transport
from radar.backtest import five_sessions
from radar.base import timing
from radar.market import announcements, flow_evidence, industry_groups, inputs, snapshots
from radar.market import quotes as feeds
from radar.market.snapshots import INDEX, check, dump, stock
from radar.research import company_profile, price_downloads, screen_inputs


def collect(previous, token, post):
    directory = snapshots.discover(previous, {}, token, lambda msg: post("progress", msg))
    if not directory["complete"] or directory["day"] != str(timing.now().date()):
        raise ValueError("无法核实今天的完整沪深清单。不会缩小为自选股或用过期清单选股")
    return directory


def _split(directory, frame, rows, batch):
    sectors = industry_groups.Snapshot(directory, frame, eligible={r["code"] for r in rows})
    for row in rows:
        if comp := sectors.comparison(row["code"]):
            row.update(industry=comp["key"], industryGap=comp["gap"])
    parts = decision_inputs.chunks(rows, batch)
    if not parts or len(parts) > screen_inputs.MAX_RESEARCH:
        raise ValueError("初选批次超出可用范围，已停止。请增大每批数量")
    return sectors, parts


def sweep(directory, batch, token, post):
    frame = snapshots.fetch(directory, token, lambda msg: post("progress", msg))
    t = timing.now()
    check(token)
    rows, excluded = decision_inputs.population(frame, t)
    sectors, parts = _split(directory, frame, rows, batch)
    stats = snapshots.compact(frame)
    scan = dict(
        day=frame["date"],
        listed=frame["listed"],
        quoted=stats["count"],
        valid=len(rows),
        missing=frame["listed"] - stats["count"],
        excluded=excluded,
        providers=stats["providers"],
        checkup=stats.get("checkup", {}),
        breadth=dict(
            up=sum(r["pct"] > 0 for r in rows),
            down=sum(r["pct"] < 0 for r in rows),
            flat=sum(r["pct"] == 0 for r in rows),
            medianPct=round(median(r["pct"] for r in rows), 3),
        ),
        parts=len(parts),
        distribution=decision_inputs.distribution(parts),
        industries=sectors.summary,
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


def check_batch(batch):
    lo, hi = decision_inputs.BOUNDS["batch"]
    if type(batch) is not int or not lo <= batch <= hi:
        raise ValueError(f"每批数量须为 {lo} 至 {hi} 之间的整数")
    return batch


def check_pool(previous, batch, token, post):
    """A fresh, public-only diagnostic. Return counts, never quotes, parts or model input."""
    check_batch(batch)
    started = timing.now()
    if timing.phase(started) == timing.NOON:
        raise ValueError("午间休市，13:00 后可重新核对盘中范围")
    if timing.phase(started) == timing.LIVE and five_sessions.window(started) != "live":
        raise ValueError("已离开模型判断时段，请在下午开盘或收盘后检查")
    check(token)
    directory = snapshots.for_quotes(previous, {}, token, lambda msg: post("progress", msg))
    if snapshots.phase_key(started) != snapshots.phase_key(timing.now()):
        raise ValueError("清单核对跨越交易时段，请重新检查股票池")
    day = str(started.date())
    if not directory.get("complete") or directory.get("day") not in (
        day,
        snapshots.asof(started) if timing.phase(started) == timing.PREVIOUS else day,
    ):
        raise ValueError("没能核实匹配交易日的完整清单，检查未使用自选或本地子集")
    frame = snapshots.fetch(directory, token, lambda msg: post("progress", msg))
    t = timing.now()
    check(token)
    if (
        not frame.get("complete")
        or frame["listed"] != len(directory["names"])
        or frame["listed"] < snapshots.MIN_LIST
        or frame["date"] != directory["day"]
        or (frame["phase"] != timing.PREVIOUS and frame["date"] != str(t.date()))
        or snapshots.phase_key(started) != snapshots.phase_key(t)
        or timing.phase(t) != frame.get("phase")
    ):
        raise ValueError("清单或时段已变化，请重新检查股票池")
    live = frame["phase"] == timing.LIVE
    if live:
        day = frame["date"]
        rows, excluded = decision_inputs.live_sample(frame, t)
    elif frame["phase"] in (timing.PREVIOUS, timing.CLOSED):
        day = snapshots.asof(t)
        # When checking at the weekend the clock still has to match Friday's close.
        cutoff = min(t, datetime.fromisoformat(day + " 23:59:59"))
        rows, excluded = decision_inputs.eligible(frame, cutoff, "close")
    else:
        raise ValueError("请在连续交易时段或收盘后检查")
    check(token)
    stats = snapshots.compact(frame)
    count = len(rows)
    if stats["count"] != count + sum(excluded.values()) or stats["count"] > frame["listed"]:
        raise ValueError("报价和清单数量不符，未估算初选范围")
    enough = count >= frame["listed"] * 0.80
    parts = 0
    if enough:
        post("progress", "按正式初选规则核对分批数量")
        _, groups = _split(directory, frame, rows, batch)
        parts = len(groups)
    check(token)
    return dict(
        checked=snapshots.stamp(t),
        day=day,
        live=live,
        source=frame["source"],
        directoryDay=frame["date"],
        providers=stats["providers"],
        listed=frame["listed"],
        quoted=stats["count"],
        missing=frame["listed"] - stats["count"],
        noTrades=stats["zeroVolume"],
        excluded=excluded,
        valid=count,
        enough=enough,
        strict=enough and count >= snapshots.MIN_LIST,
        batch=batch,
        parts=parts,
    )


def supplement(path, codes, t, token, post):
    check(token)
    fields = inputs.cloud_inputs(path, codes, t, token)
    missing = [c for c in codes if "reportDay" not in fields[c]]
    reports = inputs.enrich(missing, t, token, progress=lambda m: post("progress", m))
    inputs.merge_finance(fields, {c: {"report": r} for c, r in reports.items()}, t)
    check(token)
    return fields


def merge_features(row, incoming):
    """Treat each history as one coherent window. A lagging response cannot shift the cutoff."""
    when = incoming.get("noticeAt")
    if when and when > row.get("noticeAt", ""):
        for key in ("noticeAt", "notices7", "caution7", "earnings7"):
            row.pop(key, None)
            if key in incoming:
                row[key] = incoming[key]
    # Keep contradictory public records out of later cache merges in the same scan.
    blocked = incoming.get("blockedFlow")
    if blocked and blocked >= max(row.get("flowDay", ""), row.get("blockedFlow", "")):
        row.pop("flowDay", None)
        row.pop("flowWan", None)
        row["blockedFlow"] = blocked
    when = incoming.get("flowDay")
    if (
        when
        and inputs.number(incoming.get("flowWan"))
        and when >= row.get("flowDay", "")
        and when > row.get("blockedFlow", "")
    ):
        if when == row.get("flowDay") and incoming["flowWan"] != row.get("flowWan"):
            row.pop("flowDay", None)
            row.pop("flowWan", None)
            row["blockedFlow"] = when
        else:
            row.update(flowDay=when, flowWan=incoming["flowWan"])
    day = incoming.get("seriesDay")
    if not day or day < row.get("seriesDay", "") or row.get("blockedDay", "") >= day:
        return
    same = day == row.get("seriesDay")
    conflict = incoming.get("blockedDay") == day or (
        same
        and any(
            row[k] != incoming[k]
            for k in ("seriesClose", *decision_inputs.SERIES)
            if k in row and k in incoming
        )
    )
    if not conflict and same and row.get("depth", 0) > incoming.get("depth", 0):
        return
    for key in ("seriesDay", "seriesClose", "depth", *decision_inputs.SERIES):
        row.pop(key, None)
        if not conflict and key in incoming:
            row[key] = incoming[key]
    if conflict:
        row["seriesDay"] = row["blockedDay"] = day


def prepare(path, codes, t, token, post, disabled, flow_limit=flow_evidence.MAX_PUBLIC):
    """While the model works through later batches, gather bounded public inputs for early picks."""
    day = snapshots.asof(t)
    missing = []
    articles = []
    funds = []
    with inputs.read(path) as db:
        public = inputs.flows(db, codes, day, public=True)
        for c in codes:
            check(token)
            fields = inputs.chart_data(inputs.history(db, c, day, public=True), day)
            evidence = flow_evidence.evidence(public.get(c), c, day)
            if evidence:
                fields.update(evidence)
            elif len(funds) < flow_limit:
                funds.append(c)
            if "pct20" not in fields:
                missing.append(c)
            cached = announcements.summarize(snapshots.stored(db, "news:" + c), c, t)
            if not cached:
                articles.append(c)
            post("feature", (c, dict(fields, **cached)))
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="sr-watch") as pool:
        futures = {}
        if missing and "bars" not in disabled:
            futures["bars"] = pool.submit(histories, missing, t, token, post)
        if articles and "news" not in disabled:
            futures["news"] = pool.submit(notices, articles, token, post)
        if funds and "funds" not in disabled:
            futures["funds"] = pool.submit(flow_evidence.previous, funds, day, token, post)
        return [kind for kind, work in futures.items() if work.result() is False]


def notices(codes, token, post):
    failed = 0
    for i, c in enumerate(codes):
        if token.is_set() or (i and token.wait(1.4)):
            return
        try:
            public = company_profile.announcements(c)
            summary = announcements.summarize(public, c, timing.now())
        except (feeds.FeedError, OSError, TypeError, ValueError, KeyError, IndexError, AttributeError):
            failed += 1
        else:
            check(token)
            if summary:
                post("feature", (c, summary))
                post("notice", (c, public))
            failed = 0
        if failed >= 3:
            return False
    return True


def histories(codes, t, token, post):
    day = snapshots.asof(t)
    failed = 0
    for i, c in enumerate(codes):
        if token.is_set() or (i and token.wait(0.65)):
            return
        try:
            raw = feeds.fetch_history(c, 65, include_source=True)
            rows = price_downloads.checked(c, raw, day, None)
        except (feeds.FeedError, OSError, ValueError):
            rows = []
        check(token)
        data = inputs.chart_data(rows, day)
        if data:
            post("feature", (c, data))
            failed = 0
        else:
            failed += 1
        if failed >= 4:
            return False
    return True


class _Ticks(list):
    """Forward disputed timestamps for existing orders even if the new price is clean."""

    def __init__(self):
        super().__init__()
        self.disputed = set()


def quotes(codes, token, post, *, decision=False):
    check(token)
    requested = sorted({c for c in codes if stock(c)})
    if INDEX in codes:
        requested.insert(0, INDEX)
    # Both providers already include the levels. Do not add a second network request.
    books = frozenset(c for c in requested if c != INDEX) if decision else None
    ticks = _Ticks()
    rows = feeds.fetch_quotes(requested, book=books, conflicts=ticks.disputed, cancel=token)
    check(token)
    ticks.extend(r for r in rows if isinstance(r, dict) and r.get("code") in requested)
    return ticks


class Dispatch:
    """Placing a new request and receiving an already sent one have distinct time limits."""

    def __init__(self, token, start):
        self.token = token
        self.start = start
        self.until = decision_inputs.session_end(start)

    def is_set(self):
        return self.token.is_set()

    def can_send(self):
        return self.start <= timing.now() < self.until and not self.is_set()


@dataclass(frozen=True, slots=True)
class Reply:
    size: int
    answer: dict | None
    error: str
    usage: dict
    status: int = 0
    retry_after: int = 0


def generate(auth, kind, packet, token, *, limit=2048):
    check(token)
    levels = packet.get("priceReview") is True
    rebalance = packet.get("rebalance") is True
    prompt = decision_protocol.prompt(kind, levels=levels, rebalance=rebalance)
    usage = {}
    schema = (
        decision_protocol.schema(
            auth.model,
            kind,
            empty_review=packet.get("emptyReview") is True,
            levels=levels,
            rebalance=rebalance,
        )
        if auth.provider in ("openai", "chatgpt")
        else None
    )
    raw = ""
    try:
        raw = providers.generate(
            auth,
            prompt,
            dump(packet),
            token,
            json_object=True,
            schema=schema,
            usage=usage,
            stage=kind,
            limit=limit,
        )
        check(token)
        return Reply(len(raw), decision_protocol.parse(raw, kind, packet), "", usage)
    except transport.ServiceError as exc:
        check(token)
        return Reply(0, None, str(exc), usage, exc.status, exc.delay)
    except (ValueError, RuntimeError) as exc:
        check(token)
        return Reply(len(raw), None, str(exc), usage)
