"""Offline scanner integration and load test. Run with python -m tests.integration.full_replay.

Each phase starts a new interpreter. Only the temporary SQLite files and mode
preference survive across phases. Timings exclude network latency and throttling.
"""

import json
import resource
from collections import Counter
from datetime import datetime
from itertools import cycle
from multiprocessing import get_context
from pathlib import Path
from statistics import quantiles
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter
from unittest.mock import patch

from radar.app import core
from radar.market import demo
from radar.market import market_scan as scanner
from radar.market import quotes as feeds

DAY = demo.AS_OF[:10]
CLOCK = datetime.fromisoformat(demo.AS_OF).replace(hour=17)
CODES = tuple(
    f"{prefix}{i:03d}"
    for prefix in ("000", "001", "002", "003", "600", "601", "603", "605")
    for i in range(1, 651)
)
PAUSE_AT = 1040  # After a complete quote request, at 20% of the universe.


class Replay:
    def __init__(self):
        quotes = demo.quotes()
        stocks = [q for q in quotes if q["code"].startswith(("00", "60"))]
        self.templates = dict(zip(CODES, cycle(stocks)))
        self.index = next(q for q in quotes if q["code"] == "sh000001")
        self.listings = 0
        self.quotes = Counter()
        self.histories = Counter()

    def quote(self, code):
        if code == self.index["code"]:
            return self.index.copy()
        q = dict(self.templates[code], code=code, name=f"回放{code}", source="离线回放")
        # Online providers don't supply the local sector or pinyin fields.
        del q["sector"], q["initials"]
        return q

    def iter_market(self):
        self.listings += 1
        # Overlap pages by one symbol to exercise duplicate handling.
        for start in range(0, len(CODES), 79):
            yield [
                dict(self.quote(code), time="", ticktime=demo.AS_OF[11:])
                for code in CODES[start : start + 80]
            ]

    def fetch_quotes(self, codes):
        self.quotes.update(c for c in codes if c != self.index["code"])
        return [self.quote(c) for c in codes]

    def fetch_history(self, code, limit=150, *, include_source=False):
        self.histories[code] += 1
        bars = demo.history(self.templates[code]["code"])[-limit:]
        if include_source:
            for bar in bars:
                bar["source"] = "离线回放"
        return bars


def check_state(state, done, pause):
    assert state["latest"] == DAY and not state["stale"]
    assert Counter(q["code"] for q in state["quotes"]) == Counter(done)
    assert Counter((s["code"], s["style"]) for s in state["signals"]) == Counter(
        (c, style) for c in done for style in ("短线", "波段")
    )
    if pause:
        assert not state["report"] and not state["records"]
        return
    report = state["report"]
    assert report["date"] == DAY and report["scored"] == len(CODES)
    assert Counter(s["style"] for s in report["picks"]) == {"短线": 5, "波段": 5}
    selected = Counter((s["code"], s["style"]) for s in report["picks"])
    assert Counter((s["code"], s["style"]) for s in state["picks"]) == selected
    assert Counter((r["code"], r["style"]) for r in state["records"]) == selected
    assert all(r["date"] == DAY for r in state["records"])


