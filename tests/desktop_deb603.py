"""Real Qt close, temporary DEB upgrade and user relaunch. No login or host installation."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from desktop_kit import PRELUDE, QTimer
from test_deb603 import VERSION, isolated_host, package, pipe_args
from test_update46 import fixture

import main
from radar import deb603, native41
from radar import signature45 as sig
from radar import update46 as update

SHOW = main.Window.show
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

    with patch.object(main.Window, "show", check):
        assert main.run() == 0
    assert seen == ["demo"]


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
    commit = deb603.commit
    confirm = native41.confirm

    def consent(*args):
        def choose():
            dialog = main.QApplication.activeModalWidget()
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
})().catch(e=>{window.answer=String(e)});
"""
        )
        def loaded():
            if win.bridge.ready:
                win.view.page().runJavaScript(js)
            else:
                QTimer.singleShot(60, loaded)

        QTimer.singleShot(100, loaded)
        QTimer.singleShot(20000, win.quit)

    def launch(args, **kwargs):
        if args[0] == str(deb603.PKEXEC):
            assert installed.read_text() == "9.0.7" and lock.exists()
            steps.append("authorize")
            return LAUNCH(pipe_args(root), **kwargs)
        if args == [str(deb603.PROGRAM)]:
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
        patch.object(main.Window, "show", show),
        patch.object(native41, "confirm", side_effect=consent),
        patch.object(native41.QMessageBox, "warning", side_effect=warning),
        patch.object(deb603, "supported", return_value=True),
        patch.object(deb603, "trusted", return_value=True),
        patch.object(deb603, "commit", side_effect=install),
        patch.object(subprocess, "Popen", side_effect=launch),
    ):
        status = main.run()
    assert not errors and status == 0, (status, errors)
    assert steps == ["consent", "authorize", "commit", "restart"], json.dumps(steps)
    assert child[0].wait(timeout=35) == 0
    assert not lock.exists()
    print("DEB update: real Qt exit, isolated dpkg, profile lock and Qt reopen OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["--reopen"]:
        reopen()
    else:
        with tempfile.TemporaryDirectory() as temp:
            exercise(Path(temp))
