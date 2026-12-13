"""Password envelopes and recoverable in-place conversion of owned application files.

Old files remain in the transaction directory until the profile marker commits.
Recovery never chooses a key heuristically or guesses a password.
"""

import hashlib
import json
import os
import re
import secrets
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import host45
from . import maintenance as m
from . import sql41 as sql

MAGIC = b"SR41K01\0"
BOX_SIZE = len(MAGIC) + 16 + 12 + 32 + 16
TX = ".swap41"
MANIFEST = "files.json"
ERR = "密码不正确或密钥资料已损坏"
UNSAFE = "加密转换目录或文件状态异常，请保留原目录并检查权限"
PRIVATE = sql.PRIVATE_FILES
NUM = re.compile(r"[0-9]+\.(?:new|old)(?:-journal|-wal|-shm)?")
DBS = {f"{mode}{suffix}.sqlite3" for mode in ("live", "demo") for suffix in ("", ".scan")}


def _derive(password, salt):
    if not isinstance(password, str) or len(password) > 128:
        raise ValueError(ERR)
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=65536, r=8, p=1, maxmem=128 * 1024 * 1024, dklen=32
    )


def wrap(password, raw, context=b"profile"):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not isinstance(password, str) or not 10 <= len(password) <= 128 or not password.strip():
        raise ValueError("密码需要 10 至 128 个字符，不能全为空白")
    if len(raw) != 32:
        raise ValueError("密钥长度错误")
    salt, nonce = os.urandom(16), os.urandom(12)
    return MAGIC + salt + nonce + AESGCM(_derive(password, salt)).encrypt(nonce, raw, MAGIC + context)


def unwrap(password, data, context=b"profile"):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if len(data) != BOX_SIZE or not data.startswith(MAGIC):
        raise ValueError(ERR)
    pos = len(MAGIC)
    salt, nonce = data[pos : pos + 16], data[pos + 16 : pos + 28]
    try:
        return AESGCM(_derive(password, salt)).decrypt(nonce, data[pos + 28 :], MAGIC + context)
    except (InvalidTag, ValueError):
        raise ValueError(ERR) from None


def sync(parent):
    host45.sync_directory(parent)


