"""Ordered feature setup on the caller's existing initialization transaction."""

from radar.ai import (
    audit,
    experiment_replay,
    historical_trials,
    model_comparison,
    providers,
    quant_controller,
    research_chat,
)
from radar.app import intraday_monitor
from radar.backtest import (
    daily,
    daily_account,
    event_study,
    historical_universe,
    joint,
    minute,
    run_history,
    strategy_grid,
    validation,
    walk_forward,
)
from radar.base.preferences import POOLS
from radar.base.symbols import INDICES
from radar.market import (
    capital_flows,
    chart_adjustments,
    corporate_actions,
    data_center,
    dataset,
    demo,
    etfs_and_bse,
    event_review,
    fundamentals,
    history_versions,
    minute_archive,
    security_status,
    snapshots,
    universe_versions,
    watchlist_refresh,
)
from radar.portfolio import account, blind_replay, event_calendar, journal, plans, workspace
from radar.research import close_review, review_archive
from radar.strategy import classic as strategy
from radar.strategy import (
    classic_archive,
    formulas,
    forward_records,
    ranking_archive,
    rules,
    session_factors,
    strategy_alerts,
    strategy_drafts,
    versions,
)
from radar.workers import collector, monitor_worker

# Keep module references so each setup uses the implementation active at startup.
_FEATURES = (
    classic_archive,
    session_factors,
    ranking_archive,
    daily,
    daily_account,
    data_center,
    chart_adjustments,
    intraday_monitor,
    plans,
    review_archive,
    journal,
    validation,
    rules,
    event_study,
    blind_replay,
    research_chat,
    audit,
    model_comparison,
    close_review,
    experiment_replay,
    event_review,
    historical_trials,
    fundamentals,
    capital_flows,
    strategy_drafts,
    walk_forward,
    run_history,
    snapshots,
    providers,
    minute_archive,
    etfs_and_bse,
    formulas,
    strategy_alerts,
    strategy_grid,
    watchlist_refresh,
    joint,
    history_versions,
    dataset,
    versions,
    universe_versions,
    historical_universe,
    corporate_actions,
    collector,
    security_status,
    minute,
    event_calendar,
    account,
    forward_records,
    quant_controller,
    workspace,
    monitor_worker,
)


def setup(db, *, fresh):
    for module in _FEATURES:
        module.setup(db)
    if fresh:
        # An absent preference in an upgraded library still means "all".
        workspace.start_layout(db)


def seed(core, store):
    qs = demo.quotes()
    store.save_quotes(qs)
    core.q = {q["code"]: q for q in qs}
    for code in core.q:
        bars = demo.history(code)
        core.history[code] = bars
        store.save_bars(code, bars)
        if code in INDICES:
            continue
        for n in (24, 12, 6, 3):
            b = bars[-n - 1]
            old = {
                **core.q[code],
                **b,
                "price": b["close"],
                "prev": bars[-n - 2]["close"],
                "time": b["date"] + " 15:00:00",
            }
            for s in strategy.analyze(old, bars[:-n]):
                if s["score"] >= 75 and s["status"] == "条件满足":
                    store.record(old, s)
    for i, code in enumerate(
        ("600519", "600036", "002463", "601899", "600276", "002475", "600580", "300308")
    ):
        if code in core.q:
            store.watch(code, POOLS[i % 4])
            if i < 3:
                store.position(
                    code,
                    round(core.q[code]["price"] * (0.941, 1.027, 0.897)[i], 2),
                    (100, 1200, 500)[i],
                )
    # Generate demo events from actual points in the illustrative paths.
    for code, idx in zip(("601899", "600519", "600580", "002594", "002463"), (72, 131, 166, 214, 237)):
        if code not in core.q:
            continue
        q = core.q[code]
        p = demo.intraday(code)[idx]
        kind = "above" if p["price"] >= q["prev"] else "below"
        if code in ("600580", "601899"):
            store.rule(code, "gain", 3 if code == "600580" else 2, 240)
        else:
            store.rule(code, kind, p["price"], 240)
        store.evaluate([{**q, "time": q["time"][:11] + p["time"][:5] + ":00", "price": p["price"]}])
