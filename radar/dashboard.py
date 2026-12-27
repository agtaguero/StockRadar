"""Build the current home and detail views without changing quote or bar ownership."""

from radar.base.quote_fields import tick_bar
from radar.base.symbols import INDICES
from radar.base.timing import DEMO, PREVIOUS, STALE, UNDATED, confirmed, phase, quality
from radar.market.sector_rotation import classify
from radar.portfolio import workspace as cockpit35
from radar.strategy import classic as strategy
from radar.strategy import classic_archive as archive
from radar.strategy import forward_records
from radar.strategy import multi_strategy as multi15
from radar.strategy import subscriptions as watch18


def quote_labels(quotes, clock, mode):
    # Many CSV closes and live batches share one timestamp. Only the stamp and a positive
    # volume affect quality. Never reuse a label across clock samples.
    lookup = {}
    labels = {}
    for code, q in quotes.items():
        when = q.get("time")
        if not isinstance(when, str):
            labels[code] = quality(q, clock, mode)
            continue
        k = (when, (q.get("volume") or 0) > 0)
        if k not in lookup:
            lookup[k] = quality(q, clock, mode)
        labels[code] = lookup[k]
    return labels


def detail(core, code, clock):

    q = core.q[code]
    market = core.market_info if core.market_info.get("day") == q["time"][:10] else None
    industry, themes = classify(code, q["name"], q.get("sector", ""), market)
    bars = list(core.bars(code))
    if q["time"] and q.get("volume", 0) > 0 and q.get("low", 0) > 0:
        bar = tick_bar(q)
        if bars and bars[-1]["date"] == bar["date"]:
            bars[-1] = bar
        elif bars and bars[-1]["date"] < bar["date"]:
            bars.append(bar)
    return dict(
        quote=dict(q, quality=quality(q, clock(), core.mode)),
        industry=industry,
        themes=themes,
        bars=bars,
        intraday=core.intra.get(code, []),
        signals=core.analyze(code),
    )


def _classic(core, codes, *, reuse):
    """Only reuse projections derived from the exact cached analysis and its close date."""
    threshold = core.config["minScore"]
    if reuse and core._ranking:
        previous, score, result = core._ranking
        if (
            score == threshold
            and previous == codes
            and all(
                core.cache.get(c) is core._ratings[c][0]
                and core.q[c]["time"][:10] == core._ratings[c][1]
                for c in codes
            )
        ):
            return result
    entries = {}
    latest = ""
    visible = []
    for c in codes:
        group = core.analyze(c)
        day = core.q[c]["time"][:10]
        if group and day > latest:
            latest = day
        old = core._ratings.get(c) if reuse else None
        brief = (
            old[2]
            if old and old[0] is group
            else [
                {k: s[k] for k in ("code", "score", "style", "strategy", "status", "risk")}
                for s in group
            ]
        )
        entries[c] = (group, day, brief)
        visible.extend(brief)
    picks = strategy.candidates(
        [s for group, day, _ in entries.values() if day == latest for s in group], core.config
    )
    result = visible, latest, picks
    if reuse:
        core._ranking = (codes, threshold, result)
        core._ratings = entries
    return result


def state(core, record, *, prepare, clock):

    cfg = core.config
    data = core.db.snapshot()
    t = clock()
    evidence = core.lifecycle.evidence([a["id"] for a in data["alerts"]])
    for a in data["alerts"]:
        if a["id"] in evidence:
            a["evidence"] = evidence[a["id"]]
    data["subscriptions"] = core.lifecycle.subscriptions()
    data["multiWatch"] = watch18.listing(core)
    data["strategyNames"] = multi15.STRATEGIES
    labels = quote_labels(core.q, t, core.mode)
    eligible = {c for c, label in labels.items() if label not in (STALE, UNDATED)}
    if phase(t) == PREVIOUS and core.mode == "live":
        newest = max((core.q[c]["time"][:10] for c in eligible), default="")
        for c in list(eligible):
            if core.q[c]["time"][:10] != newest:
                eligible.discard(c)
                labels[c] = STALE
    excluded = {w["code"] for w in data["watch"] if w["group"] == "黑名单"}
    ranked = []
    for c in sorted(core.bars_available):
        if (
            c not in eligible
            or c in excluded
            or c in INDICES
            or (c.startswith("30") and not cfg["growth"])
            or (c.startswith("68") and not cfg["tech"])
        ):
            continue
        ranked.append(c)
    progress = prepare(ranked, record) if prepare else None
    if progress:
        signals, latest, picks = [], "", []
    else:
        signals, latest, picks = _classic(
            core, ranked, reuse=bool(prepare and not record and len(ranked) >= 500)
        )
    if record and not progress and not core.scan_busy:
        if core.mode == "live" and t.hour >= 15 and latest == str(t.date()):
            with core.db.connection:
                forward_records.freeze(
                    core.db.connection,
                    latest,
                    "daily",
                    picks,
                    {k: core.q[k] for k in eligible},
                    dict(
                        minScore=cfg["minScore"],
                        growth=cfg["growth"],
                        tech=cfg["tech"],
                        blocked=sorted(excluded),
                        version=archive.STRATEGY_VERSION,
                    ),
                    core.mode,
                    t,
                )
        for s in picks:
            q = core.q[s["code"]]
            if (
                q["source"] != "本地 CSV"
                and (core.mode == "demo" or confirmed(q, t))
                and "15:00:00" <= q["time"][11:]
                and (
                    core.mode == "demo"
                    or (q["time"][:10] == clock().strftime("%Y-%m-%d") and clock().hour >= 15)
                )
            ):
                core.db.record(q, s)
        data["records"] = core.db.snapshot()["records"]
    # Do not load additional histories on the GUI thread for a miniature chart.
    # Only the first watch rows need samples, and only from the in-memory cache.
    mini = {}
    for w in data["watch"]:
        if w["group"] == "黑名单":
            continue
        c = w["code"]
        ticks = core.intra.get(c, ())
        series = ticks if ticks else core.history.get(c, ())
        mini[c] = dict(
            period="分时采样" if ticks else "日线采样",
            line=[v["price" if ticks else "close"] for v in series[-30:]],
        )
        if len(mini) == 7:
            break
    index = []
    for c in INDICES:
        if c in core.q:
            prices = [b["price"] for b in core.intra.get(c, [])]
            index.append(
                dict(
                    **core.q[c],
                    line=prices or [b["close"] for b in core.bars(c)[-30:]],
                    period="分时" if prices else "日线",
                )
            )
    return dict(
        **data,
        scoreStatus=progress,
        config=cfg,
        preferences35=cockpit35.preferences(core.db.connection),
        watchLines51=mini,
        mode=core.mode,
        quotes=[dict(q, quality=labels[c]) for c, q in core.q.items()],
        phase=DEMO if core.mode == "demo" else phase(t),
        stale=sum(labels[c] in (STALE, UNDATED) for c in core.q if c not in INDICES),
        report=core.last_report(),
        indices=index,
        picks=picks,
        signals=signals,
        status=core.status,
        latest=latest,
        path=str(core.home),
        time=clock().isoformat(" ", timespec="seconds"),
    )
