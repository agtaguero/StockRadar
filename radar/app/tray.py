"""Desktop-only session controls. No portfolio, symbol, model or account data in native notices."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMessageBox, QSystemTrayIcon

from radar.ai import session_controller as cloud50

TITLE = "观潮 · 云端模拟"
_NOTICES = {
    "hidden": "已转入托盘，模拟和已授权的模型调用将继续。可在托盘菜单暂停。",
    "paused": "实验已暂停，不再请求模型。返回云端 AI 操盘查看原因或重新授权。",
    "close": "今天的模拟日结已生成。可在云端 AI 操盘查看判断和成交。",
    "finish": "五日模拟周报已生成，本轮不再请求模型。",
    "fault": "实验已停止自动请求，请回到云端 AI 操盘检查本地存储和运行状态。",
}


class Controls:
    def __init__(self, win):
        self.win = win
        self.prompt = None
        self.bound = None
        self.action = None
        self.tip = None
        self.hidden_once = None

    @property
    def desk(self):
        return self.win.bridge.plus.desks[cloud50]

    def tray_available(self):
        # A Linux panel can go away after the window was constructed.
        return self.win.has_tray and QSystemTrayIcon.isSystemTrayAvailable()

    def _allowed(self):
        return not (
            self.win.quitting or self.win.guard.locked or getattr(self.win.bridge, "sensitive", False)
        )

    def _running(self):
        d = self.desk
        return bool(self._allowed() and d.attached and d.active and d.auth)

    def install(self, menu):
        self.action = QAction("暂停云端模拟", self.win)
        self.action.triggered.connect(self.pause)
        menu.addAction(self.action)
        self.sync()

    def sync(self, notice=""):
        """Handle only application-defined status codes. Notification errors must never affect orders."""
        if not self.win.has_tray or self.action is None:
            return
        try:
            enabled = self._running()
            self.action.setVisible(enabled)
            label = self.desk.label if self._allowed() and self.desk.attached else ""
            title = "观潮 StockRadar" + (" · 云端模拟" + label if label else "")
            if title != self.tip:
                self.win.tray.setToolTip(title)
                self.tip = title
            if (
                notice in _NOTICES
                and self._allowed()
                and self.desk.attached
                and self.win.bridge.core.config["desktop"]
                and QSystemTrayIcon.supportsMessages()
            ):
                self.win.tray.showMessage(TITLE, _NOTICES[notice])
        except (RuntimeError, OSError):
            pass

    def hidden(self):
        if self._running() and self.hidden_once != self.desk.active:
            self.hidden_once = self.desk.active
            self.sync("hidden")

    def pause(self):
        if self._running():
            try:
                self.desk.request(
                    "controlCloud50", dict(id=self.desk.active, action="pause", confirm=True)
                )
            except Exception:
                # Disarm first even if the on-disk record can't be read or the wall clock changed.
                self.desk.fail_closed()
                self.win.restore()

    def request_exit(self):
        if not self._allowed():
            return
        if not self.ask():
            self.win.quit()

    def invalidate(self):
        old, self.prompt = self.prompt, None
        self.bound = None
        if old:
            old.reject()

    def ask(self):
        if not self._running():
            return False
        if self.prompt is not None:
            self.prompt.raise_()
            self.prompt.activateWindow()
            return True
        if not self.win.isVisible() or self.win.isMinimized():
            self.win.restore()
        d = self.desk
        self.bound = (d.active, d.auth)
        dlg = QMessageBox(self.win)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.setWindowTitle(TITLE)
        dlg.setText("云端模拟正在运行，是否让它继续？")
        dlg.setInformativeText(
            "退出会暂停本轮、撤销待成交委托，重启须重新授权，交易日期不顺延。"
            "选择前不新发模型请求，已发出的请求仍可能计费。"
        )
        background = dlg.addButton(
            "转入托盘继续" if self.tray_available() else "最小化继续", QMessageBox.ButtonRole.ActionRole
        )
        exit_button = dlg.addButton("暂停并退出", QMessageBox.ButtonRole.DestructiveRole)
        cancel = dlg.addButton("返回应用", QMessageBox.ButtonRole.RejectRole)
        dlg.setDefaultButton(cancel)
        dlg.setEscapeButton(cancel)
        # Keep idle locking operational. Any lock or change of authority dismisses this choice.
        dlg.setWindowModality(Qt.WindowModality.NonModal)
        self.prompt = dlg

        def chosen(_):
            if self.prompt is not dlg:
                return
            bound = self.bound
            self.prompt = self.bound = None
            if not self._running() or self.desk is not d or bound != (d.active, d.auth):
                return
            choice = dlg.clickedButton()
            if choice is exit_button:
                self.win.quit()
            elif choice is background:
                if self.tray_available():
                    self.win.hide()
                    self.hidden()
                else:
                    self.win.showMinimized()

        dlg.finished.connect(chosen)
        dlg.show()
        return True
