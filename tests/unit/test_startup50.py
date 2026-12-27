"""Check the database boundary used on every desktop startup, including SQLCipher."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from radar.app import core
from radar.base import database as sql41
from radar.market import demo
from radar.market.store import Store
from radar.portfolio import workspace as cockpit35
from radar.workers import monitor_worker as sentinel34


class Startup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def test_one_transaction_per_library_then_normal_writes(self):
        original = sql41.connect
        commits = []
        elapsed = []

        def observe(*args, **kwargs):
            db = original(*args, **kwargs)
            db.set_trace_callback(
                lambda sql: (
                    commits.append(sql.upper()) if sql.upper().startswith(("BEGIN", "COMMIT")) else None
                )
            )
            return db

        with patch.object(sql41, "connect", observe):
            for mode, fresh in [("live", True), ("demo", True), ("demo", False), ("live", False)]:
                (self.home / "mode").write_text(mode)
                commits.clear()
                start = perf_counter()
                c = core.Core(self.home)
                elapsed.append((mode, fresh, round(1000 * (perf_counter() - start))))
                with closing(c.db):
                    db = c.db.connection
                    self.assertEqual(commits, ["BEGIN IMMEDIATE;", "COMMIT"])
                    self.assertFalse(db.in_transaction)
                    self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                    self.assertGreaterEqual(db.execute("PRAGMA synchronous").fetchone()[0], 2)
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                    self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
                    self.assertEqual(len(c.q), 52 if mode == "demo" else 0)
                    self.assertIs(c.lifecycle._db, db)
                    c.db.watch("600519", "独立提交", "保存")
                    c.lifecycle.subscribe("600519", "短线")
                    with closing(original(str(self.home / (mode + ".sqlite3")))) as second:
                        self.assertEqual(
                            second.execute("SELECT note FROM watch WHERE code='600519'").fetchone()[0],
                            "保存",
                        )
                        self.assertTrue(
                            second.execute("SELECT 1 FROM lifecycle_subscriptions").fetchone()
                        )
        print("Library startup ms (mode, new, time)", elapsed, flush=True)

    def test_interrupted_demo_rolls_back_then_retries(self):
        original = demo.history
        calls = []

        def fail(code, *args, **kwargs):
            calls.append(code)
            if len(calls) > 10:
                raise RuntimeError("interrupted")
            return original(code, *args, **kwargs)

        with patch.object(demo, "history", fail), self.assertRaisesRegex(RuntimeError, "interrupted"):
            core.Core(self.home)
        with closing(sqlite3.connect(self.home / "demo.sqlite3")) as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master").fetchall())
        self.assertFalse((self.home / "mode").exists())
        c = core.Core(self.home)
        with closing(c.db):
            self.assertEqual(cockpit35.preferences(c.db.connection)["nav"], "daily")
            self.assertEqual(len(c.q), 52)
            self.assertEqual(c.db.connection.execute("SELECT COUNT(*) FROM bars").fetchone()[0], 8320)
            self.assertEqual(c.db.connection.execute("SELECT COUNT(*) FROM watch").fetchone()[0], 8)
            self.assertEqual(c.db.connection.execute("SELECT COUNT(*) FROM positions").fetchone()[0], 3)

    def test_failure_during_switch_preserves_both_libraries(self):
        c = core.Core(self.home)
        self.addCleanup(lambda: c.db.close())
        c.switch("live")
        c.db.watch("600519", "关注", "keep this")
        c.switch("demo")
        old = c.db

        def failing(db):
            with db:
                db.execute("DELETE FROM watch")
                db.execute("CREATE TABLE staged(name TEXT)")
            raise ValueError("setup stopped")

        with (
            patch.object(sentinel34, "setup", failing),
            self.assertRaisesRegex(ValueError, "setup stopped"),
        ):
            c.switch("live")
        self.assertIs(c.db, old)
        self.assertEqual(c.mode, "demo")
        self.assertEqual((self.home / "mode").read_text(), "demo")
        self.assertEqual(len(c.q), 52)
        c.switch("live")
        with c.db.connection as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='staged'").fetchall())
            self.assertEqual(db.execute("SELECT note FROM watch").fetchone()[0], "keep this")

    def test_cipher_failure_and_retry_keep_encryption(self):
        self.addCleanup(sql41.activate, None)
        sql41.activate(bytes(range(32)))
        (self.home / "mode").write_text("live")
        with (
            patch.object(sentinel34, "setup", side_effect=RuntimeError("interrupted")),
            self.assertRaises(RuntimeError),
        ):
            core.Core(self.home)
        c = core.Core(self.home)
        with closing(c.db):
            c.db.position("600519", 123, 100)
            self.assertEqual(cockpit35.preferences(c.db.connection)["nav"], "daily")
        with closing(Store(str(self.home / "live.sqlite3"))) as store:
            self.assertFalse(store.connection.execute("PRAGMA cipher_integrity_check").fetchall())
            self.assertEqual(store.connection.execute("SELECT qty FROM positions").fetchone()[0], 100)
        with (self.home / "live.sqlite3").open("rb") as f:
            self.assertNotEqual(f.read(16), b"SQLite format 3\x00")
