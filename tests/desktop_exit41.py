"""Finish the first backup even if the user exits immediately. Isolated, no network."""

import json
import os
import sqlite3
import sys
import tempfile
import threading
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QProgressDialog

from main import QApplication, QTimer, Window
from radar import maintenance


def check(home):
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "STOCKRADAR_HOME"):
        os.environ[key] = str(home)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    pending = threading.Event()
    go = threading.Event()
    errors, results, signal, dialogs = [], [], [], []
    create = maintenance.create_backup

    def delayed(*args, **kwargs):
        pending.set()
        if not go.wait(10):
            raise TimeoutError("backup was not released")
        path = create(*args, **kwargs)
        results.append(path)
        return path

    with (
        patch.object(maintenance, "create_backup", delayed),
        patch.object(threading, "excepthook", errors.append),
    ):
        win = Window(home)
        win.resize(int(os.getenv("SR_TEST_WIDTH", "1440")), int(os.getenv("SR_TEST_HEIGHT", "960")))
        win.bridge.received.connect(lambda packet: signal.append(packet[0]))
        win.show()

        def release():
            dialog = app.activeModalWidget()
            if isinstance(dialog, QProgressDialog):
                answer = json.loads(win.bridge.request('["manual41",{}]'))
                dialogs.append((dialog.labelText(), answer.get("error")))
            go.set()

        def attempt():
            if not pending.is_set():
                QTimer.singleShot(40, attempt)
                return
            QTimer.singleShot(125, release)
            win.quit()
            QTimer.singleShot(100, app.quit)

        QTimer.singleShot(60, attempt)
        QTimer.singleShot(24000, app.quit)
        app.exec()
        go.set()
        worker = win.bridge.services.thread_map.get("backupLocal")
        assert worker is not None and not worker.is_alive()
        assert not errors and "backupLocal" not in signal and not win.isVisible(), (errors, signal)
        assert len(dialogs) == 1 and "备份" in dialogs[0][0], dialogs
        assert dialogs[0][1] == "程序正在退出，已停止接收请求", dialogs
        assert len(results) == 1 and maintenance._matches(results[0]), results
        with closing(sqlite3.connect(results[0])) as db:
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            assert db.execute("SELECT count(*) FROM bars").fetchone()[0] > 0
        print("exit41 OK")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder))
