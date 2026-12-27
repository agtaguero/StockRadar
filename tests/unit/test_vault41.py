"""Only temporary profiles, synthetic passwords and generated statements."""

import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from radar.app import core
from radar.app import migration_archive as p
from radar.app import vault as v
from radar.backtest import historical_universe as replay32
from radar.backtest import historical_universe_engine as sim32
from radar.base import channels as ch
from radar.base import database as driver
from radar.market import backup_media
from radar.market import maintenance as m
from radar.workers import collector as collector41
from radar.workers import monitor_worker as sentinel34
from tests.support.file_permissions45 import assert_private, symbolic

PASS = "testing-密码-012"
NEXT = "new-example-012"
C = "600036"


class Vault(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(driver.activate, None)
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.other = self.root / "other"
        self.home.mkdir(mode=0o700)
        (self.home / "mode").write_text("live")
        c = core.Core(self.home)
        c.db.watch(C, "自选", "私人样例")
        c.db.close()
        self.db = self.home / "live.sqlite3"
        self.box = self.home / driver.MARKER
        self.channel = self.home / ch.PRIVATE
        ch.write(self.channel, {"sample": "synthetic-token"})
        self.pack = self.root / "extra.srb"

    def symbol(self, home=None):
        c = core.Core(home or self.home)
        try:
            return c.db.connection.execute("SELECT code,note FROM watch WHERE code=?", (C,)).fetchone()[
                :
            ]
        finally:
            c.db.close()

    def test_password_protection_and_ordinary_reader(self):
        self.assertEqual(self.symbol(), (C, "私人样例"))
        v.transition(self.home, PASS, enable=True)
        self.assertFalse(self.db.read_bytes().startswith(b"SQLite format"))
        self.assertNotIn("私人样例".encode(), self.db.read_bytes())
        self.assertNotIn(b"synthetic-token", self.channel.read_bytes())
        self.assertEqual(ch.read(self.channel)["sample"], "synthetic-token")
        assert_private(self, self.box)
        self.assertNotIn(PASS.encode(), self.box.read_bytes())
        db = sqlite3.connect(self.db)
        try:
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("select * from watch")
        finally:
            db.close()
        driver.activate(None)
        with self.assertRaises(ValueError):
            core.Core(self.home)
        with self.assertRaises(ValueError):
            v.unlock(self.home, NEXT)
        self.assertFalse(driver.active())
        v.unlock(self.home, PASS)
        self.assertEqual(self.symbol()[0], C)
        with self.assertRaises(ValueError):
            v.transition(self.home, NEXT, enable=False)
        v.rotate(self.home, PASS, NEXT)
        with self.assertRaises(ValueError):
            v.verify(self.home, PASS)
        v.transition(self.home, NEXT, enable=False)
        self.assertTrue(self.db.read_bytes().startswith(b"SQLite format"))
        self.assertFalse(self.box.exists())
        self.assertEqual(self.symbol()[0], C)
        self.assertIn(b"synthetic-token", self.channel.read_bytes())

    def test_protection_covers_old_managed_backups_and_scan(self):
        db = sqlite3.connect(self.home / "live.scan.sqlite3")
        db.executescript("CREATE TABLE lab(value); INSERT INTO lab VALUES('private-scan');")
        db.close()
        clear = m.create_backup(self.home, "live")
        v.transition(self.home, PASS, enable=True)
        self.assertFalse(clear.exists())
        self.assertNotIn(b"private-scan", (self.home / "live.scan.sqlite3").read_bytes())
        row = m.list_backups(self.home, "live")[0]
        self.assertTrue(row["encrypted"])
        c = core.Core(self.home)
        c.db.watch(C, "")
        c.db.close()
        m.restore_backup(self.home, "live", row["name"])
        self.assertEqual(self.symbol()[0], C)
        v.transition(self.home, PASS, enable=False)
        self.assertEqual(len(m.list_backups(self.home, "live")), 2)
        self.assertIn(
            b"private-scan", next((self.home / "backups" / "live").glob("*.scan.sqlite3")).read_bytes()
        )

    def test_backup_restore_encrypted_mode(self):
        v.transition(self.home, PASS, enable=True)
        path = m.create_backup(self.home, "live")
        self.assertNotIn(b"SQLite format 3", path.read_bytes()[:20])
        with self.assertRaises(ValueError):
            m.restore_backup(self.home, "demo", path.name)
        m.restore_backup(self.home, "live", path.name)
        self.assertEqual(self.symbol()[0], C)

    def test_rollback_between_replacements(self):
        original = self.db.read_bytes()
        replace = v.host45.replace

        def fault(a, b):
            if str(a).endswith(".new") and Path(b) == self.db:
                raise OSError("interrupted")
            return replace(a, b)

        with patch.object(v.host45, "replace", side_effect=fault), self.assertRaises(OSError):
            v.transition(self.home, PASS, enable=True)
        self.assertFalse(driver.active())
        self.assertEqual(original, self.db.read_bytes())
        self.assertFalse(self.box.exists())
        self.assertFalse((self.home / v.TX).exists())
        self.assertEqual(ch.read(self.channel)["sample"], "synthetic-token")
        self.assertEqual(self.symbol()[0], C)

    def test_interrupted_before_and_after_commit(self):
        for after in (False, True):
            actual = v.recover

            def interrupted(home):
                if (home / v.TX / v.MANIFEST).exists():
                    raise InterruptedError("offline")
                return actual(home)

            replace = v.host45.replace

            def fault(src, dst):
                if dst == self.box and not after:
                    raise OSError
                return replace(src, dst)

            with (
                patch.object(v, "recover", side_effect=interrupted),
                patch.object(v.host45, "replace", side_effect=fault),
                self.assertRaises(InterruptedError),
            ):
                v.transition(self.home, PASS, enable=True)
            driver.activate(None)
            v.recover(self.home)
            self.assertEqual(driver.protected(self.home), after)
            if after:
                v.unlock(self.home, PASS)
            self.assertEqual(self.symbol()[0], C)
            self.assertFalse((self.home / v.TX).exists())

    def test_low_space_and_hardlinks(self):
        with (
            patch("radar.app.vault.shutil.disk_usage", return_value=type("Fake", (), dict(free=1))()),
            self.assertRaisesRegex(ValueError, "空间"),
        ):
            v.transition(self.home, PASS, enable=True)
        (self.home / "demo.sqlite3").hardlink_to(self.db)
        with self.assertRaises(ValueError):
            v.transition(self.home, PASS, enable=True)
        self.assertTrue(self.db.read_bytes().startswith(b"SQLite format"))
        with self.assertRaises(ValueError):
            v.wrap("123", os.urandom(32))

    def test_symlink_in_profile(self):
        symbolic(self.home / "demo.sqlite3", self.db)
        with self.assertRaises(ValueError):
            v.transition(self.home, PASS, enable=True)
        self.assertTrue(self.db.read_bytes().startswith(b"SQLite format"))

    def test_tampered_settings_and_marker(self):
        v.transition(self.home, PASS, enable=True)
        raw = self.channel.read_bytes()
        self.channel.write_bytes(raw[:-2] + b"00")
        with self.assertRaises(ValueError):
            ch.read(self.channel, strict=True)
        raw = self.box.read_bytes()
        self.box.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        with self.assertRaises(ValueError):
            v.verify(self.home, PASS)

    def test_replay_with_encrypted_readonly_workers(self):
        v.transition(self.home, PASS, enable=True)
        c = core.Core(self.home)
        try:
            c.switch("demo")
            params = replay32.prepare(c, replay32.options(c, {})["defaults"])
            result = sim32.compute(self.home / "demo.sqlite3", params)
            self.assertGreater(result["summary"]["matched"], 0)
            self.assertEqual(len(c.q), 52)
        finally:
            c.db.close()

    def test_portable_cross_profiles(self):
        p.export(self.home, "live", self.pack, PASS)
        self.assertNotIn("私人样例".encode(), self.pack.read_bytes())
        self.assertNotIn(b"synthetic-token", self.pack.read_bytes())
        self.other.mkdir()
        (self.other / "mode").write_text("live")
        core.Core(self.other).db.close()
        v.transition(self.other, NEXT, enable=True)
        p.restore(self.other, "live", self.pack, PASS)
        self.assertEqual(self.symbol(self.other)[0], C)
        self.assertFalse((self.other / ch.PRIVATE).exists())
        self.assertTrue(all(r["encrypted"] for r in m.list_backups(self.other, "live")))
        back = self.root / "other.srb"
        p.export(self.other, "live", back, NEXT)
        driver.activate(None)
        p.restore(self.home, "live", back, NEXT)
        self.assertEqual(self.symbol()[0], C)

    def test_portable_tamper_wrong_key_and_scope_leave_db_unchanged(self):
        p.export(self.home, "live", self.pack, PASS)
        original = self.db.read_bytes()
        data = self.pack.read_bytes()
        with self.assertRaisesRegex(ValueError, "密码"):
            p.restore(self.home, "live", self.pack, NEXT)
        with self.assertRaisesRegex(ValueError, "行情库"):
            p.restore(self.home, "demo", self.pack, PASS)
        with self.assertRaisesRegex(ValueError, "同名"):
            p.export(self.home, "live", self.pack, PASS)
        with self.assertRaisesRegex(ValueError, "目录"):
            p.export(self.home, "live", self.home / "bad.srb", PASS)
        for invalid in (
            data[:80],
            data[:-1],
            data[:180] + bytes([data[180] ^ 1]) + data[181:],
            data + b"tail",
        ):
            self.pack.write_bytes(invalid)
            with self.assertRaises(ValueError):
                p.restore(self.home, "live", self.pack, PASS)
            self.assertEqual(original, self.db.read_bytes())
        self.assertEqual(m.list_backups(self.home, "live"), [])

    def test_external_daily_directory_offline_retry(self):
        backup_media.directory(self.home, self.root, PASS)
        self.assertNotIn(PASS.encode(), (self.home / backup_media.CONFIG).read_bytes())
        local = m.create_backup(self.home, "live", daily=True)
        self.assertTrue(local.exists())
        saved = backup_media.info(self.home)
        self.assertTrue((self.root / saved["lastFile"]).exists())
        self.assertEqual(saved["state"], "已保存")
        self.assertIsNone(m.create_backup(self.home, "live", daily=True))
        self.assertEqual(len(list(self.root.glob("*.srb"))), 1)
        with (
            patch.object(backup_media, "_package", side_effect=OSError("unmounted")),
            self.assertRaisesRegex(ValueError, "本机备份成功"),
        ):
            m.create_backup(self.home, "live")
        self.assertEqual(len(m.list_backups(self.home, "live")), 2)
        backup_media.forget(self.home)
        self.assertFalse(backup_media.info(self.home)["folder"])
        self.assertTrue((self.root / saved["lastFile"]).exists())

    def test_encrypted_child_pipe_without_external_requests(self):
        self.c = core.Core(self.home)
        self.c.db.watch(C, "")
        self.c.db.close()
        ch.write(self.home / collector41.CONFIG, dict(collector41.DEFAULT, enabled=True))
        v.transition(self.home, PASS, enable=True)
        child = sentinel34.start(self.home, lock=collector41.LOCK, command_name="--archive")
        try:
            limit = time.monotonic() + 8
            while time.monotonic() < limit and not ch.read(self.home / collector41.HEART).get("beat"):
                if child.poll() is not None:
                    break
                time.sleep(0.05)
            self.assertNotIn(driver.key().hex(), repr(child.args))
            self.assertTrue(collector41.running(self.home))
            self.assertTrue(ch.read(self.home / collector41.HEART)["beat"])
        finally:
            ch.write(self.home / collector41.CONFIG, collector41.DEFAULT)
            self.assertEqual(child.wait(timeout=6), 0)
