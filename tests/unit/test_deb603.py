"""PolicyKit boundary tests. Never use the machine's package database for installation."""

import importlib.util
import io
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

if __name__ == "__main__":  # Called by the Linux DEB worker with -I.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PySide6.QtCore import QObject

from radar.app import deb_install as deb
from radar.app import diagnostics as safety41
from radar.app import native_dialogs as native41
from radar.app import releases as update46
from radar.app import update_controller as updater46
from radar.base import channels as channels34
from radar.base import release_signature as sig
from tests.unit.test_update46 import fixture

ROOT = Path(__file__).resolve().parents[2]
VERSION = "9.0.8"


def helper():
    spec = importlib.util.spec_from_file_location("deb_helper", ROOT / "packaging/install-deb.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def package(folder, version=VERSION, *, name="stockradar", arch="amd64", extra=""):
    build = folder / "build"
    control = build / "DEBIAN"
    control.mkdir(parents=True, exist_ok=True)
    control.chmod(0o755)
    (control / "control").write_text(
        f"Package: {name}\nVersion: {version}\nArchitecture: {arch}\n"
        "Maintainer: local <test@example.org>\nInstalled-Size: 4\n"
        f"Description: StockRadar isolation fixture\n{extra}"
    )
    payload = build / "opt/stockradar"
    payload.mkdir(parents=True, exist_ok=True)
    (payload / "version").write_text(version)
    debfile = folder / sig.filenames(version)[0]
    # User-owned fixture files let dpkg run entirely without elevated privileges.
    subprocess.run(["/usr/bin/dpkg-deb", "--build", build, debfile], check=True, capture_output=True)
    debfile.chmod(0o600)
    return debfile


def local_dpkg(root):
    assert (root / "isolated-test").is_file() and root != Path("/")
    return ["--root=" + str(root), "--log=" + str(root / "dpkg.log"), "--force-not-root"]


def isolated_pipe(root, key):
    """Run the actual transaction over stdio. Route all package tools to an empty test root."""
    installer = helper()
    sig.PUBLIC_KEY = bytes.fromhex(key)
    command = installer.command
    status = root / "var/lib/dpkg"
    assert (root / "isolated-test").is_file() and (status / "status").is_file()

    def isolated(exe, *args, **kwargs):
        if exe == "/usr/bin/dpkg-query":
            options = ["--admindir=" + str(status)]
        elif exe == "/usr/bin/dpkg":
            assert args[:2] == ("--refuse-downgrade", "--install")
            options = local_dpkg(root)
        elif exe == "/usr/bin/apt-get":
            assert "--simulate" in args
            options = [
                "-o",
                "Dir::State::status=" + str(status / "status"),
                "-o",
                "Dir::Etc::sourcelist=/dev/null",
                "-o",
                "Dir::Etc::sourceparts=-",
            ]
        elif exe == "/usr/bin/dpkg-deb":
            options = []
        else:
            raise AssertionError(exe)
        return command(exe, *options, *args, **kwargs)

    installer.command = isolated
    installer.unlocked = lambda: None
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        installer.transaction(sys.stdin.buffer, sys.stdout.buffer, sig, VERSION, Path(tmp))


def isolated_host(folder):
    root = folder / "isolated"
    admin = root / "var/lib/dpkg"
    for d in ("updates", "info", "triggers"):
        (admin / d).mkdir(parents=True)
    (root / "isolated-test").touch()
    (admin / "status").touch()
    old = package(folder, "9.0.7")
    subprocess.run(
        ["/usr/bin/dpkg", *local_dpkg(root), "--install", old], check=True, capture_output=True
    )
    installed = root / "opt/stockradar/version"
    return root, installed


def pipe_args(root):
    return [sys.executable, "-IB", __file__, "--pipe", root, sig.PUBLIC_KEY.hex()]


@unittest.skipUnless(sys.platform == "linux", "Linux DEB")
class LinuxInstall(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.folder = Path(self.temp) / "空 格; $(never) '"
        self.folder.mkdir(mode=0o700)
        self.key = Ed25519PrivateKey.generate()
        self.enterContext(patch.object(sig, "PUBLIC_KEY", self.key.public_key().public_bytes_raw()))
        self.enterContext(patch.object(deb, "supported", return_value=True))
        self.path = self.folder / sig.filenames(VERSION)[0]
        self.path.write_bytes(b"offline" * 90000)
        self.path.chmod(0o600)
        self.installer = helper()

    def signed(self):
        raw = fixture(self.key, self.path.read_bytes(), False)
        return self.path, sig.validate(raw)["files"][self.path.name], raw, VERSION

    def test_reopen_banner_requires_current_signed_manifest_and_is_consumed_once(self):
        win = QObject()
        for manifest, expected in (("", False), ("{}", False), (self.signed()[2], True)):
            channels34.write(self.folder / update46.PREFS, {"manifest": manifest})
            with (
                patch.dict(os.environ, STOCKRADAR_UPDATED_TO=VERSION),
                patch.object(safety41, "VERSION", VERSION),
            ):
                updater = updater46.Updater(win, self.folder)
                self.assertNotIn("STOCKRADAR_UPDATED_TO", os.environ)
                self.assertEqual(updater.request({"action": "status"})["installed"], expected)
                self.assertFalse(updater.request({"action": "status"})["installed"])

    def test_external_update_does_not_start_on_resume_or_install_wrong_format(self):
        win = QObject()
        win.bridge = Mock(ready=True, sensitive=False)
        win.guard = Mock(locked=False)
        updater = updater46.Updater(win, self.folder)
        win.updater = updater
        updater.preferred = 0
        updater.index = 0
        raw = self.signed()[2]
        updater.save(manifest=raw)
        updater.doc = update46.read_manifest(raw, False)
        path, _, _ = update46.destination(self.folder, raw, False, 0, create=True)
        path.write_bytes(b"bad")
        calls = []
        with (
            patch.object(
                updater, "launch", side_effect=lambda phase, action: calls.append((phase, action))
            ),
            patch.object(deb, "authorize") as auth,
            patch.object(update46, "stream") as stream,
        ):
            updater.request({"action": "status"})
            self.assertEqual(calls, [])
            updater.request({"action": "status", "resume": True})
            self.assertEqual(calls[0][0], "verifying")
            with self.assertRaisesRegex(ValueError, "重新下载"):
                calls[0][1](None, None)
            updater.save(skipped=VERSION)
            updater.request({"action": "status", "resume": True})
            self.assertEqual(len(calls), 1)
            updater.phase = "ready"
            updater.index = 1
            with self.assertRaisesRegex(ValueError, "免安装版"):
                native41.install_update(SimpleNamespace(window=win))
            stream.assert_not_called()
            auth.assert_not_called()

    def test_policy_requires_active_admin_and_binds_only_the_installed_target(self):
        tree = ET.parse(ROOT / "packaging/com.github.agtaguero.stockradar.policy")
        (action,) = tree.findall("action")
        self.assertEqual(action.findtext("defaults/allow_active"), "auth_admin")
        self.assertEqual(action.findtext("defaults/allow_inactive"), "no")
        self.assertEqual(action.findtext("defaults/allow_any"), "no")
        (binding,) = action.findall("annotate")
        self.assertEqual(binding.get("key"), "org.freedesktop.policykit.exec.path")
        self.assertEqual(binding.text, str(deb.HELPER))
        self.assertEqual(deb.HELPER.parent, Path(self.installer.LIB))
        self.assertFalse(deb.trusted(self.path))
        self.assertFalse(deb.trusted(self.folder / "missing"))
        with self.assertRaises(SystemExit) as error:
            self.installer.main()
        self.assertEqual(error.exception.code, self.installer.SYSTEM)

    def test_refuse_path_swap_corrupt_deb_bad_signature_and_other_platform_before_auth(self):
        args = self.signed()
        with patch.object(deb, "authorize") as auth:
            for raw in ("{}", fixture(self.key, b"x", True), fixture(self.key, b"x", False, "1.0.0")):
                with self.assertRaises(deb.InvalidDownload):
                    deb.prepare(self.path, args[1], raw, VERSION)
            original = self.path.read_bytes()
            self.path.write_bytes(b"X" * len(original))
            with self.assertRaises(deb.InvalidDownload):
                deb.prepare(*args)
            self.path.write_bytes(original)
            target = self.path.rename(self.path.with_name("copy"))
            self.path.symlink_to(target)
            with self.assertRaises(deb.InvalidDownload):
                deb.prepare(*args)
            self.path.unlink()
            os.link(target, self.path)
            with self.assertRaises(deb.InvalidDownload):
                deb.prepare(*args)
            auth.assert_not_called()

    def test_private_copy_rejects_changed_bytes_even_after_first_verification(self):
        path, _, raw, version = self.signed()
        data = raw.encode()
        header = len(data).to_bytes(4, "big") + data
        for i, stream in enumerate(
            (
                header + b"X" * path.stat().st_size,
                header + b"truncated",
                header[:42],
                (65537).to_bytes(4, "big") + data,
            )
        ):
            temp = self.folder / str(i)
            temp.mkdir()
            with self.assertRaises(SystemExit) as result:
                self.installer.receive(io.BytesIO(stream), temp, sig, version)
            self.assertEqual(result.exception.code, self.installer.INVALID)
        with self.assertRaises(ValueError):
            self.installer.receive(io.BytesIO(b"\x00\x00\x00\x02{}"), self.folder, sig, version)
        with patch.object(self.installer.shutil, "disk_usage", return_value=SimpleNamespace(free=1)):
            with self.assertRaises(SystemExit) as result:
                self.installer.receive(io.BytesIO(header), self.folder, sig, version)
            self.assertEqual(result.exception.code, self.installer.SPACE)

    def test_no_deb_installer_on_unsupported_systems_and_no_generic_deb_opener(self):
        with (
            patch.object(deb, "supported", return_value=False),
            patch.object(subprocess, "Popen") as spawn,
        ):
            with self.assertRaisesRegex(ValueError, "不支持"):
                deb.prepare(*self.signed())
            with patch.object(deb, "trusted", return_value=False):
                with self.assertRaisesRegex(ValueError, "右键"):
                    deb.open_installer(self.path)
            spawn.assert_not_called()
            with patch.object(deb, "trusted", side_effect=lambda p, **kw: p.name == "gnome-software"):
                self.assertIsNone(deb.open_installer(self.path))
            spawn.return_value.wait.assert_not_called()
            self.assertEqual(
                spawn.call_args.args[0],
                ["/usr/bin/gnome-software", "--local-filename=" + str(self.path)],
            )
            self.assertNotIn("LD_LIBRARY_PATH", spawn.call_args.kwargs["env"])

    def test_gdebi_debian_entry_is_only_for_the_unprivileged_installer(self):
        # Mirror the Debian package, including its world-readable symlink mode.
        entry, target = deb.GDEBI, deb.GDEBI_SCRIPT
        self.assertEqual(entry, Path("/usr/bin/gdebi-gtk"))
        self.assertEqual(target, Path("/usr/share/gdebi/gdebi-gtk"))
        directory = stat.S_IFDIR | 0o755
        program = stat.S_IFREG | 0o755
        link = stat.S_IFLNK | 0o777
        paths = {p: (directory, 0) for p in (*entry.parents, *target.parents)}
        paths.update({entry: (link, 0), target: (program, 0)})

        def inspect(p):
            if p not in paths:
                raise FileNotFoundError
            mode, uid = paths[p]
            return SimpleNamespace(st_uid=uid, st_mode=mode)

        with (
            patch.object(Path, "lstat", inspect),
            patch.object(os, "access", return_value=True) as access,
            patch.object(os, "readlink", return_value="../share/gdebi/gdebi-gtk") as readlink,
            patch.object(subprocess, "Popen") as spawn,
        ):
            self.assertFalse(deb.trusted(entry))
            self.assertTrue(deb.trusted_installer(entry))
            self.assertIs(deb.open_installer(self.path), spawn.return_value)
            self.assertEqual(spawn.call_args.args[0], [str(entry), str(self.path)])
            spawn.assert_called_once()
            readlink.return_value = str(target)
            self.assertTrue(deb.trusted_installer(entry))
            access.return_value = False
            self.assertFalse(deb.trusted_installer(entry))
            access.return_value = True
            for path, mode, uid in (
                (entry, link, 1000),
                (entry.parent, directory | 0o020, 0),
                (target.parent, directory, 1000),
                (target.parent.parent, directory | 0o002, 0),
                (target, link, 0),
                (target, program | 0o020, 0),
                (target, program, 1000),
                (deb.HELPER, link, 0),
                (deb.PKEXEC, link, 0),
                (deb.PROGRAM, link, 0),
            ):
                with self.subTest(path=path), patch.dict(paths, {path: (mode, uid)}):
                    if path in (deb.PKEXEC, deb.HELPER, deb.PROGRAM):
                        self.assertFalse(deb.trusted(path))
                        self.assertFalse(deb.trusted_installer(path))
                    else:
                        self.assertFalse(deb.trusted_installer(entry))
            for bad in ("/tmp/gdebi-gtk", "../share/other", "/usr/bin/pkexec"):
                readlink.return_value = bad
                self.assertFalse(deb.trusted_installer(entry))
            readlink.side_effect = OSError()
            self.assertFalse(deb.trusted_installer(entry))

    def test_external_gdebi_keeps_the_caller_but_not_the_profile_lock(self):
        for code in (0, 126, 127, None):
            with self.subTest(code=code):
                lock = Mock()
                child = Mock()

                def wait():
                    lock.unlock.assert_called_once_with()
                    if code is None:
                        raise OSError()
                    return code

                child.wait.side_effect = wait
                self.assertEqual(deb.wait_for_gdebi(child, lock), code)
                child.wait.assert_called_once_with()
                child.terminate.assert_not_called()

    def test_gdebi_cancellation_can_be_reported_as_not_authorized(self):
        for status in (0, 126, 127, 1, None):
            with (
                self.subTest(status=status),
                patch.object(deb, "wait_for_gdebi", return_value=status),
                patch.object(native41.QMessageBox, "information") as message,
                patch.object(native41.QMessageBox, "warning") as warning,
                patch.object(deb, "restart") as restart,
            ):
                native41.finish_gdebi(Mock(), Mock())
                self.assertEqual(warning.called, status in (1, None))
                self.assertEqual(message.called, status == 127)
                if status == 127:
                    self.assertIn("授权已取消或未通过", message.call_args.args[2])
                restart.assert_not_called()

    def test_cancel_busy_permission_failure_no_shell_or_profile_in_request(self):
        args = self.signed()
        for code in (126, 127, 20, 21, 22, 23, 24, 25, 26, 27):
            child = Mock(stdout=io.BytesIO(), stdin=io.BytesIO(), returncode=code)
            child.wait.return_value = code
            with (
                patch.object(subprocess, "Popen", return_value=child) as spawn,
                patch.object(deb.select, "select", return_value=([child.stdout], [], [])),
            ):
                with self.assertRaisesRegex(ValueError, deb.MESSAGES[code]):
                    deb.prepare(*args)
                self.assertEqual(
                    spawn.call_args.args[0],
                    ["/usr/bin/pkexec", "--disable-internal-agent", str(deb.HELPER), VERSION],
                )
                self.assertEqual(spawn.call_args.kwargs["env"], {"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
                self.assertNotIn("shell", spawn.call_args.kwargs)
                self.assertTrue(child.stdin.closed)
                self.assertTrue(self.path.exists())

    def test_reject_other_packages_architectures_and_versions(self):
        for fields in ({"name": "other"}, {"arch": "arm64"}, {"version": "9.0.7"}):
            path = package(self.folder, **fields)
            with self.assertRaises(SystemExit) as result:
                self.installer.preflight(path, VERSION)
            self.assertEqual(result.exception.code, self.installer.INVALID)
        for installed in ("9.0.8", "10.0.0", "1.3.7-local"):
            with patch.object(self.installer, "installed", return_value=installed):
                with self.assertRaises(SystemExit) as result:
                    self.installer.transaction(io.BytesIO(), io.BytesIO(), sig, VERSION, self.folder)
                self.assertEqual(result.exception.code, self.installer.VERSION)

    def test_deny_changes_to_other_packages_and_dpkg_locks(self):
        for plan in ("", "Inst stockradar\nConf stockradar\nRemv other", "Inst libx\nConf libx"):
            with patch.object(
                self.installer, "command", side_effect=["stockradar\n9.0.8\namd64\n200", plan]
            ):
                with self.assertRaises(SystemExit) as result:
                    self.installer.preflight(self.path, VERSION)
                self.assertEqual(result.exception.code, self.installer.DEPENDENCIES)
        with patch("builtins.open", side_effect=BlockingIOError(11, "busy")):
            with self.assertRaises(SystemExit) as result:
                self.installer.unlocked()
            self.assertEqual(result.exception.code, self.installer.BUSY)

    def test_require_exact_close_confirmation_and_unchanged_installed_version(self):
        helper = self.installer
        for message in (b"", b"INSTALL", b"INSTALL\nmore", b"INSTALL\n"):
            with (
                self.subTest(message=message),
                patch.object(helper, "installed", side_effect=["9.0.7", "9.0.8"]),
                patch.object(helper, "unlocked"),
                patch.object(helper, "receive", return_value=self.path),
                patch.object(helper, "preflight"),
                patch.object(helper, "command") as command,
                patch.object(helper, "signal"),
            ):
                out = io.BytesIO()
                with self.assertRaises(SystemExit) as result:
                    helper.transaction(io.BytesIO(message), out, sig, VERSION, self.folder)
                reason = helper.VERSION if message == b"INSTALL\n" else helper.INTERRUPTED
                self.assertEqual(result.exception.code, reason)
                self.assertEqual(out.getvalue(), b"SEND\nREADY\n")
                command.assert_not_called()

    def test_no_install_during_jobs_background_writes_or_cloud_session(self):
        b = Mock(jobs={"work": True})
        b.window.updater.index = 0
        b.window.updater.ready.return_value = self.path, VERSION, {}
        b.window.continuity.desk.auth = False
        with patch.object(native41, "confirm") as confirm:
            with self.assertRaisesRegex(ValueError, "任务"):
                native41.install_update(b)
            b.jobs = {}
            b.services.has_writer.return_value = True
            with self.assertRaisesRegex(ValueError, "任务"):
                native41.install_update(b)
            b.services.has_writer.return_value = False
            with patch.object(native41.sentinel34, "running", return_value=True):
                with self.assertRaisesRegex(ValueError, "监测"):
                    native41.install_update(b)
            b.window.continuity.desk.auth = True
            with patch.object(native41, "_quiescent"):
                with self.assertRaisesRegex(ValueError, "云端"):
                    native41.install_update(b)
            confirm.assert_not_called()

    def test_failed_installation_or_incomplete_shutdown_never_restarts(self):
        updater = Mock(install_ready=False, doc={"version": VERSION})
        lock = Mock()
        with (
            patch.object(deb, "abort") as abort,
            patch.object(deb, "restart") as restart,
            patch.object(native41, "progress", side_effect=ValueError("failed")),
            patch.object(native41.QMessageBox, "warning") as warning,
        ):
            self.assertEqual(native41.finish_install(updater, lock), 1)
            abort.assert_called_once_with(updater.pending_install)
            updater.install_ready = True
            self.assertEqual(native41.finish_install(updater, lock), 1)
            warning.assert_called_once()
            lock.unlock.assert_not_called()
            restart.assert_not_called()

    def test_relaunch_uses_original_user_and_fresh_runtime(self):
        with (
            patch.object(deb, "trusted", return_value=True),
            patch.object(os, "geteuid", return_value=1000),
            patch.dict(os.environ, LD_LIBRARY_PATH="old-app", LD_LIBRARY_PATH_ORIG="/usr/lib"),
            patch.object(subprocess, "Popen") as start,
        ):
            deb.restart(VERSION)
            self.assertEqual(start.call_args.args[0], [str(deb.PROGRAM)])
            env = start.call_args.kwargs["env"]
            self.assertEqual(env["LD_LIBRARY_PATH"], "/usr/lib")
            self.assertEqual(env["PYINSTALLER_RESET_ENVIRONMENT"], "1")
            with patch.object(os, "geteuid", return_value=0), self.assertRaises(OSError):
                deb.restart(VERSION)
            start.assert_called_once()

    def test_pipe_prepare_abort_and_real_local_upgrade(self):
        root, installed = isolated_host(self.folder)
        start = subprocess.Popen

        def launch(args, **kwargs):
            if args[0] == "/usr/bin/dpkg-deb":
                return start(args, **kwargs)
            self.assertEqual(args[0], str(deb.PKEXEC))
            return start(pipe_args(root), **kwargs)

        with patch.object(subprocess, "Popen", side_effect=launch):
            package(self.folder, extra="Depends: stockradar-test-missing\n")
            with self.assertRaisesRegex(ValueError, "其他软件包"):
                deb.prepare(*self.signed())
            package(self.folder)
            proc = deb.prepare(*self.signed())
            self.assertEqual(installed.read_text(), "9.0.7")
            deb.abort(proc)
            self.assertEqual(proc.returncode, self.installer.INTERRUPTED)
            self.assertEqual(installed.read_text(), "9.0.7")
            proc = deb.prepare(*self.signed())
            self.path.write_bytes(b"changed after preflight")
            deb.commit(proc)
            self.assertEqual(installed.read_text(), VERSION)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--pipe"]:
        isolated_pipe(Path(sys.argv[2]), sys.argv[3])
    else:
        unittest.main()
