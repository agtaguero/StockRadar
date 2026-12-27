"""Native dialogs keep passwords out of WebEngine and bridge messages."""

# Keep the system-specific installer and Windows registry out of other platforms.
import shlex
import subprocess
import threading
import time
from contextlib import nullcontext

from PySide6.QtCore import QEventLoop, QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QMessageBox,
    QProgressDialog,
)

from radar.app import companion as companion51
from radar.app import diagnostics as safety41
from radar.app import exchange as exchange60
from radar.app import merge as merge60
from radar.app import migration_archive as portable41
from radar.app import releases as update46
from radar.app import vault as vault41
from radar.base import database as sql41
from radar.base import host as host45
from radar.base import timing
from radar.market import backup_media
from radar.portfolio import workspace as cockpit35
from radar.workers import collector as collector41
from radar.workers import monitor_worker as sentinel34

OPS = {
    "vault41",
    "lock41",
    "protect41",
    "unprotect41",
    "rotate41",
    "idle41",
    "portable41",
    "restore41",
    "directory41",
    "forget41",
    "inspect41",
    "logs41",
    "update41",
    "checkUrl41",
    "install46",
    "openDeb46",
    "copyApt46",
    "exportSync60",
    "previewSync60",
    "applySync60",
}


class Cancel(Exception):
    pass


def answer(parent, prompt):
    text, ok = QInputDialog.getText(parent, "观潮 · 本机安全", prompt, QLineEdit.EchoMode.Password)
    if not ok:
        raise Cancel
    return text


def new_password(parent, label):
    first = answer(parent, label + "，10 至 128 个字符。\n请另行妥善保管，遗失无法找回。")
    if len(first) < 10 or len(first) > 128 or not first.strip():
        raise ValueError("密码需要 10 至 128 个字符，不能全为空白")
    if first != answer(parent, "请再次输入以确认。"):
        raise ValueError("两次输入的密码不一致")
    return first


def confirm(win, title, text, accept=""):
    if accept:
        dlg = QMessageBox(QMessageBox.Icon.Question, title, "", parent=win)
        dlg.setTextFormat(Qt.TextFormat.PlainText)
        dlg.setText(text)
        proceed = dlg.addButton(accept, QMessageBox.ButtonRole.AcceptRole)
        cancel = dlg.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        dlg.setDefaultButton(cancel)
        dlg.setEscapeButton(cancel)
        dlg.exec()
        accepted = dlg.clickedButton() == proceed
        dlg.deleteLater()
        if not accepted:
            raise Cancel
        return
    choice = QMessageBox.question(
        win,
        title,
        text,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        QMessageBox.StandardButton.Cancel,
    )
    if choice != QMessageBox.StandardButton.Yes:
        raise Cancel


def gate(home, parent=None):
    if not sql41.protected(home):
        return True
    while True:
        try:
            password = answer(parent, "输入启动密码以打开观潮。取消将退出软件。")
            if parent is None:
                vault41.unlock(home, password)
            else:
                vault41.authenticate(home, password)
            return True
        except Cancel:
            return False
        except ValueError as exc:
            QMessageBox.warning(parent, "未能解锁", str(exc))
        except OSError:
            QMessageBox.warning(parent, "未能解锁", "无法读取密钥资料，请检查目录权限。")
            return False


def start(home):
    try:
        vault41.recover(home)
        return gate(home)
    except Exception:
        QMessageBox.critical(
            None,
            "暂时无法启动",
            "上次资料转换未能安全收尾。请保留整个数据目录，检查磁盘空间、文件归属与访问权限。",
        )
        return False


