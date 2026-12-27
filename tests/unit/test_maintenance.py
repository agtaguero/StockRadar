"""Every file, including XDG autostart entries, lives under a throwaway directory."""

import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from radar.app.core import Core
from radar.market import maintenance as m
from radar.market.store import Store
from tests.support.file_permissions45 import assert_private, symbolic

DAY = datetime(2026, 2, 6, 12, 0)


def watch(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return dict(db.execute("SELECT code, note FROM watch"))


class PrivateDirectory(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / ("行情 100% #1？" if os.name == "nt" else "行情 100% #1?")
        self.config = self.root / "配置"
        env = patch.dict(os.environ, HOME=tmp.name, XDG_CONFIG_HOME=str(self.config))
        env.start()
        self.addCleanup(env.stop)


@unittest.skipIf(os.name == "nt", "仅 XDG 桌面，Windows 登录项由 windows_payload45 验证")
class LoginTests(PrivateDirectory):
    def setUp(self):
        super().setUp()
        self.path = self.config / "autostart" / "stockradar.desktop"

    def test_query_and_disable_without_consent_create_nothing(self):
        self.assertFalse(m.autostart_enabled())
        self.assertFalse(m.set_autostart(False))
        for value in (None, 1, "true"):
            with self.assertRaises(ValueError):
                m.set_autostart(value)
        with self.assertRaises(ValueError):
            m.set_autostart(True, home=self.root / "a\nHidden=true")
        exe = self.root / "invalid=exe"
        exe.symlink_to(sys.executable)
        with patch.object(sys, "executable", str(exe)), self.assertRaises(ValueError):
            m.set_autostart(True)
        self.assertFalse(self.config.exists())

    def test_source_virtualenv_and_default_xdg_path(self):
        del os.environ["XDG_CONFIG_HOME"]
        exe = self.root / "虚拟环境 python"
        exe.symlink_to(sys.executable)
        path = self.root / ".config/autostart/stockradar.desktop"
        with patch.object(sys, "executable", str(exe)), patch.object(sys, "frozen", False, create=True):
            self.assertTrue(m.set_autostart(True, home=self.home))
            self.assertTrue(m.autostart_enabled())
            self.assertTrue(m.set_autostart(True, home=self.home))
            with self.assertRaises(ValueError):
                m.set_autostart(True, home=self.root)
        entry = path.read_text()
        self.assertIn(f'"{exe}"', entry)
        self.assertIn(f'"{Path(m.__file__).resolve().parents[2] / "main.py"}"', entry)
        self.assertIn(f'"STOCKRADAR_HOME={str(self.home).replace("%", "%%")}"', entry)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertFalse(m.set_autostart(False))
        self.assertFalse(path.exists())

    def test_frozen_exec_escapes_field_codes_and_reserved_characters(self):
        exe = self.root / '观潮 %u "test" $HOME \\ `'
        exe.symlink_to(sys.executable)
        with patch.object(sys, "executable", str(exe)), patch.object(sys, "frozen", True, create=True):
            m.set_autostart(True)
        (line,) = [line for line in self.path.read_text().splitlines() if line.startswith("Exec=")]
        expected = r'观潮 %%u \\"test\\" \\$HOME \\\\ \\`'
        self.assertEqual(line, f'Exec=/usr/bin/env "{self.root}/{expected}"')
        if shutil.which("desktop-file-validate"):
            subprocess.run(["desktop-file-validate", str(self.path)], check=True, capture_output=True)

    def test_other_or_edited_entries_are_never_removed_or_overwritten(self):
        m.set_autostart(True)
        edited = self.path.read_text().replace("Terminal=false", "Terminal=true")
        for data in (edited, "[Desktop Entry]\nType=Application\nName=用户创建\n"):
            self.path.write_text(data)
            self.assertFalse(m.autostart_enabled())
            for enabled in (True, False):
                with self.assertRaises(ValueError):
                    m.set_autostart(enabled)
                self.assertEqual(self.path.read_text(), data)

    def test_no_relative_config_or_symlinked_file_or_directory(self):
        with patch.dict(os.environ, XDG_CONFIG_HOME="relative"):
            with self.assertRaises(ValueError):
                m.set_autostart(True)
        other = self.root / "other"
        other.mkdir()
        self.config.mkdir(mode=0o700)
        self.path.parent.symlink_to(other)
        with self.assertRaises(ValueError):
            m.set_autostart(True)
        self.assertFalse(list(other.iterdir()))
        self.path.parent.unlink()
        self.path.parent.mkdir(mode=0o700)
        self.path.symlink_to(other / "not-created")
        for enabled in (True, False):
            with self.assertRaises(ValueError):
                m.set_autostart(enabled)
        self.assertTrue(self.path.is_symlink())
        self.assertFalse(list(other.iterdir()))


class SnapshotTests(PrivateDirectory):
    def setUp(self):
        super().setUp()
        self.db = self.home / "live.sqlite3"
        self.scan = self.home / "live.scan.sqlite3"
        self.store = Store(self.db)
        self.addCleanup(self.store.close)
        self.store.watch("600000", "自选", "之前")

    def local(self, **kwargs):
        return m.create_backup(self.home, "live", **kwargs)

    def test_concurrent_daily_uses_committed_wal_pages_only(self):
        con = self.store.connection
        con.execute("PRAGMA journal_mode=WAL")
        self.store.watch("600000", "自选", "已提交")
        con.execute("UPDATE watch SET note='未提交'")
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.local(daily=True, now=DAY), range(4)))
        self.assertEqual(results.count(None), 3)
        backup = next(path for path in results if path)
        self.assertEqual(watch(backup), {"600000": "已提交"})
        self.assertEqual(list(backup.parent.iterdir()), [backup])
        assert_private(self, backup)
        assert_private(self, backup.parent)
        self.assertEqual(con.execute("SELECT note FROM watch").fetchone()[0], "未提交")
        con.rollback()

    def test_daily_by_beijing_date_prunes_only_old_automatic_files_per_mode(self):
        self.assertEqual(m.list_backups(self.home, "live"), [])
        self.assertFalse((self.home / "backups").exists())
        manual = self.local(now=DAY)
        same_time = self.local(now=DAY)
        self.assertNotEqual(manual, same_time)
        Store(self.home / "demo.sqlite3").close()
        demo = m.create_backup(self.home, "demo", daily=True, now=DAY)
        first = self.local(now=DAY, daily=True)
        utc = DAY.replace(tzinfo=timezone.utc, hour=15, minute=59)
        self.assertIsNone(self.local(daily=True, now=utc))
        self.assertIsNotNone(self.local(daily=True, now=utc + timedelta(minutes=1)))
        for day in range(2, 8):
            self.local(daily=True, now=DAY + timedelta(days=day))
        rows = m.list_backups(self.home, "live")
        self.assertEqual([r["kind"] for r in rows], ["daily"] * 7 + ["manual"] * 2)
        self.assertEqual(rows[0]["time"], "2026-02-13 12:00:00")
        self.assertEqual(rows[6]["time"], "2026-02-07 00:00:00")
        self.assertEqual(rows[-1]["size"], manual.stat().st_size)
        self.assertFalse(first.exists())
        self.assertTrue(manual.is_file() and same_time.is_file() and demo.is_file())
        self.assertEqual([r["name"] for r in m.list_backups(self.home, "demo")], [demo.name])

    def test_failed_daily_cannot_prune_previous_or_publish_partial_files(self):
        first = self.local(daily=True, keep=1, now=DAY)
        with patch.object(m, "_publish", side_effect=OSError("写入失败")):
            with self.assertRaises(OSError):
                self.local(daily=True, keep=1, now=DAY + timedelta(days=1))
        self.assertEqual(list(first.parent.iterdir()), [first])
        first.write_bytes(first.read_bytes()[:-16])
        self.assertEqual(m.list_backups(self.home, "live"), [])
        self.assertIsNotNone(self.local(daily=True, keep=1, now=DAY))
        self.assertTrue(first.is_file())
        for value in (0, -1, True, 0.1):
            with self.assertRaises(ValueError):
                self.local(daily=True, keep=value, now=DAY)

    def test_restore_and_undo_including_scan_archives_and_other_mode(self):
        backup = self.local()
        self.store.watch("600000", "自选", "之后")
        self.store.close()
        old = backup.read_bytes()
        other = self.home / "demo.scan.sqlite3"
        other.write_bytes(b"demo")
        for suffix in ("", "-wal", "-shm", "-journal"):
            part = Path(str(self.scan) + suffix)
            part.touch(mode=0o600)
            part.write_text("scan" + suffix)
        safety = m.restore_backup(self.home, "live", backup.name)
        self.assertEqual(backup.read_bytes(), old)
        self.assertEqual(watch(self.db), {"600000": "之前"})
        self.assertEqual(watch(safety), {"600000": "之后"})
        self.assertEqual(other.read_bytes(), b"demo")
        for suffix in ("", "-wal", "-shm", "-journal"):
            self.assertFalse(Path(str(self.scan) + suffix).exists())
            archive = safety.with_name(safety.stem + ".scan.sqlite3" + suffix)
            self.assertEqual(archive.read_text(), "scan" + suffix)
        self.assertEqual({r["kind"] for r in m.list_backups(self.home, "live")}, {"manual", "safety"})
        with closing(Store(self.db)) as reopened:
            self.assertEqual(reopened.connection.execute("PRAGMA application_id").fetchone()[0], 0)
            self.assertEqual(watch(self.local()), {"600000": "之前"})
        m.restore_backup(self.home, "live", safety.name)
        self.assertEqual(watch(self.db), {"600000": "之后"})
        self.local(daily=True, keep=1, now=DAY)
        self.local(daily=True, keep=1, now=DAY + timedelta(days=1))
        self.assertTrue(safety.is_file())

    def test_core_reload_restores_demo_settings_positions_subscriptions_and_report(self):
        self.store.close()
        core = Core(self.home)
        self.addCleanup(lambda: core.db.close())
        self.assertEqual(core.mode, "demo")
        core.db.configure({"dailyBackup": False})
        core.lifecycle.subscribe("600519", "波段", close_only=True)
        with core.db.connection as db:
            db.execute("""INSERT INTO reports VALUES('2025-12-17','{"date":"2025-12-17","picks":[]}')""")
        before = core.db.snapshot()
        backup = m.create_backup(core.home, core.mode)
        core.db.configure({"dailyBackup": True})
        core.db.position("600519", 0, 0)
        core.db.close()
        m.restore_backup(core.home, core.mode, backup.name)
        core.switch("demo")
        self.assertFalse(core.config["dailyBackup"])
        self.assertEqual(core.db.snapshot(), before)
        self.assertEqual(core.lifecycle.subscriptions()[0]["code"], "600519")
        self.assertEqual(core.last_report()["date"], "2025-12-17")
        self.assertEqual(watch(self.db), {"600000": "之前"})
        self.assertIsNotNone(m.create_backup(core.home, core.mode, daily=True))

    def prepare_restore(self):
        backup = self.local()
        self.store.watch("600000", "自选", "需保留")
        self.store.close()
        self.scan.touch(mode=0o600)
        self.scan.write_bytes(b"resume")
        return backup

    def assert_preserved(self):
        self.assertEqual(watch(self.db), {"600000": "需保留"})
        self.assertEqual(self.scan.read_bytes(), b"resume")

    def test_invalid_names_modified_and_cross_mode_files_are_rejected_before_safety(self):
        backup = self.prepare_restore()
        Store(self.home / "demo.sqlite3").close()
        demo = m.create_backup(self.home, "demo")
        for name in (
            None,
            str(backup),
            "../" + backup.name,
            "./" + backup.name,
            demo.name,
            "live.sqlite3",
        ):
            with self.assertRaises(ValueError):
                m.restore_backup(self.home, "live", name)
        backup.write_bytes(demo.read_bytes())
        self.assertEqual(m.list_backups(self.home, "live"), [])
        with self.assertRaisesRegex(ValueError, "模式"):
            m.restore_backup(self.home, "live", backup.name)
        self.assert_preserved()
        changed = self.local()
        with closing(sqlite3.connect(changed)) as con:
            con.execute("UPDATE watch SET note='被改动'")
            con.commit()
        with self.assertRaisesRegex(ValueError, "内容"):
            m.restore_backup(self.home, "live", changed.name)
        self.assert_preserved()
        self.assertFalse(list(backup.parent.glob("*-safety-*")))

    def test_schema_version_and_startup_json_are_verified_even_with_valid_digest(self):
        self.prepare_restore()
        for sql in (
            "DROP TABLE alerts",
            "ALTER TABLE bars RENAME COLUMN close TO absent",
            "PRAGMA user_version=999",
            "INSERT INTO settings VALUES('growth', 'not-json')",
            "CREATE TRIGGER unexpected AFTER UPDATE ON watch BEGIN SELECT 1; END",
        ):
            with self.subTest(sql=sql):
                backup = self.local()
                with closing(sqlite3.connect(backup)) as con:
                    con.execute(sql)
                    con.commit()
                prefix = backup.name.rsplit("-", 1)[0]
                new = backup.rename(backup.with_name(f"{prefix}-{m._digest(backup, prefix)}.sqlite3"))
                with self.assertRaises(ValueError):
                    m.restore_backup(self.home, "live", new.name)
                self.assert_preserved()
        self.assertFalse(list(backup.parent.glob("*-safety-*")))

    def test_restore_failure_before_safety_or_mid_transaction_preserves_database_and_scan(self):
        backup = self.prepare_restore()
        with patch.object(m, "_publish", side_effect=OSError("磁盘已满")):
            with self.assertRaises(OSError):
                m.restore_backup(self.home, "live", backup.name)
        self.assert_preserved()
        original = m._transfer

        def fail_after_first_page(source, target):
            def interrupt(status, remaining, total):
                self.assertGreater(remaining, 0)
                raise sqlite3.OperationalError("写入中断")

            if self.scan.exists():
                return original(source, target)  # Safety copy
            source.backup(target, pages=1, progress=interrupt)

        with patch.object(m, "_transfer", fail_after_first_page):
            with self.assertRaisesRegex(sqlite3.OperationalError, "写入中断"):
                m.restore_backup(self.home, "live", backup.name)
        self.assert_preserved()
        (safety,) = backup.parent.glob("*-safety-*.sqlite3")
        self.assertEqual(watch(safety), {"600000": "需保留"})

    def test_busy_destination_times_out_and_rolls_back_scan_archive(self):
        backup = self.prepare_restore()
        with closing(sqlite3.connect(self.db)) as con, patch.object(m, "_BUSY_TIMEOUT", 0):
            con.execute("BEGIN IMMEDIATE")
            with self.assertRaises(sqlite3.OperationalError):
                m.restore_backup(self.home, "live", backup.name)
        self.assert_preserved()

    def test_no_external_links_or_non_database_paths(self):
        backup = self.prepare_restore()
        outside = backup.rename(self.root / "outside")
        backup.hardlink_to(outside)
        self.assertEqual(m.list_backups(self.home, "live"), [])
        with self.assertRaises(ValueError):
            m.restore_backup(self.home, "live", backup.name)
        self.assert_preserved()
        with self.assertRaises(ValueError):
            m.create_backup(self.home, "../other")
        with self.assertRaises(FileNotFoundError):
            m.create_backup(self.home, "demo")
        self.assertFalse((self.home / "demo.sqlite3").exists())

    def test_symbolic_paths_rejected_for_restore_and_export(self):
        backup = self.prepare_restore()
        outside = backup.rename(self.root / "outside")
        symbolic(backup, outside)
        self.assertEqual(m.list_backups(self.home, "live"), [])
        with self.assertRaises(ValueError):
            m.restore_backup(self.home, "live", backup.name)
        backup.unlink()
        outside.rename(backup)
        symbolic(Path(str(self.scan) + "-wal"), self.root / "absent")
        with self.assertRaises(ValueError):
            m.restore_backup(self.home, "live", backup.name)
        self.assert_preserved()
        hidden = backup.parent.rename(self.root / "moved")
        symbolic(backup.parent, hidden)
        self.assertEqual(m.list_backups(self.home, "live"), [])
        with self.assertRaises(ValueError):
            self.local()
        self.assert_preserved()
        target = self.root / "导出"
        target.touch(mode=0o600)
        link = self.root / "链接"
        symbolic(link, target)
        with self.assertRaises(ValueError):
            m.export_backup(self.home, "live", link)

    def test_export_includes_wal_and_preserves_destination_on_failure(self):
        self.store.connection.execute("PRAGMA journal_mode=WAL")
        self.store.watch("600000", "自选", "已提交")
        target = self.root / "手动导出.sqlite3"
        target.touch(mode=0o600)
        target.write_bytes(b"original")
        with patch.object(m, "_transfer", side_effect=sqlite3.OperationalError("占用中")):
            with self.assertRaises(sqlite3.OperationalError):
                m.export_backup(self.home, "live", target)
        self.assertEqual(target.read_bytes(), b"original")
        self.assertEqual(m.export_backup(self.home, "live", target), target)
        self.assertEqual(watch(target), {"600000": "已提交"})
        link = self.root / "链接"
        link.hardlink_to(target)
        for path in (self.db, self.home / "demo.sqlite3", self.local(), link):
            with self.assertRaises(ValueError):
                m.export_backup(self.home, "live", path)
        link.unlink()
        Path(str(target) + "-wal").touch()
        with self.assertRaises(ValueError):
            m.export_backup(self.home, "live", target)
