"""Bounded diagnostics for synchronous Store writes on both database drivers."""

import json
import sqlite3
import tempfile
import unittest
from collections import namedtuple
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from radar.base import database, write_metrics
from radar.market.store import Store


class ConnectionMetrics(unittest.TestCase):
    def test_frozen_and_source_calls_preserve_only_known_locations(self):
        Code = namedtuple("Code", "co_filename")

        def frame(location, parent=None):
            return SimpleNamespace(f_code=Code(location), f_lineno=41, f_back=parent)

        for caller, expected in (
            ("main.py", "main.py:41"),
            ("radar/market/store.py", "store.py:41"),
            (str(write_metrics.APP_ROOT / "radar/market/store.py"), "store.py:41"),
            ("radar/private/account.py", "other:0"),
            ("../user.py", "other:0"),
        ):
            wrapper = frame(write_metrics._site.__code__.co_filename, frame(caller))
            with self.subTest(caller=caller), patch.object(write_metrics, "__file__", "internal.py"):
                getframe = SimpleNamespace(_getframe=lambda depth: wrapper)
                with patch.object(write_metrics, "sys", getframe):
                    self.assertEqual(write_metrics._site(), expected)

    def test_busy_timeout_on_real_store_and_recovery(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / "not-for-export.sqlite3"
            s = Store(path)
            try:
                db = s.connection
                self.assertEqual(db.execute("PRAGMA busy_timeout").fetchone()[0], 5000)
                db.execute("PRAGMA busy_timeout=50")
                before = write_metrics.snapshot(db)
                other = sqlite3.connect(path)
                try:
                    other.execute("BEGIN IMMEDIATE")
                    with self.assertRaises(sqlite3.OperationalError) as exc:
                        s.watch("600036", "自选", "private-note")
                    self.assertEqual(exc.exception.sqlite_errorcode, sqlite3.SQLITE_BUSY)
                finally:
                    other.close()
                blocked = write_metrics.snapshot(db)
                self.assertEqual(blocked["busyErrors"], before["busyErrors"] + 1)
                self.assertGreater(blocked["over16"], before["over16"])
                self.assertGreaterEqual(blocked["maxMs"], 35)
                self.assertTrue(any(r["site"].startswith("store.py:") for r in blocked["slow"]))
                self.assertFalse(db.in_transaction)
                self.assertFalse(db.execute("SELECT * FROM watch").fetchall())
                s.watch("600036", "自选", "private-note")
                self.assertEqual(db.execute("SELECT note FROM watch").fetchone()[0], "private-note")
                report = json.dumps(write_metrics.snapshot(db), ensure_ascii=False)
                for forbidden in (
                    str(root),
                    "not-for-export",
                    "600036",
                    "自选",
                    "private",
                    "INSERT",
                    "locked",
                ):
                    self.assertNotIn(forbidden, report)
                self.assertGreater(write_metrics.snapshot(db)["calls"], blocked["calls"])
            finally:
                s.close()

    def test_accounting_and_rollback_both_drivers(self):
        for driver in (database.plain, database.cipher()):
            with self.subTest(driver=driver.__name__):
                db = driver.connect(":memory:", factory=write_metrics.factory(driver.Connection))
                self.addCleanup(db.close)
                db.execute("CREATE TABLE t(a UNIQUE)")
                before = write_metrics.snapshot(db)["calls"]
                with db:
                    db.execute("  select 1").fetchone()
                    db.execute("PRAGMA user_version")
                self.assertEqual(write_metrics.snapshot(db)["calls"], before)
                with patch.object(
                    write_metrics, "_now", side_effect=[0, 201_000_000, 300_000_000, 316_000_000]
                ):
                    with db:
                        db.executemany("insert into t values(?)", [(1,), (2,)])
                r = write_metrics.snapshot(db)
                self.assertEqual(r["calls"], before + 2)
                self.assertEqual((r["over16"], r["over200"], r["maxMs"]), (1, 1, 201))
                with self.assertRaises(driver.IntegrityError):
                    with db:
                        db.execute("INSERT INTO t VALUES(3)")
                        db.execute("INSERT INTO t VALUES(2)")
                self.assertEqual(db.execute("SELECT * FROM t").fetchall(), [(1,), (2,)])
                self.assertFalse(db.in_transaction)
                self.assertEqual(write_metrics.snapshot(db)["busyErrors"], 0)
                db.executescript("BEGIN IMMEDIATE; DELETE FROM t;")
                db.commit()
                self.assertFalse(db.execute("SELECT * FROM t").fetchall())

    def test_bounded_numeric_counters_are_independent(self):
        metrics = write_metrics.Writes()
        for i in range(5000):
            metrics.add(16_000_000, False, lambda: self.fail("slow path on short write"))
        for i in range(100):
            metrics.add((101 + i) * 1_000_000, i == 0, lambda: f"store.py:{i}")
        metrics.add(200_000_001, False, lambda: "store.py:999")
        stats = metrics.read()
        self.assertLessEqual(len(stats["slow"]), 12)
        self.assertEqual(
            (stats["calls"], stats["over16"], stats["over200"], stats["busyErrors"]), (5101, 101, 1, 1)
        )
        self.assertEqual(stats["slow"][0]["site"], "store.py:999")
        stats["slow"][0]["site"] = "test mutation"
        self.assertNotIn("mutation", json.dumps(metrics.read()))
        self.assertEqual(write_metrics.Writes().read()["calls"], 0)
