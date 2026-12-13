"""Authenticated, self-contained migration archives for one selected market library.

Directory mode keeps a public recipient and a password-encrypted private key only.
Every archive has a fresh ephemeral sender, SQLCipher data key and independent MAC.
"""

import hashlib
import hmac
import os
import stat
import struct
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

from . import channels34 as ch
from . import maintenance as m
from . import sql41 as sql
from . import vault41 as vault

MAGIC = b"SR41B01\0"
HEADER = struct.Struct(f">8s4s32s{vault.BOX_SIZE}s32sQ")
LABEL = b"stockradar/4.1/portable"
BLOCK = 1024 * 1024
MAC = 32
CONFIG = ".storage41.json"
INVALID = "迁移包格式或完整性校验失败，请使用原始 .srb 文件"


def _types():
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey

    return X25519PrivateKey, X25519PublicKey


def recipient(password):
    private, _ = _types()
    key = private.generate()
    public = key.public_key().public_bytes_raw()
    wrapped = vault.wrap(password, key.private_bytes_raw(), LABEL + public)
    return dict(recipient=public.hex(), box=wrapped.hex())


def _derive(own, public, context):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    _, point = _types()
    shared = own.exchange(point.from_public_bytes(public))
    data = HKDF(
        algorithm=hashes.SHA256(), length=64, salt=hashlib.sha256(context).digest(), info=LABEL
    ).derive(shared)
    return data[:32], data[32:]


def _stream(src, dst, size, mac):
    while size > 0:
        piece = src.read(min(BLOCK, size))
        if not piece:
            raise ValueError(INVALID)
        mac.update(piece)
        dst.write(piece)
        size -= len(piece)


def _path(home, path):
    if Path(path).suffix.lower() != ".srb":
        raise ValueError("请选择 .srb 迁移包")
    p = Path(path)
    folder = p.parent.resolve(strict=True)
    if folder.is_relative_to(Path(home).resolve()) or p.is_symlink():
        raise ValueError("请选择应用数据目录以外的普通文件")
    return folder / p.name


def _package(path, mode, source, who):
    private, _ = _types()
    ephemeral = private.generate()
    public = bytes.fromhex(who["recipient"])
    box = bytes.fromhex(who["box"])
    if len(box) != vault.BOX_SIZE or len(public) != 32:
        raise ValueError("备份目录设置无效")
    sender = ephemeral.public_key().public_bytes_raw()
    ctx = mode.encode() + public + box + sender
    secret, sign = _derive(ephemeral, public, ctx)
    if os.path.lexists(path):
        raise ValueError("已存在同名文件，请另选未使用的文件名")
    with TemporaryDirectory(dir=path.parent, prefix=".stockradar-") as tmp:
        payload = Path(tmp) / "db"
        sql.convert(source, payload, sql.key(), secret, mode=mode, mark=True)
        size = payload.stat().st_size
        head = HEADER.pack(MAGIC, mode.encode(), public, box, sender, size)
        mac = hmac.new(sign, head, hashlib.sha256)
        out = Path(tmp) / "complete"
        out.touch(mode=0o600)
        with out.open("wb") as f, payload.open("rb") as data:
            f.write(head)
            _stream(data, f, size, mac)
            f.write(mac.digest())
            f.flush()
            os.fsync(f.fileno())
        m._publish(out, path)
    return path


def export(home, mode, path, password):
    source = m._database(home, mode)
    target = _path(home, path)
    with m._LOCK:
        return _package(target, mode, source, recipient(password))


