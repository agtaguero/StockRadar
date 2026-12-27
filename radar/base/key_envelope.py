"""Password envelope shared by profile keys and portable backup recipients."""

import hashlib
import os

MAGIC = b"SR41K01\0"
BOX_SIZE = len(MAGIC) + 16 + 12 + 32 + 16
ERR = "密码不正确或密钥资料已损坏"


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
