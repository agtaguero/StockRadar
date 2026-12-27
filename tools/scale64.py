"""Optional full-size offline daily audit. Includes SQLite loading, cancellation and a GUI heartbeat."""

import gc
import json
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

from radar.app import core
from radar.research import price_tape as tape64
from radar.research import study_inputs as history64
from radar.research import study_results as evidence64


def seed(home, size=5000, n=250):
    days = history64._calendar("2025-12-31", n, "2025-12-31")
    codes = [
        f"{prefix}{i:03d}"
        for prefix in ("600", "601", "603", "605", "000", "001", "002", "003")
        for i in range(1, 1000)
    ][:size]
    path = Path(home)
    (path / "mode").write_text("live")
    c = core.Core(path)
    try:
        c.db.configure(dict(auto=False, dailyBackup=False))
        db = c.db.connection
        listing = ",".join(codes)
        # Keep all securities liquid and alternate momentum. A zero-pick
        # dataset would not exercise millions of opening auction matches.
        patterns = []
        for p in range(48):
            previous = 1000 + 25 * p
            series = []
            for i, day in enumerate(days):
                close = 1000 + 25 * p + ((p + i) % 3) * 25 + i
                bar = dict(
                    date=day,
                    close=close / 100,
                    open=previous / 100,
                    low=(min(previous, close) - 7) / 100,
                    high=(max(previous, close) + 3) / 100,
                    volume=100_000_000,
                    amount=1_500_000_000,
                    name="样本",
                )
                series.append(
                    (day, day + " 16:00:00.000000", bar["close"], json.dumps(bar, separators=(",", ":")))
                )
                previous = close
            patterns.append(series)
        with db:
            db.executemany(
                "INSERT INTO pool32 VALUES (?,1,?,'site',0,0,?,'','','')",
                ((d, d + " 16:00:00", listing) for d in days),
            )
            db.executemany(
                "INSERT INTO bars32 VALUES(?,?,1,?,'site','first',?,?)",
                (
                    (c, d, seen, close, b)
                    for j, c in enumerate([*codes, tape64.INDEX])
                    for d, seen, close, b in patterns[j % len(patterns)]
                ),
            )
    finally:
        c.db.close()
    return path / "live.sqlite3"


def evaluate(path, token, post, n):
    start = time.monotonic()
    book = history64.load(
        path, "live", dict(tech=False, growth=False), dict(days=n, end="2025-12-31"), token, post
    )
    print(
        "load_seconds", round(time.monotonic() - start, 3), len(book.stocks), len(book.days), flush=True
    )
    try:
        return evidence64.evaluate(book, None, token, post)
    finally:
        post("释放逐股资料")
        start = time.monotonic()
        book.release()
        print("release_seconds", round(time.monotonic() - start, 3), flush=True)


def run(size, n):
    from PySide6.QtCore import QCoreApplication, QTimer

    app = QCoreApplication([])
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(1) as executor:
        path = seed(folder, size, n)
        print("fixture_bytes", path.stat().st_size, flush=True)
        failed = Event()

        def cancel(_):
            failed.set()

        try:
            executor.submit(evaluate, path, failed, cancel, n).result()
        except InterruptedError:
            pass
        else:
            raise AssertionError("expected an aborted scan")
        frames = []

        stage = ""
        clocks = {}

        def on_gc(event, data):
            generation = data["generation"]
            if event == "start":
                clocks[generation] = time.monotonic()
            elif generation in clocks:
                duration = round((time.monotonic() - clocks[generation]) * 1000, 2)
                if duration > 100:
                    print("collection_ms", generation, duration, flush=True)

        def progress(message):
            nonlocal stage
            stage = message
            if (
                "日检验" in message
                and f"/ {n} " in message
                and int(message.split(" /")[0].split(" ")[-1]) % 25 == 0
            ):
                print(round(time.monotonic() - start, 2), message, flush=True)

        def beat():
            now = time.monotonic()
            if frames and now - frames[-1] > 0.12:
                print(
                    "long_gap_ms",
                    round(1000 * (now - frames[-1]), 1),
                    "elapsed",
                    round(now - start, 2),
                    stage,
                    flush=True,
                )
            frames.append(now)
            if job.done():
                app.quit()

        start = time.monotonic()
        gc.callbacks.append(on_gc)
        job = executor.submit(evaluate, path, Event(), progress, n)
        timer = QTimer()
        timer.timeout.connect(beat)
        timer.start(20)
        app.exec()
        timer.stop()
        gc.callbacks.remove(on_gc)
        result = job.result()
        elapsed = time.monotonic() - start
        latencies = sorted(1000 * (b - a) for a, b in zip([start, *frames], frames))
        print(
            "seconds",
            round(elapsed, 2),
            "heartbeat_p95_max_ms",
            round(latencies[int(0.95 * len(latencies))], 2),
            round(latencies[-1], 2),
        )
        if sys.platform == "linux":
            import resource

            print("peak_MiB", round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2))
        assert result["stocks"] == size and result["sessions"] == n
        for group in result["groups"].values():
            for outcome in group:
                print(outcome["h"], outcome["n"], outcome["peers"]["orders"])
                assert outcome["n"] > 0 and outcome["peers"]["orders"] >= size
        assert len(frames) > max(1, elapsed * 5)


if __name__ == "__main__":
    run(5000, 250)
