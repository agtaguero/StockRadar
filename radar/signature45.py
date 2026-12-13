"""Pinned release identity. Verify an Ed25519-signed manifest or detached file without a network."""

import base64
import hashlib
import json
import mmap
import re
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PUBLIC_KEY = base64.b64decode("jPswsg5A364UrYgr13znVbVkMBd7HkE0pDARJ+0Ta2A=")
FORMAT = "stockradar-ed25519-v1"
VERSION = re.compile(r"(?:0|[1-9][0-9]{0,3})(?:\.(?:0|[1-9][0-9]{0,3})){2}")
SHA = re.compile("[0-9a-f]{64}")
LEGACY = {"product", "version", "arch", "sha256"}
FIELDS = LEGACY | {"format", "fingerprint", "commit", "files", "signature"}


def public():
    return Ed25519PublicKey.from_public_bytes(PUBLIC_KEY)


def fingerprint():
    der = public().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return hashlib.sha256(der).hexdigest()


def filenames(version, *, windows=False):
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise ValueError("版本号须为三段数字")
    if windows:
        prefix = f"StockRadar-{version}-windows-x64"
        return (f"{prefix}.zip", f"{prefix}-setup.exe")
    return (
        f"stockradar_{version}_amd64.deb",
        f"StockRadar-{version}-linux-x86_64.tar.gz",
        f"StockRadar-{version}-source.tar.gz",
        f"StockRadar-{version}-Guide.pdf",
    )


def canonical(data):
    return json.dumps(
        {k: v for k, v in data.items() if k != "signature"},
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("清单包含重复字段")
    return dict(pairs)


def validate(raw, *, legacy=False):
    """Reject ambiguous encodings, unsupported algorithms, truncated envelopes and duplicate JSON keys."""
    try:
        if not isinstance(raw, (str, bytes)) or len(raw) > 65536:
            raise ValueError
        data = json.loads(raw, object_pairs_hook=_unique)
        if (
            not isinstance(data, dict)
            or data.get("product") != "StockRadar"
            or data.get("arch") != "amd64"
        ):
            raise ValueError
        windows = data.get("platform") == "windows"
        names = filenames(data["version"], windows=windows)
        if not SHA.fullmatch(data["sha256"]):
            raise ValueError
        if legacy and set(data) == LEGACY:
            return data
        if (
            set(data) != (FIELDS | {"platform"} if windows else FIELDS)
            or data["format"] != FORMAT
            or data["fingerprint"] != fingerprint()
            or not re.fullmatch("[a-f0-9]{40}", data["commit"])
            or not isinstance(data["files"], dict)
            or set(data["files"]) != set(names)
        ):
            raise ValueError
        for item in data["files"].values():
            if (
                not isinstance(item, dict)
                or set(item) != {"bytes", "sha256"}
                or type(item["bytes"]) is not int
                or not 0 < item["bytes"] <= 2 * 1024**3
                or not SHA.fullmatch(item["sha256"])
            ):
                raise ValueError
        if data["files"][names[0]]["sha256"] != data["sha256"]:
            raise ValueError
        signature = base64.b64decode(data["signature"], validate=True)
        if base64.b64encode(signature).decode() != data["signature"]:
            raise ValueError
        public().verify(signature, canonical(data))
        return data
    except (InvalidSignature, ValueError, TypeError, KeyError, RecursionError, OverflowError):
        raise ValueError("版本清单格式或 Ed25519 签名无效，请勿安装") from None


def read_small(path, limit=65536):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("校验文件必须是普通文件")
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    if not 0 < len(raw) <= limit:
        raise ValueError("校验文件为空或过大")
    return raw


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify_bytes(payload, signature):
    try:
        public().verify(signature, payload)
    except (ValueError, InvalidSignature):
        raise ValueError("Ed25519 文件签名无效，请勿安装") from None


def detached(path):
    """The .sig is the raw 64-byte signature of the file, compatible with openssl pkeyutl -rawin."""
    path = Path(path)
    signature = read_small(path.with_name(path.name + ".sig"), 64)
    try:
        if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 2 * 1024**3:
            raise ValueError
        with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
            public().verify(signature, data)
    except (ValueError, InvalidSignature, OSError):
        raise ValueError("Ed25519 文件签名无效，请勿安装") from None
