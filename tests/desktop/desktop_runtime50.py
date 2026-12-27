"""Exercise a real Qt window and an isolated, encrypted library with a fake system tray."""

import os
import secrets
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from radar.ai import audit as audit50
from radar.ai import cloud_engine as paper50
from radar.ai import cloud_jobs
from radar.ai import session_controller as cloud50
from radar.ai import transport as transport29
from radar.app import core, desktop_window, web_bridge
from radar.app import native_dialogs as native41
from radar.app import tray as tray50
from radar.app import vault as vault41
from radar.base import database as sql41
from radar.base import timing
from radar.market import quotes as feeds
from tests.unit.test_cloud50 import SECRET, at

if os.name == "nt" and (Path(sys.executable).parent / "python313._pth").is_file():
    root = Path(sys.executable).resolve().parents[1] / "app"
    for module in ("radar", "main"):
        assert Path(sys.modules[module].__file__).resolve().is_relative_to(root)

CLOCK = at(hms="08:30:00")


class Tray:
    available = False

    def __init__(self, *args):
        self.messages = []
        self.activated = Mock()
        self.title = ""

    @staticmethod
    def isSystemTrayAvailable():
        return Tray.available

    @staticmethod
    def supportsMessages():
        return True

    def showMessage(self, *msg):
        self.messages.append(msg)

    def setToolTip(self, name):
        self.title = name

    def setContextMenu(self, menu):
        self.menu = menu

    def show(self):
        pass


def process_for(milliseconds):
    # The Windows distribution ships QtCore, with no dependency on the Qt test library.
    loop = QEventLoop()
    QTimer.singleShot(milliseconds, loop.quit)
    loop.exec()


def new(home):
    win = desktop_window.Window(home)
    win.updater.timer.stop()
    win.show()
    for _ in range(500):
        process_for(25)
        if win.bridge.ready:
            return win
    raise AssertionError("desktop did not load")


def start(win, **args):
    d = win.bridge.plus.desks[cloud50]
    win.bridge.plus.request(
        "saveModel29",
        dict(
            purpose="cloud50",
            provider="openai",
            model="gpt-6-luna",
            enabled=True,
            cloud=True,
            key=SECRET,
        ),
    )
    p = d.request("previewCloud50", args)
    assert p["runtime"] == d.page()["runtime"]
    assert p["runtime"]["tray"] == win.has_tray
    assert p["runtime"]["secure"] and p["runtime"]["idle"] == 15
    d.request("authorizeCloud50", dict(confirm=True, check=p["check"], costs=True))
    assert d.auth and d.status == "running" and d.active == 1
    return d


def choose(win, title):
    dlg = win.continuity.prompt
    assert dlg is not None
    process_for(80)
    assert dlg.isVisible() and not dlg.isModal()
    assert SECRET not in dlg.text() + dlg.informativeText()
    snap = os.environ.get("SR_SHOTS")
    if snap:
        dlg.grab().save(str(Path(snap) / "runtime50-native.png"))
    next(b for b in dlg.buttons() if b.text() == title).click()
    process_for(50)
    assert win.continuity.prompt is None