def progress(win, title, task, hint="完成前请勿中断电源。"):
    """Keep the event loop responsive during large SQLCipher conversions and integrity checks."""
    result = []

    def run():
        try:
            result.append((True, task()))
        except BaseException as exc:
            result.append((False, exc))

    dlg = QProgressDialog(title + "\n" + hint, None, 0, 0, win)
    dlg.setCancelButton(None)
    dlg.setWindowTitle("观潮 · 处理中")
    dlg.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
    dlg.setWindowModality(Qt.WindowModality.ApplicationModal)
    dlg.setMinimumDuration(0)
    loop = QEventLoop(win)
    timer = QTimer(win)
    thread = threading.Thread(target=run, name="local-maintenance")
    timer.timeout.connect(lambda: loop.quit() if not thread.is_alive() else None)
    thread.start()
    timer.start(60)
    dlg.show()
    loop.exec()
    timer.stop()
    thread.join()
    dlg.close()
    dlg.deleteLater()
    timer.deleteLater()
    loop.deleteLater()
    ok, value = result[0]
    if not ok:
        raise value
    return value


def _quiescent(b):
    if b.jobs or b.services.has_writer():
        raise ValueError("请等待备份、行情或计算任务完成后再操作")
    if sentinel34.running(b.core.home) or collector41.running(b.core.home):
        raise ValueError("请先暂停重点监测和后台积累，等待独立进程退出")


def _reopen(b, title, operation):
    _quiescent(b)
    c = b.core
    mode = c.mode
    b.stop(switching=True)
    c.db.close()
    try:
        progress(b.window, title, operation)
    finally:
        c.switch(mode)
        b.reset_schedule()
        b.plus.attach()
        b.send(state=b.snapshot())


def file_name(win, title, default, ext):
    name, _ = QFileDialog.getSaveFileName(win, title, default, f"{title} (*{ext})")
    if not name:
        raise Cancel
    return name if name.lower().endswith(ext) else name + ext


def _can_install(b):
    _quiescent(b)
    cloud = b.window.continuity.desk
    if cloud.attached and cloud.active and cloud.auth:
        raise ValueError("请先在「云端 AI 操盘」暂停正在运行的模拟，再安装更新")


def _invalid(updater):
    updater.phase = "idle"
    updater.problem = "下载文件校验未通过，请重新下载"
    updater.emit()


def _direct_deb(b, path, version, item):
    from radar.app import deb_install as deb603

    win = b.window
    updater = win.updater
    _can_install(b)
    if not deb603.supported():
        raise ValueError(deb603.UNAVAILABLE)
    confirm(
        win,
        "安装观潮 " + version + " 并重启",
        "请先保存并备份重要资料。系统将请求管理员授权，观潮不会读取密码。\n"
        "授权和检查通过后，观潮会安全退出，完成安装后自动重新打开。\n\n" + path.name,
        "继续安装",
    )
    _can_install(b)
    try:
        proc = progress(
            win,
            "正在核对安装条件，请在系统窗口授权",
            lambda: deb603.prepare(path, item, updater.prefs["manifest"], version),
            "取消授权后，观潮会保留已下载的文件。",
        )
    except deb603.InvalidDownload:
        _invalid(updater)
        raise
    try:
        _can_install(b)
    except Exception:
        deb603.abort(proc)
        raise
    updater.pending_install = proc
    _close_after_reply(b)
    return {}


def _close_after_reply(b):
    def close_after_reply():
        # No new WebChannel request can start between preflight and shutdown.
        b.sensitive = False
        b.window.quit()

    QTimer.singleShot(0, close_after_reply)


def finish_install(updater, lock):
    """The profile remains exclusively locked until dpkg has finished."""
    from radar.app import deb_install as deb603

    proc = updater.pending_install
    if not updater.install_ready:
        deb603.abort(proc)
        return 1
    try:
        progress(
            None,
            "正在安装观潮 " + updater.doc["version"] + " · 完成后自动重新打开",
            lambda: deb603.commit(proc),
        )
    except (OSError, ValueError) as exc:
        detail = str(exc) if isinstance(exc, ValueError) else "无法确认系统安装结果。"
        QMessageBox.warning(
            None, "观潮 · 更新未完成", detail + "\n安装包已保留。请检查系统中的版本后再打开观潮。"
        )
        return 1
    lock.unlock()
    try:
        deb603.restart(updater.doc["version"])
    except OSError:
        QMessageBox.information(None, "观潮 · 更新已安装", "请从应用菜单重新打开观潮。")
    return 0


