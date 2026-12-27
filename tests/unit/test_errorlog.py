"""The local error trail keeps code locations and never the text of an exception."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import radar
from radar.base import error_log as errorlog
from radar.base import quote_fields
from radar.market import quotes as feeds

ROOT = Path(radar.__file__).resolve().parents[1]
SECRET = "600519 /home/user/private sk-secret 12345.67"


class Trail(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        for target, name in ((sys, "excepthook"), (threading, "excepthook")):
            quiet = patch.object(target, name, lambda *args: None)
            quiet.start()
            self.addCleanup(quiet.stop)
        errorlog.install(self.home, "app", "6.0.6")
        self.addCleanup(errorlog.uninstall)
        self.file = self.home / "logs" / "app.log"

    def capture(self, exc):
        try:
            raise exc
        except type(exc) as caught:
            errorlog.record(caught)

    def test_type_and_place_without_message(self):
        try:
            try:
                sqlite3.connect(":memory:").execute(f"SELECT '{SECRET}' FROM missing")
            except sqlite3.Error as exc:
                raise RuntimeError(SECRET) from exc
        except RuntimeError as exc:
            errorlog.record(exc)
        self.capture(FileNotFoundError(2, "missing", "/home/user/private"))
        raw = self.file.read_text()
        for part in ("600519", "private", "secret", "12345"):
            self.assertNotIn(part, raw)
        first, second = errorlog.recent(self.home)
        self.assertEqual(first["error"], ["RuntimeError", "sqlite3.OperationalError SQLITE_ERROR"])
        self.assertRegex(first["at"][0], r"^lib/test_errorlog\.py:\d+ test_type_and_place")
        self.assertEqual(second["error"], ["FileNotFoundError ENOENT"])
        if os.name != "nt":
            self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)

    def test_program_files_keep_their_relative_path(self):
        try:
            quote_fields.symbol("invalid")
        except ValueError as exc:
            errorlog.record(exc, fatal=True)
        self.assertRegex(errorlog.recent(self.home)[0]["at"][-1], r"^radar/base/quote_fields\.py:\d+ symbol$")

    def test_known_layers_and_legacy_frames_only(self):
        for filename in ("radar/feeds.py", "radar/market/quotes.py", "radar/base/quote_fields.py"):
            self.assertEqual(errorlog._place(str(ROOT / filename)), filename)
            self.assertRegex(filename + ":17 read", errorlog._LINE)
        for filename in ("radar/private/notes.py", "radar/base/sub/notes.py", "radar/../notes.py"):
            self.assertEqual(errorlog._place(filename), "lib/notes.py")
            self.assertNotRegex(filename + ":17 read", errorlog._LINE)

    def test_normal_results_are_skipped_but_bugs_are_kept(self):
        self.capture(feeds.FeedError("超时"))
        self.capture(InterruptedError("stop"))
        self.capture(ValueError("请输入正数"))
        errorlog.record(None)
        self.assertFalse(self.file.exists())
        self.capture(ValueError("invalid literal for int()"))
        self.assertEqual(len(errorlog.recent(self.home)), 1)

    def test_repeats_are_counted(self):
        with patch.object(errorlog.time, "monotonic") as clock:
            for at in (0, 5, 10, errorlog.REPEAT + 1):
                clock.return_value = at
                self.capture(KeyError("x"))
        rows = errorlog.recent(self.home)
        self.assertEqual([r.get("repeated", 0) for r in rows], [0, 2])

    def test_rotation_is_bounded(self):
        with patch.object(errorlog, "LIMIT", 1500), patch.object(errorlog, "REPEAT", -1):
            for _ in range(60):
                self.capture(KeyError("x"))
        self.assertLessEqual(self.file.stat().st_size, 1500)
        self.assertLessEqual(self.file.with_suffix(".log.1").stat().st_size, 1500)
        self.assertEqual(len(list(self.file.parent.iterdir())), 2)

    def test_uncaught_errors_in_threads_and_main(self):
        thread = threading.Thread(target=lambda: 1 / 0, name="market-sweep")
        thread.start()
        thread.join()
        try:
            raise ValueError("请核对")
        except ValueError as exc:
            sys.excepthook(type(exc), exc, exc.__traceback__)
        rows = errorlog.recent(self.home)
        self.assertEqual([r["error"][0] for r in rows], ["ZeroDivisionError", "ValueError"])
        self.assertEqual(rows[0]["thread"], "market-sweep")

    def test_unwritable_log_never_raises(self):
        with patch.object(errorlog.os, "open", side_effect=PermissionError):
            self.capture(KeyError("x"))
        blocked = self.home / "file"
        blocked.write_text("")
        errorlog.uninstall()
        errorlog.install(blocked, "app", "6.0.6")
        self.capture(KeyError("x"))

    def test_edited_file_cannot_inject_text_into_an_export(self):
        self.capture(KeyError("x"))
        good = json.loads(self.file.read_text())
        with self.file.open("a") as out:
            for bad in (
                {**good, "error": [SECRET]},
                {**good, "at": ["持仓 600519"]},
                {**good, "thread": "a b"},
                {**good, "thread": "account-600519"},
                {**good, "error": "private"},
                {**good, "at": ["/home/user/private.py:1 run"]},
                {**good, "at": ["private"]},
                {**good, "error": {"ValueError": SECRET}},
                {**good, "error": []},
                {**good, "error": ["ValueError"] * 5},
                {**good, "at": good["at"] * (errorlog.FRAMES + 1)},
                {k: v for k, v in good.items() if k != "time"},
            ):
                out.write(json.dumps(bad) + "\n")
            out.write(json.dumps({**good, "note": SECRET}) + "\n{broken\n")
        rows = errorlog.recent(self.home)
        self.assertEqual(len(rows), 2)
        self.assertNotIn("private", json.dumps(rows))

    def test_custom_thread_labels_are_not_recorded(self):
        def worker():
            self.capture(RuntimeError(SECRET))

        t = threading.Thread(target=worker, name="account-600519")
        t.start()
        t.join()
        self.assertNotIn("600519", self.file.read_text())
        self.assertEqual(errorlog.recent(self.home)[0]["thread"], "other")

    def test_oversized_or_nested_lines_are_skipped_without_losing_valid_ones(self):
        self.capture(RuntimeError("x"))
        with self.file.open("ab") as out:
            out.write(b"[" * 2000 + b"]" * 2000 + b"\n" + b" " * 8200 + self.file.read_bytes())
        self.assertEqual(len(errorlog.recent(self.home)), 1)

    def test_separate_process_uses_its_own_file(self):
        code = (
            "import sys;from radar.base import error_log as errorlog;"
            "errorlog.install(sys.argv[1],'monitor','6.0.6');raise KeyError('" + SECRET + "')"
        )
        done = subprocess.run(
            [sys.executable, "-B", "-c", code, str(self.home)],
            cwd=ROOT,
            capture_output=True,
            check=False,
        )
        self.assertEqual(done.returncode, 1)
        rows = errorlog.recent(self.home)
        self.assertEqual([(r["process"], r["error"]) for r in rows], [("monitor", ["KeyError"])])


if __name__ == "__main__":
    unittest.main()
