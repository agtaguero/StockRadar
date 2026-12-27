"""Optional offline pressure run. The two deliberate long locks are separate controls."""

import argparse
import json
import multiprocessing
import tempfile
import time
from datetime import datetime, timedelta
from unittest.mock import patch

from radar.app import core
from radar.base import database as sql41
from radar.base import write_metrics as waits66
from radar.workers import collector as collector41
from radar.workers import monitor_worker as sentinel34
from tests.unit.test_focus34 import quote
from tests.unit.test_lab39 import minute

STAMP = datetime(2026, 12, 11, 10, 5)
DAY = str(STAMP.date())
SPAWN = multiprocessing.get_context("spawn")


def hold(path, lock, duration):
    db = sql41.connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        lock.set()
        time.sleep(duration)
        db.commit()
    finally:
        db.close()


def controls(c):
    for sec in (2, 7):
        lock = SPAWN.Event()
        p = SPAWN.Process(target=hold, args=(c.home / "live.sqlite3", lock, sec))
        p.start()
        try:
            assert lock.wait(20)
            start = time.monotonic()
            busy = False
            try:
                c.db.watch("600036", "观察", str(sec))
            except sql41.OperationalError as exc:
                if exc.sqlite_errorcode != sql41.SQLITE_BUSY:
                    raise
                busy = True
            elapsed = time.monotonic() - start
            print("control", sec, "elapsed_ms", round(1000 * elapsed), "busy", busy, flush=True)
            assert elapsed >= min(sec, 5) - 0.3 and busy == (sec == 7)
        finally:
            p.join(15)
            assert p.exitcode == 0
        assert not c.db.connection.in_transaction
        assert c.db.connection.execute("SELECT note FROM watch WHERE code='600036'").fetchone()[0] == "2"


def monitor(home, ready, stop, counts):
    db = sql41.connect(home / "live.sqlite3", timeout=2)
    try:
        db.row_factory = sql41.Row
        sentinel34.setup(db)
        sentinel34.delivery43.recover(db)
        book = {}
        ready.set()
        sequence = 0
        while not stop.is_set():
            tick = STAMP + timedelta(seconds=sequence)
            rows = [dict(quote(code=str(600000 + number)), time=str(tick)) for number in range(96)]
            sentinel34.process(db, book, rows, "", {}, tick)
            sequence += 1
            stop.wait(0.015)
        counts.value = sequence
    finally:
        db.close()


def archive(home, ready, stop, counts):
    c = collector41.Context(home)
    try:
        sequence = 0
        ready.set()
        with patch("radar.base.timing.now", return_value=STAMP.replace(hour=17)):
            while not stop.is_set():
                code = str(601000 + sequence % 64)
                size = 1000 + sequence
                packet = dict(
                    code=code,
                    mode="live",
                    source="合成测试",
                    rows=[minute(i, size=size, day=DAY) for i in range(1, 241)],
                )
                state, _ = collector41.save(c, code, "minutes", [packet], DAY)
                assert state == "ok"
                sequence += 1
                stop.wait(0.015)
        counts.value = sequence
    finally:
        c.db.close()


def sample(c, rounds):
    from PySide6.QtCore import QCoreApplication, QTimer

    app = QCoreApplication.instance() or QCoreApplication([])
    stop = SPAWN.Event()
    workers = []
    counts = []
    delays = []
    intervals = []
    errors = []
    timer = QTimer()
    last = time.perf_counter()

    def step():
        nonlocal last
        start = time.perf_counter()
        intervals.append(start - last)
        last = start
        try:
            c.db.watch(str(600000 + len(delays) % 96), "观察", str(len(delays)))
            delays.append(time.perf_counter() - start)
        except Exception as exc:
            errors.append(exc)
        if errors or len(delays) >= rounds:
            timer.stop()
            app.quit()

    try:
        for task in (archive, monitor):
            ready = SPAWN.Event()
            counter = SPAWN.Value("i", 0)
            process = SPAWN.Process(target=task, args=(c.home, ready, stop, counter))
            process.start()
            workers.append(process)
            counts.append(counter)
            assert ready.wait(20)
        last = time.perf_counter()
        timer.timeout.connect(step)
        timer.start(8)
        app.exec()
    finally:
        stop.set()
        for process in workers:
            process.join(15)
            assert process.exitcode == 0
    if errors:
        raise errors[0]
    archived, monitored = [counter.value for counter in counts]
    db = c.db.connection
    assert min(archived, monitored) > 1
    for table, expected in (("watch", 96), ("quotes", 96), ("minute25", 240 * min(archived, 64))):
        assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == expected, table
    assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    assert not db.in_transaction
    longest_run = consecutive = 0
    for elapsed in delays:
        consecutive = consecutive + 1 if elapsed > 0.2 else 0
        longest_run = max(longest_run, consecutive)
    print(
        json.dumps(
            dict(
                archive=archived,
                monitor=monitored,
                writes=len(delays),
                p95Ms=round(sorted(delays)[int(rounds * 0.95)] * 1000, 2),
                maxMs=round(max(delays) * 1000, 2),
                over16=sum(t > 0.016 for t in delays),
                over200=sum(t > 0.2 for t in delays),
                consecutive=longest_run,
                maxEventIntervalMs=round(max(intervals) * 1000, 2),
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--long-locks", action="store_true")
    parser.add_argument("--rounds", type=int, default=1000)
    options = parser.parse_args()
    if options.rounds < 100:
        parser.error("at least 100 writes")
    with tempfile.TemporaryDirectory() as root:
        c = core.Core(root)
        c.switch("live")
        try:
            sample(c, options.rounds)
            before = waits66.snapshot(c.db.connection)
            print("instrument", json.dumps(before), flush=True)
            assert before["calls"] >= 2 * options.rounds
            if options.long_locks:
                controls(c)
                after = waits66.snapshot(c.db.connection)
                print("with controls", json.dumps(after), flush=True)
                assert after["busyErrors"] == before["busyErrors"] + 1
                assert after["over200"] >= before["over200"] + 2
                assert after["maxMs"] >= 4700
        finally:
            c.db.close()
