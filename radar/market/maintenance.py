"""Login entry and per-mode SQLite snapshots. No startup side effects."""

# Login entries load Windows registry support on Windows only.
import hashlib
import os
import re
import sys
import threading
import time
from contextlib import ExitStack, closing, contextmanager
from datetime import datetime
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

from radar.base import database as base_database
from radar.base import host, schema
from radar.base.host import owned as _owned
from radar.base.host import publish as _publish
from radar.base.launch_paths import APP_ROOT
from radar.base.schema import MODE_IDS as _MODE_IDS
from radar.base.schema import validate as _validate
from radar.base.timing import CST
from radar.market import backup_media

_ENTRY_MARK = b"X-StockRadar-Managed="
_NAME = re.compile(
    r"(demo|live)-(daily|manual|safety)-([0-9]{8}-[0-9]{12})-[0-9a-f]{8}-([0-9a-f]{24})\.sqlite3"
)
_STAMP = "%Y%m%d-%H%M%S%f"
_LOCK = threading.Lock()  # One process per data directory, enforced by QLockFile.
_BUSY_TIMEOUT = 5
_SIDECARS = ("-wal", "-shm", "-journal")


def _directory(path, create):
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    _owned(path, directory=True)
    return path


@contextmanager
def _stage(folder, name="data"):
    # Keep SQLite sidecars private, including on errors. Publishing stays on the same filesystem.
    with TemporaryDirectory(dir=folder, prefix=".stockradar-") as private:
        path = Path(private, name)
        path.touch(mode=0o600, exist_ok=False)
        yield path


def _desktop_path(create=False):
    root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    if not root.is_absolute():
        raise ValueError("XDG_CONFIG_HOME 必须是绝对路径")
    if create:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    _owned(root, directory=True)
    return _directory(root / "autostart", create) / "stockradar.desktop"


def _quote(arg):
    # Desktop Entry processes string escapes first, then Exec double-quote escapes and field codes.
    if not arg.isprintable():
        raise ValueError("登录启动路径含有不支持的字符")
    escaped = "".join(("\\" if c in '"\\$`' else "") + c for c in arg)
    return '"' + escaped.replace("\\", "\\\\").replace("%", "%%") + '"'


def _desktop_entry(home):
    # Keep a virtual environment's python symlink. Resolving it would lose its site-packages.
    exe = Path(sys.executable).absolute()
    if not exe.is_file() or not os.access(exe, os.X_OK):
        raise ValueError("无法找到可执行程序")
    if "=" in str(exe):  # env would consume the executable as another environment assignment.
        raise ValueError("登录启动的程序路径不能含等号")
    args = [str(exe)]
    if not getattr(sys, "frozen", False):
        script = APP_ROOT / "main.py"
        if not script.is_file():
            raise ValueError("无法找到源码入口 main.py")
        args.append(str(script))
    if home is not None:
        args.insert(0, "STOCKRADAR_HOME=" + str(Path(home).absolute()))
    command = "/usr/bin/env " + " ".join(map(_quote, args))
    data = (
        "[Desktop Entry]\nType=Application\nName=StockRadar\nName[zh_CN]=观潮 StockRadar\n"
        f"Exec={command}\nTerminal=false\nX-GNOME-Autostart-enabled=true\n"
    ).encode("utf-8")
    return data + _ENTRY_MARK + hashlib.sha256(data).hexdigest().encode() + b"\n"


def _managed_entry(path):
    if _owned(path).st_size <= 65536:
        entry = path.read_bytes()
        data, mark, digest = entry.rpartition(_ENTRY_MARK)
        if mark and digest == hashlib.sha256(data).hexdigest().encode() + b"\n":
            return entry
    raise ValueError("同名登录启动项已存在或已被修改，请先在桌面设置中检查")


def autostart_enabled():
    """Only report entries that this application can manage. Never create a directory here."""
    try:
        if host.WINDOWS:
            from radar.base import windows

            return windows.autostart()
        return bool(_managed_entry(_desktop_path()))
    except (ValueError, OSError):
        return False


def set_autostart(enabled, *, home=None):
    """Call only after an explicit choice in settings. The entry is per OS user."""
    if type(enabled) is not bool:
        raise ValueError("请选择是否登录启动")
    if host.WINDOWS:
        from radar.base import windows

        return windows.autostart(enabled, home)
    entry = _desktop_entry(home) if enabled else None
    try:
        path = _desktop_path(create=enabled)
    except FileNotFoundError:
        if enabled:
            raise
        return False
    try:
        current = _managed_entry(path)
    except FileNotFoundError:
        if enabled:
            with _stage(path.parent) as temp:
                temp.write_bytes(entry)
                _publish(temp, path)
    else:
        if not enabled:
            path.unlink()
        elif entry != current:
            raise ValueError("原启动路径不同，请先关闭登录启动再重新开启")
    return enabled


def _database(home, mode):
    if mode not in ("demo", "live"):
        raise ValueError("行情模式错误")
    return Path(home).resolve() / f"{mode}.sqlite3"


