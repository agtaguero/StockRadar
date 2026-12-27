"""Native window, local page policy and lifetime of the single desktop instance."""

from pathlib import Path

from PySide6.QtCore import QLockFile, Qt, QUrl
from PySide6.QtGui import QAction, QColor, QIcon
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QSystemTrayIcon

from radar.app import companion as companion51
from radar.app import diagnostics as safety41
from radar.app import native_dialogs as native41
from radar.app import tray as tray50
from radar.app import update_controller as updater46
from radar.app.web_bridge import Bridge, library_error
from radar.base import database as sql41
from radar.base import error_log as errorlog
from radar.base import host as host45
from radar.base.launch_paths import APP_ROOT

ASSETS = APP_ROOT / "ui"


class LocalPage(QWebEnginePage):
    def acceptNavigationRequest(self, url, nav_type, main_frame):
        return url.isLocalFile() and Path(url.toLocalFile()) == ASSETS / "index.html"


class Window(QMainWindow):
    def __init__(self, home):
        super().__init__()
        self.setWindowTitle("观潮  ·  StockRadar")
        self.setWindowIcon(QIcon(str(ASSETS / "icon.svg")))
        # Qt screen geometry already accounts for desktop scaling and docked panels.
        # Leave room for the window manager's borders and title bar on first show.
        area = self.screen().availableGeometry()
        width = max(1, min(1440, area.width() - 16))
        height = max(1, min(940, area.height() - 52))
        self.setMinimumSize(min(760, width), min(500, height))
        self.resize(width, height)
        self.view = QWebEngineView(self)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setCentralWidget(self.view)
        page = LocalPage(self.view)
        self.view.setPage(page)
        page.setBackgroundColor(QColor("#0b111b"))
        for key in (
            "LocalContentCanAccessRemoteUrls",
            "JavascriptCanOpenWindows",
            "LocalStorageEnabled",
        ):
            page.settings().setAttribute(getattr(QWebEngineSettings.WebAttribute, key), False)
        self.has_tray = QSystemTrayIcon.isSystemTrayAvailable()
        self.bridge = Bridge(self, home)
        self.channel = QWebChannel(page)
        self.channel.registerObject("radar", self.bridge)
        page.setWebChannel(self.channel)
        self.view.load(QUrl.fromLocalFile(str(ASSETS / "index.html")))
        self.quitting = False
        self.guard = native41.Guard(self)
        self.updater = updater46.Updater(self, home)
        self.continuity = tray50.Controls(self)
        if self.has_tray:
            self.tray = QSystemTrayIcon(self.windowIcon(), self)
            self.tray.setToolTip("观潮 StockRadar")
            menu = QMenu(self)
            for label, handler in [("显示观潮", self.restore), ("退出", self.continuity.request_exit)]:
                if label == "退出":
                    self.continuity.install(menu)
                action = QAction(label, self)
                action.triggered.connect(handler)
                menu.addAction(action)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(
                lambda reason: (
                    self.restore() if reason == QSystemTrayIcon.ActivationReason.Trigger else None
                )
            )
            self.tray.show()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # The desktop layout needs at least 1000 × 660 logical pixels. Adjust only
        # below that threshold, never zooming the desktop itself or native dialogs.
        size = event.size()
        scale = min(1.0, size.width() / 1000, size.height() / 660)
        zoom = max(0.5, int(scale * 100) / 100)
        if abs(self.view.zoomFactor() - zoom) > 0.001:
            self.view.setZoomFactor(zoom)

    def notify(self, alerts):
        if self.guard.locked:
            return
        cfg = self.bridge.core.config
        if cfg["sound"]:
            QApplication.beep()
        if cfg["desktop"] and self.has_tray:
            lines = [a["message"] for a in alerts[:5]]
            self.tray.showMessage("观潮 · 监测提醒", "\n".join(lines))

    def test_notification(self):
        if not self.has_tray or not QSystemTrayIcon.supportsMessages():
            return "当前桌面不支持系统托盘通知，触发记录仍保存在应用内"
        self.tray.showMessage("观潮 · 测试通知", "桌面通知自检，不涉及任何证券或交易。")
        return "已向桌面发送测试通知。未看到时请检查勿扰模式和系统通知权限"

    def restore(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit(self):
        self.quitting = True
        self.close()

    def closeEvent(self, event):
        if getattr(self.bridge, "sensitive", False) or self.guard.locked:
            event.ignore()
            return
        if self.bridge.core.config["tray"] and not self.quitting and self.continuity.tray_available():
            companion51.clear(self)
            self.hide()
            self.continuity.hidden()
            event.ignore()
        elif not self.quitting and self.continuity.ask():
            event.ignore()
        else:
            self.quitting = True
            # WebChannel can deliver an already queued page read during shutdown.
            # This branch runs only after tray, lock and cancellation checks.
            self.bridge.sensitive = True
            self.bridge.ready = False
            self.continuity.invalidate()
            self.bridge.timer.stop()
            self.guard.timer.stop()
            self.bridge.stop(switching=sql41.active())
            writers = self.bridge.services.finishing()
            if pending := self.updater.close():
                writers.append(pending)
            if writers:
                # Keep the profile lock and application alive until the atomic files
                # have been published. The dialog pumps Qt while the workers finish.

                def finish():
                    for worker in writers:
                        worker.join()

                label = "正在安全结束写入，随后退出"
                if self.bridge.services.thread_map.get("backupLocal") in writers:
                    label = "正在完成本地备份等写入，随后退出"
                native41.progress(self, label, finish)
            self.bridge.core.db.close()
            if self.updater.pending_install is not None:
                if self.has_tray:
                    self.tray.hide()
                self.updater.install_ready = True
            event.accept()


def start(home, argv):
    with host45.qt_input_setup():
        app = QApplication(argv[:1])
    app.setApplicationName("StockRadar")
    app.setDesktopFileName("stockradar")
    if host45.WINDOWS:
        from PySide6.QtCore import QLibraryInfo, QTranslator

        # Keep native Qt buttons consistent with the Chinese desktop, including
        # on machines using a non-Chinese Windows display language.
        translator = QTranslator(app)
        if translator.load("qtbase_zh_CN", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
            app.installTranslator(translator)
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = QLockFile(str(home / "stockradar.lock"))
    if not lock.tryLock(0):
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.information(None, "观潮", "数据目录正在使用，请检查正在运行的窗口或托盘。")
        return 1
    errorlog.install(home, "app", safety41.VERSION)
    if not native41.start(home):
        return 1
    try:
        window = Window(home)
    except Exception as exc:
        errorlog.record(exc, fatal=True)
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.critical(
            None,
            "观潮 · 无法打开本机资料",
            library_error(exc),
        )
        return 1
    window.show()
    window.updater.start()
    result = app.exec()
    if window.updater.pending_install is not None:
        return native41.finish_install(window.updater, lock)
    if window.updater.gdebi is not None:
        native41.finish_gdebi(window.updater.gdebi, lock)
    return result
