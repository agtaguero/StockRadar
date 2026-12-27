"""A small persisted attempt ledger for the opt-in post-market data job."""

from datetime import datetime, time, timedelta

from radar.base import sessions as trading
from radar.base import timing
from radar.market import data_center as center17
from radar.market import snapshots as market50
from radar.market.snapshots import stamp
from radar.research import close_review as daily50

DELAYS = (5, 20)
KEY = "autoClose50"


def load(db, t):
    p = center17.read(db, KEY, {})
    if isinstance(p, str):
        return dict(day=p, status="done", attempt=1) if p else {}
    if not isinstance(p, dict) or not p:
        return {}
    if p.get("status") == "running":
        # An interrupted app is never evidence that the close was actually completed.
        p = failed(p, max(t, datetime.fromisoformat(p["started"])))
        center17.write(db, KEY, p)
    return p


def begin(plan, day, t):
    count = plan.get("attempt", 0) if plan.get("day") == day else 0
    return dict(day=day, status="running", attempt=count + 1, started=stamp(t))


def eligible(t):
    """Do not compete with opening auctions or request yesterday's close during live trading."""
    if not trading.verified(t.date()):
        return False
    if trading.is_session(t.date()) and time(9, 10) <= t.time() < daily50.CLOSE:
        return False
    return timing.phase(t) in (timing.CLOSED, timing.PREVIOUS)


def should(plan, day, t):
    if not eligible(t):
        return False
    if plan.get("day") != day:
        return True
    return plan.get("status") == "retry" and plan["attempt"] <= len(DELAYS) and plan["retry"] <= stamp(t)


def failed(plan, t):
    if plan.get("status") != "running":
        return plan
    trial = plan["attempt"]
    if trial > len(DELAYS):
        return dict(plan, status="failed", retry="")
    deadline = t + timedelta(minutes=DELAYS[trial - 1])
    return dict(plan, status="retry", retry=stamp(deadline))


def stopped(plan, day):
    return dict(
        day=day, attempt=plan.get("attempt", 0) if plan.get("day") == day else 0, status="cancelled"
    )


def after(plan, report, t):
    """A fully successful manual refresh can also satisfy the automatic job."""
    c = report["coverage"]
    if (
        c["complete"]
        and c["listed"] >= market50.MIN_LIST
        and report["day"] <= c["directoryDay"] <= str(t.date())
        and report["market"]["n"] >= c["listed"] * 0.8
    ):
        return dict(
            day=report["day"],
            status="done",
            attempt=plan.get("attempt", 0) if plan.get("day") == report["day"] else 0,
        )
    return failed(plan, t)


def badge(plan, cfg, t):
    d = t.date()
    status = plan.get("status", "") if plan.get("day") == daily50.due(t) and cfg["network"] else ""
    if not cfg["enabled"]:
        return {}
    if not (trading.is_session(d) and t.time() < daily50.CLOSE):
        d = trading.next_session(d)
    upcoming = stamp(datetime.combine(d, daily50.CLOSE)) if trading.automatic(d) else ""
    reason = {
        "done": "最近一次全市场复盘已完成",
        "running": "正在自动更新全市场收盘",
        "cancelled": "已停止本次收盘的自动联网更新",
        "failed": "三次均未取得足够的收盘样本，可手动刷新",
        "retry": "全市场收盘未取全",
    }.get(status, "")
    retry = plan.get("retry", "") if status == "retry" else ""
    if retry:
        deadline = max(t, datetime.fromisoformat(retry))
        if not eligible(deadline) or daily50.due(deadline) != plan["day"]:
            reason += "，已离开可补查时段"
            retry = ""
        else:
            reason += f"，计划 {retry[:16]} 第 {plan['attempt'] + 1} 次尝试"
    return dict(status=status, message=reason, retry=retry, upcoming=upcoming)
