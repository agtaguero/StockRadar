"""Small, explicit Win32 boundary. Imported only on Windows."""

import ctypes as ct
import msvcrt
import os
import stat
import subprocess
import winreg
from ctypes.wintypes import BOOL, DWORD, HANDLE, LPCWSTR
from functools import lru_cache
from pathlib import Path

from radar.base import launch_paths

_kernel = ct.WinDLL("kernel32", use_last_error=True)
_security = ct.WinDLL("advapi32", use_last_error=True)
P = ct.c_void_p
OUT = ct.POINTER(P)
SIZE = ct.POINTER(DWORD)


def _api(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.restype = result
    fn.argtypes = args
    return fn


_open = _api(_kernel, "OpenProcess", HANDLE, DWORD, BOOL, DWORD)
_wait = _api(_kernel, "WaitForSingleObject", DWORD, HANDLE, DWORD)
_close = _api(_kernel, "CloseHandle", BOOL, HANDLE)
_free = _api(_kernel, "LocalFree", P, P)
_move = _api(_kernel, "MoveFileExW", BOOL, LPCWSTR, LPCWSTR, DWORD)
_lock = _api(_kernel, "LockFile", BOOL, HANDLE, DWORD, DWORD, DWORD, DWORD)
_create = _api(_kernel, "CreateFileW", HANDLE, LPCWSTR, DWORD, DWORD, P, DWORD, DWORD, HANDLE)
_info = _api(_kernel, "GetFileInformationByHandle", BOOL, HANDLE, P)
_token = _api(_security, "OpenProcessToken", BOOL, HANDLE, DWORD, OUT)
_user = _api(_security, "GetTokenInformation", BOOL, HANDLE, DWORD, P, DWORD, SIZE)
_sid = _api(_security, "IsWellKnownSid", BOOL, P, DWORD)
_equal = _api(_security, "EqualSid", BOOL, P, P)
_ace = _api(_security, "GetAce", BOOL, P, DWORD, OUT)
_by_name = _api(
    _security, "GetNamedSecurityInfoW", DWORD, LPCWSTR, DWORD, DWORD, OUT, OUT, OUT, OUT, OUT
)
_by_handle = _api(_security, "GetSecurityInfo", DWORD, HANDLE, DWORD, DWORD, OUT, OUT, OUT, OUT, OUT)


def alive(pid):
    proc = _open(0x100000, False, pid)  # SYNCHRONIZE only
    if not proc:
        return False
    try:
        return _wait(proc, 0) == 258  # WAIT_TIMEOUT
    finally:
        _close(proc)


def exclusive(fd):
    if not _lock(msvcrt.get_osfhandle(fd), 0, 0, 1, 0):
        error = ct.get_last_error()
        if error == 33:  # ERROR_LOCK_VIOLATION
            raise BlockingIOError
        raise ct.WinError(error)


def move(source, dest, *, replace=False):
    # Deliberately no COPY_ALLOWED. Publication must stay on the same volume.
    if not _move(str(source), str(dest), 8 | int(replace)):
        raise ct.WinError(ct.get_last_error())


def _regular_info(handle):
    info = (DWORD * 13)()  # BY_HANDLE_FILE_INFORMATION
    if not _info(handle, info):
        raise ct.WinError(ct.get_last_error())
    if info[0] & (stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_DIRECTORY):
        raise ValueError("不能读取目录或重解析点")
    return info


def single_link(path):
    # Zero desired access and full sharing to inspect metadata while SQLite
    # holds a WAL mapping. Still reject reparse points and multiple hard links.
    handle = _create(str(path), 0, 7, None, 3, 0x200000, None)
    if handle == P(-1).value:
        raise ct.WinError(ct.get_last_error())
    try:
        return _regular_info(handle)[10] == 1
    finally:
        _close(handle)


def reader(path, *, deny_rename=False):
    if ":" in Path(path).name:
        raise ValueError("不能读取备用数据流")
    # OPEN_EXISTING and FILE_FLAG_OPEN_REPARSE_POINT. Inspect the *opened* object,
    # never the result of a separate path check followed by an ordinary open.
    handle = _create(str(path), 0x80000000, 1 if deny_rename else 5, None, 3, 0x200000, None)
    if handle == P(-1).value:
        raise ct.WinError(ct.get_last_error())
    try:
        _regular_info(handle)
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        _close(handle)
        raise
    return os.fdopen(fd, "rb")


@lru_cache(maxsize=1)
def _identity():
    token, size = HANDLE(), DWORD()
    if not _token(HANDLE(-1), 8, ct.byref(token)):  # current process, TOKEN_QUERY
        raise ct.WinError(ct.get_last_error())
    try:
        _user(token, 1, None, 0, ct.byref(size))
        data = ct.create_string_buffer(size.value)
        if not _user(token, 1, data, size, ct.byref(size)):
            raise ct.WinError(ct.get_last_error())
        return data  # TOKEN_USER contains a pointer into the same buffer.
    finally:
        _close(token)


def owned(path, *, private, fd=None):
    """Owner and effective allow-list on NTFS. No permissive fallback for FAT."""
    owner, acl, sd = P(), P(), P()
    args = 1, 5, ct.byref(owner), None, ct.byref(acl), None, ct.byref(sd)
    status = _by_name(str(path), *args) if fd is None else _by_handle(msvcrt.get_osfhandle(fd), *args)
    if status:
        raise ct.WinError(status)
    try:
        user = P.from_buffer(_identity()).value
        if not owner or not acl or not _equal(user, owner):
            return False
        # ACCESS_ALLOWED_ACE: header, mask, variable-length SID. Allow only
        # the user, SYSTEM and Administrators to modify local databases. For
        # credentials even read access by a different account is disallowed.
        for index in range(ct.c_ushort.from_address(acl.value + 4).value):
            ace = P()
            if not _ace(acl, index, ct.byref(ace)):
                return False
            kind, flags = (ct.c_ubyte * 2).from_address(ace.value)
            if flags & 8 or kind == 1:  # inherit only, or a deny ACE
                continue
            if kind != 0:
                return False
            principal = ace.value + 8
            mask = DWORD.from_address(ace.value + 4).value
            # CPython 3.13 creates mode 0700 directories with inheritable
            # SYSTEM, Administrators and OWNER RIGHTS (S-1-3-4) ACEs on NTFS.
            # OWNER RIGHTS is safe only after checking the actual owner above.
            if not (_equal(principal, user) or any(_sid(principal, k) for k in (22, 26, 71))):
                if mask & (0xD00D0157 if private else 0x500D0156):
                    return False
        return True
    finally:
        _free(sd)


RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
ENTRY = "StockRadar"


def _login(home):
    args = launch_paths.command(windows=True)
    if not Path(args[0]).is_file() or not Path(home).is_absolute():
        raise ValueError("登录启动需要有效的程序和资料目录")
    default = launch_paths.windows_default()
    # Always quote the executable, including when it contains no spaces.
    value = f'"{args[0]}" ' + subprocess.list2cmdline([*args[1:], "--login"])
    if Path(home) != default:
        value += " " + subprocess.list2cmdline(["--profile", str(home)])
    if not value.isprintable() or len(value.encode("utf-16-le")) > 518:
        raise ValueError("登录启动路径过长或含有不支持的字符")
    return value


def autostart(enabled=None, home=None):
    """Read-only until explicit opt-in. Never edit a different installation's entry."""
    value = _login(home or launch_paths.profile(windows=True))
    hive = winreg.HKEY_CURRENT_USER
    try:
        access = winreg.KEY_QUERY_VALUE | (winreg.KEY_SET_VALUE if enabled is not None else 0)
        with winreg.OpenKey(hive, RUN, 0, access) as key:
            entry = winreg.QueryValueEx(key, ENTRY)
            if entry != (value, winreg.REG_SZ):
                raise ValueError("另一个安装位置或账号配置已使用此登录项，请先在原程序中关闭")
            if enabled is False:
                winreg.DeleteValue(key, ENTRY)
                return False
            return True
    except FileNotFoundError:
        if enabled is not True:
            return False
        with winreg.CreateKeyEx(hive, RUN, 0, access) as key:
            winreg.SetValueEx(key, ENTRY, 0, winreg.REG_SZ, value)
        return True
