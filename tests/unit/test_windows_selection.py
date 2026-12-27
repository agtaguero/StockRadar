"""Exercise Windows tag selection and isolated interpreter setup on either CI host."""

import json
import os
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tests.release import windows_release46, windows_suite45
from tests.release.windows_selection import TagTests, installed_script

TESTS = Path(__file__).resolve().parents[1]


class WindowsSelection(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def test_grouped_checkout_never_falls_back_to_an_old_flat_script(self):
        tests = self.root / "tests"
        (tests / "unit").mkdir(parents=True)
        (tests / "test_update46.py").touch()
        tree = TagTests(tests)
        with self.assertRaisesRegex(ValueError, "未发现"):
            tree.shared()
        with self.assertRaisesRegex(ValueError, "test_update46"):
            tree.release_units()
        with self.assertRaisesRegex(ValueError, "windows_upgrade60"):
            tree.has("upgrade", "windows_upgrade60")

    def test_source_desktop_samples_use_fresh_processes(self):
        with patch.object(subprocess, "run") as run, patch("builtins.print"):
            windows_suite45.desktop_samples(TESTS)
        self.assertEqual(
            [call.args[0][5] for call in run.call_args_list],
            [
                "tests.desktop.desktop_plan662",
                "tests.desktop.desktop_agent662",
                "tools.assistant_performance662",
                "tools.daily_performance65",
                "tools.window_scale64",
            ],
        )
        self.assertEqual(run.call_args_list[-1].args[0][6:], ["--quick", "--trace"])
        for call in run.call_args_list:
            self.assertEqual(call.args[0][:5], [sys.executable, "-B", "-X", "utf8", "-m"])
            self.assertEqual(call.kwargs["cwd"], TESTS.parent)
            self.assertEqual(call.kwargs["env"]["QT_QPA_PLATFORM"], "windows")

    def test_flat_and_grouped_installation_order_and_isolation(self):
        legacy = self.root / "tests"
        legacy.mkdir()
        for stem in (
            "test_update46 test_publishing46 windows_suite45 desktop_release45 desktop_navigation60 "
            "chart_performance451 windows_payload45 test_updates63 windows_upgrade60"
        ).split():
            (legacy / f"{stem}.py").touch()
        for folder, prefix in ((legacy, ""), (TESTS, "tests.unit.")):
            with self.subTest(folder=folder):
                tree = TagTests(folder)
                run = Mock()
                with patch("builtins.print"):
                    windows_release46.run_units(folder, self.root, run)
                groups = []
                for call in run.call_args_list:
                    program, *command = call.args
                    self.assertEqual(program, self.root / "runtime/python.exe")
                    self.assertEqual(command[:5], ["-I", "-B", "-u", "-X", "utf8"])
                    self.assertEqual(command[5], tree.path("release", "windows_suite45"))
                    self.assertEqual(call.kwargs["cwd"], self.root)
                    self.assertTrue(1 <= len(command[6:]) <= 6)
                    groups.extend(command[6:])
                self.assertCountEqual(groups, tree.release_units())
                self.assertIn(prefix + "test_update46", groups)
                self.assertIn(prefix + "test_updates63", groups)
                self.assertEqual(len(groups), len(set(groups)))
                payload = tree.module("release", "windows_payload45")
                self.assertEqual(
                    list(tree.release_desktop())[-2:],
                    [(payload, ("flow",)), (payload, ("workers",))],
                )
                self.assertTrue(tree.path("upgrade", "windows_upgrade60").is_file())
                charts = list(tree.chart_runs())
                self.assertTrue(all(path.is_file() for path, _, _ in charts))
                self.assertEqual(
                    [(scale, mode) for _, scale, mode in charts],
                    [
                        ("1", "profile"),
                        ("1.25", "profile"),
                        ("1.25", "market"),
                        ("1.5", "profile"),
                        ("1.5", "market"),
                    ],
                )

    def test_grouped_daily_comparison_keeps_the_old_zip_in_the_same_run(self):
        archive = self.root / "old.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("StockRadar/runtime/python.exe", b"fixture")
        versions = []

        def run(program, *command, overrides, **kwargs):
            self.assertEqual(command[-1], installed_script("tools.daily_performance65"))
            self.assertEqual(overrides["SR_TESTS"], str(TESTS))
            version = "7.0.0" if program.is_relative_to(self.root / "new") else "6.3.0"
            versions.append(version)
            return json.dumps(
                dict(platform="Windows", version=version, rounds=60, viewport=[1024, 720], scale=1)
            )

        with patch.object(windows_release46, "fetch", return_value=(archive, None)):
            windows_release46.compare_daily(self.root, TESTS, self.root / "new", "7.0.0", run)
        self.assertEqual(versions, ["6.3.0", "7.0.0", "7.0.0", "6.3.0"])

    def test_packaged_process_loads_tag_fixtures_and_installed_application(self):
        def write(path, code=""):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(code, encoding="utf-8")

        host = self.root / "installed"
        checkout = self.root / "tag"
        tests = checkout / "tests"
        write(host / "runtime/launch.py", "def prepare():\n    global ready\n    ready = True\n")
        write(host / "app/radar/__init__.py", "origin = 'installed'\n")
        write(host / "app/main.py", "origin = 'installed'\n")
        for name in ("radar/__init__.py", "main.py"):
            write(checkout / name, "raise RuntimeError('checkout import')\n")
        probe = """import launch, main, radar, sys
assert launch.ready and sys.argv[1:] == ['flow']
print(main.origin, radar.origin)
"""
        write(tests / "probe.py", probe)
        write(tests / "__init__.py")
        write(tests / "desktop/__init__.py")
        write(tests / "desktop/probe.py", probe)
        write(checkout / "tools/__init__.py")
        write(checkout / "tools/probe.py", probe)
        boot = """import sys
from pathlib import Path
root = Path(sys.argv.pop(1))
sys.executable = str(root / 'runtime/python.exe')
sys.path[:0] = [str(root / 'runtime'), str(root / 'app')]
"""

        def execute(name, before=""):
            return subprocess.run(
                [
                    sys.executable,
                    "-IB",
                    "-X",
                    "utf8",
                    "-c",
                    boot + before + installed_script(name),
                    host,
                    "flow",
                ],
                env=dict(os.environ, SR_TESTS=str(tests)),
                cwd=checkout,
                timeout=20,
                capture_output=True,
                text=True,
            )

        for name in ("probe", "tests.desktop.probe", "tools.probe"):
            result = execute(name)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "installed installed")
        result = execute("tests.desktop.probe", "sys.path.insert(0, str(Path.cwd()))\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Expected installed radar", result.stderr)
