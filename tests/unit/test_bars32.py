"""日线档案、合成修订和旧版数据兼容。仅临时 SQLite 库。"""

import json
import sqlite3
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from radar.app.core import Core
from radar.backtest import joint
from radar.base import timing
from radar.market import bar_inputs, bar_versions, demo, disclosures, maintenance
from radar.market.store import Store
from radar.strategy import formulas

CODE = "600519"
INDEX = "sh000300"
PREV = "2025-12-09"
DAY = "2025-12-10"
NEXT = "2025-12-11"
CLOCK = datetime(2025, 12, 10, 15, 0, 1, 120)


def candle(close=10, day=DAY, **kwargs):
    return (
        dict(date=day, open=10, high=max(12, close), low=min(9, close), close=close, volume=100) | kwargs
    )


class ReplayInputs(unittest.TestCase):
    def test_signals_and_execution_keep_distinct_action_rules(self):
        for changes, signal, execution in (
            ({}, True, True),
            (dict(exRight=True), False, True),
            (dict(adjusted=True), False, False),
            (dict(finalized=False), False, False),
            (dict(volume=0), False, False),
        ):
            with self.subTest(changes=changes):
                raw = json.dumps(candle(**changes))
                row = dict(code=CODE, date=DAY, close=10, data=raw)
                self.assertEqual(bool(bar_inputs.signal_bar(CODE, DAY, 10, raw)), signal)
                self.assertEqual(bool(bar_inputs.paper_bar(row)), execution)


