"""One read-only teaching exercise, built entirely in memory from invented prices.

No credential, provider, feed, database, real experiment identifier or user input.
Nothing here populates a cloud history or grants authority to the scheduling desk.
"""

from datetime import datetime, timedelta

from radar.ai import cloud_engine as paper50
from radar.ai import decision_inputs as pilot50
from radar.ai import decision_protocol
from radar.ai import equity_curve as trace50
from radar.backtest import five_sessions as session47
from radar.market import demo
from radar.market import snapshots as market50

# Valid lot sizes for the exercise. These internal identifiers never reach the UI.
A, B = "600001", "000002"
_LABELS = {A: "教学甲", B: "教学乙", market50.INDEX: "示例指数"}
_INITIAL = (1000, 2000, 400000)
# Integer cents at 09:58, the following observation, and the close, respectively.
_PATH = (
    ((1020, 1980, 401000), (1021, 1981, 401010), (1040, 2010, 402000)),
    ((1060, 1990, 404000), (1059, 1991, 403980), (1080, 2000, 403000)),
    ((1050, 1970, 401000), (1050, 1970, 401000), (1040, 2010, 400000)),
    ((1020, 2050, 402000), (1020, 2052, 402030), (1040, 2000, 403000)),
    ((1050, 1930, 401000), (1050, 1928, 400990), (1060, 1900, 404000)),
)
# A gain despite selling too early, a loss despite reducing exposure in time.
_CASES = (
    (A, "buy", "甲在昨收上方，试着参与上涨。", "盘中涨幅可能回吐，买入当天不能卖出。"),
    (A, "sell", "甲继续上涨，先兑现这部分浮盈。", "如果上涨延续，卖出会少赚。"),
    ("", "", "两只都低于昨收，先保留现金。", "空仓可能错过下午反弹。"),
    (B, "buy", "乙转强，尝试新的方向。", "上涨可能持续很短，次日才能卖出。"),
    (B, "sell", "乙走弱且已有浮亏，卖出以控制继续下跌的损失。", "卖出后仍可能反弹。"),
)


def _steps(start, points, start_prices):
    first, next_tick, end = points
    for minute in range(0, 241, 4):
        t = start + timedelta(minutes=minute + (90 if minute >= 120 else 0))
        initial, final, i, n = (
            (start_prices, first, minute, 28) if minute <= 28 else (next_tick, end, minute - 28, 212)
        )
        yield t, tuple(a + round((b - a) * i / n) for a, b in zip(initial, final))
        if minute == 28:
            yield t + timedelta(seconds=15), next_tick


def _sample(s, t, ticks, prev, prices):
    phase = session47.window(t)
    for (code, name), previous, value in zip(_LABELS.items(), prev, prices):
        q = ticks.setdefault(
            code,
            dict(
                code=code,
                name=name,
                source=demo.SOURCE,
                open=previous / 100,
                prev=previous / 100,
                high=previous / 100,
                low=previous / 100,
                amount=0,
                volume=0,
            ),
        )
        price = value / 100
        q.update(
            time=market50.stamp(t),
            price=price,
            high=max(q["high"], price),
            low=min(q["low"], price),
            amount=q["amount"] + value * 1000,
            volume=q["volume"] + 100000,
        )
        if not phase or session47._check(q, t, True, phase):
            raise ValueError("无法核对教学样本")
    paper50._account_tick(s, t, phase, ticks.copy(), {}, None, (), ())


def _choice(s, t, samples, case):
    code, side, view, risk = case
    orders = []
    if code:
        orders.append(
            dict(
                side=side,
                code=code,
                amount=16000 if code == A and side == "buy" else 21000 if side == "buy" else 0,
                why=view,
                risk=risk,
                basis=["price", "pct"] + (["pnlPct"] if side == "sell" else []),
            )
        )
    packet = pilot50.decision_message(s, samples, t, {})
    raw = dict(orders=orders, next=60, view=view, risk=risk)
    answer = decision_protocol.parse(market50.dump(raw), "decide", packet)
    s["serial"] += 1
    paper50.accept(
        s,
        answer,
        packet,
        t + timedelta(seconds=4),
        sources={k: demo.SOURCE for k in _LABELS},
    )
    return dict(
        view=view,
        risk=risk,
        time=market50.stamp(t),
        name=_LABELS.get(code, ""),
        info=[dict(name=r["name"], price=r["price"], pct=r["pct"]) for r in packet["rows"]],
        evidence=answer["orders"][0]["evidence"] if orders else [],
        budget=orders[0]["amount"] if orders else 0,
    )


def _build():
    s = paper50.new({}, {}, datetime(2026, 3, 9, 9, 30))
    prices = _INITIAL
    days = []
    for day, points, case in zip(s["dates"], _PATH, _CASES, strict=True):
        ticks = {}
        start = datetime.fromisoformat(day + " 09:30:00")
        decision_time = start + timedelta(minutes=28)
        for t, values in _steps(start, points, prices):
            _sample(s, t, ticks, prices, values)
            if t == decision_time:
                choice = _choice(s, t, ticks, case)
        paper50.roll(s, t, confirmed=True)
        d = s["daily"][-1]
        rows = d["impact"]["rows"]
        if d["impact"]["net"] is None or bool(rows) != bool(case[0]):
            raise ValueError("教学情境未对平")
        days.append(
            dict(
                day=day,
                choice=choice,
                rows=[dict(r, code="示例") for r in rows],
                **{k: d[k] for k in ("change", "equity", "cash", "floating", "realized")},
                stay=d["impact"]["baseline"],
                delta=d["impact"]["net"],
            )
        )
        prices = points[-1]
    return s, days


def practice():
    """Provide original decision and comparison pairs to the offline practice desk."""
    session, _ = _build()
    return session["daily"], session["_events"]


def show():
    s, days = _build()
    trace = trace50.view(s)
    for group in trace["links"].values():
        for trade in group:
            trade["code"] = "示例"
    return dict(
        example=True,
        principal=s["config"]["capital"],
        dates=s["dates"],
        index=s["index"],
        daily=days,
        result=paper50.summary(s),
        trace=trace,
    )
