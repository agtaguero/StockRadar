"""Release file selection has to work without Git and across both platforms."""

import hashlib
import importlib.util
import os
import re
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.release.verify_release import verify_source
from tests.upgrade.windows_upgrade60 import check_cleanup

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
        names = ["app/ui/shared/chart.js", "app/docs/USER-GUIDE.md", "app/radar/__init__.py"]
        script = self.policy.script(names)
        current, previous = script.split("!macro cleanPrevious base marker")
        self.assertIn(r"app\radar\core.py", previous)
        self.assertNotIn(r"app\radar\core.py", current)
        self.assertIn(r"app\docs\USER-GUIDE.md", previous)
        self.assertIn(r"app\docs\USER-GUIDE.md", current)
        self.assertIn(r"app\ui\shared\chart.js", current)
        self.assertNotIn(r"app\ui\shared\chart.js", previous)
        self.assertNotIn("RMDir /r", script)
        self.assertNotIn("*", script)
        for macro in current, previous:
            for folder in re.findall(r'RMDir "([^"]+)"', macro):
                self.assertIn(f'GetFileAttributesW(w "{folder}")', macro)
            self.assertIn("IntOp $8 $8 & 0x410", macro)
            self.assertIn("${If} $8 = 0x10", macro)
        setup = (ROOT / "packaging/windows/setup.nsi").read_text(encoding="utf-8")
        self.assertEqual(setup.count("!insertmacro cleanPrevious"), 1)
        self.assertIn('!insertmacro readOwner "$OldDir"', setup)
        self.assertIn("FileSeek $0 0 END $2", setup)
        self.assertIn("StrLen $1 $OwnerMarker", setup)
        self.assertIn("${OrIf} $1 <> $2", setup)
        self.assertEqual(setup.count('!insertmacro cleanPayload "$OldDir"'), 1)
        self.assertIn(
            '${If} $OwnerMarker S== "StockRadar ${VERSION}"\n'
            '      !insertmacro cleanPayload "$OldDir"\n'
            "    ${Else}\n"
            '      !insertmacro cleanPrevious "$OldDir" "$OwnerMarker"\n'
            "    ${EndIf}",
            setup,
        )
        self.assertIn('${If} $OwnerMarker S!= "StockRadar ${VERSION}"', setup)

    def test_generated_removals_match_each_released_inventory(self):
        # Read the generated NSIS instructions, not just the input file. The
        # first Windows ZIP had four more files than the 4.5.0 source tag.
        previous = self.policy.script(["app/ui/shared/app.js"]).split("!macro cleanPrevious")[1]
        markers = re.findall(
            r'\$\{If\} \$\{marker\} S== "StockRadar ([0-9.]+)"\s+StrCpy \$9 (\d+)', previous
        )
        self.assertIn("StrCpy $9 0", previous)
        self.assertEqual(len(markers), 23)
        introduced = {}
        threshold = 0
        for line in previous.splitlines():
            if match := re.fullmatch(r"\s*\$\{If\} \$9 >= (\d+)", line):
                threshold = int(match[1])
            if 'Delete "' in line:
                self.assertGreater(threshold, 0)
                path = (
                    line.strip().removeprefix('Delete "${base}\\').removesuffix('"').replace("\\", "/")
                )
                self.assertNotIn(path, introduced)
                introduced[path] = threshold

        # SHA-256 of each complete version followed by its sorted ZIP paths,
        # one LF after every field. This includes all runtime and license files.
        digest = hashlib.sha256()
        for version, index in markers:
            paths = {p for p, first in introduced.items() if first <= int(index)}
            paths.remove("Uninstall.exe")
            paths.remove("StockRadar.install")
            if version == "6.6.1":
                self.assertNotIn("app/radar/tools662.py", paths)
            if version == "6.6.2":
                self.assertIn("app/radar/tools662.py", paths)
                self.assertEqual(len(paths), 1067)
                flat = r"app/(?:radar/[^/]+\.py|ui/[^/]+\.(?:css|js)|docs/[^/]+\.md)"
                self.assertEqual(sum(bool(re.fullmatch(flat, p)) for p in paths), 498)
            digest.update(("\n".join([version, *sorted(paths)]) + "\n").encode("ascii"))
        self.assertEqual(
            digest.hexdigest(), "249ea313a6bffdc4da79df5f0ca56547ab741140bf67cc5094f3a8b5394924f5"
        )

    def test_old_file_listing_cannot_select_arbitrary_content(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "paths.txt"
            for name in ("../file.py", "ui/*.js", "app/a.py", "docs/x/../y.md", "radar/key.pem"):
                path.write_text("[4.5.0]\n" + name + "\n", encoding="ascii")
                with self.subTest(name=name), self.assertRaises(ValueError):
                    self.policy.releases(path)
            accepted = self.policy.PREVIOUS.read_text(encoding="ascii")
            path.write_text(accepted.replace("[6.6.2]", "[6.6.9]"), encoding="ascii")
            with self.assertRaises(ValueError):
                self.policy.releases(path)

    def test_upgrade_probes_follow_only_the_renamed_directory(self):
        for version in ("6.0.0", "6.6.2"):
            with self.subTest(version=version):
                self.check_renamed_directory(version)

    def check_renamed_directory(self, version):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            current = root / "Programs/StockRadar"
            old = current.with_name("old.tmp")
            unrelated = current.with_name("other")
            names = ("app/radar/core.py", "app/ui/app.js", "runtime/python.exe", "StockRadar.install")
            plan = "app/docs/plan-6.6.2.md"
            if version == "6.6.2":
                names += (plan, "app/radar/agent662.py", "app/ui/plan662.js")
            foreign = (plan if version == "6.0.0" else "app/radar/app/core.py", "app/ui/shared/app.js")
            for name in names:
                path = current / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("StockRadar " + version, encoding="ascii")
            unrelated.mkdir()
            check_cleanup("seed", current, root)
            current.rename(old)
            current.mkdir()
            with self.assertRaises(AssertionError):
                check_cleanup("verify", current, root)
            for name in names:
                if name != plan:
                    (old / name).unlink()
            if version == "6.6.2":
                with self.assertRaisesRegex(AssertionError, re.escape(plan)):
                    check_cleanup("verify", current, root)
                (old / plan).unlink()
            check_cleanup("verify", current, root)
            for name in foreign:
                probe = old / name
                original = probe.read_bytes()
                probe.write_text("changed", encoding="ascii")
                with self.assertRaisesRegex(AssertionError, re.escape(name)):
                    check_cleanup("verify", current, root)
                probe.write_bytes(original)
