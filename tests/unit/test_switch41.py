"""Never redirect the old form to an incompletely initialized stock library."""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radar.app import core


class ChangeMode(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.c = core.Core(self.home)
        self.addCleanup(lambda: self.c.db.close())
        self.before = self.c.db
        self.quotes = self.c.q
        self.other = self.home / "live.sqlite3"

    def intact(self):
        self.assertEqual(self.c.mode, "demo")
        self.assertEqual(self.c.pref.read_text(), "demo")
        self.assertIs(self.c.db, self.before)
        self.assertIs(self.c.q, self.quotes)
        self.assertEqual(len(self.c.state()["quotes"]), 52)
        self.assertFalse(list(self.home.glob(".mode-*")))

    def test_corrupt_other_database(self):
        blob = b"damaged file" * 1500
        self.other.write_bytes(blob)
        with self.assertRaises(sqlite3.DatabaseError):
            self.c.switch("live")
        self.intact()
        self.assertEqual(self.other.read_bytes(), blob)

    def test_failed_migration_after_open_and_retry(self):
        with (
            patch("radar.market.security_status.setup", side_effect=OSError("storage")),
            self.assertRaises(OSError),
        ):
            self.c.switch("live")
        self.intact()
        self.c.switch("live")
        self.assertEqual(self.c.q, {})
        self.assertEqual(self.c.pref.read_text(), "live")
        self.c.switch("demo")
        self.assertEqual(self.c.q, self.quotes)

    def test_damaged_settings_dont_replace_original_profile(self):
        with (
            patch.object(core.Store, "settings", side_effect=ValueError("invalid data")),
            self.assertRaises(ValueError),
        ):
            self.c.switch("live")
        self.intact()

    def test_failed_preference_write(self):
        with patch.object(Path, "replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.c.switch("live")
        self.intact()
