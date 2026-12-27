"""Deterministic offline tour. Never reads network data or the manual trading account."""

from datetime import datetime
from math import sin

from radar.backtest import five_sessions as session47
from radar.backtest import ridge as learning47
from radar.market import demo


def _row(code, name, rows, i, clock):
    bar = rows[i]
    op = bar["open"]
    if clock.hour == 15:
        last, hi, lo, volume = (bar[k] for k in ("close", "high", "low", "volume"))
    else:
        # Generate a tiny move from the known open without consulting the end-of-day range.
        last = op if clock.hour == 9 else round(op * (1 + 0.007 * sin(int(code[-4:]) + i)), 2)
        hi, lo = max(op, last), min(op, last)
        volume = (1 if clock.hour == 9 else 2) * 1_000_000
    return dict(
        code=code,
        name=name,
        source=demo.SOURCE,
        time=session47.stamp(clock),
        price=last,
        prev=rows[i - 1]["close"],
        open=op,
        high=hi,
        low=lo,
        volume=volume,
        amount=last * volume,
    )


def start():
    return datetime.fromisoformat(demo.history(session47.INDEX)[-5]["date"] + " 09:29:00")


def play(params, codes, token=None):
    series = {c: demo.history(c) for c in [*codes, session47.INDEX]}
    names = {q["code"]: q["name"] for q in demo.quotes()}
    if any(not rows or c not in names for c, rows in series.items()):
        raise ValueError("演示仅支持内置合成行情中的股票")
    state = session47.new(params, codes, start(), simulated=True)
    for i, day in enumerate(state["dates"], -5):
        if token and token.is_set():
            raise InterruptedError("回放已取消")
        subset = {code: [dict(b, source=demo.SOURCE) for b in series[code][:i]] for code in codes}
        state["models"][day] = learning47.train(subset, day, state["config"]["strategy"])
        for hour in ("09:31:00", "14:51:00", "15:00:03"):
            t = datetime.fromisoformat(day + " " + hour)
            quotes = [_row(c, names[c], rows, i, t) for c, rows in series.items()]
            session47.observe(state, t, quotes)
    if state["status"] != "finished":
        raise ValueError("演示未能完成，检查合成日线与日历")
    return state