def write(path, data):
    with NamedTemporaryFile(dir=path.parent, prefix=".key-", delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            host45.replace(temp, path)
            sync(path.parent)
        finally:
            temp.unlink(missing_ok=True)


def verify(home, password):
    file = Path(home) / sql.MARKER
    if not sql.protected(home):
        raise ValueError("尚未启用启动密码")
    info = m._owned(file)
    if info.st_size != BOX_SIZE or not host45.safe(file, info, private=True):
        raise ValueError(UNSAFE)
    return unwrap(password, file.read_bytes())


def unlock(home, password):
    sql.activate(verify(home, password))


def authenticate(home, password):
    if not sql.active() or not secrets.compare_digest(verify(home, password), sql.key()):
        raise ValueError(ERR)


def rotate(home, old, new):
    authenticate(home, old)
    write(Path(home) / sql.MARKER, wrap(new, sql.key()))


def _type(name):
    path = Path(name)
    if path.is_absolute() or ".." in path.parts or str(path) != name:
        raise ValueError(UNSAFE)
    if len(path.parts) == 1:
        if name in PRIVATE:
            return "settings"
        if name in DBS:
            return "scan" if ".scan." in name else "main"
    if len(path.parts) == 3 and path.parts[0] == "backups" and path.parts[1] in ("demo", "live"):
        match = m._NAME.fullmatch(path.name.replace(".scan.sqlite3", ".sqlite3"))
        if match and match[1] == path.parts[1]:
            return "scan" if ".scan." in name else "backup"
    raise ValueError(UNSAFE)


def managed(home):
    home = Path(home)
    files = []
    for name in sorted(DBS | PRIVATE):
        path = home / name
        if os.path.lexists(path):
            m._owned(path)
            files.append(path)
    for mode in ("demo", "live"):
        try:
            folder = m._folder(m._database(home, mode), mode)
        except FileNotFoundError:
            continue
        for path in sorted(folder.iterdir()):
            if m._NAME.fullmatch(path.name.replace(".scan.sqlite3", ".sqlite3")):
                m._owned(path)
                if _type(str(path.relative_to(home))) == "backup" and not m._matches(path):
                    raise ValueError("已有本机备份的校验值不一致，请移至单独目录核查后再转换")
                files.append(path)
    return files


def _checked(home, name):
    _type(name)
    path = home / name
    if path.parent.resolve() != path.parent:
        raise ValueError(UNSAFE)
    return path


def _discard(folder):
    for entry in folder.iterdir():
        if not (
            entry.name == MANIFEST
            or entry.name == "key"
            or NUM.fullmatch(entry.name)
            or entry.name.startswith(".key-")
        ):
            raise ValueError(UNSAFE)
        m._owned(entry)
    # Keep the journal until after all old or staged database files are gone.
    for entry in folder.iterdir():
        if entry.name != MANIFEST:
            entry.unlink()
    (folder / MANIFEST).unlink(missing_ok=True)
    folder.rmdir()
    sync(folder.parent)


def recover(home):
    """Roll back a pre-commit interruption or finish cleanup after the atomic marker switch."""
    home = Path(home).resolve()
    folder = home / TX
    if not os.path.lexists(folder):
        return
    m._owned(folder, directory=True)
    journal = folder / MANIFEST
    if not os.path.lexists(journal):
        if any(p.name.endswith(".old") for p in folder.iterdir()):
            raise ValueError(UNSAFE)
        _discard(folder)
        return
    if m._owned(journal).st_size > 16 * 1024 * 1024:
        raise ValueError(UNSAFE)
    plan = json.loads(journal.read_text("utf-8"))
    if type(plan.get("was")) is not bool or not isinstance(plan.get("files"), list):
        raise ValueError(UNSAFE)
    committed = sql.protected(home) != plan["was"]
    for i, (old, new) in enumerate(plan["files"]):
        src = _checked(home, old)
        dst = _checked(home, new)
        saved = folder / f"{i}.old"
        if old != new and (
            _type(old) != "backup"
            or src.parent != dst.parent
            or old.rsplit("-", 1)[0] != new.rsplit("-", 1)[0]
        ):
            raise ValueError(UNSAFE)
        if committed:
            m._owned(dst)
        elif os.path.lexists(saved):
            m._owned(saved)
            if os.path.lexists(dst) and dst != src:
                m._owned(dst)
                dst.unlink()
            host45.replace(saved, src)
            sync(src.parent)
        else:
            m._owned(src)
    _discard(folder)


def _install(home, folder, items, was):
    for i, (old, new) in enumerate(items):
        src, dst = home / old, home / new
        if old != new and os.path.lexists(dst):
            raise ValueError("目标名称已存在，请检查备份目录")
        host45.replace(src, folder / f"{i}.old")
        sync(folder)
        host45.replace(folder / f"{i}.new", dst)
        sync(dst.parent)
    sync(folder)
    if was:
        host45.replace(home / sql.MARKER, folder / "key")
    else:
        host45.replace(folder / "key", home / sql.MARKER)
    sync(home)


def transition(home, password, *, enable):
    """The UI must own the profile lock and close all databases before entering."""
    from . import collector41, sentinel34

    home = Path(home).resolve()
    recover(home)
    was = sql.protected(home)
    if enable == was or was != sql.active():
        raise ValueError("当前保护状态已变化")
    if sentinel34.running(home) or collector41.running(home):
        raise ValueError("请先暂停独立监测和后台积累并等待退出")
    if was:
        authenticate(home, password)
    old = sql.key()
    new = os.urandom(32) if enable else None
    wrapped = wrap(password, new) if enable else None
    files = managed(home)
    if shutil.disk_usage(home).free < 1.3 * sum(f.stat().st_size for f in files) + 32 * 1024 * 1024:
        raise ValueError("工作空间不足，请先为副本和校验预留可用空间")
    folder = home / TX
    folder.mkdir(mode=0o700)
    sync(home)
    items = []
    try:
        if enable:
            write(folder / "key", wrapped)
        for i, path in enumerate(files):
            before = str(path.relative_to(home))
            after = before
            kind = _type(before)
            dst = folder / f"{i}.new"
            mode = path.name[:4]
            if kind == "settings":
                info = path.stat()
                if info.st_size > 1024 * 1024 or not host45.safe(path, info, private=True):
                    raise ValueError(UNSAFE)
                raw = sql.private(path.read_bytes(), path.name, old, decrypt=True)
                if not isinstance(json.loads(raw), dict):
                    raise ValueError(UNSAFE)
                write(dst, sql.private(raw, path.name, new))
            else:
                if any(os.path.lexists(str(path) + s) for s in m._SIDECARS):
                    raise ValueError("数据库存在活动日志，请关闭其他进程再重试")
                sql.convert(path, dst, old, new, mode=mode if kind != "scan" else "")
                if kind == "backup":
                    prefix = path.name.rsplit("-", 1)[0]
                    after = str(
                        path.with_name(prefix + "-" + m._digest(dst, prefix) + ".sqlite3").relative_to(
                            home
                        )
                    )
            items.append([before, after])
        write(folder / MANIFEST, json.dumps(dict(files=items, was=was)).encode())
        _install(home, folder, items, was)
    finally:
        committed = sql.protected(home) != was
        if committed:
            sql.activate(new)
        recover(home)
    return len(items)
