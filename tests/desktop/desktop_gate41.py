"""Drive the native password dialogs without a real profile, real secrets or external input."""

import json
import os
import secrets
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit, QMessageBox

from radar.app import native_dialogs as native41
from radar.app import vault as vault41
from radar.app.core import Core
from radar.app.desktop_window import Window
from radar.base import database as sql41


def run(home):
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "STOCKRADAR_HOME"):
        os.environ[key] = str(home)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    secret = secrets.token_urlsafe(24)
    c = Core(home)
    c.db.configure(dict(auto=False, dailyBackup=False))
    c.db.close()
    vault41.transition(home, secret, enable=True)
    sql41.activate(None)
    errors = []
    expected = []
    dialogs = []
    win = None

    def respond():
        widget = app.activeModalWidget()
        if widget is None:
            return
        try:
            if isinstance(widget, QMessageBox):
                dialogs.append("refused")
                assert "密码" in widget.text() and secret not in widget.text()
                widget.accept()
                return
            if isinstance(widget, QInputDialog):
                assert widget.textEchoMode() == QLineEdit.EchoMode.Password
                value = expected.pop(0)
                if win is not None:
                    assert (
                        win.guard.locked and not win.view.isVisible() and not win.bridge.timer.isActive()
                    )
                    result = json.loads(win.bridge.request('["manual41",{}]'))
                    assert "锁定" in result["error"]
                if value is None:
                    dialogs.append("cancelled")
                    widget.reject()
                else:
                    dialogs.append("password")
                    widget.setTextValue(value)
                    widget.accept()
        except BaseException as exc:
            errors.append(type(exc).__name__)
            widget.reject()

    timer = QTimer()
    timer.timeout.connect(respond)
    timer.start(50)
    expected.extend([secret + "x", None])
    assert not native41.start(home) and not sql41.active()
    assert not errors and dialogs == ["password", "refused", "cancelled"], (errors, dialogs)
    expected.append(secret)
    assert native41.start(home) and sql41.active()
    win = Window(home)
    win.resize(int(os.getenv("SR_TEST_WIDTH", "1440")), int(os.getenv("SR_TEST_HEIGHT", "960")))
    win.show()
    expected.extend([secret, None])
    completed = []

    def check():
        try:
            if not win.bridge.ready:
                QTimer.singleShot(200, check)
                return
            win.guard.last = time.monotonic() - 60 * win.guard.timeout - 10
            win.guard.check()
            assert not win.guard.locked and win.view.isVisible() and win.bridge.timer.isActive()
            assert not errors and len(expected) == 1
            win.guard.lock()
            assert not win.isVisible() and win.quitting and not expected and not errors
            completed.append(True)
        except BaseException as exc:
            errors.append(type(exc).__name__)
        finally:
            if completed or errors:
                app.quit()

    QTimer.singleShot(1200, check)
    QTimer.singleShot(30000, app.quit)
    app.exec()
    timer.stop()
    assert completed and not errors, (dialogs, errors)
    sql41.activate(None)
    print("gate41 OK", dialogs)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="stockradar-gate-") as folder:
        run(Path(folder))