class Versions(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.path = self.home / "live.sqlite3"
        (self.home / "mode").write_text("live")
        blocked = patch("radar.market.quotes.urlopen", side_effect=AssertionError("测试不应联网"))
        self.network = blocked.start()
        self.addCleanup(blocked.stop)
        mocked = patch.object(timing, "now", return_value=CLOCK)
        self.clock = mocked.start()
        self.addCleanup(mocked.stop)
        self.core = Core(self.home)
        self.addCleanup(lambda: self.core.db.close())

    def tearDown(self):
        self.network.assert_not_called()

    @property
    def db(self):
        return self.core.db.connection

    def save(self, *bars, **kwargs):
        self.core.db.save_bars(CODE, bars, **kwargs)

    def versions(self, code=CODE, end=NEXT, **kwargs):
        return bar_versions.versions(self.db, self.core.mode, code, end, **kwargs)

    def query(self, **kwargs):
        return bar_versions.request(self.core, "bars32", kwargs)

    def test_duplicate_noisy_metadata_revisit_and_precise_cutoff(self):
        original = candle(source="来源甲", observed="2021-01-01", seen="2000-01-01")
        self.save(candle(finalized=False))
        self.assertFalse(self.versions())
        self.save(original)
        self.clock.return_value = CLOCK + timedelta(microseconds=1)
        self.save(original, dict(reversed(list(original.items())), finalized=True, seen="1998-08-17"))
        self.save(dict(original, source="相同价格的另一供应商"))
        self.save(candle(11, source="来源乙"))
        self.save(candle(12, finalized=False))
        versions = self.versions()
        a, b = versions[DAY]
        self.assertEqual((a["version"], a["source"], a["seen"]), (1, "来源甲", str(CLOCK)))
        self.assertEqual((b["version"], b["kind"], b["source"]), (2, "revision", "来源乙"))
        self.assertFalse(bar_versions.as_of(versions, CLOCK - timedelta(microseconds=1)))
        self.assertEqual(bar_versions.as_of(versions, CLOCK)[DAY], a)
        self.assertEqual(bar_versions.as_of(versions, b["seen"])[DAY], b)
        self.assertEqual(bar_versions.as_of(versions, DAY)[DAY], b)
        self.clock.return_value = CLOCK + timedelta(days=1)
        self.save(original, candle(9), original)
        self.assertEqual([row["version"] for row in self.versions()[DAY]], list(range(1, 6)))
        self.assertEqual(bar_versions.as_of(self.versions(), DAY)[DAY], b)
        self.assertEqual(bar_versions.as_of(self.versions(), NEXT)[DAY]["version"], 5)
        self.assertEqual(self.core.db.bars(CODE), [original])

    def test_old_live_baseline_never_backdates_or_repeats(self):
        path = self.home / "old.sqlite3"
        row = candle(day=PREV, source="旧资料", seen="2000-01-01")
        with closing(sqlite3.connect(path)) as old, old:
            old.execute("""CREATE TABLE bars(code TEXT,date TEXT,close REAL,data TEXT,finalized INTEGER,
                               PRIMARY KEY (code,date))""")
            old.executemany(
                "INSERT INTO bars VALUES(?,?,?,?,?)",
                ((CODE, PREV, 10, json.dumps(row), 1), (CODE, DAY, 10, json.dumps(candle()), 0)),
            )
        with closing(Store(path)) as upgraded:
            versions = bar_versions.versions(upgraded.connection, "live", CODE, DAY)
            self.assertEqual(set(versions), {PREV})
            (first,) = versions[PREV]
            self.assertEqual(
                (first["seen"], first["kind"], first["source"]), (str(CLOCK), "baseline", "旧资料")
            )
            self.assertEqual(bar_versions.as_of(versions, PREV), {})
            self.assertEqual(bar_versions.as_of(versions, CLOCK)[PREV]["bar"]["close"], 10)
            self.assertFalse(upgraded.bars(CODE)[1]["finalized"])
        self.clock.return_value += timedelta(days=1)
        with closing(Store(path)) as reopened:
            self.assertEqual(bar_versions.versions(reopened.connection, "live", CODE, DAY), versions)

    def test_direct_sql_replacement_withdrawal_deletion_reinstatement(self):
        sql = "INSERT OR REPLACE INTO bars VALUES(?,?,?,?,?)"
        row = (CODE, DAY, 10, json.dumps(candle()))
        with self.db:
            self.db.execute(sql, (*row, 1))
            self.db.execute(sql, (*row, 1))
            self.db.execute(sql, (*row, 0))
            self.db.execute("UPDATE bars SET finalized=1")
            self.db.execute("UPDATE bars SET finalized=0")
            self.db.execute("UPDATE bars SET finalized=1")
        self.clock.return_value += timedelta(days=1)
        with self.db:
            self.db.execute("DELETE FROM bars")
        self.core.switch("live")
        history = self.versions()
        self.assertEqual(
            [r["kind"] for r in history[DAY]],
            ["first", "withdrawn", "restored", "withdrawn", "restored", "deleted"],
        )
        self.assertEqual(bar_versions.bounds(self.core), (DAY, DAY))
        self.assertEqual(bar_versions.as_of(history, DAY)[DAY]["bar"]["close"], 10)
        self.assertIsNone(bar_versions.as_of(history, NEXT)[DAY]["bar"])
        self.save(candle())
        self.assertEqual(self.versions()[DAY][-1]["kind"], "restored")
        with self.db:
            self.db.execute("UPDATE bars SET code='600036'")
        self.assertEqual(self.versions()[DAY][-1]["kind"], "deleted")
        self.assertEqual(self.versions("600036")[DAY][-1]["bar"]["close"], 10)

    def test_invalid_correction_masks_previous_valid_close(self):
        self.save(candle())
        with self.db:
            self.db.execute("UPDATE bars SET close=11")
            self.db.execute("UPDATE bars SET data='bad'")
        for item in self.versions()[DAY][1:]:
            self.assertIsNone(item["bar"])
            self.assertTrue(item["reason"])
        self.assertIsNone(bar_versions.as_of(self.versions(), None)[DAY]["bar"])
        self.assertEqual(self.query()["rows"][1]["previousClose"], 10)
        self.save(candle())
        self.assertEqual(self.versions()[DAY][-1]["bar"]["close"], 10)

    def test_csv_and_direct_source_do_not_change_market_json(self):
        path = self.home / "sample.csv"
        path.write_text(
            "code,name,date,open,high,low,close,volume\n"
            f"{CODE},示例,{PREV},10,12,9,10,100\n"
            f"{CODE},示例,{DAY},10,12,9,11,100\n",
            encoding="utf-8",
        )
        self.core.import_daily(path)
        self.assertEqual({r["source"] for r in self.query()["rows"]}, {"本地 CSV"})
        self.assertFalse(any("source" in b for b in self.core.db.bars(CODE)))
        self.save(candle(12, source="更新源"), source="后备源")
        self.save(candle(10))
        self.assertEqual(
            [r["source"] for r in self.versions()[DAY]], ["本地 CSV", "更新源", "来源未注明"]
        )

    def test_warmup_benchmark_cutoff_close_and_late_arrival(self):
        self.clock.return_value = CLOCK.replace(hour=14)
        self.core.db.save_bars(INDEX, [candle()])
        benchmark = self.versions(INDEX)
        self.assertEqual(bar_versions.bounds(self.core), ("", ""))
        self.assertFalse(bar_versions.as_of(benchmark, self.clock.return_value))
        self.assertEqual(bar_versions.as_of(benchmark, DAY + " 15:00:00")[DAY]["version"], 1)
        self.save(candle(), candle(day=NEXT))
        self.clock.return_value = CLOCK + timedelta(days=1)
        self.save(candle(day=PREV))
        self.assertEqual(list(self.versions(end=DAY)), [PREV, DAY])
        self.assertEqual(list(self.versions(start=DAY)), [DAY, NEXT])
        self.assertEqual(list(bar_versions.as_of(self.versions(), DAY)), [DAY])
        self.assertEqual(list(bar_versions.as_of(self.versions(), NEXT)), [PREV, DAY, NEXT])
        self.assertEqual(bar_versions.bounds(self.core), (PREV, NEXT))
        self.assertEqual(self.query(code=INDEX)["total"], 1)

    def test_atomic_batches_outer_rollback_and_archive_failure(self):
        with self.assertRaises(ValueError):
            self.save(candle(), candle(day=PREV, high=float("nan")), source="回滚")
        self.assertFalse(self.versions())
        self.assertFalse(self.core.db.bars(CODE))
        self.db.execute("BEGIN")
        self.save(candle())
        self.db.rollback()
        self.assertFalse(self.versions())
        self.assertFalse(self.core.db.bars(CODE))
        self.db.execute("""CREATE TEMP TRIGGER fail32 BEFORE INSERT ON main.bars32
            WHEN NEW.version=2 BEGIN SELECT RAISE(ABORT,'无法保存新版'); END""")
        self.save(candle())
        with self.assertRaisesRegex(sqlite3.IntegrityError, "无法保存新版"):
            self.save(candle(day=PREV), candle(11))
        self.assertEqual(self.core.db.bars(CODE), [candle()])
        self.assertEqual([r["source"] for r in self.query()["rows"]], ["来源未注明"])

    def test_bad_clock_and_unverifiable_seen(self):
        self.save(candle())
        self.clock.return_value -= timedelta(microseconds=1)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "时钟"):
            self.save(candle(11))
        self.assertEqual(self.core.db.bars(CODE), [candle()])
        with self.db:
            self.db.execute("UPDATE bars32 SET seen=''")
        with self.assertRaisesRegex(ValueError, "采集时间"):
            self.versions()

    def test_read_only_backup_contains_records_but_no_triggers(self):
        self.save(candle(), candle(11))
        expected = self.versions()
        backup = maintenance.create_backup(self.home, "live")
        with closing(sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)) as copy:
            self.assertFalse(copy.execute("SELECT 1 FROM sqlite_schema WHERE type='trigger'").fetchone())
            self.assertEqual(bar_versions.versions(copy, "live", CODE, DAY), expected)
            self.assertEqual(copy.total_changes, 0)

    def test_query_paging_and_filters(self):
        self.assertEqual(self.query()["total"], 0)
        self.save(candle(day=PREV), *(candle(10 + i) for i in range(22)))
        latest = self.query(page=1, revisedOnly=True)
        self.assertEqual((latest["days"], latest["changedDays"], latest["total"]), (2, 1, 22))
        self.assertEqual((latest["first"], latest["last"], latest["pages"]), (PREV, DAY, 2))
        item = latest["rows"][0]
        self.assertEqual((item["bar"]["close"], item["previousClose"]), (31, 30))
        self.assertEqual(item["previousBar"]["volume"], 100)
        self.assertEqual(item["previousSeen"], str(CLOCK))
        other = self.query(code=CODE, day=DAY, version=1)
        self.assertEqual(other["page"], 2)
        self.assertEqual([r["version"] for r in other["rows"]], [2, 1])
        self.assertFalse(self.query(day=NEXT)["rows"])
        self.assertFalse(self.query(day=PREV, revisedOnly=True)["rows"])
        for bad in (
            dict(code="DROP"),
            dict(day="2025-02-29"),
            dict(revisedOnly=1),
            dict(page=True),
            dict(version=1),
            dict(day=DAY, version=23),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.query(**bad)
        json.dumps(latest, allow_nan=False)

    def test_demo_isolated_signal_change_and_original_history(self):
        self.save(candle())
        live = self.query()
        self.core.switch("demo")
        original = self.core.db.bars(CODE)
        self.assertEqual(original, demo.history(CODE))
        self.assertEqual(bar_versions.bounds(self.core), (original[0]["date"], original[-1]["date"]))
        ledger = self.query(code=CODE, revisedOnly=True)
        self.assertEqual((ledger["total"], ledger["changedDays"]), (4, 2))
        history = self.versions()
        for day in ("2025-11-25", DAY):
            first, amended = history[day]
            self.assertEqual(first["source"], "合成演示")
            self.assertEqual(bar_versions.as_of(history, day)[day], first)
            self.assertEqual(bar_versions.as_of(history, amended["seen"])[day], amended)
            for cutoff, expected in ((day, False), (None, True)):
                rows = [
                    v["bar"] for v in bar_versions.as_of(history, cutoff).values() if v["day"] <= day
                ]
                self.assertIs(formulas.evaluate(joint._DEFAULT, rows, day)["matched"], expected)
            data = disclosures.snapshots_db(self.db, "demo", [CODE], [day])[CODE][day]
            self.assertGreater(data["stock"]["main"], 0)
            self.assertGreaterEqual(data["report"]["roe"], 5)
        self.assertEqual(self.core.db.bars(CODE), original)
        self.core.switch("live")
        self.assertEqual(self.query(), live)
        self.core.switch("demo")
        self.assertEqual(self.query(code=CODE, revisedOnly=True), ledger)
