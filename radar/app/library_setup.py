"""Ordered feature setup on the caller's existing initialization transaction."""

from radar.ai import audit as audit50
from radar.ai import experiment_replay as drill59
from radar.ai import historical_trials as experiment55
from radar.ai import model_comparison as contest56
from radar.ai import providers as model29
from radar.ai import quant_controller as quant47
from radar.ai import research_chat as assistant29
from radar.app import intraday_monitor as service18
from radar.backtest import daily as lab16
from radar.backtest import daily_account as paper16
from radar.backtest import event_study as study22
from radar.backtest import historical_universe as replay32
from radar.backtest import joint as joint30
from radar.backtest import minute as lab39
from radar.backtest import run_history as log54
from radar.backtest import strategy_grid as tester26
from radar.backtest import validation as validation20
from radar.backtest import walk_forward as learning57
from radar.base.preferences import POOLS
from radar.base.symbols import INDICES
from radar.market import capital_flows as funds28
from radar.market import chart_adjustments as adjust17
from radar.market import corporate_actions as rights33
from radar.market import data_center as center17
from radar.market import dataset as point52
from radar.market import demo, history_versions
from radar.market import etfs_and_bse as assets25
from radar.market import event_review as events29
from radar.market import fundamentals as finance28
from radar.market import minute_archive as archive25
from radar.market import security_status as facts41
from radar.market import snapshots as market50
from radar.market import universe_versions as pool32
from radar.market import watchlist_refresh as refresh30
from radar.portfolio import account as account37
from radar.portfolio import blind_replay as replay23
from radar.portfolio import event_calendar as calendar38
from radar.portfolio import journal as diary20
from radar.portfolio import plans as plan19
from radar.portfolio import workspace as cockpit35
from radar.research import close_review as daily50
from radar.research import review_archive as review20
from radar.strategy import classic as strategy
from radar.strategy import classic_archive as archive
from radar.strategy import formulas as formula26
from radar.strategy import forward_records
from radar.strategy import ranking_archive as journal15
from radar.strategy import rules as rules21
from radar.strategy import session_factors as factors15
from radar.strategy import strategy_alerts as alerts26
from radar.strategy import strategy_drafts as language29
from radar.strategy import versions as strategy54
from radar.workers import collector as collector41
from radar.workers import monitor_worker as sentinel34

# Keep module references so each setup uses the implementation active at startup.
_FEATURES = (
    archive,
    factors15,
    journal15,
    lab16,
    paper16,
    center17,
    adjust17,
    service18,
    plan19,
    review20,
    diary20,
    validation20,
    rules21,
    study22,
    replay23,
    assistant29,
    audit50,
    contest56,
    daily50,
    drill59,
    events29,
    experiment55,
    finance28,
    funds28,
    language29,
    learning57,
    log54,
    market50,
    model29,
    archive25,
    assets25,
    formula26,
    alerts26,
    tester26,
    refresh30,
    joint30,
    history_versions,
    point52,
    strategy54,
    pool32,
    replay32,
    rights33,
    collector41,
    facts41,
    lab39,
    calendar38,
    account37,
    forward_records,
    quant47,
    cockpit35,
    sentinel34,
)


def setup(db, *, fresh):
    for module in _FEATURES:
        module.setup(db)
    if fresh:
        # An absent preference in an upgraded library still means "all".
        cockpit35.start_layout(db)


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
