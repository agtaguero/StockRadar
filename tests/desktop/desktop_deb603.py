"""Real Qt close, temporary DEB upgrade and user relaunch. No login or host installation."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

if __name__ == "__main__":  # Called by the Linux DEB worker with -I.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PySide6.QtWidgets import QApplication

import main
from radar.app import deb_install, desktop_window, native_dialogs, workspace_jobs
from radar.app import releases as update
from radar.base import release_signature as sig
from tests.support.desktop_kit import PRELUDE, QTimer
from tests.unit.test_deb603 import VERSION, isolated_host, package, pipe_args
from tests.unit.test_update46 import fixture

SHOW = desktop_window.Window.show
LAUNCH = subprocess.Popen


def reopen():
    seen = []

    def check(win):
        SHOW(win)
        win.bridge.timer.stop()
        win.updater.timer.stop()

        def loaded():
            if win.bridge.ready:
                seen.append(win.bridge.core.mode)
                win.quit()
            else:
                QTimer.singleShot(60, loaded)

        QTimer.singleShot(100, loaded)
        QTimer.singleShot(15000, win.quit)

    with patch.object(desktop_window.Window, "show", check):
        assert main.run() == 0
    assert seen == ["demo"]


def external():
    """GDebi invokes pkexec later. The parent must stay alive after closing the UI."""
    key = Ed25519PrivateKey.generate()
    payload = b"offline test"
    process = Mock()
    errors = []
    state = []
    lock = main.HOME / "stockradar.lock"

    def show(win):
        updater = win.updater
        raw = fixture(key, payload, False)
        updater.doc = update.read_manifest(raw, False)
        updater.save(enabled=False, manifest=raw)
        path, _, _ = update.destination(main.HOME, raw, False, 0, create=True)
        path.write_bytes(payload)
        path.chmod(0o600)
        updater.index, updater.phase = 0, "ready"
        win.bridge.timer.stop()
        SHOW(win)

        def request():
            if not win.bridge.ready or win.bridge.jobs or win.bridge.services.has_writer():
                QTimer.singleShot(60, request)
                return
            result = json.loads(win.bridge.request('["openDeb46", {}]'))
            if result or not win.bridge.sensitive:
                errors.append(result)
                win.quit()
                return
            assert "error" in json.loads(win.bridge.request('["openDeb46", {}]'))
            state.append(win)

        QTimer.singleShot(100, request)
        QTimer.singleShot(25000, win.quit)

    def launch(path):
        assert lock.exists() and path.read_bytes() == payload
        return process

    def wait():
        (win,) = state
        assert not win.isVisible() and win.updater.closed
        assert not lock.exists()
        return 126

    process.wait.side_effect = wait
    with (
        patch.object(sig, "PUBLIC_KEY", key.public_key().public_bytes_raw()),
        patch.object(desktop_window.Window, "show", show),
        patch.object(native_dialogs, "confirm"),
        patch.object(deb_install, "open_installer", side_effect=launch) as installer,
        patch.object(deb_install, "restart") as restart,
        patch.object(native_dialogs.QMessageBox, "warning") as warning,
    ):
        assert main.run() == 0 and not errors, errors
        installer.assert_called_once()
        process.wait.assert_called_once_with()
        restart.assert_not_called()
        warning.assert_not_called()
    print("GDebi handoff: window closed, lock released, caller alive until cancellation OK")


def exercise(base):
    root, installed = isolated_host(base)
    key = Ed25519PrivateKey.generate()
    payload = package(base).read_bytes()
    profile = base / "演示 资料"
    profile.mkdir(mode=0o700)
    for name in ("STOCKRADAR_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
        os.environ[name] = str(profile)
    main.HOME = profile
    steps, child, errors = [], [], []
    lock = profile / "stockradar.lock"
    commit = deb_install.commit
    confirm = native_dialogs.confirm
    calculate = workspace_jobs.calculate
    resume = Event()

    def hold_review(*args, **kwargs):
        # A new demo profile starts a review, followed by its first backup.
        # Reproduce a slow first start without relying on machine speed.
        if not resume.wait(25):
            raise TimeoutError("No installation attempt during the demo review")
        return calculate(*args, **kwargs)

    def consent(*args):
        def choose():
            dialog = QApplication.activeModalWidget()
            buttons = {b.text(): b for b in dialog.buttons()}
            if not (
                dialog.defaultButton().text() == "取消"
                and "继续安装" in buttons
                and VERSION in dialog.windowTitle()
            ):
                errors.append("Unexpected installation prompt")
                dialog.reject()
                return
            steps.append("consent")
            buttons["继续安装"].click()

        QTimer.singleShot(80, choose)
        confirm(*args)

    def show(win):
        updater = win.updater
        win.bridge.timer.stop()
        raw = fixture(key, payload, False)
        updater.doc = update.read_manifest(raw, False)
        updater.save(enabled=False, manifest=raw)
        path, _, _ = update.destination(profile, raw, False, 0, create=True)
        path.write_bytes(payload)
        path.chmod(0o600)
        updater.index = 0
        updater.preferred = 0
        SHOW(win)
        js = (
            PRELUDE
            + """
