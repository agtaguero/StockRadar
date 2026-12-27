"""Unprivileged side of the Linux DEB updater. No shell, passwords or user paths in argv."""

import os
import select
import stat
import subprocess
import sys
from pathlib import Path

from radar.app import releases as update46

PROGRAM = Path("/opt/stockradar/StockRadar")
PKEXEC = Path("/usr/bin/pkexec")
HELPER = Path("/usr/libexec/stockradar/install-update")
GDEBI = Path("/usr/bin/gdebi-gtk")
GDEBI_SCRIPT = Path("/usr/share/gdebi/gdebi-gtk")
MESSAGES = {
    20: "系统复核未通过，请重新下载正式版。",
    21: "软件管理器正忙。请等其他安装或系统更新完成后重试。",
    22: "系统安装版本已变化或被冻结。请从应用菜单重新打开观潮，核对版本。",
    23: "更新需要调整其他软件包。请退出观潮，用系统软件安装器打开 DEB 并检查依赖。",
    24: "安装空间不足。请清理系统盘和临时目录后重试。",
    25: "更新准备已中断。请重新发起安装。",
    26: "系统未完成安装。请用系统软件安装器检查观潮的安装状态和依赖。",
    27: "系统安装组件不可用。请重新安装官方 DEB 或使用系统软件安装器。",
    126: "已取消系统授权。安装包已保留，可以再次安装。",
    127: "授权已取消或未通过。文件已保留，可重试。若未见弹窗，请选择「其他安装方式」。",
}
UNAVAILABLE = "当前环境不支持直接更新。请退出观潮，用系统软件安装器打开 DEB。"


class InstallationError(ValueError):
    pass


class InvalidDownload(InstallationError):
    pass


def trusted(path, *, directory=False):
    """Check the fixed executable and its ancestors. Never search PATH."""
    try:
        for part in (*reversed(path.parents), path):
            info = part.lstat()
            kind = stat.S_ISREG if part == path and not directory else stat.S_ISDIR
            if not kind(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
                return False
        return os.access(path, os.X_OK)
    except OSError:
        return False


def supported():
    return (
        sys.platform == "linux"
        and bool(getattr(sys, "frozen", False))
        and os.geteuid() != 0
        and Path(sys.executable) == PROGRAM
        and all(trusted(path) for path in (PROGRAM, PKEXEC, HELPER))
    )


def failed(code):
    msg = MESSAGES.get(code, "系统安装程序未能完成。请检查授权服务或使用系统软件安装器。")
    if code == 20:
        raise InvalidDownload(msg)
    raise InstallationError(msg)


def expect(proc, reply):
    readable, _, _ = select.select([proc.stdout], [], [], 200)
    if not readable:
        failed(25)
    if proc.stdout.readline(16) != reply:
        failed(proc.wait(timeout=5))


def abort(proc):
    # The helper cannot touch dpkg without an exact commit message and EOF.
    # Do not terminate a system package manager or a desktop password dialog.
    try:
        proc.stdin.close()
    except OSError:
        pass
    proc.stdout.close()
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        pass


def prepare(path, item, raw, version):
    if not supported():
        raise ValueError(UNAVAILABLE)
    try:
        signed = update46.read_manifest(raw, False)
        if not (
            signed["version"] == version
            and update46.newer(version)
            and path.name == update46.packages(version, False)[0]
            and signed["files"][path.name] == item
            and 0 < item["bytes"] <= update46.LIMIT
        ):
            failed(20)
        data = raw.encode("utf-8")
        with update46.verified_file(path, item) as file:
            return authorize(file, data, version, item["bytes"])
    except InstallationError:
        raise
    except (OSError, ValueError):
        raise InvalidDownload("安装包或签名校验失败，请重新下载。") from None


def authorize(file, manifest, version, size):
    try:
        proc = subprocess.Popen(
            [str(PKEXEC), "--disable-internal-agent", str(HELPER), version],
            cwd="/",
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
    except OSError:
        failed(27)
    try:
        expect(proc, b"SEND\n")
        proc.stdin.write(len(manifest).to_bytes(4, "big") + manifest)
        while size:
            data = file.read(min(size, update46.CHUNK))
            if not data:
                failed(20)
            proc.stdin.write(data)
            size -= len(data)
        proc.stdin.flush()
        expect(proc, b"READY\n")
        return proc
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        abort(proc)
        if isinstance(exc, ValueError):
            raise
        failed(proc.returncode)


def commit(proc):
    # Only called once the main window has closed and all writers have exited.
    try:
        proc.stdin.write(b"INSTALL\n")
        proc.stdin.close()
    except OSError:
        abort(proc)
        failed(proc.returncode)
    proc.stdout.close()
    code = proc.wait()  # Never kill dpkg on a timeout.
    if code:
        failed(code)


def restart(version):
    if not trusted(PROGRAM) or os.geteuid() == 0:
        raise OSError("无法以原账户启动")
    env = os.environ.copy()
    if original := env.pop("LD_LIBRARY_PATH_ORIG", ""):
        env["LD_LIBRARY_PATH"] = original
    else:
        env.pop("LD_LIBRARY_PATH", None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    env["STOCKRADAR_UPDATED_TO"] = version
    subprocess.Popen([str(PROGRAM)], cwd="/", env=env, close_fds=True, start_new_session=True)


def trusted_installer(path):
    """Debian's GDebi package uses a fixed alias. Never follow a user-selected link."""
    if trusted(path):
        return True
    if path != GDEBI:
        return False
    try:
        info = path.lstat()
        return (
            stat.S_ISLNK(info.st_mode)
            and info.st_uid == 0
            and trusted(path.parent, directory=True)
            and os.readlink(path) in ("../share/gdebi/gdebi-gtk", str(GDEBI_SCRIPT))
            and trusted(GDEBI_SCRIPT)
        )
    except OSError:
        return False


def open_installer(path):
    """Return the GDebi process whose caller must outlive its authorization request."""
    # Generic DEB associations can be archive viewers. Ask a desktop installer explicitly.
    for app, option in (
        (str(GDEBI), ""),
        ("/usr/bin/deepin-deb-installer", ""),
        ("/usr/bin/gnome-software", "--local-filename="),
        ("/usr/bin/plasma-discover", "--local-filename="),
    ):
        if trusted_installer(Path(app)):
            env = {
                k: v
                for k, v in os.environ.items()
                if not k.startswith(("LD_", "_PYI_", "PYTHON", "QT_"))
            }
            try:
                process = subprocess.Popen(
                    [app, option + str(path)], env=env, cwd="/", close_fds=True, start_new_session=True
                )
                # GDebi execs pkexec on "Install". With no session subreaper,
                # exiting now makes its parent PID 1 and pkexec refuses the request.
                # Other software centres can stay open indefinitely after handoff.
                return process if app == str(GDEBI) else None
            except OSError:
                continue
    raise ValueError("未找到可用的软件安装器。请选择「打开文件夹」，右键用系统软件安装器打开 DEB。")


def wait_for_gdebi(process, lock):
    """Called after closing all profile writers. The user controls the external installer."""
    lock.unlock()
    try:
        # No timeout or termination. A child may already be applying the package.
        return process.wait()
    except OSError:
        return None