def run_phase(home, phase):
    replay = Replay()
    path = home / "scan.sqlite3"
    cancel = Event()
    commits = Counter()
    commit_ms = []
    pause, rescan = phase == "pause", phase == "rescan"
    started = perf_counter()
    app = core.Core(home)

    def commit(batch):
        start = perf_counter()
        accepted = app.commit_batch(batch)
        commit_ms.append((perf_counter() - start) * 1000)
        commits.update(q["code"] for q, _ in batch)
        if pause and len(commits) >= PAUSE_AT:
            cancel.set()
        return accepted

    try:
        before = app.db.history_info()
        assert len(before) == {"pause": 0, "resume": PAUSE_AT, "rescan": len(CODES)}[phase]
        assert (
            scanner.summary(path)["status"]
            == {
                "pause": "idle",
                "resume": "paused",
                "rescan": "complete",
            }[phase]
        )
        assert scanner.completed_codes(path) == before.keys()
        old_report = app.last_report()
        old_records = app.db.snapshot()["records"]
        assert bool(old_report) == bool(old_records) == rescan
        scan_start = perf_counter()
        with (
            patch.object(core, "now", lambda: CLOCK),
            patch.object(scanner, "now", lambda: CLOCK),
            patch.object(scanner, "_INTERVAL", 0),
            patch.object(feeds, "urlopen", side_effect=AssertionError("Network access")) as http,
            patch.object(feeds, "iter_market", replay.iter_market),
            patch.object(feeds, "fetch_quotes", replay.fetch_quotes),
            patch.object(feeds, "fetch_history", replay.fetch_history),
        ):
            summary = scanner.run(
                path,
                config=app.config,
                excluded=set(),
                history_info=before,
                cancel=cancel,
                progress=lambda info: None,
                commit=commit,
                restart=rescan,
            )
            scan_end = perf_counter()
            http.assert_not_called()
            assert summary["status"] == ("paused" if pause else "complete"), summary
            assert summary["date"] == DAY and summary["total"] == len(CODES)
            assert summary["done"] == summary["scored"] == (PAUSE_AT if pause else len(CODES))
            done = scanner.completed_codes(path)
            assert len(done) == summary["done"] and done <= set(CODES)
            expected = Counter(done if rescan else done - before.keys())
            assert commits == replay.quotes == expected
            assert replay.listings == (0 if phase == "resume" else 1)
            assert replay.histories == (Counter() if rescan else expected)
            publish_start = perf_counter()
            published = app.publish(summary, done, universe=scanner.universe(path), blocked=set())
            state_start = perf_counter()
            assert published == (not pause)
            state = app.state()
            encode_start = perf_counter()
            payload = json.dumps(state, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            size = len(payload.encode("utf-8"))
            end = perf_counter()

        if not pause:
            db = app.db.connection
            assert db.execute("SELECT count(*) FROM archive_members").fetchone()[0] == len(CODES)
            assert db.execute("SELECT count(*) FROM archive_signals").fetchone()[0] == len(CODES) * 2
            assert db.execute("SELECT count(*) FROM archive_signals WHERE picked").fetchone()[0] == 10
        assert app.db.history_info() == dict.fromkeys(done, (150, DAY))
        # The final scan reuses the same closes. It must not add a second version.
        assert (
            app.db.connection.execute(
                "SELECT count(*) FROM bars32 WHERE version=1 AND source='离线回放'"
            ).fetchone()[0]
            == len(done) * 150
        )
        assert not app.db.connection.execute("SELECT 1 FROM bars32 WHERE version>1 LIMIT 1").fetchone()
        check_state(state, done, pause)
        if rescan:
            assert state["report"] == old_report and state["records"] == old_records
    finally:
        app.db.close()

    print(
        json.dumps(
            dict(
                phase=phase,
                status=summary["status"],
                scored=len(done),
                commits=commits.total(),
                history_requests=replay.histories.total(),
                signals=len(state["signals"]),
                records=len(state["records"]),
                scan_seconds=round(scan_end - scan_start, 3),
                batches=len(commit_ms),
                batch_p95_ms=round(quantiles(commit_ms, n=100, method="inclusive")[94], 1),
                batch_max_ms=round(max(commit_ms), 1),
                publish_ms=round((state_start - publish_start) * 1000, 1),
                state_ms=round((encode_start - state_start) * 1000, 1),
                encode_ms=round((end - encode_start) * 1000, 1),
                state_bytes=size,
                elapsed_seconds=round(end - started, 3),
                peak_rss_mib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    with TemporaryDirectory(prefix="stockradar-replay-") as temp:
        home = Path(temp)
        (home / "mode").write_text("live")
        ctx = get_context("spawn")
        for phase in ("pause", "resume", "rescan"):
            child = ctx.Process(target=run_phase, args=(home, phase))
            child.start()
            child.join()
            if child.exitcode:
                raise SystemExit(f"Replay failed during {phase} (exit {child.exitcode})")
        print(
            "Offline replay OK",
            len(CODES),
            "symbols,",
            (home / "live.sqlite3").stat().st_size,
            "DB bytes",
        )
