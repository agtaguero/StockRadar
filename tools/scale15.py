"""Offline 5,200-stock screening and journal test. Run python -B -m tools.scale15."""

import json
import resource
import sys
from collections import Counter
from contextlib import closing
from operator import itemgetter
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from radar.app import library_setup
from radar.base import preferences
from radar.market import demo
from radar.market import quotes as feeds
from radar.market.store import Store
from radar.strategy import multi_strategy, ranking, ranking_archive
from tests.integration.full_replay import CLOCK, CODES, DAY, Replay


def seed(path):
    def initialize(store, _connection, fresh):
        # The independent ranking writer requires a fully initialized library.
        library_setup.setup(store.connection, fresh=fresh)

    replay = Replay()
    quotes = replay.fetch_quotes(CODES)
    for q in quotes:
        q["sector"] = replay.templates[q["code"]]["sector"]
    quotes.append(next(q for q in demo.quotes() if q["code"] == "sh000300"))
    with closing(Store(path, initialize=initialize)) as store:
        db = store.connection
        store.save_quotes(quotes)
        # Serialize each 60-day template once. Each symbol still has its own indexed rows in SQLite.
        templates = {}
        for q in quotes:
            code = q["code"]
            template = replay.templates.get(code, q)["code"]
            if template not in templates:
                templates[template] = [
                    (b["date"], b["close"], json.dumps(b, allow_nan=False, separators=(",", ":")))
                    for b in demo.history(template)[-60:]
                ]
        with db:
            db.executemany(
                "INSERT INTO bars(code,date,close,data,finalized) VALUES(?,?,?,?,1)",
                (
                    (q["code"], *row)
                    for q in quotes
                    for row in templates[replay.templates.get(q["code"], q)["code"]]
                ),
            )
        assert store.history_info() == dict.fromkeys((q["code"] for q in quotes), (60, DAY))
        return store.quotes()


signal_key = itemgetter("code", "strategy")


def check_pages(fetch, total):
    first, second = fetch(1), fetch(2)
    last = fetch(total + 1)
    size = len(first["rows"])
    assert 1 <= size <= 50 and len(second["rows"]) == size
    assert first["total"] == second["total"] == last["total"] == total
    assert first["pages"] == last["filters"]["page"] == (total + size - 1) // size
    assert len(last["rows"]) == total - (first["pages"] - 1) * size
    records = first["rows"] + second["rows"] + last["rows"]
    assert len(set(map(signal_key, records))) == len(records)
    return first, last


def run(path):
    started = perf_counter()
    quotes = seed(path)
    seeded = path.stat().st_size
    scope = dict.fromkeys(CODES, "scored")
    total = len(CODES) * len(multi_strategy.STRATEGIES)
    assert len(CODES) == 5200 and total == 62400

    def build(minimum):
        return ranking.build(
            path,
            quotes,
            "live",
            dict(preferences.DEFAULTS, minScore=minimum),
            set(),
            None,
            None,
            CLOCK,
            scope=scope,
            day=DAY,
        )

    first_start = perf_counter()
    book = build(75)
    built = perf_counter()
    assert book.info["saved"] and book.info["scored"] == book.info["universe"] == len(CODES)
    assert len(book.rows) == total
    with (
        closing(Store(path)) as store,
        patch.object(multi_strategy, "evaluate", side_effect=AssertionError("Rescore")),
    ):
        db = store.connection
        paging = perf_counter()
        picks = book.page()
        assert picks["total"] == 10 and len(picks["rows"]) == 10
        assert Counter(r["style"] for r in picks["rows"]) == {"短线": 5, "波段": 5}
        assert len({(r["code"], r["style"]) for r in picks["rows"]}) == 10
        check_pages(lambda p, current=book: current.page({"picked": "", "page": p}), total)
        relative = book.page({"picked": "", "strategy": "相对强度"})
        assert relative["total"] == len(CODES) and all(r["available"] for r in relative["rows"])
        unavailable = book.page({"picked": "", "strategy": "竞价异动", "status": "数据不足"})
        assert unavailable["total"] == len(CODES)
        paged = perf_counter()
        first, last = check_pages(
            lambda p: ranking_archive.query(db, {"page": p, "pageSize": 41}), total
        )
        info = first["day"]
        assert first["dates"] == [DAY] and info["signals"] == total
        assert info["total"] == info["scored"] == len(CODES)
        assert info["picked"] == 10 and info["minScore"] == 75
        assert info["states"] == Counter(row[3] for row in book.rows)
        frozen = ranking_archive.query(db, {"picked": 1})
        assert frozen["total"] == 10
        assert sorted(frozen["rows"], key=signal_key) == sorted(picks["rows"], key=signal_key)
        symbol = ranking_archive.query(db, {"code": CODES[0]})
        live = book.page({"picked": "", "code": CODES[0]})
        assert symbol["member"] == "scored" and symbol["total"] == 12
        assert sorted(symbol["rows"], key=signal_key) == sorted(live["rows"], key=signal_key)
        queried = perf_counter()
    archived = path.stat().st_size
    del book

    # An intentional threshold change makes a second publication for this date easy to detect.
    repeat_start = perf_counter()
    repeated = build(100)
    repeat_end = perf_counter()
    assert repeated.info["threshold"] == 100 and repeated.info["saved"] is False
    with closing(Store(path)) as store:
        db = store.connection
        assert ranking_archive.query(db, {"pageSize": 41}) == first
        assert ranking_archive.query(db, {"page": total + 1, "pageSize": 41}) == last
        assert ranking_archive.query(db, {"picked": 1}) == frozen
        assert db.execute("SELECT count(*) FROM journal15_signals").fetchone()[0] == total
        assert db.execute("PRAGMA foreign_key_check").fetchone() is None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return dict(
        symbols=len(CODES),
        strategies=len(multi_strategy.STRATEGIES),
        signals=total,
        picked=info["picked"],
        statuses=info["states"],
        repeated_saved=repeated.info["saved"],
        seed_seconds=round(first_start - started, 3),
        build_and_freeze_seconds=round(built - first_start, 3),
        live_pages_ms=round((paged - paging) * 1000, 1),
        journal_pages_ms=round((queried - paged) * 1000, 1),
        repeat_seconds=round(repeat_end - repeat_start, 3),
        elapsed_seconds=round(perf_counter() - started, 3),
        journal_growth_mib=round((archived - seeded) / 2**20, 2),
        peak_rss_mib=round(peak / (2**20 if sys.platform == "darwin" else 1024), 1),
    )


if __name__ == "__main__":
    with (
        TemporaryDirectory(prefix="stockradar-scale15-") as temp,
        patch.object(feeds, "urlopen", side_effect=AssertionError("Network access")) as http,
    ):
        report = run(Path(temp) / "scale.sqlite3")
        http.assert_not_called()
    print(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
