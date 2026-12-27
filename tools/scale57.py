"""Reproducible desktop-size market. 75 synthetic closes, cropped to a 55-session study."""

import json
import math
import sys
import tempfile
import time
from pathlib import Path
from threading import Event

from radar.app import core
from radar.app import research_desk as research52
from radar.backtest import walk_forward as learning57
from radar.base import timing
from radar.market import dataset as point52
from radar.market import snapshots as market50


def seed(home, size=5200):
    Path(home, "mode").write_text("live")
    c = core.Core(home)
    db = c.db.connection
    codes = [
        f"{p}{i:03}"
        for p in ("600", "601", "603", "605", "000", "001", "002", "003")
        for i in range(1, 1000)
    ][:size]
    last = "2025-09-18"
    names = {v: "合成股" + v for v in codes}
    values = {k: 9 + i % 30 for i, k in enumerate([*codes, market50.INDEX])}
    dates = point52.span(point52.previous(last, 74), last, last)
    with db:
        for i, d in enumerate(dates):
            quotes = {}
            for j, (key, prev) in enumerate(values.items()):
                op = round(prev * (1 + 0.003 * math.sin(i + j)), 2)
                price = values[key] = round(
                    op * (1 + 0.017 * math.sin(i / 5 + j / 13) + 0.003 * math.sin(5 * i + 7 * j)), 2
                )
                volume = 10000 + (j * 18 + i * 13) % 50000
                quotes[key] = dict(
                    code=key,
                    name=names.get(key, "合成指数"),
                    price=price,
                    prev=prev,
                    open=op,
                    high=max(op, price),
                    low=min(op, price),
                    volume=volume,
                    amount=volume * price * 100,
                    time=d + " 15:00:00",
                    source="合成",
                )
            frame = dict(
                quotes=quotes,
                complete=True,
                phase=timing.CLOSED,
                observed=d + " 16:00:00",
                listed=len(names),
            )
            assert point52.capture(
                db, dict(day=d, names=names, complete=True), frame, json.dumps(frame, ensure_ascii=False)
            )
    return c, dates[-55:]


def main():
    with tempfile.TemporaryDirectory() as home:
        t = time.perf_counter()
        c, days = seed(home)
        print("seed", time.perf_counter() - t, flush=True)
        try:
            x = dict(pool="market", style="adaptive", start=days[0], end=days[-1])
            t = time.perf_counter()
            r = research52.compute(c.home / "live.sqlite3", "live", "learn", x, Event(), lambda *_: None)
            study = time.perf_counter() - t
            assert r["coverage"][-1]["complete"] >= 5000 and r["final"]["training"] > 0
            t = time.perf_counter()
            learning57.save(c.db.connection, r)
            duration = time.perf_counter() - t
            view = research52.Result(r)
            t = time.perf_counter()
            for page in range(100):
                assert len(view.page(dict(page=page))["rows"]) == 20
            ms = (time.perf_counter() - t) * 10
            print(
                "members",
                r["meta"]["codes"],
                "train",
                r["final"]["training"],
                "study_s",
                round(study, 3),
                "save_ms",
                round(duration * 1000, 3),
                "page_ms",
                round(ms, 3),
                flush=True,
            )
            if sys.platform == "linux":
                import resource

                print("max RSS MiB", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)
        finally:
            c.db.close()


if __name__ == "__main__":
    main()