def finish_gdebi(process, lock):
    """The ordinary caller outlives GDebi. The window and database are already closed."""
    from radar.app import deb_install as deb603

    status = deb603.wait_for_gdebi(process, lock)
    if status == 127:
        # Some PolicyKit agents report Esc as "not authorized" instead of cancellation.
        QMessageBox.information(
            None,
            "观潮 · 系统授权未完成",
            "授权已取消或未通过。安装包已保留，可重新打开观潮重试。"
            "若未见授权窗口，请检查桌面授权服务或换用其他系统软件安装器。",
        )
    elif status not in (0, 126):
        QMessageBox.warning(
            None,
            "观潮 · 请核对系统安装状态",
            "GDebi 未正常结束。安装包已保留，请在系统软件管理器核对版本。",
        )


def install_update(b, *, copy_command=False, external=False):
    win = b.window
    updater = win.updater
    path, version, item = updater.ready()
    if updater.index != 0:
        raise ValueError("免安装版请打开下载目录，解压至新文件夹")
    if external and host45.WINDOWS:
        raise ValueError("仅 Linux 安装版可使用系统软件安装器")
    if copy_command:
        if host45.WINDOWS or not path.name.endswith(".deb") or not str(path).isprintable():
            raise ValueError("当前路径无法安全复制为安装命令")
    elif not host45.WINDOWS and not external:
        return _direct_deb(b, path, version, item)
    else:
        _can_install(b)
        confirm(
            win,
            "安装观潮 " + version,
            "请先备份所需资料。确认后将再次核验文件，打开系统安装程序并退出观潮。\n"
            + (
                "Windows 可能显示未知发布者，请确认文件来源。"
                if host45.WINDOWS
                else "这是备用方式。请在软件安装器内确认安装，完成后从应用菜单打开观潮。"
            )
            + "\n\n"
            + path.name,
        )
    guard = nullcontext()
    if host45.WINDOWS:
        from radar.base import windows as win45

        # Deny writes and renames until CreateProcess has loaded the verified executable.
        guard = win45.reader(path, deny_rename=True)
    with guard:
        try:
            progress(win, "正在重新验证安装包", lambda: update46.verify_file(path, item))
        except (ValueError, OSError):
            _invalid(updater)
            raise ValueError(updater.problem) from None
        if copy_command:
            QApplication.clipboard().setText("sudo apt install " + shlex.quote(str(path)))
            return {}
        _can_install(b)
        if host45.WINDOWS:
            subprocess.Popen([str(path), "/WAITFORSTOCKRADAR"], cwd=path.parent, close_fds=True)
        else:
            from radar.app import deb_install as deb603

            updater.gdebi = deb603.open_installer(path)
            if updater.gdebi is not None:
                _close_after_reply(b)
                return {}
    QTimer.singleShot(0, win.quit)
    return {}


