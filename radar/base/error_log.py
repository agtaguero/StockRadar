"""Bounded local error trail. Exception types and code locations only, never their messages."""

import errno
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from radar.base import launch_paths, timing
from radar.base.quote_fields import FeedError

FOLDER = "logs"
LIMIT = 256 * 1024
REPEAT = 600
FRAMES = 12
KINDS = ("app", "archive", "monitor")
ROOT = launch_paths.APP_ROOT
_THREAD = re.compile(
    r"MainThread|market-sweep|strategy-backtest|local-maintenance|refresh|detail|history17"
    r"|calendar(?:Auto|17)|release-(?:checking|downloading|verifying)|other"
)
_CJK = re.compile("[\u4e00-\u9fff]")
_lock = threading.Lock()
_file = None
_version = ""
_seen = {}


def _place(filename):
    """Program files are named. Everything else is reduced to a file name without its folder."""
    path = Path(filename.replace(" ", "_") if filename.startswith("<") else filename)
    try:
        path = path.resolve().relative_to(ROOT) if path.is_absolute() else path
    except (OSError, ValueError):
        return "lib/" + path.name
    if path.parts == ("main.py",):
        return path.name
    if path.parts[:1] == ("radar",) and (
        len(path.parts) == 2 or len(path.parts) == 3 and path.parts[1] in launch_paths.LAYERS
    ):
        return path.as_posix()
    return "lib/" + path.name


def _kind(exc):
    cls = type(exc)
    name = cls.__qualname__ if cls.__module__ == "builtins" else f"{cls.__module__}.{cls.__qualname__}"
    code = getattr(exc, "sqlite_errorname", None)
    if code is None and isinstance(exc, OSError) and type(exc.errno) is int:
        code = errno.errorcode.get(exc.errno, "")
    return f"{name} {code}" if isinstance(code, str) and code else name


def _frames(exc):
    rows = []
    tb = exc.__traceback__
    while tb is not None:
        code = tb.tb_frame.f_code
        line = f"{_place(code.co_filename)}:{tb.tb_lineno} {code.co_name}"
        if _LINE.fullmatch(line):
            rows.append(line)
        tb = tb.tb_next
    return rows[-FRAMES:]


def expected(exc):
    """Feed outages, cancellations and Chinese validation messages are normal results."""
    if isinstance(exc, (FeedError, InterruptedError)):
        return True
    return isinstance(exc, ValueError) and bool(exc.args) and bool(_CJK.search(str(exc.args[0])))


def _append(entry):
    raw = (json.dumps(entry, ensure_ascii=True, separators=(",", ":")) + "\n").encode()
    if _file.exists() and _file.stat().st_size + len(raw) > LIMIT:
        os.replace(_file, _file.with_suffix(".log.1"))
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_BINARY", 0)
    fd = os.open(_file, flags, 0o600)
    try:
        os.write(fd, raw)
    finally:
        os.close(fd)


def record(exc, *, fatal=False):
    """Safe from any thread and any except block. A logging failure must stay invisible."""
    try:
        if exc is None or _file is None or (not fatal and expected(exc)):
            return
        chain, item = [], exc
        while item is not None and len(chain) < 4 and all(item is not other for other in chain):
            chain.append(item)
            item = item.__cause__ or (None if item.__suppress_context__ else item.__context__)
        at = _frames(exc)
        key = (_kind(exc), *at)
        thread = threading.current_thread().name
        with _lock:
            clock = time.monotonic()
            first, count = _seen.get(key, (None, 0))
            if first is not None and clock - first < REPEAT:
                _seen[key] = (first, count + 1)
                return
            if len(_seen) >= 200:
                _seen.clear()
            _seen[key] = (clock, 0)
            entry = dict(
                time=str(timing.now())[:19],
                version=_version,
                thread=thread if _THREAD.fullmatch(thread) else "other",
                error=[_kind(e) for e in chain],
                at=at,
            )
            if count:
                entry["repeated"] = count
            _append(entry)
    except Exception:
        return


def install(home, kind, version):
    """One file per process kind, so rotation never races between processes."""
    global _file, _version
    if kind not in KINDS:
        raise ValueError("日志类型无效")
    try:
        folder = Path(home) / FOLDER
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if folder.is_symlink():
            return
    except OSError:
        return
    with _lock:
        _file, _version = folder / (kind + ".log"), version
        _seen.clear()
    previous, thread_previous = sys.excepthook, threading.excepthook

    def hook(cls, exc, tb):
        record(exc, fatal=True)
        previous(cls, exc, tb)

    def thread_hook(args):
        if args.exc_type is not SystemExit:
            record(args.exc_value, fatal=True)
        thread_previous(args)

    sys.excepthook, threading.excepthook = hook, thread_hook


def uninstall():
    global _file
    with _lock:
        _file = None
        _seen.clear()


_ENTRY = {
    "time": re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9:]{8}"),
    "version": re.compile(r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}"),
    "thread": _THREAD,
}
# The flat form remains readable for diagnostic records written before 7.0.
_LAYER = "|".join(launch_paths.LAYERS)
_LINE = re.compile(
    rf"(?:main\.py|(?:radar(?:/(?:{_LAYER}))?|lib)/"
    r"[A-Za-z_][A-Za-z0-9_]{0,70}\.py|lib/<[A-Za-z_]{1,40}>)"
    r":[0-9]{1,7} [A-Za-z_<>][A-Za-z0-9_<>]{0,119}"
)
_TYPE = re.compile(r"[A-Za-z_][A-Za-z0-9_.<>]{0,119}(?: [A-Z][A-Z0-9_]{0,59})?")


def _clean(raw):
    """Files can be edited by hand. Export only entries that still have the written form."""
    try:
        if len(raw) > 8192:
            return None
        entry = json.loads(raw)
        if (
            not isinstance(entry, dict)
            or not isinstance(entry["error"], list)
            or not 1 <= len(entry["error"]) <= 4
            or not isinstance(entry["at"], list)
            or len(entry["at"]) > FRAMES
            or not all(rx.fullmatch(entry[k]) for k, rx in _ENTRY.items())
            or not all(_TYPE.fullmatch(v) for v in entry["error"])
            or not all(_LINE.fullmatch(v) for v in entry["at"])
        ):
            return None
        result = {k: entry[k] for k in (*_ENTRY, "error", "at")}
        if type(entry.get("repeated")) is int:
            result["repeated"] = entry["repeated"]
        return result
    except (ValueError, TypeError, KeyError, RecursionError):
        return None


def recent(home, limit=60):
    if (Path(home) / FOLDER).is_symlink():
        return []
    rows = []
    for kind in KINDS:
        for suffix in (".log.1", ".log"):
            path = Path(home) / FOLDER / (kind + suffix)
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                with path.open("rb") as stream:
                    lines = stream.read(2 * LIMIT).splitlines()
            except OSError:
                continue
            rows.extend(dict(process=kind, **entry) for raw in lines if (entry := _clean(raw)))
    rows.sort(key=lambda r: r["time"])
    return rows[-limit:]
