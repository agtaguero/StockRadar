"""Opt-in CPU/memory benchmark of the large replay path. Uses generated isolated fixtures."""

import json
import resource
import tempfile
import time
from datetime import date, datetime
from pathlib import Path

from radar.app import core
from radar.backtest import historical_universe as replay32
from radar.backtest import historical_universe_engine as sim32
from radar.base import sessions as trading
from radar.market import flow_reports as flowfeeds28
from radar.market import history_versions
from radar.market import security_status as facts41
from radar.market import universe_versions as pool32
from radar.strategy import formulas as formula26


def run():
    start = time.perf_counter()
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "mode").write_text("live")
        c = core.Core(folder)
        try:
            db = c.db.connection
            days = [date(2025, 12, 17)]
            for _ in range(199):
                days.insert(0, trading.previous_session(days[0]))
            codes = ["60%04d" % i for i in range(600)]
            day0 = str(days[0])
            with db:
                db.executemany("INSERT INTO watch VALUES(?,?,?)", [(k, "自选", "") for k in codes])
                for k in codes:
                    for t, v in (("listed", "上市"), ("st", "正常"), ("trade", "交易")):
                        facts41._put(
                            db,
                            dict(
                                code=k,
                                kind=t,
                                day=day0,
                                slot="",
                                value=v,
                                base=0,
                                published=day0 + " 08:00:00",
                                source="临时样例",
                            ),
                            day0 + " 08:00:00",
                        )
                for when in days:
                    d = str(when)
                    pool32.capture(c, datetime.fromisoformat(d + " 17:00:00"))
                    data = json.dumps(dict(date=d, open=10, high=10.1, low=9.8, close=10, volume=100000))
                    db.executemany(
                        "INSERT INTO bars32 VALUES(?,?,1,?,'样本','first',10,?)",
                        [(k, d, d + " 15:10:00.000000", data) for k in codes],
                    )
                    for k in codes:
                        history_versions.append(
                            db,
                            flowfeeds28.record("stock", k, "样例", d, [100, 0, 0], "临时"),
                            d + " 16:00:00",
                            False,
                        )
            rule = dict(
                name="扩展模式",
                buy=dict(logic="all", conditions=[dict(metric="close", op=">", value=0)]),
                sell=dict(logic="all", conditions=[dict(metric="close", op=">=", value=11)]),
            )
            params = dict(
                pool="watch",
                mode="live",
                growth=True,
                tech=True,
                strategy=formula26.normalize(rule),
                extra=[dict(metric="main", op=">", value=0)],
                dayCount=len(days),
                start=day0,
                end=str(days[-1]),
                scale="wide",
                facts="strict",
                poolName="自选",
                capital=100000,
                maxPositions=5,
            )
            prepared = time.perf_counter()
            r = sim32.compute(Path(folder) / "live.sqlite3", params)
            assert r["summary"]["total"] == r["summary"]["matched"] == 120000, r["summary"]
            assert r["summary"]["facts"]["complete"] == 120000
            calculated = time.perf_counter()
            report = replay32.archive(params, r)
            key = replay32.save(db, params, report)
            assert replay32.report(db, key)["summary"]["matched"] == 120000
            saved = time.perf_counter()
            print(
                "600 x 200 | 120000 signals | setup %.1fs compute %.1fs save+read %.1fs, peak RSS %.1f MiB"
                % (
                    prepared - start,
                    calculated - prepared,
                    saved - calculated,
                    resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
                )
            )
        finally:
            c.db.close()


if __name__ == "__main__":
    run()
