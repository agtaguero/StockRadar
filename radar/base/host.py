"""OS differences for the desktop and its independent workers. No Qt dependency."""

# Load win45 only inside Windows branches. It requires msvcrt and winreg.
import os
import shutil
import stat
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from radar.base import launch_paths

WINDOWS = os.name == "nt"
MONITOR_LOCK = ".focus34.lock"
COLLECTOR_LOCK = ".collector41.lock"


class WritersRunning(ValueError):
    """A live library needs both independent workers to release their locks."""


def configure_input_method():
    """Select Qt input contexts for this process before QApplication starts."""
    env = os.environ
    if sys.platform != "linux" or env.get("QT_IM_MODULES"):
        return
    module = env.get("QT_IM_MODULE", "").strip().lower()
    if not module:
        # Let the Wayland compositor handle its own text-input protocol.
        platform = env.get("QT_QPA_PLATFORM", "").split(":")[0]
        if platform.startswith("wayland") or (
            not platform and (env.get("WAYLAND_DISPLAY") or env.get("XDG_SESSION_TYPE") == "wayland")
        ):
            return
        xim = env.get("XMODIFIERS", "").lower()
        module = xim[4:] if xim.startswith("@im=") else env.get("GTK_IM_MODULE", "").lower()
    if module in ("fcitx", "fcitx5"):
        # The PySide6 wheel includes IBus but not Fcitx. Fcitx 5 provides
        # an IBus frontend too. Keep a working native Qt plugin first and
        # never load a different distribution's private Qt ABI by path.
        env["QT_IM_MODULES"] = "fcitx;ibus"
    elif module == "ibus" and not env.get("QT_IM_MODULE"):
        env["QT_IM_MODULES"] = "ibus"


@contextmanager
def qt_input_setup():
    """Let Qt construct its input context, without changing apps later opened from here."""
    if sys.platform != "linux":
        yield
        return
    env = os.environ
    keys = ("QT_IM_MODULES", "IBUS_USE_PORTAL")
    original = {key: env.get(key) for key in keys}
    try:
        configure_input_method()
        modules = env.get("QT_IM_MODULES", "").lower().split(";")
        # Qt 6.8's direct IBus backend refuses to connect unless ibus-daemon is
        # installed. Fcitx 5's own IBus frontend also exposes a session bus portal.
        if (
            "ibus" in modules
            and any(m in modules for m in ("fcitx", "fcitx5"))
            and env.get("DBUS_SESSION_BUS_ADDRESS")
            and not any(k in env for k in ("IBUS_USE_PORTAL", "IBUS_ADDRESS_FILE", "IBUS_ADDRESS"))
            and not shutil.which("ibus-daemon")
        ):
            env["IBUS_USE_PORTAL"] = "1"
        yield
    finally:
        for key, value in original.items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = value


def profile():
    return launch_paths.profile(windows=WINDOWS)


def command():
    return launch_paths.command(windows=WINDOWS)


def exclusive(file):
    """Hold an exclusive non-blocking lock until close, including on empty files."""
    if not WINDOWS:
        import fcntl

        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return
    from radar.base import windows as win45

    win45.exclusive(file.fileno())


@contextmanager
def pause_writers(home, mode):
    """Keep independent writers out of a live upgrade or restore through commit."""
    with ExitStack() as locks:
        if mode == "live":
            for name in (MONITOR_LOCK, COLLECTOR_LOCK):
                path = Path(home) / name
                try:
                    path.touch(mode=0o600, exist_ok=False)
                except FileExistsError:
                    owned(path)
                handle = locks.enter_context(path.open("r+b"))
                try:
                    exclusive(handle)
                except BlockingIOError:
                    raise WritersRunning("请先停止独立监测和后台积累，再打开联网资料库") from None
        yield


def alive(pid):
    if not 0 < pid <= 0xFFFFFFFF:
        return False
    if WINDOWS:
        from radar.base import windows as win45

        return win45.alive(pid)
    return Path(f"/proc/{pid}").exists()


def safe(path, info, *, private=False, fd=None):
    """Do not interpret Windows' synthetic POSIX mode bits as file permissions."""
    if WINDOWS:
        from radar.base import windows as win45

        if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return False
        return win45.owned(path, private=private, fd=fd)
    return info.st_uid == os.geteuid() and not info.st_mode & (0o077 if private else 0o022)


def owned(path, *, directory=False):
    info = path.lstat()
    valid = (
        stat.S_ISDIR(info.st_mode)
        if directory
        else stat.S_ISREG(info.st_mode) and single_link(path, info)
    )
    if not valid or not safe(path, info):
        raise ValueError(f"路径类型、所有者或权限不安全，已取消操作：{path}")
    return info


def reader(path):
    if WINDOWS:
        from radar.base import windows as win45

        return win45.reader(path)
    return os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")


def single_link(path, info):
    if WINDOWS and info.st_nlink == 0:
        # Windows stat may return partial metadata for a shared SQLite -shm
        # file. Query the actual handle instead of assuming zero means one.
        from radar.base import windows as win45

        return win45.single_link(path)
    return info.st_nlink == 1


def replace(source, dest):
    if WINDOWS:
        from radar.base import windows as win45

        return win45.move(source, dest, replace=True)
    os.replace(source, dest)


def sync_directory(folder):
    if WINDOWS:
        return  # Windows uses MOVEFILE_WRITE_THROUGH on each rename instead.
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish(path, target):
    if WINDOWS:
        from radar.base import windows as win45

        return win45.move(path, target)
    os.link(path, target)  # An existing file, even a dangling symlink, is never replaced.
    path.unlink()
    sync_directory(target.parent)


def write_private(path, data):
    with NamedTemporaryFile(dir=path.parent, prefix=".key-", delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            replace(temp, path)
            sync_directory(path.parent)
        finally:
            temp.unlink(missing_ok=True)


def locked(path):
    if not path.exists():
        return False
    try:
        with path.open("rb") as f:
            exclusive(f)
        return False
    except BlockingIOError:
        return True
    except FileNotFoundError:
        return False
