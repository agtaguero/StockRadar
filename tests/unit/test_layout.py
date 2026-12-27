"""Release file selection has to work without Git and across both platforms."""

import importlib.util
import os
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.release.verify_release import verify_source

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("distribution_layout", ROOT / "packaging/layout.py")
layout = importlib.util.module_from_spec(spec)
spec.loader.exec_module(layout)


class DistributionLayout(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tree = Path(folder.name).resolve()
        for directory, names in layout.FILES.items():
            for name in names.split():
                self.write(f"{directory}/{name}".lstrip("/"))
        for image in layout.IMAGES:
            self.write(f"docs/images/{image}.png")

    def write(self, path):
        target = self.tree / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(path, encoding="utf-8")

    def test_only_reviewed_directories_and_types(self):
        common = ("radar/base/calendar.py", "ui/pages/portfolio/list.js", "ui/shared/chart.css")
        extra = (
            "tests/__init__.py",
            "tests/unit/test_calendar.py",
            "tests/desktop/desktop_calendar.py",
            "tests/integration/calendar_workers.py",
            "tests/release/verify.py",
            "tests/support/fixtures.py",
            "tests/fixtures/ledger_inputs_6_6_2.json",
            "tests/fixtures/ledger_expected_6_6_2.json",
            "tests/upgrade/migrate.py",
            "tools/measure.py",
        )
        private = (
            "ui/unused.js",
            "ui/unused.css",
            "ui/pages/unreviewed/module.js",
            "ui/pages/portfolio/.old.js",
            "ui/shared/notes.md",
            "docs/images/personal.png",
            "radar/app/__pycache__/local.py",
            "radar/app/credentials.json",
            "tests/unit/recordings/session.py",
            "tests/fixtures/user.json",
            "tests/private/holdings.csv",
            "tools/local/bench.py",
        )
        for name in common + extra + private:
            self.write(name)
        desktop = set(layout.desktop_files(self.tree))
        source = set(layout.source_files(self.tree))
        self.assertTrue(set(common) <= desktop < source)
        self.assertTrue(set(extra) <= source - desktop)
        self.assertTrue(set(private).isdisjoint(source))

    @unittest.skipIf(os.name == "nt", "Linux 构建机检查符号链接和文件名大小写")
    def test_links_and_cross_platform_collisions_stop_packaging(self):
        self.write("radar/base/market.py")
        link = self.tree / "radar/base/Market.py"
        link.symlink_to(self.tree / "README.md")
        with self.assertRaisesRegex(ValueError, "链接"):
            layout.source_files(self.tree)
        link.unlink()
        self.write("radar/base/Market.py")
        with self.assertRaisesRegex(ValueError, "重复"):
            layout.source_files(self.tree)
        link.unlink()
        (self.tree / "tests/unit").symlink_to(self.tree / "radar", target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "链接"):
            layout.source_files(self.tree)

    def test_compare_extracted_archive_to_checked_out_files(self):
        # Also exercise verification against a source archive without .git.
        for name in ("ROADMAP", "USER-GUIDE", "UPGRADING", "WINDOWS"):
            self.write(f"docs/{name}.md")
        self.write("radar/app/window.py")
        shutil.copyfile(ROOT / "packaging/layout.py", self.tree / "packaging/layout.py")
        with TemporaryDirectory() as temp:
            archive = shutil.copytree(self.tree, Path(temp) / "source")
            verify_source(archive, self.tree)
            path = archive / "radar/app/window.py"
            path.write_text("changed", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "源码内容不同"):
                verify_source(archive, self.tree)
            path.unlink()
            with self.assertRaisesRegex(RuntimeError, "清单差异"):
                verify_source(archive, self.tree)


class WindowsOwnership(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "windows_ownership", ROOT / "packaging/windows/ownership.py"
        )
        cls.policy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.policy)

    def test_upgrade_cleanup_is_limited_to_verified_flat_files(self):
        before = self.policy.retired_files([])
        self.assertEqual(len(before), 498)
        names = ["app/ui/shared/chart.js", "app/docs/USER-GUIDE.md", "app/radar/__init__.py"]
        self.assertEqual(self.policy.retired_files(names), before - set(names))
        script = self.policy.script(names)
        previous, current = script.split("!macro cleanPayload base")
        self.assertIn(r"app\radar\core.py", previous)
        self.assertNotIn(r"app\radar\core.py", current)
        self.assertNotIn(r"app\docs\USER-GUIDE.md", previous)
        self.assertIn(r"app\docs\USER-GUIDE.md", current)
        self.assertIn(r"app\ui\shared\chart.js", current)
        self.assertNotIn("RMDir /r", script)
        self.assertNotIn("*", script)
        self.assertIn("GetFileAttributesW", previous)
        self.assertIn("0x400", current)
        setup = (ROOT / "packaging/windows/setup.nsi").read_text(encoding="utf-8")
        self.assertEqual(setup.count("!insertmacro cleanPrevious"), 1)
        self.assertIn('!insertmacro cleanPrevious "$OldDir"', setup)

    def test_old_file_listing_cannot_select_arbitrary_content(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "paths.txt"
            for name in ("../file.py", "ui/*.js", "app/a.py", "docs/x/../y.md", "radar/key.pem"):
                path.write_text(name, encoding="ascii")
                with self.subTest(name=name), self.assertRaises(ValueError):
                    self.policy.retired_files([], listing=path)
