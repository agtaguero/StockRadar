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
                if tree.grouped:
                    scheduled = {name for name, _ in tree.release_desktop()}
                    for entry in ("desktop_manual41", "desktop_model29"):
                        self.assertIn(tree.module("desktop", entry), scheduled)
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

    def test_only_an_explicit_windows_acceptance_can_change_the_upgrade_source(self):
        source = windows_release46.upgrade_source
        payload = dict(version="7.0.0", upgrade_from="6.6.2")
        request = dict(action="stockradar-check-windows", client_payload=payload)
        for event in (
            dict(release={"tag_name": "v7.0.0"}),
            dict(inputs={"version": "7.0.0"}),
            request | dict(client_payload={"version": "6.6.2"}),
            request | dict(client_payload={"version": "7.0.0"}),
        ):
            self.assertEqual(source(event), "6.0.0")
        for data in (payload, payload | dict(manifests=["linux", "windows"])):
            self.assertEqual(source(request | dict(client_payload=data)), "6.6.2")
        for event in (
            dict(inputs=payload),
            dict(client_payload=payload),
            request | dict(action="stockradar-attach"),
            request | dict(release={"tag_name": "v7.0.0"}),
            request | dict(upgrade_from="6.6.2"),
        ):
            with self.subTest(event=event), self.assertRaisesRegex(ValueError, "upgrade_from"):
                source(event)
        for key, values in (
            ("compare_daily", [True, False, None]),
            ("upgrade_from", ["6.0.0", "6.6.1", None, True, 662]),
            ("version", ["6.6.2", "7.bad", "8.0.0", None]),
        ):
            for value in values:
                with (
                    self.subTest(key=key, value=value),
                    self.assertRaisesRegex(ValueError, "upgrade_from"),
                ):
                    source(request | dict(client_payload=payload | {key: value}))

    def test_upgrade_needs_both_success_records(self):
        profile = "Windows profile 6.6.2 seed OK"
        cleanup = "Windows upgrade cleanup seed OK"
        good = f"log\r\n{profile}\r\n{cleanup}\r\n"
        windows_release46.verify_profile(good, "6.6.2", "seed")
        for output in (
            "",
            profile,
            cleanup,
            good.replace("6.6.2", "6.0.0"),
            good.replace("seed", "verify"),
        ):
            with self.subTest(output=output), self.assertRaises(ValueError):
                windows_release46.verify_profile(output, "6.6.2", "seed")

    def test_disposable_uninstall_verifies_files_and_user_data(self):
        portable = self.root / "portable"
        portable.mkdir()
        (portable / "StockRadar.exe").touch()
        for case in ("preserve", "leftover", "database", "foreign"):
            with self.subTest(case=case):
                install = self.root / case
                (install / "app").mkdir(parents=True)
                db = self.root / "迁移样本" / "live.sqlite3"
                db.parent.mkdir(exist_ok=True)
                db.write_bytes(b"synthetic")
                (self.root / "probe.txt").write_text("keep")
                for filename in ("StockRadar.exe", "Uninstall.exe", "StockRadar.install"):
                    (install / filename).touch()

                def simulate(program, flag):
                    self.assertEqual((program, flag), (install / "Uninstall.exe", "/S"))
                    program.unlink()
                    (install / "StockRadar.install").unlink()
                    if case != "leftover":
                        (install / "StockRadar.exe").unlink()
                    if case == "database":
                        db.write_bytes(b"changed")
                    if case == "foreign":
                        (install / "app" / "保留用户文件.txt").write_text("changed")

                verify = windows_release46.verify_uninstall
                with patch.object(windows_release46.time, "monotonic", side_effect=[0, 90]):
                    if case == "preserve":
                        with patch("builtins.print"):
                            verify(install, portable, self.root, simulate)
                    else:
                        with self.assertRaisesRegex(ValueError, "卸载"):
                            verify(install, portable, self.root, simulate)

    def test_grouped_daily_comparison_keeps_the_old_zip_in_the_same_run(self):
        versions, homes = [], set()

        def fetch(version, folder, *, only):
            self.assertEqual(only, "zip")
            archive = folder / "old.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("StockRadar/runtime/python.exe", version)
            return archive, None

        def run(program, *command, overrides, **kwargs):
            self.assertEqual(command[-1], installed_script("tools.daily_performance65"))
            self.assertEqual(overrides["SR_TESTS"], str(TESTS))
            self.assertEqual(overrides["SR_DAILY_ROUNDS"], "60")
            self.assertEqual(kwargs["cwd"], program.parents[1])
            home = Path(overrides["STOCKRADAR_HOME"])
            self.assertTrue(home.is_dir() and home not in homes)
            homes.add(home)
            version = "7.0.0" if program.is_relative_to(self.root / "new") else program.read_text()
            versions.append(version)
            report = dict(platform="Windows", version=version, rounds=60, viewport=[1024, 720], scale=1)
            return json.dumps(report | self.timings())

        with patch.object(windows_release46, "fetch", side_effect=fetch) as downloads:
            for baseline in (None, "6.3.0", "6.6.2"):
                with self.subTest(baseline=baseline):
                    earlier = [baseline] if baseline else ["6.3.0", "6.6.2"]
                    target = self.root / str(baseline)
                    target.mkdir()
                    versions.clear()
                    downloads.reset_mock()
                    windows_release46.compare_daily(
                        target, TESTS, self.root / "new", "7.0.0", run, baseline=baseline
                    )
                    self.assertEqual([call.args[0] for call in downloads.call_args_list], earlier)
                    self.assertEqual(versions, [*earlier, "7.0.0", "7.0.0", *reversed(earlier)])
                    for old in earlier:
                        self.assertEqual(
                            [v for v in versions if v in (old, "7.0.0")], [old, "7.0.0", "7.0.0", old]
                        )

    def test_manual_baseline_selection_cannot_request_arbitrary_versions(self):
        cases = [("6.6.2", "6.6.2"), ("7.0.0", "6.0.0"), ("7.0.0", True), ("7.0.0", "")]
        with patch.object(windows_release46, "fetch") as fetch:
            for version, baseline in cases:
                with (
                    self.subTest(version=version, baseline=baseline),
                    self.assertRaisesRegex(ValueError, "基线"),
                ):
                    windows_release46.compare_daily(
                        self.root, TESTS, self.root / "new", version, Mock(), baseline=baseline
                    )
            fetch.assert_not_called()

    @staticmethod
    def timings():
        return {
            action: {phase: dict(median=1, p95=2, max=3) for phase in ("layout", "next")}
            for action in ("ideas50", "review50", "market50", "value", "tape")
        }

    def test_daily_measurements_include_the_slowest_frame_without_a_speed_limit(self):
        from tools.daily_performance65 import summarize

        rows = [{"ideas50": {"layout": i, "next": i * 2, "nodes": 25 - i}} for i in range(1, 21)]
        rows[-1]["ideas50"]["next"] = 5000.125
        report = summarize(dict(results=rows))
        self.assertEqual(report["rounds"], 20)
        self.assertEqual(report["ideas50"]["layout"], dict(median=10.5, p95=19, max=20))
        self.assertEqual(report["ideas50"]["next"], dict(median=21, p95=38, max=5000.12))
        self.assertEqual(report["ideas50"]["nodes"], [5, 24])
        for value in (True, None, "3", 1, float("nan"), float("inf")):
            data = self.timings()
            data["value"]["next"]["max"] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "窗口耗时无效"):
                windows_release46._check_daily_times(data)
        data = self.timings()
        del data["tape"]["layout"]["max"]
        with self.assertRaisesRegex(ValueError, "缺少窗口耗时"):
            windows_release46._check_daily_times(data)

    def test_encrypted_desktop_verifies_loaded_modules_without_main(self):
        from radar.base.launch_paths import APP_ROOT
        from tests.desktop import desktop_runtime50 as runtime

        checkout = self.root / "checkout.py"
        checkout.touch()
        with patch.dict(sys.modules):
            sys.modules.pop("main", None)
            runtime.verify_installed_modules(APP_ROOT)
            self.assertNotIn("main", sys.modules)
            for module in (
                runtime.radar,
                runtime.desktop_window,
                runtime.core,
                runtime.web_bridge,
                runtime.database,
                runtime.vault,
            ):
                with (
                    self.subTest(module=module.__name__),
                    patch.object(module, "__file__", str(checkout)),
                    self.assertRaisesRegex(RuntimeError, module.__name__),
                ):
                    runtime.verify_installed_modules(APP_ROOT)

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