def _folder(database, mode, *, create=False):
    root = _directory(database.parent / "backups", create)
    return _directory(root / mode, create)


def _clock(now=None):
    now = now or datetime.now(CST)
    return now.astimezone(CST).replace(tzinfo=None) if now.tzinfo else now


def _describe(path, mode):
    match = _NAME.fullmatch(path.name)
    if not match or match[1] != mode:
        raise ValueError("请选择当前模式的本地备份")
    stamp = datetime.strptime(match[3], _STAMP)
    size = _owned(path).st_size
    with path.open("rb") as file:
        header = file.read(72)
    page_size = int.from_bytes(header[16:18], "big")
    page_count = int.from_bytes(header[28:32], "big")
    if base_database.active():
        if (
            size < 4096
            or size % 4096
            or header.startswith(b"SQLite format 3\x00")
            or any(os.path.lexists(str(path) + s) for s in _SIDECARS)
        ):
            raise ValueError("加密备份格式不匹配")
        try:
            with closing(base_database.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                if db.execute("PRAGMA application_id").fetchone()[0] != _MODE_IDS[mode]:
                    raise ValueError("加密备份的行情库不匹配")
        except base_database.Error:
            raise ValueError("加密备份校验失败") from None
        return dict(
            name=path.name,
            kind=match[2],
            time=str(stamp.replace(microsecond=0)),
            size=size,
            encrypted=True,
        )
    if (
        size < 512
        or not header.startswith(b"SQLite format 3\x00")
        or int.from_bytes(header[68:72], "big") != _MODE_IDS[mode]
        or (65536 if page_size == 1 else page_size) * page_count != size
        or any(os.path.lexists(str(path) + suffix) for suffix in _SIDECARS)
    ):
        raise ValueError("备份损坏或行情模式不匹配")
    return dict(name=path.name, kind=match[2], time=str(stamp.replace(microsecond=0)), size=size)


def list_backups(home, mode):
    """Read only headers for the settings list. Restore checks the full contents."""
    database = _database(home, mode)
    try:
        paths = list(_folder(database, mode).iterdir())
    except (OSError, ValueError):
        return []
    rows = []
    for path in paths:
        try:
            rows.append(_describe(path, mode))
        except (OSError, ValueError):
            continue
    return sorted(rows, key=lambda row: row["name"].split("-", 2)[2], reverse=True)


def _digest(path, prefix, output=None):
    digest = hashlib.sha256(prefix.encode("ascii"))
    with path.open("rb") as source:
        while block := source.read(1024 * 1024):
            digest.update(block)
            if output:
                output.write(block)
    return digest.hexdigest()[:24]


def _matches(path, output=None):
    prefix, suffix = path.name.rsplit("-", 1)
    return suffix == _digest(path, prefix, output) + ".sqlite3"


def _transfer(source, target):
    # sqlite3.backup retries locks indefinitely, even with a connection timeout.
    blocked = None

    def progress(status, remaining, total):
        nonlocal blocked
        if status in (5, 6):  # SQLITE_BUSY, SQLITE_LOCKED
            blocked = blocked or time.monotonic()
            if time.monotonic() - blocked >= _BUSY_TIMEOUT:
                raise base_database.OperationalError("数据库正忙，请稍后重试")
        else:
            blocked = None

    source.backup(target, pages=256, progress=progress, sleep=0.05)


def _check_paths(database):
    _owned(database)
    for suffix in _SIDECARS:
        try:
            _owned(Path(str(database) + suffix))
        except FileNotFoundError:
            continue  # A concurrent commit can remove a rollback journal at any point.


def _snapshot(database, temp, mode, *, mark=True, safety=False):
    _check_paths(database)
    with (
        closing(base_database.connect(database.as_uri() + "?mode=ro", uri=True, timeout=0.25)) as src,
        closing(base_database.connect(temp)) as dst,
    ):
        version = schema.active_version(src)
        _transfer(src, dst)
        dst.execute("PRAGMA trusted_schema=OFF")
        if not safety:
            _validate(dst, mode)
        dst.execute("PRAGMA journal_mode=DELETE")
        if mark:
            dst.execute(f"PRAGMA application_id={_MODE_IDS[mode]}")
    if safety:
        # Read the final file with the current driver and key, just like restore.
        with closing(base_database.connect(temp.as_uri() + "?mode=ro", uri=True)) as check:
            check.execute("PRAGMA trusted_schema=OFF")
            if _validate(check, mode, restoring=True) != version:
                raise ValueError("安全副本版本不匹配")


def _publish_backup(temp, mode, folder, kind, stamp):
    prefix = f"{mode}-{kind}-{stamp.strftime(_STAMP)}-{token_hex(4)}"
    backup = folder / f"{prefix}-{_digest(temp, prefix)}.sqlite3"
    _publish(temp, backup)
    if kind == "safety" and not _matches(backup):
        raise ValueError("安全副本内容校验失败")
    return backup


def _save(database, mode, folder, kind, stamp):
    with _stage(folder) as temp:
        _snapshot(database, temp, mode, safety=kind == "safety")
        return _publish_backup(temp, mode, folder, kind, stamp)


def safety_copy(home, mode, *, filename=None):
    """Local rollback point only. A second connection includes committed WAL pages."""
    database = _database(home, mode)
    if filename is not None:
        database = database.with_name(filename)
    with _LOCK:
        return _save(database, mode, _folder(database, mode, create=True), "safety", _clock())


def create_backup(home, mode, *, daily=False, keep=7, now=None):
    """Return the new Path, or None if today's automatic backup already exists."""
    if type(daily) is not bool or type(keep) is not int or keep < 1:
        raise ValueError("备份参数无效")
    database = _database(home, mode)
    stamp = _clock(now)
    with _LOCK:
        folder = _folder(database, mode, create=True)
        if not daily:
            backup = _save(database, mode, folder, "manual", stamp)
            backup_media.mirror(home, mode, backup)
            return backup
        rows = [r for r in list_backups(home, mode) if r["kind"] == "daily"]
        today = str(stamp.date())
        for row in rows:
            if row["time"][:10] == today and _matches(folder / row["name"]):
                if backup_media.info(home)["state"].endswith("写入失败"):
                    backup_media.mirror(home, mode, folder / row["name"])
                return None
        backup = _save(database, mode, folder, "daily", stamp)
        backup_media.mirror(home, mode, backup)
        for row in rows[keep - 1 :]:
            old = folder / row["name"]
            if _matches(old):
                old.unlink()
        return backup


def export_backup(home, mode, path):
    """Export the open database to the path the user confirmed in the Save As dialog."""
    database = _database(home, mode)
    path = Path(path)
    target = path.parent.resolve(strict=True) / path.name
    if target.is_relative_to(database.parent):
        raise ValueError("请选择数据目录以外的位置")
    with _LOCK:
        if target.is_symlink() or target.exists():
            _owned(target)
        if any(os.path.lexists(str(target) + suffix) for suffix in _SIDECARS):
            raise ValueError("导出目标可能正在使用，请更换文件名")
        with _stage(target.parent) as temp:
            _snapshot(database, temp, mode, mark=False)
            os.replace(temp, target)
    return target


def _archive_scan(database, mode, safety, undo):
    for suffix in ("", *_SIDECARS):
        path = database.parent / f"{mode}.scan.sqlite3{suffix}"
        try:
            _owned(path)
        except FileNotFoundError:
            continue
        archive = safety.with_name(safety.stem + ".scan.sqlite3" + suffix)
        if os.path.lexists(archive):
            raise FileExistsError(archive)
        path.rename(archive)
        undo.callback(archive.rename, path)


def restore_backup(home, mode, name, *, prepare=None):
    """The caller must stop workers and close Store first. Reopen it on either outcome."""
    database = _database(home, mode)
    if not isinstance(name, str) or not _NAME.fullmatch(name) or not name.startswith(mode + "-"):
        raise ValueError("请选择当前模式的本地备份")
    return _restore(database, mode, prepare, name=name)


def restore_archive(home, mode, extract, *, prepare=None):
    """Retain an imported archive as a local manual backup before attempting restore."""
    return _restore(_database(home, mode), mode, prepare, extract=extract)


def _restore(database, mode, prepare, *, name=None, extract=None):
    with host.pause_writers(database.parent, mode), _LOCK:
        try:
            _check_paths(database)
        except FileNotFoundError:
            raise ValueError("找不到目标行情库，请先在桌面打开备份对应的资料库") from None
        with closing(base_database.connect(database.as_uri() + "?mode=ro", uri=True)) as current:
            schema.active_version(current)
        folder = _folder(database, mode, create=extract is not None)
        if extract is not None:
            with _stage(folder) as temp:
                extract(temp)
                path = _publish_backup(temp, mode, folder, "manual", _clock())
        else:
            path = folder / name
        _describe(path, mode)
        with _stage(database.parent, database.name) as temp:
            with temp.open("wb") as output:
                if not _matches(path, output):
                    raise ValueError("备份内容或文件名已改变，请选择其他备份")
            with closing(base_database.connect(temp)) as src:
                src.execute("PRAGMA trusted_schema=OFF")
                version = _validate(src, mode, restoring=True)
                src.execute("PRAGMA application_id=0")
            # Desktop callers can run all application migrations on the private copy.
            # A raw restore retains the original version for the next desktop open.
            if version != schema.VERSION and prepare is not None:
                prepare(temp.parent, mode)
                version = schema.VERSION
            with closing(base_database.connect(temp.as_uri() + "?mode=ro", uri=True)) as src:
                if schema.active_version(src) != version:
                    raise ValueError("备份升级未完成")
                safety = _save(database, mode, folder, "safety", _clock())
                with (
                    closing(
                        base_database.connect(database.as_uri() + "?mode=rw", uri=True, timeout=0.25)
                    ) as dst,
                    ExitStack() as undo,
                ):
                    schema.active_version(dst)
                    _archive_scan(database, mode, safety, undo)
                    # SQLite rolls back the entire destination transaction if backup fails.
                    _transfer(src, dst)
                    undo.pop_all()
                return safety
