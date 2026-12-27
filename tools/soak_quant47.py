"""Optional offline simulation at the 50-stock limit. Run with python -m tools.soak_quant47.

Synthetic quotes and fixed rankings isolate the clock, settlement and storage work.
No network requests or changes to any existing profile.
"""

import math
import sqlite3
import statistics
import time
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from radar.ai import quant_controller
from radar.backtest import execution_ledger, five_sessions, review
from radar.base import sessions as trading

CODES = [f"600{i:03}" for i in range(50)]
INTERVAL = timedelta(seconds=30)


def ranking(day):
    return dict(
        day=str(day),
        cutoff=str(trading.previous_session(day)),
        signals={
            code: dict(
                score=65 + 20 * math.cos(i + day.day),
                factor=64 + 25 * math.sin(i - day.day),
                prev=round(10 + i * 0.22, 2),
                why="合成评分",
                factorWhy="合成对照",
            )
            for i, code in enumerate(CODES)
        },
    )


def frames(start, number):
    # Continuous trading ends at 14:57. Supply a separate close for valuation.
    rows = []
    for i, code in enumerate([*CODES, five_sessions.INDEX]):
        op = 3900.0 if code == five_sessions.INDEX else round(10 + i * 0.22, 2)
        rows.append(
            dict(
                code=code,
                name="合成样本",
                source="腾讯证券",
                open=op,
                prev=op,
                low=op,
                high=op,
                volume=0,
                amount=0,
            )
        )
    tick = start.replace(hour=9, minute=30)
    k = 0
    while True:
        for i, q in enumerate(rows):
            p = round(q["open"] * (1 + 0.086 * math.sin((number * 474 + k) * 0.01 + i / 10)), 2)
            q.update(
                time=five_sessions.stamp(tick),
                price=p,
                high=max(q["high"], p),
                low=min(q["low"], p),
                volume=q["volume"] + 1_000_000,
                amount=q["amount"] + 1_000_000 * p,
            )
        yield tick, rows
        k += 1
        if tick.hour == 15:
            break
        tick += INTERVAL
        if (tick.hour, tick.minute) == (11, 30):
            tick = start.replace(hour=13)
        if (tick.hour, tick.minute) == (14, 57):
            tick = start.replace(hour=15)


def simulate(path):
    settings = dict(slots=10, hold=2, stop=4, take=5, pool="manual")
    state = five_sessions.new(settings, CODES, datetime(2026, 12, 14, 9, 25))
    with closing(sqlite3.connect(path)) as db:
        quant_controller.setup(db)
        quant_controller._save(db, state)
    samples = []
    for number, day in enumerate(state["dates"]):
        with closing(sqlite3.connect(path)) as db:
            start = datetime.fromisoformat(day)
            state = quant_controller._read(db, active=True)
            state["models"][day] = ranking(start.date())
            quant_controller._save(db, state)
            for tick, quotes in frames(start, number):
                before = time.perf_counter()
                state = quant_controller._read(db, active=True)
                changed = five_sessions.observe(state, tick, quotes)
                assert changed
                quant_controller._save(db, state)
                samples.append(1000 * (time.perf_counter() - before))
                if (tick.hour, tick.minute, tick.second) == (10, 30, 0):
                    balances = review.snapshot(state)
                    with closing(sqlite3.connect(path)) as other:
                        restored = quant_controller._read(other, active=True)
                        assert balances == review.snapshot(restored)
                        five_sessions.observe(restored, tick, quotes)
                        assert balances == review.snapshot(restored)
                for key in execution_ledger.BOOKS:
                    book = state[key]
                    assert len(book["holdings"]) <= 10
                    assert book["cash"] == 10_000_000 + sum(f["cashFlow"] for f in book["trades"])
            assert len(state["daily"]) == number + 1 and not state["daily"][-1]["notes"]
            assert state["coverage"][day]["frames"] == 474
            print(
                day,
                "trades",
                len(state["ai"]["trades"]),
                "bytes",
                len(quant_controller._dump(state).encode()),
                flush=True,
            )
    with closing(sqlite3.connect(path)) as db:
        assert not quant_controller._read(db, active=True)
        state = quant_controller._read(db)
        assert state["status"] == "finished"
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    for key in execution_ledger.BOOKS:
        trades = state[key]["trades"]
        assert trades and not state[key]["holdings"]
        assert sum(d[key]["change"] for d in state["daily"]) == state["weekly"][key]["pnl"]
        assert all(t["side"] != "卖出" or t["entryTime"][:10] < t["time"][:10] for t in trades)
        assert len({(t["time"][:10], t["code"]) for t in trades}) == len(trades)
    stats = statistics.median(samples), statistics.quantiles(samples, n=100)[94], max(samples)
    print(
        "PASS",
        len(samples) * 51,
        "quotes. Read, execute and commit ms (median, p95, max)",
        *[round(v, 2) for v in stats],
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    with TemporaryDirectory(prefix="stockradar-quant-") as temp:
        simulate(Path(temp) / "simulation.sqlite3")
