import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radar.app import manual as manual41
from radar.app.core import Core
from radar.portfolio import workspace as cockpit35

ROOT = Path(__file__).resolve().parents[2]


class OfflineGuide(unittest.TestCase):
    def test_print_illustrations_refer_to_each_title_once(self):
        chapters = manual41.guide()["chapters"]
        self.assertGreaterEqual(len(chapters), 68)
        titles = [c["title"] for c in chapters]
        steps = (ROOT / "tests/desktop/capture_guide41.py").read_text(encoding="utf-8")
        names = re.findall(r"await (?:screen|capture)\('([^']+)'", steps)
        self.assertCountEqual(names, titles)
        groups = [c["group"] for c in chapters]
        # A group split across the book produces duplicate PDF section headers.
        self.assertEqual(
            [g for i, g in enumerate(groups) if not i or groups[i - 1] != g], list(dict.fromkeys(groups))
        )

    def test_all_destinations_resolve_and_all_pages_have_topics(self):
        js = (ROOT / "ui" / "shared/app.js").read_text()
        names = re.findall(
            r"\b\w+:\s*'([^']+)'", js.split("const pages = {")[1].split("const extensions=")[0]
        )
        topics = manual41.request(None, "manual41", {"path": "not-a-user-file"})["chapters"]
        self.assertGreaterEqual(len(names), 55)
        self.assertEqual(set(names), {p for t in topics for p in t["pages"]})
        self.assertGreaterEqual(len(topics), 55)
        self.assertEqual(len(topics), len({t["title"] for t in topics}))
        for t in topics:
            self.assertGreaterEqual(len(t["lines"]), 3, t["title"])
            self.assertTrue(t["pages"])
            # The app and print companion share a deliberately small, offline syntax.
            for line in t["lines"]:
                self.assertNotRegex(line, r"\*\*|`|\]\(", t["title"])
        for text in (
            "Errno 2",
            "Alt + 1",
            "导出加密迁移包",
            "CSV",
            "F1",
            "T+1",
            "Ctrl + K",
            "日 K",
            "20 日质量",
            "送达记录",
            "Ed25519",
            "60 秒",
        ):
            self.assertIn(text, str(topics))

    def test_frozen_path_and_missing_file_recovery(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(sys, "frozen", True, create=True),
            patch.object(sys, "executable", str(Path(folder) / "StockRadar")),
        ):
            with self.assertRaisesRegex(ValueError, "手册"):
                manual41.guide()
            path = Path(folder) / "docs" / "USER-GUIDE.md"
            path.parent.mkdir()
            path.write_text("缺少目录")
            with self.assertRaisesRegex(ValueError, "手册"):
                manual41.guide()
            path.write_bytes((ROOT / "docs" / path.name).read_bytes())
            self.assertEqual(manual41.guide()["chapters"][0]["title"], "第一次打开")

    def test_hint_stays_dismissed_only_in_this_library(self):
        with tempfile.TemporaryDirectory() as folder:
            c = Core(folder)
            try:
                self.assertNotIn("guide41", cockpit35.preferences(c.db.connection))
                cockpit35.save(c.db.connection, dict(guide41=True))
                cockpit35.save(c.db.connection, dict(finder="j"))
                c.switch("live")
                self.assertNotIn("guide41", cockpit35.preferences(c.db.connection))
            finally:
                c.db.close()
            c = Core(folder)
            try:
                c.switch("demo")
                self.assertTrue(cockpit35.preferences(c.db.connection)["guide41"])
            finally:
                c.db.close()