def _action(b, op, x):
    c = b.core
    home = c.home
    win = b.window
    mode = c.mode
    label = "联网" if mode == "live" else "演示"
    if op in ("exportSync60", "previewSync60", "applySync60"):
        return _sync(b, op, x, label)
    if op == "vault41":
        return safety41.summary(b)
    if op in ("install46", "copyApt46", "openDeb46"):
        return install_update(b, copy_command=op == "copyApt46", external=op == "openDeb46")
    if op == "lock41":
        if not sql41.active():
            raise ValueError("请先启用启动密码和加密")
        QTimer.singleShot(60, win.guard.lock)
        return {}
    if op == "idle41":
        if not sql41.active():
            raise ValueError("请先开启密码保护")
        safety41.idle(home, x.get("minutes"))
        win.guard.refresh()
        return dict(message="自动锁定设置已更新")
    if op in ("protect41", "unprotect41"):
        _quiescent(b)
        enable = op == "protect41"
        if sql41.active() == enable:
            raise ValueError("本机保护状态已变化")
        if enable:
            password = new_password(win, "设置启动密码")
            confirm(
                win,
                "确认启用加密",
                "将转换示例库、联网库、扫描进度、内置备份和私有渠道设置。已导出的普通文件不会改变。\n遗忘密码将无法打开这些资料。确认继续？",
            )
        else:
            password = answer(win, "请输入当前启动密码。")
            confirm(
                win,
                "确认关闭保护",
                "所有本机数据库、内置备份及已保存的私有渠道设置将恢复为明文。确认继续？",
            )
        _reopen(b, "正在转换并校验本机文件", lambda: vault41.transition(home, password, enable=enable))
        win.guard.refresh()
        return dict(message="已开启启动密码和数据库加密" if enable else "本机保护已关闭")
    if op == "rotate41":
        current = answer(win, "输入当前启动密码。")
        new = new_password(win, "设置新启动密码")
        vault41.rotate(home, current, new)
        return dict(message="启动密码已更换，迁移包仍使用自己的密码")
    if op == "portable41":
        path = file_name(win, "加密迁移包", f"StockRadar-{mode}.srb", ".srb")
        password = new_password(win, "为本次迁移包设置独立密码")
        progress(win, "正在导出" + label + "库", lambda: portable41.export(home, mode, path, password))
        return dict(message="已保存" + label + "库的加密迁移包")
    if op == "restore41":
        _quiescent(b)
        path, _ = QFileDialog.getOpenFileName(win, "选择可信的观潮迁移包", "", "观潮迁移包 (*.srb)")
        if not path:
            raise Cancel
        password = answer(win, "请输入创建该迁移包时设置的密码。")
        confirm(
            win,
            "恢复" + label + "库",
            "通过完整性校验后会先保存本机安全副本，再用所选资料替换当前"
            + label
            + "库。只导入可信的本人备份。确认继续？",
        )
        _reopen(
            b,
            "正在验证迁移包并恢复资料",
            lambda: portable41.restore(home, mode, path, password, prepare=c.prepare_restore),
        )
        return dict(message="迁移完成，原库已保存为安全副本", restored=True)
    if op in ("directory41", "forget41"):
        if "backupLocal" in b.jobs:
            raise ValueError("请等待本次备份完成再修改目录")
        if op == "directory41":
            path = QFileDialog.getExistingDirectory(win, "选择额外加密备份目录")
            if not path:
                raise Cancel
            password = new_password(win, "为此目录以后生成的迁移包设置密码")
            backup_media.directory(home, path, password)
            return dict(message="已设置备份目录，下一次本机备份时会生成加密副本")
        confirm(win, "停用额外备份", "已有文件会保留，以后仅自动保存本机恢复点。确认继续？")
        backup_media.forget(home)
        return dict(message="已停用额外目录")
    if op == "inspect41":
        return dict(
            checks=progress(win, "正在校验数据页和最新本机备份", lambda: safety41.inspect(home, mode))
        )
    if op == "logs41":
        path = file_name(win, "导出脱敏诊断", "StockRadar-诊断.json", ".json")
        progress(win, "正在生成本机诊断", lambda: safety41.export(path, home, safety41.reduced(b)))
        return dict(message="已保存脱敏诊断，仅写入所选本地文件")
    if op == "update41":
        path, _ = QFileDialog.getOpenFileName(
            win,
            "选择观潮安装包或版本清单",
            "",
            "Windows 发行文件 (*.exe *.zip *.json)"
            if host45.WINDOWS
            else "观潮发行文件 (*.deb *.json *.zip *.exe)",
        )
        if not path:
            raise Cancel
        return progress(win, "正在检查版本和文件校验值", lambda: safety41.local(path))
    if op == "checkUrl41":
        if x.get("consent") is not True:
            raise ValueError("请确认访问所填地址")
        return progress(win, "正在读取指定的版本清单", lambda: safety41.remote(x.get("url")))
    raise ValueError("未知维护操作")


def request(b, op, x):
    if getattr(b, "sensitive", False):
        raise ValueError("正在进行本机维护")
    b.sensitive = True
    started = b.timer.isActive()
    b.timer.stop()
    try:
        return _action(b, op, x)
    except Cancel:
        return dict(cancelled=True)
    except (OSError, sql41.Error):
        raise ValueError("本机读写失败，请检查文件、磁盘空间和目录权限") from None
    finally:
        b.sensitive = (op == "install46" and b.window.updater.pending_install is not None) or (
            op == "openDeb46" and b.window.updater.gdebi is not None
        )
        if started and not b.sensitive:
            b.timer.start(5000)
        b.window.guard.touch()


