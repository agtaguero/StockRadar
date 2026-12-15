"""OS differences for the desktop and its independent workers. No Qt dependency."""

import os
import shutil
import stat
import sys
from contextlib import contextmanager
from pathlib import Path

WINDOWS = os.name == "nt"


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
    if override := os.getenv("STOCKRADAR_HOME"):
        return Path(override).absolute()
    if WINDOWS:
        return Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData/Local") / "StockRadar"
    return Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share") / "stockradar"


def command():
    if getattr(sys, "frozen", False) or (
        WINDOWS and Path(sys.executable).name.lower() == "stockradar.exe"
    ):
        return [sys.executable]
    return [sys.executable, "-B", str(Path(__file__).resolve().parents[1] / "main.py")]


def exclusive(file):
    """Hold an exclusive non-blocking lock until close, including on empty files."""
    if not WINDOWS:
        import fcntl

        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return
    from . import win45

    win45.exclusive(file.fileno())


def alive(pid):
    if not 0 < pid <= 0xFFFFFFFF:
        return False
    if WINDOWS:
        from . import win45

        return win45.alive(pid)
    return Path(f"/proc/{pid}").exists()


def safe(path, info, *, private=False, fd=None):
    """Do not interpret Windows' synthetic POSIX mode bits as file permissions."""
    if WINDOWS:
        from . import win45

        if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return False
        return win45.owned(path, private=private, fd=fd)
    return info.st_uid == os.geteuid() and not info.st_mode & (0o077 if private else 0o022)


def reader(path):
    if WINDOWS:
        from . import win45

        return win45.reader(path)
    return os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")


def single_link(path, info):
    if WINDOWS and info.st_nlink == 0:
        # Windows stat may return partial metadata for a shared SQLite -shm
        # file. Query the actual handle instead of assuming zero means one.
        from . import win45

        return win45.single_link(path)
    return info.st_nlink == 1


def replace(source, dest):
    if WINDOWS:
        from . import win45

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