def unpack(home, mode, path, password, output):
    private, _ = _types()
    source = _path(home, path)
    with os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        statinfo = os.fstat(f.fileno())
        if not stat.S_ISREG(statinfo.st_mode):
            raise ValueError(INVALID)
        raw = f.read(HEADER.size)
        if len(raw) != HEADER.size:
            raise ValueError(INVALID)
        magic, library, pub, wrapped, sender, size = HEADER.unpack(raw)
        if magic != MAGIC or size < 4096 or size % 4096 or size + HEADER.size + MAC != statinfo.st_size:
            raise ValueError(INVALID)
        if library != mode.encode():
            raise ValueError("迁移包与当前行情库不符，请先切换到对应的演示或联网库")
        material = vault.unwrap(password, wrapped, LABEL + pub)
        own = private.from_private_bytes(material)
        if not hmac.compare_digest(own.public_key().public_bytes_raw(), pub):
            raise ValueError(INVALID)
        secret, sign = _derive(own, sender, library + pub + wrapped + sender)
        mac = hmac.new(sign, raw, hashlib.sha256)
        with TemporaryDirectory(dir=home, prefix=".stockradar-") as tmp:
            copy = Path(tmp) / "encrypted"
            copy.touch(mode=0o600)
            with copy.open("wb") as dst:
                _stream(f, dst, size, mac)
            if not hmac.compare_digest(mac.digest(), f.read(MAC)) or f.read(1):
                raise ValueError(INVALID)
            sql.convert(copy, output, secret, sql.key(), mode=mode, mark=True, validate_source=True)


def restore(home, mode, path, password):
    """Materialize a validated snapshot before invoking the normal restore + safety copy."""
    from . import collector41, sentinel34

    if mode == "live" and (sentinel34.running(home) or collector41.running(home)):
        raise ValueError("请先暂停独立进程，等待退出后再导入")
    folder = m._folder(m._database(home, mode), mode, create=True)
    with m._LOCK, m._stage(folder) as temp:
        unpack(home, mode, path, password, temp)
        prefix = f"{mode}-manual-{m._clock().strftime(m._STAMP)}-{token_hex(4)}"
        name = f"{prefix}-{m._digest(temp, prefix)}.sqlite3"
        m._publish(temp, folder / name)
    return m.restore_backup(home, mode, name)


def directory(home, path, password):
    folder = Path(path)
    if (
        not folder.is_absolute()
        or folder.is_symlink()
        or folder.resolve().is_relative_to(Path(home).resolve())
    ):
        raise ValueError("请使用应用目录以外的独立备份目录")
    folder = folder.resolve(strict=True)
    m._owned(folder, directory=True)
    if not os.access(folder, os.W_OK | os.X_OK):
        raise ValueError("当前目录不可写")
    record = dict(folder=str(folder), **recipient(password))
    ch.write(Path(home) / CONFIG, record)


def forget(home):
    (Path(home) / CONFIG).unlink(missing_ok=True)


def info(home):
    values = ch.read(Path(home) / CONFIG, strict=True)
    return {k: values.get(k, "") for k in ("folder", "last", "lastFile", "state")}


def mirror(home, mode, source):
    """Called under maintenance._LOCK. Local recovery succeeds independently of media access."""
    path = Path(home) / CONFIG
    who = ch.read(path, strict=True)
    if not who:
        return
    try:
        folder = Path(who["folder"])
        if folder.resolve(strict=True) != folder or not folder.is_absolute():
            raise ValueError
        m._owned(folder, directory=True)
        name = "观潮-" + source.stem + ".srb"
        out = _path(home, folder / name)
        # Reuse a previous success only for this exact local snapshot.
        if (
            out.is_file()
            and who.get("lastFile") == name
            and who.get("lastSize") == out.stat().st_size
            and who.get("state") == "已保存"
        ):
            return
        if out.exists():
            out = out.with_name(out.stem + "-" + token_hex(4) + ".srb")
        _package(out, mode, source, who)
        who.update(
            lastFile=out.name, lastSize=out.stat().st_size, state="已保存", last=str(m._clock())[:19]
        )
    except Exception:
        who.update(state="本机备份成功，额外目录写入失败", last=str(m._clock())[:19])
        ch.write(path, who)
        raise ValueError("本机备份成功，额外目录写入失败，请检查挂载、权限和剩余空间") from None
    ch.write(path, who)
