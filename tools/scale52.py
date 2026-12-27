"""Deterministic large A-share history exercise. No public or user data."""

import json
import tempfile
import time
from datetime import datetime
from pathlib import Path
from threading import Event
from unittest.mock import patch

from radar.app import core, research_desk
from radar.backtest import historical_universe
from radar.market import capital_flows, universe_versions
from tests.unit.test_history30 import flow
from tests.unit.test_sim32 import DAYS, ZERO, _rule


def seed(home, size=5200, n=5):
    Path(home, "mode").write_text("live")
    c = core.Core(home)
    db = c.db.connection
    codes = [
        f"{prefix}{j:03d}"
        for prefix in ("000", "001", "002", "003", "600", "601", "603", "605")
        for j in range(1, 1000)
    ][:size]
    for k, d in enumerate(DAYS[:n]):
        at = datetime.fromisoformat(d + " 16:45:00")
        bar = dict(
            date=d,
            open=10,
            high=10.8,
            low=9.5,
            close=10.51 if k % 2 else 10,
            volume=200000,
            amount=2020000,
        )
        raw = json.dumps(bar)
        with patch("radar.base.timing.now", return_value=at):
            with db:
                db.executemany(
                    "INSERT INTO bars(code,date,close,data,finalized) VALUES(?,?,?,?,1)",
                    ((v, d, bar["close"], raw) for v in codes),
                )
            capital_flows._save(db, [flow(d, 2000, code=v) for v in codes[::17]], False)
            assert universe_versions.capture(c, at)
    return c, codes


def main():
    with tempfile.TemporaryDirectory() as home:
        c, codes = seed(home)
        try:
            path = c.home / "live.sqlite3"
            args = dict(
                pool="local",
                start=DAYS[0],
                end=DAYS[4],
                scale="batch",
                extra=[dict(metric="main", op=">", value=0)],
                strategy=_rule(),
                capital=100000,
                maxPositions=5,
                costs=ZERO,
            )
            params = historical_universe.prepare(c, args)
            times = {}
            t = time.perf_counter()
            result = research_desk.compute(path, "live", "coverage", args, Event(), lambda *a: None)
            times["coverage"] = time.perf_counter() - t
            assert result["meta"]["codes"] == len(codes) and result["usable"] == 5
            assert all(r["ready"] == len(codes) for r in result["daily"])
            t = time.perf_counter()
            scan = research_desk.Result(
                research_desk.compute(
                    path,
                    "live",
                    "factors",
                    dict(args, start=DAYS[4], strategy="flow"),
                    Event(),
                    lambda *a: None,
                )
            )
            times["factors"] = time.perf_counter() - t
            assert scan.info["members"] == len(codes)
            assert len(scan.rows[0]["parts"]) == 4
            t = time.perf_counter()
            for page in range(100):
                screen = scan.page(dict(page=page))
                assert len(screen["rows"]) == 20 and "proof" not in screen["rows"][0]
            times["factor_page_ms"] = (time.perf_counter() - t) * 10
            t = time.perf_counter()
            key = historical_universe._worker(path, params, Event(), lambda *a: None)
            times["replay"] = time.perf_counter() - t
            db = c.db.connection
            report = historical_universe.report(db, key)
            assert report["summary"]["total"] == len(codes) * 5
            assert report["summary"]["matched"] == len(codes[::17]) * 5
            assert report["run"]["metrics"]["filled"] > 0
            t = time.perf_counter()
            for page in range(1, 101):
                rows = historical_universe.page(db, dict(id=key, page=page))
                assert rows["total"] == len(codes) * 5 and len(rows["rows"]) == 20
            times["page_ms"] = (time.perf_counter() - t) * 10
            assert historical_universe.page(db, dict(id=key, code=codes[-1]))["total"] == 5
            token = Event()
            try:
                historical_universe._worker(
                    path, params, token, lambda event, v: token.set() if "重放历史信号" in v else None
                )
            except InterruptedError:
                pass
            else:
                raise AssertionError("cancel did not interrupt")
            assert len(historical_universe.recent(db)) == 1
            print(
                "history",
                len(codes),
                "stocks x",
                len(DAYS[:5]),
                "days",
                report["summary"]["matched"],
                "matches",
            )
            print("seconds except average page_ms", {k: round(v, 4) for k, v in times.items()})
        finally:
            c.db.close()


if __name__ == "__main__":
    main()