class Guard(QObject):
    """A privacy screen suspends controls, background services and desktop notifications."""

    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.locked = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        self.timer.start(5000)
        self.refresh()

    def touch(self):
        self.last = time.monotonic()

    def refresh(self):
        self.touch()
        self.timeout = safety41.timeout(self.win.bridge.core.home)

    def check(self):
        if (
            sql41.active()
            and self.timeout > 0
            and time.monotonic() - self.last >= 60 * self.timeout
            and not QApplication.activeModalWidget()
        ):
            self.lock()

    def lock(self):
        win = self.win
        b = win.bridge
        if self.locked or not sql41.active() or getattr(b, "sensitive", False):
            return
        self.locked = True

        companion51.clear(win)
        if getattr(b, "console60", None) and b.console60.preview is not None:
            b.console60.clear()
            b.send(discarded60=True)
        win.view.hide()
        b.timer.stop()
        b.plus.detach(True)
        if not gate(b.core.home, win):
            self.locked = False
            win.quit()
            return
        self.touch()
        self.locked = False
        b.plus.attach()
        b.timer.start(5000)
        win.view.show()
        win.view.setFocus()


def _sync(b, op, x, label):

    c, win, desk = b.core, b.window, b.console60
    mode, home = c.mode, c.home
    if op == "exportSync60":
        selected = x.get("selected")
        notes = x.get("notes", False)
        items = exchange60._chosen(selected, notes)
        labels = "、".join(exchange60.LABELS[i] for i in items)
        if notes:
            labels += "（含自选备注）"
        confirm(
            win,
            "导出加密同步文件",
            f"从{label}库导出{labels}。\n文件只应交给自己的设备。请妥善保管独立密码。",
        )
        name = f"StockRadar-{mode}-{timing.now():%Y%m%d-%H%M%S}.srsync"
        path = file_name(win, "另存加密同步文件", name, exchange60.SUFFIX)
        password = new_password(win, "设置同步文件密码")
        return progress(
            win, "正在加密所选资料", lambda: exchange60.export(home, mode, path, password, items, notes)
        )
    if op == "previewSync60":
        path, _ = QFileDialog.getOpenFileName(
            win, "选择自己导出的同步文件", "", "加密同步文件 (*.srsync)"
        )
        if not path:
            raise Cancel
        password = answer(win, "请输入同步文件的独立密码。")
        draft = progress(
            win, "正在解密并核对差异，不修改本机", lambda: merge60.preview(home, mode, path, password)
        )
        desk.clear()
        desk.preview = draft
        return desk.request("exchangePage60", dict(token=draft.token))
    if not desk.preview:
        raise ValueError(merge60.EXPIRED)
    preview = desk.preview
    preview.verify(mode, x.get("token"))
    summary = preview.summary()
    if (
        not summary["selected"]
        or x.get("selected") != summary["selected"]
        or x.get("confirm") is not True
    ):
        raise ValueError("请核对所选资料的数量")
    _quiescent(b)
    lines = "、".join(f"{exchange60.LABELS[k]} {n} 项" for k, n in summary["parts"].items())
    confirm(
        win,
        "将所选资料合并到" + label + "库",
        f"{lines}。其中有 {summary['replace']} 项冲突或同名。\n"
        "将先保存本机安全副本，再写入选中的项目。勾选的冲突使用文件版本，同名策略另存。没有勾选的资料不会改变。确认继续？",
    )
    _quiescent(b)
    now = timing.now()
    stamp = cockpit35.day_of(c, now) + " " + str(now.time())[:8]
    saved = progress(
        win, "正在备份，复核差异并合并", lambda: preview.apply(home, mode, x.get("token"), stamp)
    )
    desk.clear()
    c.revision15 += 1
    if "watch" in summary["parts"] or "positions" in summary["parts"]:
        b.capture_pool(timing.now(), notify=False)
    b.frames.reset()
    b.send(state=b.snapshot(), merged60=True)
    return dict(saved, message=f"已合并 {saved['selected']} 项，原资料保存在本机安全副本中")
