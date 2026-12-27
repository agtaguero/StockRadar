"""Query lifetimes, native transaction boundaries and staging for both database drivers."""

import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from radar.base import database, write_metrics
from radar.base.data_access import LibraryAccess, ReadAccess
from radar.market.store import StagedWrites, Store


class ScopedAccess(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE items(item TEXT UNIQUE)")
        self.store = LibraryAccess(self.db)

    def test_read_only_capabilities_do_not_touch_the_current_transaction(self):
        self.db.execute("INSERT INTO items VALUES ('uncommitted')")
        reader = ReadAccess(self.db)
        self.assertFalse(hasattr(reader, "run"))
        self.assertFalse(hasattr(reader, "connection"))
        with reader.reading() as view:
            results = view.execute(" SELECT item FROM items")
            for obj in (view, results):
                for attr in (
                    "commit",
                    "rollback",
                    "connection",
                    "close",
                    "executescript",
                    "executemany",
                ):
                    self.assertFalse(hasattr(obj, attr), attr)
            self.assertFalse(hasattr(results, "execute"))
            self.assertEqual([column[0] for column in results.description], ["item"])
            self.assertEqual(results.fetchone(), ("uncommitted",))
            for sql in (
                "UPDATE items SET item='changed'",
                "DELETE FROM items",
                "WITH a AS (SELECT 1) DELETE FROM items",
                "PRAGMA user_version=2",
                "DROP TABLE items",
                "COMMIT",
                "BEGIN",
                "ROLLBACK",
                "SAVEPOINT unexpected",
            ):
                for query in (view.execute, reader.one, reader.rows):
                    with self.subTest(sql=sql), self.assertRaises(ValueError):
                        query(sql)
        with self.assertRaises(RuntimeError):
            _ = results.description
        self.assertTrue(self.db.in_transaction)
        self.db.rollback()
        self.assertEqual(reader.rows("SELECT item FROM items"), [])

    def test_cursor_lifetime_and_failed_reader(self):
        with self.store.reading() as reader:
            stream = iter(reader.execute("SELECT 1 UNION ALL SELECT 2"))
            self.assertEqual(next(stream), (1,))
        with self.assertRaises(RuntimeError):
            next(stream)
        with self.assertRaises(RuntimeError):
            reader.execute("SELECT 1")
        partial = []

        def fail(view):
            partial.append(view.execute("SELECT 3"))
            raise ValueError("cancelled")

        with self.assertRaisesRegex(ValueError, "cancelled"):
            self.store.read(fail)
        with self.assertRaises(RuntimeError):
            partial[0].fetchall()

    def test_independent_write_blocks_retain_commit_order(self):
        changes = []
        self.db.set_trace_callback(changes.append)

        def two_blocks(session):
            before = session.execute("SELECT count(*) FROM items").fetchone()
            self.assertEqual(before, (0,))
            with session:
                result = session.executemany("INSERT INTO items VALUES (?)", ((i,) for i in ("a", "b")))
                self.assertEqual(result.rowcount, 2)
                self.assertEqual(session.total_changes, 2)
            with session:
                self.assertEqual(session.execute("INSERT INTO items VALUES ('c')").lastrowid, 3)
                session.execute("INSERT INTO items VALUES ('b')")

        with self.assertRaises(sqlite3.IntegrityError):
            self.store.run(two_blocks)
        self.assertEqual(self.store.rows("SELECT item FROM items ORDER BY item"), [("a",), ("b",)])
        self.assertEqual(
            [text.strip() for text in changes if text.startswith(("BEGIN", "COMMIT", "ROLLBACK"))],
            ["BEGIN", "COMMIT", "BEGIN", "ROLLBACK"],
        )
        self.assertFalse(self.db.in_transaction)

    def test_write_context_is_explicit_and_cannot_own_schema(self):
        with self.store.session() as session:
            with self.assertRaises(ValueError):
                session.execute("INSERT INTO items VALUES ('a')")
            with session:
                for sql in ("DROP TABLE items", "COMMIT", "END", "ROLLBACK", "PRAGMA query_only=1"):
                    with self.assertRaises(ValueError):
                        session.execute(sql)
                session.execute("INSERT INTO items VALUES ('a')")
        with self.assertRaises(RuntimeError):
            session.execute("SELECT 1")
        with self.assertRaisesRegex(ValueError, "abort"):
            with self.store.writing() as view:
                view.execute("DELETE FROM items")
                raise ValueError("abort")
        self.assertEqual(self.store.one("SELECT item FROM items"), ("a",))

    def test_failed_inner_savepoint_keeps_outer_work_rollbackable(self):
        statements = []
        self.db.set_trace_callback(statements.append)
        self.db.execute("BEGIN")
        with self.store.savepoint() as outer:
            outer.execute("INSERT INTO items VALUES ('a')")
            with self.assertRaisesRegex(ValueError, "abort"):
                with self.store.savepoint() as inner:
                    inner.execute("INSERT INTO items VALUES ('b')")
                    raise ValueError("abort")
            self.assertEqual(outer.execute("SELECT * FROM items").fetchall(), [("a",)])
            self.assertFalse(hasattr(outer, "__enter__"))
        self.assertTrue(self.db.in_transaction)
        self.assertNotIn("COMMIT", statements)
        self.assertEqual(
            [s for s in statements if "plan19_request" in s],
            [
                "SAVEPOINT plan19_request",
                "SAVEPOINT plan19_request",
                "ROLLBACK TO plan19_request",
                "RELEASE plan19_request",
                "RELEASE plan19_request",
            ],
        )
        self.db.rollback()
        self.assertEqual(self.store.rows("SELECT * FROM items"), [])

    def test_opening_transaction_retains_exclusive_control(self):
        self.db.execute("BEGIN")
        staged = LibraryAccess(StagedWrites(self.db))
        with staged.writing() as view:
            view.execute("INSERT INTO items VALUES ('a')")
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(staged.read(lambda db: list(db.execute("SELECT item FROM items"))), [("a",)])
        self.db.rollback()
        self.assertEqual(self.store.rows("SELECT item FROM items"), [])

    def test_sqlite_and_sqlcipher_share_row_and_change_semantics(self):
        self.addCleanup(database.activate, database.key())
        for encrypted in (False, True):
            with self.subTest(encrypted=encrypted), tempfile.TemporaryDirectory() as temp:
                database.activate(os.urandom(32) if encrypted else None)
                with closing(Store(Path(temp) / "demo.sqlite3", demo=True)) as store:
                    expected = store.total_changes
                    with store.writing() as writer:
                        writer.execute("INSERT INTO watch VALUES (?, ?, ?)", ("000001", "自选", "测试"))
                    self.assertEqual(store.total_changes, expected + 1)
                    row = store.one("SELECT * FROM watch WHERE code=?", ("000001",))
                    self.assertEqual(row["note"], "测试")
                    self.assertIsInstance(row, database.Row)
                    size = store.page_bytes()
                    self.assertIs(type(size), int)
                    self.assertGreater(size, 0)
                    self.assertEqual(size, (Path(temp) / "demo.sqlite3").stat().st_size)
                    self.assertEqual(store.write_stats(), write_metrics.snapshot(store.connection))

    def test_slow_writes_identify_the_feature_not_the_adapter(self):
        with tempfile.TemporaryDirectory() as temp:
            with closing(Store(Path(temp) / "demo.sqlite3", demo=True)) as store:
                # Schema creation can also be slow on a loaded machine. Isolate this sample.
                store.connection.write_waits66 = write_metrics.Writes()
                path = write_metrics.PACKAGE / "market/store.py"
                # Model a program frame without an actual wait or query logging.
                sample = "with store.writing() as view:\n    view.execute('DELETE FROM watch')"
                with patch.object(write_metrics, "_now", side_effect=[0, 30000000, 31000000, 59000000]):
                    exec(compile(sample, str(path), "exec"), {"store": store})
                sites = {row["site"] for row in store.write_stats()["slow"]}
                self.assertEqual(sites, {"store.py:1", "store.py:2"})
