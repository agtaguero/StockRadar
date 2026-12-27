"""Sign a validated local Linux build, or independently verify all release files. No uploading."""

import argparse
import base64
import json
import mmap
import os
import stat
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import NamedTemporaryFile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from radar.app import diagnostics as safety41
from radar.base import release_signature as sig

ROOT = Path(__file__).resolve().parents[1]
VERSION = safety41.VERSION
PUBLIC = "StockRadar-release.pem"
MANIFEST = f"StockRadar-{VERSION}.json"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_key(path, folder):
    path = Path(path)
    require(not path.is_symlink() and path.is_file(), "请选择私有签名密钥")
    path = path.resolve()
    require(
        not any(path.is_relative_to(d.resolve()) for d in (ROOT, folder)), "私钥须保存在库和发行目录之外"
    )
    mode = path.stat()
    require(
        mode.st_uid == os.getuid()
        and not (mode.st_mode & 0o077)
        and stat.S_ISREG(mode.st_mode)
        and not path.parent.stat().st_mode & 0o077,
        "私钥须由本人持有，使用 0700 目录和 0600 文件",
    )
    key = serialization.load_pem_private_key(sig.read_small(path), password=None)
    require(
        isinstance(key, Ed25519PrivateKey) and key.public_key().public_bytes_raw() == sig.PUBLIC_KEY,
        "密钥不匹配已固定的发布公钥",
    )
    return key


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def check_source(archive):
    require(not git("status", "--porcelain"), "源码仓库须干净，请先审阅并提交改动")
    revision = git("rev-parse", "HEAD")
    expected = set(git("ls-files").splitlines())
    with tarfile.open(archive, "r:gz") as source:
        for item in source:
            if item.isdir():
                continue
            name = item.name.removeprefix("StockRadar/")
            require(
                item.isfile() and name in expected and item.name.startswith("StockRadar/"),
                "源码包包含额外文件",
            )
            target = ROOT / name
            require(
                not target.is_symlink()
                and item.size == target.stat().st_size
                and source.extractfile(item).read() == target.read_bytes(),
                f"源码与已提交版本不一致 {name}",
            )
            expected.remove(name)
    require(not expected, f"源码包缺文件 {sorted(expected)[:5]}")
    return revision


def metadata(folder, version, *, windows=False):
    files = {}
    for name in sig.filenames(version, windows=windows):
        file = folder / name
        require(
            not file.is_symlink() and file.is_file() and 0 < file.stat().st_size <= 2 * 1024**3,
            f"缺少普通发行文件 {name}",
        )
        files[name] = dict(bytes=file.stat().st_size, sha256=sig.digest(file))
    return files


def build_manifest(files, commit, key, version=VERSION, *, windows=False):
    primary = sig.filenames(version, windows=windows)[0]
    payload = dict(
        product="StockRadar",
        arch="amd64",
        version=version,
        format=sig.FORMAT,
        fingerprint=sig.fingerprint(),
        files=files,
        sha256=files[primary]["sha256"],
        commit=commit,
    )
    if windows:
        payload["platform"] = "windows"
    payload["signature"] = base64.b64encode(key.sign(sig.canonical(payload))).decode()
    raw = (json.dumps(payload, sort_keys=True, indent=2) + "\n").encode()
    sig.validate(raw)
    return raw


def sums(files):
    return "".join(f"{files[name]['sha256']}  {name}\n" for name in sorted(files)).encode()


def sign(folder, path):
    files = metadata(folder, VERSION)
    deb, portable, src, guide = sig.filenames(VERSION)
    revision = check_source(folder / src)
    info = safety41.local(folder / deb)
    require(info["version"] == VERSION and info["verified"], "DEB 版本或构建摘要不一致")
    table = folder / "SHA256SUMS"
    require(
        sorted(sig.read_small(table).splitlines())
        == sorted(sums({name: files[name] for name in (deb, portable, src)}).splitlines()),
        "构建摘要与发行文件不一致",
    )
    with (folder / guide).open("rb") as f:
        require(f.read(5) == b"%PDF-", "缺少图文手册")
    pub = sig.read_small(ROOT / "packaging" / PUBLIC)
    require(
        serialization.load_pem_public_key(pub).public_bytes_raw() == sig.PUBLIC_KEY, "仓库公钥不匹配"
    )
    key = read_key(path, folder)
    with (folder / deb).open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        detached = key.sign(data)
    checks = sums(files)
    docs = {
        MANIFEST: build_manifest(files, revision, key),
        PUBLIC: pub,
        deb + ".sig": detached,
        "SHA256SUMS.sig": key.sign(checks),
    }
    require(not any(os.path.lexists(folder / name) for name in docs), "已存在签名或版本文件，拒绝覆盖")
    for name, raw in docs.items():
        with (folder / name).open("xb") as f:
            f.write(raw)
    with NamedTemporaryFile(dir=folder, delete=False) as tmp:
        tmp.write(checks)
    os.chmod(tmp.name, 0o644)
    os.replace(tmp.name, table)
    verify(folder)


def verify(folder):
    manifest = sig.validate(sig.read_small(folder / MANIFEST))
    require(manifest["version"] == VERSION, "目标软件版本错误")
    files = metadata(folder, VERSION)
    require(files == manifest["files"], "存在文件缺失或被更改")
    require(
        sig.read_small(folder / PUBLIC)
        == sig.public().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        ),
        "发布公钥被替换",
    )
    require(sig.read_small(folder / "SHA256SUMS") == sums(files), "SHA256SUMS 与清单不匹配")
    sig.detached(folder / "SHA256SUMS")
    deb = folder / sig.filenames(VERSION)[0]
    sig.detached(deb)
    result = safety41.local(deb)
    require(result["signed"] and result["commit"] == manifest["commit"], "客户端验证失败")
    print("Ed25519 OK", VERSION, manifest["commit"], sig.fingerprint())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=("sign", "verify"))
    p.add_argument("folder", type=Path)
    p.add_argument("--key", type=Path, help="本机仓库外的 Ed25519 私钥文件，仅签名需要")
    args = p.parse_args()
    folder = args.folder.resolve(strict=True)
    if args.operation == "sign":
        if not args.key:
            p.error("缺少 --key")
        sign(folder, args.key)
    else:
        verify(folder)


if __name__ == "__main__":
    main()
