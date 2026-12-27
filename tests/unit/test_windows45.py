"""Cross-platform contracts. These tests never use a publisher key or a real profile."""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from radar.app import diagnostics
from radar.base import host, release_signature

ROOT = Path(__file__).resolve().parents[2]
WIN = ROOT / "packaging/windows"
spec = importlib.util.spec_from_file_location("release_windows_test", ROOT / "packaging/release.py")
release = importlib.util.module_from_spec(spec)
with patch.object(sys, "path", sys.path.copy()):
    spec.loader.exec_module(release)


class WindowsHost(unittest.TestCase):
    def test_local_windows_can_accelerate_and_compatibility_modes_are_isolated(self):
        spec = importlib.util.spec_from_file_location("win_boot", WIN / "launch.py")
        boot = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(boot)
        inherited = {
            "QT_OPENGL": "software",
            "QT_QUICK_BACKEND": "software",
            "QTWEBENGINE_CHROMIUM_FLAGS": "--no-sandbox --remote-debugging-port=9011",
            "QTWEBENGINE_DISABLE_SANDBOX": "1",
            "QTWEBENGINE_REMOTE_DEBUGGING": "9011",
        }
        for mode in ("local", "wine", "remote", "fallback"):
            dlls = SimpleNamespace(
                ntdll=SimpleNamespace(wine_get_version=True) if mode == "wine" else SimpleNamespace(),
                user32=SimpleNamespace(GetSystemMetrics=lambda key: key == 0x1000 and mode == "remote"),
                shell32=SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=lambda _: None),
            )
            with (
                self.subTest(mode=mode),
                patch.dict(os.environ, inherited),
                patch.object(boot.ctypes, "windll", dlls, create=True),
                patch.object(Path, "is_file", return_value=True),
            ):
                boot.prepare(software=mode == "fallback")
                self.assertNotIn("QTWEBENGINE_DISABLE_SANDBOX", os.environ)
                self.assertNotIn("QTWEBENGINE_REMOTE_DEBUGGING", os.environ)
                if mode == "local":
                    self.assertTrue(inherited.keys().isdisjoint(os.environ))
                else:
                    self.assertEqual(os.environ["QT_OPENGL"], "software")
                    self.assertEqual(os.environ["QT_QUICK_BACKEND"], "software")
                    self.assertEqual(
                        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"],
                        "--disable-gpu --disable-gpu-compositing",
                    )

    def test_profiles_keep_linux_and_windows_separate(self):
        with patch.dict(os.environ, {"LOCALAPPDATA": "/first", "XDG_DATA_HOME": "/second"}, clear=True):
            with patch.object(host, "WINDOWS", True):
                self.assertEqual(host.profile(), Path("/first/StockRadar"))
                os.environ["STOCKRADAR_HOME"] = "/override/中文 路径"
                self.assertEqual(host.profile(), Path("/override/中文 路径").absolute())
                os.environ.pop("STOCKRADAR_HOME")
            with patch.object(host, "WINDOWS", False):
                self.assertEqual(host.profile(), Path("/second/stockradar"))

    def test_worker_command_uses_one_entry_point(self):
        with (
            patch.object(host, "WINDOWS", True),
            patch.object(sys, "executable", "A B/StockRadar.exe"),
        ):
            self.assertEqual(host.command(), [sys.executable])
        with patch.object(sys, "executable", "python.exe"):
            script = Path(host.__file__).resolve().parents[2] / "main.py"
            self.assertEqual(host.command(), ["python.exe", "-B", str(script)])
        self.assertTrue(host.alive(os.getpid()))
        for pid in (-1, 0, 2**32):
            self.assertFalse(host.alive(pid))

    def test_conflicting_lock_and_release(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "测试.lock"
            with path.open("a+b") as writer, path.open("rb") as other:
                host.exclusive(writer)
                with self.assertRaises(BlockingIOError):
                    host.exclusive(other)
            with path.open("rb") as other:
                host.exclusive(other)
            # CPython can return partial stat data for a memory-mapped WAL
            # sidecar. The Windows fallback must inspect the real link count.
            partial = SimpleNamespace(st_nlink=0)
            self.assertEqual(host.single_link(path, partial), host.WINDOWS)
            path.with_suffix(".second").hardlink_to(path)
            self.assertFalse(host.single_link(path, partial))
            self.assertFalse(host.single_link(path, path.stat()))

    def test_pinned_inputs_do_not_mix_host_architectures(self):
        rows = json.loads((WIN / "lock.json").read_bytes())
        names = {r["name"] for r in rows}
        self.assertEqual(len(names), len(rows))
        self.assertIn("python-3.13.17-embed-amd64.zip", names)
        self.assertIn("sqlcipher3-0.6.5-cp313-cp313-win_amd64.whl", names)
        for row in rows:
            self.assertRegex(row["sha256"], "^[0-9a-f]{64}$")
            self.assertTrue(row["url"].endswith("/" + row["name"]))
            self.assertTrue(row["name"].endswith(("win_amd64.whl", "none-any.whl", "amd64.zip")))

    def test_launcher_and_installer_properties(self):
        version = diagnostics.VERSION
        self.assertIn(version + ".0", (WIN / "StockRadar.manifest").read_text())
        self.assertIn(version, (WIN / "StockRadar.rc").read_text())
        self.assertIn(release_signature.fingerprint(), (WIN / "README.txt").read_text())
        setup = (WIN / "setup.nsi").read_text()
        self.assertIn("Target amd64-unicode", setup)
        self.assertIn("RequestExecutionLevel user", setup)
        self.assertNotIn("RMDir /r", setup)
        self.assertNotIn("HKLM", setup)
        self.assertNotIn("--no-sandbox", (WIN / "launch.py").read_text())
        self.assertIn("packaging/windows", (ROOT / "packaging/layout.py").read_text())


class WindowsRelease(unittest.TestCase):
    version = diagnostics.VERSION

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        key = Ed25519PrivateKey.generate()
        mocked = patch.object(release_signature, "PUBLIC_KEY", key.public_key().public_bytes_raw())
        mocked.start()
        self.addCleanup(mocked.stop)
        self.files = [self.folder / n for n in release_signature.filenames(self.version, windows=True)]
        for i, f in enumerate(self.files):
            f.write_bytes(b"fake" + bytes([i]))
        self.manifest = self.files[0].with_suffix(".json")
        self.data = release.metadata(self.folder, self.version, windows=True)
        self.commit = "a" * 40
        self.raw = release.build_manifest(self.data, self.commit, key, self.version, windows=True)
        self.manifest.write_bytes(self.raw)
        self.key = key

    def test_verifies_both_artifacts_without_execution(self):
        with patch("subprocess.run", side_effect=AssertionError("never execute downloaded files")):
            result = diagnostics.local(self.manifest)
            self.assertEqual(result["platform"], "windows")
            self.assertTrue(result["signed"])
            self.assertFalse(result["verified"])
            for path in self.files:
                result = diagnostics.local(path)
                self.assertTrue(result["signed"] and result["verified"])
                self.assertEqual(result["commit"], self.commit)
                self.assertEqual(result["artifact"], path.suffix[1:])
                self.assertEqual(result["sha256"], self.data[path.name]["sha256"])

    def test_rejects_substitution_even_if_the_size_matches(self):
        for path in self.files:
            path.write_bytes(b"other")
            with self.assertRaises(ValueError):
                diagnostics.local(path)
        for field in ("platform", "sha256", "version", "signature", "files"):
            obj = json.loads(self.raw)
            obj.pop(field)
            with self.assertRaises(ValueError):
                diagnostics.manifest(json.dumps(obj))

    def test_requires_signed_matching_version_and_original_name(self):
        self.manifest.unlink()
        for path in self.files:
            with self.assertRaisesRegex(ValueError, "签名清单"):
                diagnostics.local(path)
        name = self.folder / "other.exe"
        name.write_bytes(self.files[1].read_bytes())
        with self.assertRaises(ValueError):
            diagnostics.local(name)
        self.manifest.write_text(json.dumps(dict(platform="windows", sha256="b" * 64)))
        with self.assertRaises(ValueError):
            diagnostics.local(self.files[0])

    def test_conflicting_detached_signature_is_not_ignored(self):
        path = self.files[1]
        sidecar = path.with_name(path.name + ".sig")
        sidecar.write_bytes(self.key.sign(path.read_bytes()))
        self.assertTrue(diagnostics.local(path)["signed"])
        sidecar.write_bytes(self.key.sign(b"different"))
        with self.assertRaises(ValueError):
            diagnostics.local(path)

    def test_windows_avoids_recommending_linux_packages(self):
        legacy = json.dumps(dict(product="StockRadar", version="5.0.0", arch="amd64", sha256="b" * 64))
        with patch.object(host, "WINDOWS", True):
            with self.assertRaisesRegex(ValueError, "Windows"):
                diagnostics.manifest(legacy)
            self.assertTrue(diagnostics.manifest(self.raw)["signed"])
