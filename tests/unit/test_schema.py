"""Library format boundaries. All profiles and keys are disposable."""

import os
import secrets
import sqlite3
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

import radar
from radar.app import core
from radar.app import migration_archive as portable41
from radar.app import vault as vault41
from radar.base import database as sql41
from radar.base import host as host45
from radar.base import schema
from radar.market import backup_media, demo, maintenance
from radar.market.store import Store
from radar.workers import collector as collector41
from radar.workers import monitor_worker as sentinel34


def _crash_before_commit(home, proof):
    home = Path(home)
    if (home / ".fixture").read_text() != proof:
        raise ValueError("expected temporary fixture")
    connect = sql41.connect
    stamped = False

    def trace(statement):
        nonlocal stamped
        if statement.upper() == "PRAGMA USER_VERSION=2":
            stamped = True
        if stamped and statement.upper() == "COMMIT":
            os._exit(83)

    def interrupt(path, *args, **kwargs):
        db = connect(path, *args, **kwargs)
        if path == str(home / "live.sqlite3"):
            db.execute("PRAGMA cache_size=3")
            db.execute("PRAGMA cache_spill=ON")
            db.set_trace_callback(trace)
        return db

    with patch.object(sql41, "connect", interrupt):
        core.Core(home)


class LibraryVersions(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(sql41.activate, None)
        self.home = Path(tmp.name, "profile")
        self.home.mkdir(mode=0o700)
        (self.home / "mode").write_text("live")
        self.path = self.home / "live.sqlite3"

    def old(self, mode="live"):
        path = self.home / f"{mode}.sqlite3"
        with closing(Store(path, demo=mode == "demo")) as store:
            store.watch("600519", "自选", "升级前")
            if mode == "demo":
                store.save_quotes(demo.quotes()[:1])
            with store.connection as db:
                db.execute("DROP TABLE conflicts42")
                db.execute("PRAGMA user_version=1")
        return path

    def copies(self, mode="live"):
        return list((self.home / "backups" / mode).glob("*-safety-*.sqlite3"))

    def test_each_mode_upgrades_only_on_first_open_and_does_not_mirror(self):
        self.old()
        other = self.old("demo")
        original = other.read_bytes()
        with patch.object(backup_media, "mirror", side_effect=AssertionError):
            app = core.Core(self.home)
            self.addCleanup(lambda: app.db.close())
            self.assertEqual(other.read_bytes(), original)
            self.assertEqual(self.copies("demo"), [])
            for mode in ("live", "demo", "live", "demo"):
                app.switch(mode)
                self.assertEqual(schema.version(app.db.connection), 2)
                (copy,) = self.copies(mode)
                self.assertTrue(maintenance._matches(copy))
                with closing(sql41.connect(copy)) as saved:
                    self.assertEqual(schema.validate(saved, mode, restoring=True), 1)
                    self.assertFalse(
                        saved.execute("SELECT 1 FROM sqlite_schema WHERE name='conflicts42'").fetchone()
                    )

    def wal_upgrade(self):
        self.old()
        setup = sentinel34.setup
        with closing(sql41.connect(self.path, timeout=0.01)) as writer:
            self.assertEqual(writer.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
            writer.execute("PRAGMA wal_autocheckpoint=0")
            with writer:
                writer.execute("UPDATE watch SET note='已提交到 WAL'")
            self.assertGreater(Path(str(self.path) + "-wal").stat().st_size, 0)

            def check(db):
                self.assertEqual(schema.version(db), 1)
                self.assertTrue(sentinel34.running(self.home))
                self.assertTrue(collector41.running(self.home))
                with self.assertRaises(sql41.OperationalError):
                    writer.execute("BEGIN IMMEDIATE")
                (copy,) = self.copies()
                self.assertEqual(copy.read_bytes().startswith(b"SQLite format 3"), not sql41.active())
                with closing(sql41.connect(copy)) as saved:
                    self.assertEqual(schema.validate(saved, "live", restoring=True), 1)
                    self.assertEqual(
                        saved.execute("SELECT note FROM watch").fetchone()[0], "已提交到 WAL"
                    )
                    if sql41.active():
                        self.assertFalse(saved.execute("PRAGMA cipher_integrity_check").fetchall())
                setup(db)

            with patch.object(sentinel34, "setup", check), closing(core.Core(self.home).db) as store:
                self.assertEqual(schema.version(store.connection), 2)
            self.assertFalse(sentinel34.running(self.home))
            self.assertFalse(collector41.running(self.home))

    def test_clear_backup_includes_uncheckpointed_pages_under_writer_reservation(self):
        self.wal_upgrade()

    def test_cipher_backup_includes_uncheckpointed_pages_and_keeps_key(self):
        sql41.activate(secrets.token_bytes(32))
        self.wal_upgrade()

    def test_concurrent_first_opens_recheck_after_writer_lock(self):
        self.old()
        first_read = Barrier(2, timeout=10)
        version = schema.active_version

        def meet(db, **kwargs):
            value = version(db, **kwargs)
            if value == 1 and db.row_factory is sql41.Row and not db.in_transaction:
                first_read.wait()
            return value

        def open_library():
            with closing(core.Core(self.home).db) as store:
                return schema.version(store.connection)

        with patch.object(schema, "active_version", meet), ThreadPoolExecutor(max_workers=2) as pool:
            work = [pool.submit(open_library) for _ in range(2)]
            self.assertEqual([f.result() for f in work], [2, 2])
        self.assertEqual(len(self.copies()), 1)

    def test_process_exit_between_version_write_and_commit_recovers_old_data(self):
        self.old()
        proof = secrets.token_hex(16)
        (self.home / ".fixture").write_text(proof)
        command = [
            sys.executable,
            "-I",
            "-B",
            "-c",
            "import sys, runpy; sys.path.insert(0, sys.argv[1]); "
            "runpy.run_path(sys.argv[2])['_crash_before_commit'](*sys.argv[3:])",
            str(Path(radar.__file__).resolve().parent.parent),
            str(Path(__file__).resolve()),
            str(self.home),
            proof,
        ]
        process = subprocess.run(
            command,
            capture_output=True,
            timeout=60,
            env=dict(os.environ, STOCKRADAR_HOME=str(self.home)),
        )
        self.assertEqual(process.returncode, 83, process.stderr)
        with closing(sql41.connect(self.path)) as db:
            self.assertEqual(schema.active_version(db), 1)
            self.assertFalse(
                db.execute("SELECT 1 FROM sqlite_schema WHERE name='conflicts42'").fetchone()
            )
            self.assertEqual(db.execute("SELECT note FROM watch").fetchone()[0], "升级前")
        (copy,) = self.copies()
        self.assertTrue(maintenance._matches(copy))
        with closing(core.Core(self.home).db) as store:
            self.assertEqual(schema.active_version(store.connection), 2)

    def test_backup_failure_prevents_any_schema_or_data_change(self):
        original = self.old().read_bytes()
        transfer = maintenance._transfer

        def incomplete(src, dst):
            transfer(src, dst)
            dst.execute("DROP TABLE settings")

        for name, side_effect, error in (
            ("_transfer", incomplete, ValueError),
            ("_publish", OSError("disk full"), OSError),
        ):
            with (
                self.subTest(name=name),
                patch.object(maintenance, name, side_effect=side_effect),
                self.assertRaises(error),
            ):
                core.Core(self.home)
            self.assertEqual(self.path.read_bytes(), original)
            self.assertFalse(self.copies())

    def test_legacy_persistent_trigger_is_rejected_before_it_can_run(self):
        with closing(sql41.connect(self.path)) as db, db:
            db.execute("CREATE TABLE bars(code TEXT, date TEXT, close REAL, data TEXT)")
            db.execute("INSERT INTO bars VALUES('600519','2025-12-01',10,'{}')")
            db.execute(
                """CREATE TRIGGER unexpected BEFORE UPDATE ON bars
                   BEGIN SELECT RAISE(ABORT, 'trigger ran'); END"""
            )
        original = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "结构"):
            core.Core(self.home)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse(self.copies())

    def test_failure_to_write_final_marker_rolls_back_all_setup_and_allows_retry(self):
        original = self.old().read_bytes()
        connect = sql41.connect

        def authorize(action, name, value, *ignored):
            if action == sqlite3.SQLITE_PRAGMA and name == "user_version" and value == "2":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        def guarded(path, *args, **kwargs):
            db = connect(path, *args, **kwargs)
            if path == str(self.path):
                db.set_authorizer(authorize)
            return db

        with patch.object(sql41, "connect", guarded), self.assertRaises(sqlite3.DatabaseError):
            core.Core(self.home)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(len(self.copies()), 1)
        with closing(core.Core(self.home).db) as store:
            self.assertEqual(schema.version(store.connection), 2)
            self.assertEqual(store.connection.execute("SELECT note FROM watch").fetchone()[0], "升级前")

    def test_invalid_startup_preference_rolls_back_the_application_tables(self):
        self.old()
        with closing(sql41.connect(self.path)) as db, db:
            db.execute("INSERT INTO settings VALUES('weights15','{}')")
        original = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "权重"):
            core.Core(self.home)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(len(self.copies()), 1)

    def test_existing_writer_prevents_upgrade_restore_and_protection_change(self):
        original = self.old().read_bytes()
        backup = maintenance.create_backup(self.home, "live")
        for name in (collector41.LOCK, sentinel34.LOCK):
            with self.subTest(name=name), (self.home / name).open("a+b") as running:
                host45.exclusive(running)
                with self.assertRaisesRegex(ValueError, "后台积累"):
                    core.Core(self.home)
                with self.assertRaisesRegex(ValueError, "后台积累"):
                    maintenance.restore_backup(self.home, "live", backup.name)
                with self.assertRaisesRegex(ValueError, "后台积累"):
                    vault41.transition(self.home, None, enable=True)
                self.assertEqual(self.path.read_bytes(), original)
                self.assertFalse(self.copies())

    def test_workers_never_create_or_repair_legacy_unknown_or_incomplete_tables(self):
        self.addCleanup(os.umask, os.umask(0o077))
        with closing(sql41.connect(self.path)) as db:
            db.execute("CREATE TABLE bars(code TEXT, date TEXT, close REAL, data TEXT)")
        for version in (0, 1, 2, 3, -1):
            with closing(sql41.connect(self.path)) as db:
                db.execute(f"PRAGMA user_version={version}")
            original = self.path.read_bytes()
            with (
                self.subTest(version=version),
                patch.object(sentinel34, "allowed", return_value=True),
                patch.object(collector41, "current", return_value=True),
                patch.object(sentinel34, "setup", side_effect=AssertionError),
                patch.object(collector41, "setup", side_effect=AssertionError),
            ):
                self.assertEqual(collector41.serve(self.home), 3)
                self.assertEqual(sentinel34.serve(self.home), 3)
                self.assertEqual(self.path.read_bytes(), original)
                self.assertFalse(self.copies())

    def test_collector_opens_current_library_without_persistent_setup(self):
        core.Core(self.home).db.close()
        before = self.path.read_bytes()
        with patch.object(collector41, "setup", side_effect=AssertionError):
            collector41.Context(self.home).db.close()
        self.assertEqual(self.path.read_bytes(), before)
        with closing(sql41.connect(self.path)) as db:
            db.execute("DROP TABLE collect41")
        with self.assertRaises(schema.UnsupportedVersion):
            collector41.Context(self.home)

    def test_future_versions_refused_before_open_backup_conversion_and_restore(self):
        self.old()
        backup = maintenance.create_backup(self.home, "live")
        with closing(sql41.connect(self.path)) as db:
            db.execute("PRAGMA user_version=3")
        original = self.path.read_bytes()
        out = self.home / "converted"
        with self.assertRaises(schema.UnsupportedVersion):
            core.Core(self.home)
        with self.assertRaises(schema.UnsupportedVersion):
            maintenance.create_backup(self.home, "live")
        with self.assertRaises(schema.UnsupportedVersion):
            maintenance.restore_backup(self.home, "live", backup.name)
        with (
            patch.object(portable41, "unpack", side_effect=AssertionError),
            self.assertRaises(schema.UnsupportedVersion),
        ):
            portable41.restore(self.home, "live", self.home.parent / "unused.srb", None)
        with self.assertRaises(schema.UnsupportedVersion):
            sql41.convert(self.path, out, None, secrets.token_bytes(32), mode="live")
        self.assertFalse(out.exists())
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse(self.copies())

    def test_raw_restore_defers_version_until_full_desktop_reopen(self):
        self.old()
        backup = maintenance.create_backup(self.home, "live")
        core.Core(self.home).db.close()
        maintenance.restore_backup(self.home, "live", backup.name)
        with closing(sql41.connect(self.path)) as db:
            self.assertEqual(schema.active_version(db), 1)
        with self.assertRaises(schema.UnsupportedVersion):
            collector41.Context(self.home)
        with closing(core.Core(self.home).db) as store:
            self.assertEqual(schema.active_version(store.connection), 2)
            self.assertTrue(
                store.connection.execute("SELECT 1 FROM sqlite_schema WHERE name='collect41'").fetchone()
            )

    def test_v0_restore_checks_migration_before_replacing_library_or_scan(self):
        with closing(sql41.connect(self.path)) as db, db:
            db.execute("CREATE TABLE bars(code TEXT, date TEXT, close REAL, data TEXT)")
            db.execute("""INSERT INTO bars VALUES('600519','2025-12-01',10,'{}')""")
        app = core.Core(self.home)
        app.db.watch("600519", "自选", "保留")
        app.db.close()
        (backup,) = self.copies()
        old = backup.read_bytes()
        original = self.path.read_bytes()
        scan = self.home / "live.scan.sqlite3"
        scan.write_bytes(b"paused")
        with (
            patch.object(sentinel34, "setup", side_effect=RuntimeError("interrupted")),
            self.assertRaisesRegex(RuntimeError, "interrupted"),
        ):
            maintenance.restore_backup(self.home, "live", backup.name, prepare=app.prepare_restore)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(scan.read_bytes(), b"paused")
        self.assertEqual(self.copies(), [backup])
        safety = maintenance.restore_backup(self.home, "live", backup.name, prepare=app.prepare_restore)
        self.assertEqual(backup.read_bytes(), old)
        with closing(sql41.connect(self.path)) as db:
            self.assertEqual(schema.active_version(db), 2)
            self.assertEqual(db.execute("SELECT finalized FROM bars").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM watch").fetchone()[0], 0)
        with closing(sql41.connect(safety)) as saved:
            self.assertEqual(saved.execute("SELECT note FROM watch").fetchone()[0], "保留")

    def test_legacy_portable_restore_into_cipher_library_preserves_old_archive(self):
        self.old()
        password = secrets.token_urlsafe(20)
        bundle = self.home.parent / "legacy.srb"
        portable41.export(self.home, "live", bundle, password)
        original = bundle.read_bytes()
        vault41.transition(self.home, password, enable=True)
        app = core.Core(self.home)
        app.db.watch("600519", "自选", "导入前")
        app.db.close()
        safety = portable41.restore(self.home, "live", bundle, password, prepare=app.prepare_restore)
        self.assertEqual(bundle.read_bytes(), original)
        self.assertFalse(self.path.read_bytes().startswith(b"SQLite format 3"))
        with closing(sql41.connect(self.path)) as db:
            self.assertEqual(schema.active_version(db), 2)
            self.assertEqual(db.execute("SELECT note FROM watch").fetchone()[0], "升级前")
        with closing(sql41.connect(safety)) as saved:
            self.assertEqual(saved.execute("SELECT note FROM watch").fetchone()[0], "导入前")
        vault41.transition(self.home, password, enable=False)
        versions = []
        for row in maintenance.list_backups(self.home, "live"):
            path = self.home / "backups" / "live" / row["name"]
            self.assertTrue(maintenance._matches(path))
            with closing(sql41.connect(path)) as db:
                versions.append(schema.validate(db, "live", restoring=True))
        self.assertCountEqual(versions, [1, 1, 2])