def run(home):
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "STOCKRADAR_HOME"):
        os.environ[key] = str(home)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    (home / "mode").write_text("live")
    session = core.Core(home)
    session.db.configure(dict(auto=False, dailyBackup=False, tray=False, desktop=True))
    session.db.close()
    secret = secrets.token_urlsafe(24)
    vault41.transition(home, secret, enable=True)
    vault41.unlock(home, secret)
    with (
        patch.object(desktop_window, "QSystemTrayIcon", Tray),
        patch.object(tray50, "QSystemTrayIcon", Tray),
        patch.object(web_bridge, "now", return_value=CLOCK),
        patch.object(timing, "now", return_value=CLOCK),
        patch.object(core, "now", return_value=CLOCK),
        patch.object(feeds, "get_text", side_effect=AssertionError("external connection")) as online,
        patch.object(transport29, "chat", side_effect=AssertionError("external model")) as model,
    ):
        w = new(home)
        d = start(w)
        ctrl = w.continuity
        book = audit50.read(d.db)
        assert not cloud_jobs.limited(d, book, CLOCK)
        assert not w.close()
        original = ctrl.prompt
        assert not w.close() and ctrl.prompt is original
        assert cloud_jobs.limited(d, book, CLOCK)
        choose(w, "返回应用")
        assert d.auth and not cloud_jobs.limited(d, book, CLOCK) and w.isVisible()
        assert not w.close()
        choose(w, "最小化继续")
        assert w.isMinimized() and d.auth and w.bridge.timer.isActive()
        w.restore()
        assert not w.close()
        process_for(60)
        # Use the encrypted test library. Password dialog behavior has its own gate test.
        with patch.object(native41, "gate", return_value=True) as gate:
            w.guard.last = time.monotonic() - 60 * w.guard.timeout - 5
            w.guard.check()
            gate.assert_called_once()
        assert not d.auth and not ctrl.prompt and audit50.read(d.db)["status"] == "paused"
        assert w.bridge.timer.isActive()
        assert not d.models.snapshot()["enabled"] and not d.models.snapshot()["hasKey"]
        d = start(w, id=1)
        assert not w.close()
        choose(w, "暂停并退出")
        assert w.quitting and not w.isVisible() and not d.auth
        Tray.available = True
        w = new(home)
        ctrl = w.continuity
        d = ctrl.desk
        assert not d.auth and not ctrl.action.isVisible()
        assert not d.models.snapshot()["ready"]
        assert audit50.read(d.db)["status"] == "paused"
        d = start(w, id=1)
        assert ctrl.action.isVisible() and "运行中" in w.tray.title
        w.bridge.core.mutate("settings", {"tray": True})
        assert d.runtime()["hide"]
        Tray.available = False
        assert not d.runtime()["hide"] and not w.close() and w.isVisible()
        choose(w, "最小化继续")
        assert d.auth and w.isMinimized()
        Tray.available = True
        w.restore()
        assert not w.close() and not ctrl.prompt and not w.isVisible()
        assert w.tray.messages[-1][1] == tray50._NOTICES["hidden"]
        n = len(w.tray.messages)
        w.restore()
        w.close()
        assert len(w.tray.messages) == n and d.auth
        ctrl.request_exit()
        choose(w, "转入托盘继续")
        assert d.auth and not w.isVisible()
        ctrl.action.trigger()
        assert not d.auth and not ctrl.action.isVisible()
        assert audit50.read(d.db)["status"] == "paused"
        assert w.tray.messages[-1][1] == tray50._NOTICES["paused"]
        w.restore()
        n = len(w.tray.messages)
        w.bridge.core.mutate("settings", {"desktop": False})
        d = start(w, id=1)
        ctrl.request_exit()
        w.bridge.plus.request("clearModelKey29", {})
        assert d.auth and ctrl.prompt and d.models.snapshot()["ready"]
        w.bridge.plus.request("clearModelKey29", {"purpose": "cloud50"})
        assert ctrl.prompt is None and not d.auth and not w.quitting
        assert len(w.tray.messages) == n
        w.bridge.core.mutate("settings", {"desktop": True})
        d = start(w, id=1)
        book = audit50.read(d.db)
        assert paper50.roll(book, at(hms="15:10:00"))
        d.commit(book)
        assert w.tray.messages[-1][1] == tray50._NOTICES["close"]
        assert paper50.roll(book, at("2026-12-18", "15:10:00"))
        d.commit(book)
        assert not d.auth and not ctrl.action.isVisible()
        assert w.tray.messages[-1][1] == tray50._NOTICES["finish"]
        assert all(SECRET not in str(row) and "100000" not in str(row) for row in w.tray.messages)
        ctrl.request_exit()
        assert w.quitting and not w.isVisible()
        model.assert_not_called()
        online.assert_not_called()
        process_for(100)
    sql41.activate(None)
    print("desktop_runtime50 OK")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder))
