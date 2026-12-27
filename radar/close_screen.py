"""Freeze a complete market scan and its forward-tracking evidence together."""

import json

from radar.strategy import classic as strategy
from radar.strategy import classic_archive as archive
from radar.strategy import forward_records


def publish(core, summary, codes, *, universe, blocked, clock):
    """Publish one dated, immutable first-pass list only with confirmed coverage."""
    if (
        summary.get("status") != "complete"
        or not summary.get("listed")
        or len(codes) != summary["scored"]
    ):
        return False
    day = summary["date"]
    if any(c not in core.q or core.q[c]["time"][:10] != day or not core.analyze(c) for c in codes):
        return False
    config = {**core.config, **summary.get("config", {})}
    signals = [s for c in sorted(codes) for s in core.analyze(c)]
    ranked = strategy.candidates(signals, config)
    report = dict(
        date=day,
        total=summary["total"],
        scored=len(codes),
        minScore=config["minScore"],
        picks=[
            dict(s, price=core.q[s["code"]]["price"], name=core.q[s["code"]]["name"]) for s in ranked
        ],
    )
    con = core.db.connection
    try:
        archive.freeze(
            con,
            report,
            dict(summary, config=config),
            signals,
            core.q,
            universe=universe,
            blocked=blocked,
            on_publish=lambda: forward_records.freeze(
                con,
                day,
                "sweep",
                report["picks"],
                {k: core.q[k] for k in codes},
                dict(
                    minScore=config["minScore"],
                    growth=config["growth"],
                    tech=config["tech"],
                    version=archive.STRATEGY_VERSION,
                    blocked=sorted(blocked or []),
                ),
                core.mode,
                clock(),
            ),
        )
    except ValueError:
        # A date or scope mismatch must never create a partial report.
        return False
    if day == str(clock().date()) and core.mode == "live":
        # Re-running a day cannot silently append a different ranking to the first report.
        first = json.loads(con.execute("SELECT result FROM reports WHERE day=?", (day,)).fetchone()[0])
        for item in first["picks"]:
            signal = dict(item)
            price = signal.pop("price")
            name = signal.pop("name")
            original = core.q.get(item["code"])
            if original and original["time"][:10] == day:
                core.db.record(dict(original, price=price, name=name), signal)
    return True
