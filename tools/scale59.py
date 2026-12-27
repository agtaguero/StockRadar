"""Full-size comparison with a synthetic, strict historical snapshot, no network."""

import json
import tempfile
import time
from threading import Event

from radar.ai import experiment_replay as d
from radar.ai import historical_engine
from radar.ai import historical_trials as ep
from tests.unit.test_experiment55 import PARAMS, live


def noop(*args):
    pass


def main():
    with tempfile.TemporaryDirectory() as home:
        size = 5200
        c = live(home, size)
        try:
            token = Event()
            db = c.db.connection
            path = c.home / "live.sqlite3"
            p = historical_engine.parameters(db, dict(PARAMS, kind="sample", calls=500, tokens=4000000))
            world = historical_engine.prepare(path, "live", p, token, noop)
            data = ep.summary(world, p, None)
            k = ep.begin(db, data)
            report, body = ep.run(world, p, token, noop, Event(), None)
            ep.finish(db, k, report["state"], dict(data, metrics=report["metrics"]), body)
            t = time.perf_counter()
            case = d.prepare(path, "live", k, token, noop)
            prep = time.perf_counter() - t
            t = time.perf_counter()
            key = d.begin(db, case)
            stored = time.perf_counter() - t
            t = time.perf_counter()
            cache = {}
            r = d.view(db, dict(id=key), cache)
            first = time.perf_counter() - t
            assert r["total"] == size
            assert len(json.dumps(r)) < 5000
            t = time.perf_counter()
            for i in range(20):
                v = d.view(db, dict(id=key, page=i), cache)
                assert len(v["rows"]) == 16
            avg = (time.perf_counter() - t) / 20
            t = time.perf_counter()
            for step in range(4):
                r = d.advance(db, dict(id=key, step=step, tag="review", orders=[]))
            advance = (time.perf_counter() - t) / 4
            assert r["done"]
            print(dict(codes=size, prep=prep, store=stored, first=first, page=avg, advance=advance))
        finally:
            c.db.close()


if __name__ == "__main__":
    main()
