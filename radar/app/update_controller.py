"""Per-window update state. Network and hashing work never run on the WebChannel thread."""

# Only the Linux DEB installer path needs the package manager module.
import os
import queue
import threading
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl
from PySide6.QtGui import QDesktopServices

from radar.app import diagnostics as safety41
from radar.app import releases as update
from radar.base import channels as channels34
from radar.base import host as host45


def settings(path):
    raw = channels34.read(path, strict=True)
    values = {
        k: raw.get(k, default)
        for k, default in (
            ("enabled", True),
            ("attempt", 0),
            ("checked", 0),
            ("skipped", ""),
            ("manifest", ""),
        )
    }
    if not (
        type(values["enabled"]) is bool
        and all(type(values[k]) is int and 0 <= values[k] <= 32503680000 for k in ("attempt", "checked"))
        and all(isinstance(values[k], str) for k in ("manifest", "skipped"))
    ):
        raise ValueError("更新设置损坏")
    return values


def due(values, now):
    return values["enabled"] and (now < values["attempt"] or now - values["attempt"] >= update.DAY)


class Updater(QObject):
    def __init__(self, win, home):
        super().__init__(win)
        self.win = win
        self.home = Path(home)
        self.windows = host45.WINDOWS
        self.preferred = int(update.portable(self.windows))
        self.file = self.home / update.PREFS
        self.doc = None
        self.worker = None
        self.stop = threading.Event()
        self.events = queue.SimpleQueue()
        self.phase = "idle"
        self.index = self.preferred
        self.count = 0
        self.problem = ""
        self.auto = False
        self.dismissed = False
        self.closed = False
        self.pending_install = None
        self.gdebi = None
        self.install_ready = False
        try:
            self.prefs = settings(self.file)
        except (OSError, ValueError):
            self.prefs = dict(enabled=False, attempt=0, checked=0, skipped="", manifest="")
            self.problem = "无法读取更新设置，已暂停自动检查。请检查资料目录权限后重新设置。"
        if self.prefs["manifest"]:
            try:
                self.doc = update.read_manifest(self.prefs["manifest"], self.windows)
            except ValueError:
                self.prefs.update(manifest="", checked=0)
        installed = os.environ.pop("STOCKRADAR_UPDATED_TO", "")
        self.just_installed = bool(
            not self.windows and self.doc and self.doc["version"] == installed == safety41.VERSION
        )
        self.poll = QTimer(self)
        self.poll.setInterval(125)
        self.poll.timeout.connect(self.collect)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.automatic)

    def start(self):
        self.timer.start(15000)

    def available(self):
        return bool(self.doc and update.newer(self.doc["version"]))

    def view(self, notify=False):
        available = self.available()
        version = self.doc["version"] if self.doc else ""
        show = available and self.prefs["skipped"] != version
        files = []
        if available:
            for name in update.packages(version, self.windows):
                files.append(dict(name=name, **self.doc["files"][name]))
        stamp = self.prefs["checked"]
        direct = False
        if self.phase == "ready" and self.index == 0 and not self.windows:
            from radar.app import deb_install as deb603

            direct = deb603.supported()
        return dict(
            current=safety41.VERSION,
            version=version,
            windows=self.windows,
            direct=direct,
            available=available,
            enabled=self.prefs["enabled"],
            checked=datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M") if stamp else "",
            skipped=available and not show,
            notify=bool(notify and show and not self.dismissed),
            phase=self.phase,
            problem=self.problem,
            files=files,
            count=self.count,
            index=self.index,
            preferred=self.preferred,
        )

    def busy(self):
        return self.win.guard.locked or self.win.bridge.sensitive or not self.win.bridge.ready

    def automatic(self):
        if self.closed or self.busy() or self.worker:
            return
        self.timer.start(15 * 60 * 1000)
        if due(self.prefs, int(time.time())):
            try:
                self.check(True)
                self.emit()
            except ValueError as exc:
                self.problem = str(exc)
                self.emit()

    def save(self, **changes):
        values = self.prefs | changes
        try:
            channels34.write(self.file, values)
        except (OSError, ValueError):
            raise ValueError("无法保存更新设置，请检查个人资料目录和可用空间") from None
        self.prefs = values

    def emit(self, notify=False):
        self.win.bridge.send(update46=self.view(notify))

    def launch(self, phase, action):
        out = self.events
        self.stop = threading.Event()
        stop = self.stop
        self.problem = ""
        self.phase = phase
        self.count = 0

        def run():
            try:
                value = action(stop, lambda size: out.put(("progress", size)))
                out.put(("done", value))
            except update.Cancelled:
                out.put(("cancel", ""))
            except ValueError as exc:
                out.put(("failed", str(exc)))
            except OSError:
                out.put(("failed", "无法保存安装包，请检查更新目录权限和可用空间"))
            except Exception:
                out.put(("failed", "更新未完成，请稍后重试或打开 GitHub 发布页"))

        self.worker = threading.Thread(target=run, name="release-" + phase, daemon=True)
        self.worker.start()
        self.poll.start()

    def check(self, auto):
        self.save(attempt=int(time.time()))
        self.auto = auto
        windows = self.windows
        self.launch("checking", lambda stop, progress: update.latest(windows, stop))

    def resume_deb(self):
        """Only look at a previously signed target. Do not hit the network or start installation."""
        if (
            self.phase != "idle"
            or self.problem
            or self.worker
            or self.windows
            or self.preferred
            or not self.available()
            or self.prefs["skipped"] == self.doc["version"]
        ):
            return
        try:
            path, _, item = update.destination(self.home, self.prefs["manifest"], False, 0)
            if not path.is_file():
                return
        except (OSError, ValueError):
            return

        def verify(stop, progress):
            try:
                update.verify_file(path, item)
            except (OSError, ValueError):
                raise ValueError("上次下载的安装包未通过校验，请重新下载。") from None
            return path

        self.index = 0
        self.launch("verifying", verify)

    def collect(self):
        if self.closed or self.busy():
            return
        previous = self.count
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "progress":
                self.count = value
                continue
            self.poll.stop()
            self.worker = None
            checking = self.phase == "checking"
            self.phase = "idle"
            notify = False
            if self.stop.is_set() or kind == "cancel":
                self.phase = "cancelled"
            elif kind == "failed":
                self.problem = value
            elif checking:
                try:
                    doc = update.read_manifest(value, self.windows)
                    skipped = self.prefs["skipped"] if self.auto else ""
                    self.save(manifest=value, checked=int(time.time()), skipped=skipped)
                    self.doc = doc
                    self.index = self.preferred
                    self.dismissed = False
                    notify = self.auto and self.prefs["enabled"]
                    if notify:
                        self.resume_deb()
                        notify = self.phase != "verifying"
                except ValueError as exc:
                    self.problem = str(exc)
            else:
                self.phase = "ready"
                self.count = self.doc["files"][value.name]["bytes"]
                notify = True
            self.emit(notify)
            return
        if self.count != previous:
            self.emit()

    def ready(self):
        update.require(self.phase == "ready" and not self.worker, "请先完成安装包下载与校验")
        return update.destination(self.home, self.prefs["manifest"], self.windows, self.index)

    def request(self, data):
        action = data.get("action")
        update.require(not self.pending_install and self.gdebi is None, "已请求安装，请等待安装完成")
        if action == "status":
            if data.get("resume") is True:
                self.resume_deb()
            result = self.view()
            result["installed"] = self.just_installed
            self.just_installed = False
            return result
        if action == "cancel" and self.worker:
            self.stop.set()
        elif action == "auto":
            update.require(type(data.get("enabled")) is bool)
            self.save(enabled=data["enabled"])
            if not data["enabled"] and self.worker and self.phase == "checking" and self.auto:
                self.stop.set()
        elif action == "notes":
            target = update.RELEASES + ("/tag/v" + self.doc["version"] if self.doc else "/latest")
            update.require(
                QDesktopServices.openUrl(QUrl(target)), "无法启动浏览器，请检查系统默认浏览器"
            )
        elif action == "later":
            self.dismissed = True
        elif self.worker:
            raise ValueError("正在处理更新，请等待完成或取消")
        elif action == "check":
            self.check(False)
        elif action == "skip" and self.available():
            self.save(skipped=self.doc["version"])
        elif action == "folder":
            path, _, _ = self.ready()
            update.require(
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent))), "无法打开更新目录"
            )
        elif action == "download" and self.available():
            index = data.get("index")
            update.require(type(index) is int and index in (0, 1), "请选择安装包")
            if self.prefs["skipped"]:
                self.save(skipped="")
            self.index = index
            self.dismissed = False
            self.auto = False
            params = self.home, self.prefs["manifest"], self.windows, index
            self.launch("downloading", lambda stop, progress: update.download(*params, stop, progress))
        else:
            raise ValueError("请重新检查正式版")
        return self.view()

    def close(self):
        self.closed = True
        self.timer.stop()
        self.poll.stop()
        self.stop.set()
        if self.phase == "downloading" and self.worker and self.worker.is_alive():
            return self.worker
        return None