await click('#openUpdate46');
await until(()=>q('#update46[open]'));
await until(()=>q('[data-update46=install]'),'recover signed package');
check(q('[data-update46=install]').innerText.includes('重启'),'no direct update');
await click('[data-update46=install]');
await until(()=>q('#problem46')?.innerText.includes('请等待备份'),'blocked during review');
window.answer='blocked';
await until(()=>window.retryInstall,'wait for review and backup');
await click('[data-update46=install]');
})().catch(e=>{window.answer=String(e)});
"""
        )

        def retry():
            if win.bridge.jobs or win.bridge.services.has_writer():
                QTimer.singleShot(60, retry)
                return
            win.view.page().runJavaScript("window.retryInstall=true")

        def result(answer):
            if not answer:
                QTimer.singleShot(60, poll)
                return
            if answer != "blocked" or steps or workspace_jobs.CLOSE not in win.bridge.jobs:
                errors.append(f"Unexpected result during review: {answer}, {steps}")
                resume.set()
                win.quit()
                return
            steps.append("blocked")
            resume.set()
            retry()

        def poll():
            win.view.page().runJavaScript("window.answer || ''", result)

        def loaded():
            if win.bridge.ready:
                win.view.page().runJavaScript(js)
                poll()
            else:
                QTimer.singleShot(60, loaded)

        QTimer.singleShot(100, loaded)
        QTimer.singleShot(35000, win.quit)

    def launch(args, **kwargs):
        if args[0] == str(deb_install.PKEXEC):
            assert installed.read_text() == "9.0.7" and lock.exists()
            steps.append("authorize")
            return LAUNCH(pipe_args(root), **kwargs)
        if args == [str(deb_install.PROGRAM)]:
            assert installed.read_text() == VERSION and not lock.exists()
            assert kwargs["env"]["STOCKRADAR_HOME"] == str(profile)
            assert kwargs["env"]["STOCKRADAR_UPDATED_TO"] == VERSION
            steps.append("restart")
            child.append(LAUNCH([sys.executable, "-IB", __file__, "--reopen"], **kwargs))
            return child[-1]
        raise AssertionError("Unexpected executable in update test")

    def install(proc):
        assert lock.exists() and installed.read_text() == "9.0.7"
        steps.append("commit")
        commit(proc)

    def warning(_parent, _title, message):
        errors.append(message)

    with (
        patch.object(sig, "PUBLIC_KEY", key.public_key().public_bytes_raw()),
        patch.object(workspace_jobs, "calculate", hold_review),
        patch.object(desktop_window.Window, "show", show),
        patch.object(native_dialogs, "confirm", side_effect=consent),
        patch.object(native_dialogs.QMessageBox, "warning", side_effect=warning),
        patch.object(deb_install, "supported", return_value=True),
        patch.object(deb_install, "trusted", return_value=True),
        patch.object(deb_install, "commit", side_effect=install),
        patch.object(subprocess, "Popen", side_effect=launch),
    ):
        status = main.run()
    assert not errors and status == 0, (status, errors)
    assert steps == ["blocked", "consent", "authorize", "commit", "restart"], json.dumps(steps)
    assert child[0].wait(timeout=35) == 0
    assert not lock.exists()
    subprocess.run([sys.executable, "-IB", __file__, "--external"], check=True, timeout=40)
    print(
        "DEB update: busy rejection, retry, real Qt exit, isolated dpkg, profile lock and Qt reopen OK"
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--reopen"]:
        reopen()
    elif sys.argv[1:] == ["--external"]:
        with tempfile.TemporaryDirectory() as temp:
            main.HOME = Path(temp)
            for name in ("STOCKRADAR_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
                os.environ[name] = temp
            external()
    else:
        with tempfile.TemporaryDirectory() as temp:
            exercise(Path(temp))
