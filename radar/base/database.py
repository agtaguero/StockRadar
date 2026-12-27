"""One driver per unlocked process. Never fall back to cleartext on a cipher error."""

import os
import sqlite3 as plain
import stat
import sys
from contextlib import closing
from pathlib import Path

from radar.base import host as host45
from radar.base import schema

_key = None
_parent = None
MARKER = ".vault41"
PRIVATE_FILES = frozenset(
    (
        ".channels34.json",
        ".focus34.json",
        ".heartbeat34.json",
        ".collector41.json",
        ".collector41.status",
        ".storage41.json",
        ".safe41.json",
        ".updates46.json",
    )
)
BOX = b"SR41-file\0"


def cipher():
    try:
        import sqlcipher3

        return sqlcipher3
    except (ImportError, OSError):
        raise ValueError("本机缺少 SQLCipher，请使用完整的观潮发行包") from None


def active():
    return _key is not None


def activate(value):
    global _key
    if value is not None and (not isinstance(value, bytes) or len(value) != 32):
        raise ValueError("无效的数据库密钥")
    _key = value


def key():
    return _key


def protected(home):
    return os.path.lexists(Path(home) / MARKER)


def __getattr__(attr):
    return getattr(cipher() if active() else plain, attr)


def opening(path, secret, *args, **kw):
    """Use SQLCipher on both sides of a conversion. Bind the raw key, never a password."""
    db = cipher().connect(path, *args, **kw)
    try:
        if secret is not None:
            if type(secret) is not bytes or len(secret) != 32:
                raise ValueError("密钥长度错误")
            db.execute(f"""PRAGMA key = "x'{secret.hex()}'" """)
            if not db.execute("PRAGMA cipher_version").fetchone():
                raise ValueError("未能加载数据库加密组件")
        db.execute("PRAGMA temp_store=MEMORY")
        return db
    except BaseException:
        db.close()
        raise


def connect(database, *args, require_current=False, **kw):
    """Independent writers can only use an already initialized desktop library."""
    db = opening(database, key(), *args, **kw) if active() else plain.connect(database, *args, **kw)
    if require_current:
        try:
            schema.active_version(db, worker=True)
        except BaseException:
            db.close()
            raise
    return db


def convert(source, target, old, new, *, mode="", mark=None, validate_source=False):
    """SQLCipher's documented conversion, preserving identity and checking the result."""
    if source.resolve() == target.resolve() or target.exists() and target.stat().st_size:
        raise ValueError("必须使用空的独立目标文件")
    host45.owned(source)
    try:
        with closing(opening(source.resolve().as_uri() + "?mode=ro", old, uri=True, timeout=4)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if mode and validate_source:
                user = schema.validate(db, mode, restoring=True)
            else:
                user = schema.version(db) if mode else db.execute("PRAGMA user_version").fetchone()[0]
                if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                    raise ValueError("原始数据库完整性校验失败")
            app = db.execute("PRAGMA application_id").fetchone()[0]
            if mode and app not in (0, schema.MODE_IDS[mode]):
                raise ValueError("资料所属行情库不一致")
            if mark is not None:
                app = schema.MODE_IDS[mode] if mark else 0
            target.touch(mode=0o600, exist_ok=True)
            raw = f"x'{new.hex()}'" if new is not None else ""
            db.execute("ATTACH DATABASE ? AS converted KEY ?", (str(target), raw))
            db.execute("SELECT sqlcipher_export('converted')").fetchone()
            db.execute(f"PRAGMA converted.user_version={user}")
            db.execute(f"PRAGMA converted.application_id={app}")
            db.execute("DETACH DATABASE converted")
        with closing(opening(target, new)) as check:
            check.execute("PRAGMA trusted_schema=OFF")
            # Marked backups receive this page check as part of the full restore validation.
            if (
                new is not None
                and mark is not True
                and check.execute("PRAGMA cipher_integrity_check").fetchone()
            ):
                raise ValueError("密文完整性校验失败")
            if mode:
                schema.validate(check, mode, restoring=mark is True)
            elif check.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("扫描资料校验失败")
            if check.execute("PRAGMA user_version").fetchone()[0] != user:
                raise ValueError("资料版本校验失败")
        with target.open("r+b") as handle:
            os.fsync(handle.fileno())
    except cipher().Error:
        raise ValueError("数据库转换或校验失败，请检查原库状态和剩余空间") from None


def private(raw, name, secret, *, decrypt=False):
    if name not in PRIVATE_FILES or secret is None:
        return raw
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    ad = BOX + name.encode()
    box = AESGCM(secret)
    if not decrypt:
        nonce = os.urandom(12)
        return BOX + nonce + box.encrypt(nonce, raw, ad)
    try:
        if not raw.startswith(BOX):
            raise ValueError
        at = len(BOX)
        return box.decrypt(raw[at : at + 12], raw[at + 12 :], ad)
    except (InvalidTag, ValueError):
        raise ValueError("私有设置校验失败") from None


def child_unlock(home):
    """The launching process writes the key once through an anonymous stdin pipe."""
    global _parent
    if not protected(home):
        return True
    if sys.stdin is None or not stat.S_ISFIFO(os.fstat(sys.stdin.fileno()).st_mode):
        return False
    parent = os.getppid()
    if parent <= 1:
        return False
    data = sys.stdin.buffer.read(33)
    if len(data) != 32:
        return False
    activate(data)
    _parent = parent
    return True


def parent_alive():
    return _parent is None or (
        os.getppid() == _parent and (not host45.WINDOWS or host45.alive(_parent))
    )
