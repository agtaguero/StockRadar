"""Audit a Windows build, sign it locally, or check a signed distribution. Never install or upload."""

import argparse
import hashlib
import mmap
import os
import stat
import sys
import zipfile
from pathlib import Path, PurePosixPath

import build

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release
from release import VERSION, require

from radar.app import diagnostics as safety41
from radar.base import name_initials as initials50
from radar.base import release_signature as sig

MANIFEST = build.BASE + ".json"
SUMS = build.BASE + "-SHA256SUMS.txt"


def payload(file, *, checkout=False, installed=None):
    checked = set()
    with zipfile.ZipFile(file) as z:
        inventory = z.read("StockRadar/FILES.sha256")
        hashes = {}
        for row in inventory.decode("ascii").splitlines():
            sha, name = row.split("  ", 1)
            require(name not in hashes and sig.SHA.fullmatch(sha), "清单条目无效")
            hashes[name] = sha
        hashes["FILES.sha256"] = hashlib.sha256(inventory).hexdigest()
        for item in z.infolist():
            name = item.filename.removeprefix("StockRadar/")
            path = PurePosixPath(name)
            require(
                item.filename == "StockRadar/" + path.as_posix()
                and not path.is_absolute()
                and ".." not in path.parts
                and not item.is_dir()
                and not stat.S_ISLNK(item.external_attr >> 16)
                and not any(symbol in name for symbol in ("\\", ":", "\n", "\r"))
                and name.casefold() not in checked
                and name in hashes,
                "ZIP 路径重复、越界或缺少校验信息",
            )
            checked.add(name.casefold())
            require(
                path.suffix.lower() not in {".srb", ".key", ".sqlite3", ".db", ".log", ".pyc"}
                and not path.name.startswith(".")
                and (path.suffix.lower() != ".pem" or name == release.PUBLIC),
                "检测到非发行数据 " + name,
            )
            with z.open(item) as f:
                require(
                    hashlib.file_digest(f, "sha256").hexdigest() == hashes[name], "ZIP 不完整 " + name
                )
            if installed is not None:
                target = installed / name
                require(
                    target.is_file()
                    and target.resolve().is_relative_to(installed.resolve())
                    and not target.is_symlink()
                    and sig.digest(target) == hashes[name],
                    "安装程序与 ZIP 内容不一致 " + name,
                )
        require(len(checked) == len(hashes), "ZIP 中缺少清单内的文件")
        for name in (
            "StockRadar.exe",
            "StockRadarCheck.exe",
            "StockRadar-Guide.pdf",
            "runtime/python313.dll",
            "runtime/site-packages/PySide6/QtWebEngineProcess.exe",
            "app/docs/USER-GUIDE.md",
            "app/docs/WINDOWS.md",
            "app/docs/UPGRADING.md",
            "app/PRIVACY.md",
            "app/docs/TODO.md",
        ):
            require(name in hashes, "缺少 " + name)
        index = f"runtime/site-packages/pypinyin/{initials50.NAME}"
        require(hashes.get(index) == initials50.DIGEST, "首字母索引与锁定词典不一致")
        if checkout:
            tracked = set(release.git("ls-files").splitlines())
            for name, origin in build.sources().items():
                require(
                    origin.relative_to(build.ROOT).as_posix() in tracked
                    and hashes.get(name) == sig.digest(origin),
                    f"发行文件与已提交内容不一致 {name}",
                )
    print("ZIP OK", len(checked), "files", "+ installed" if installed else "")


def sign(folder, path, installed):
    require(not release.git("status", "--porcelain"), "请先审核并提交本次更改")
    commit = release.git("rev-parse", "HEAD")
    files = release.metadata(folder, VERSION, windows=True)
    payload(folder / build.ZIP, checkout=True, installed=installed)
    key = release.read_key(path, folder)
    sums = release.sums(files)
    docs = {
        MANIFEST: release.build_manifest(files, commit, key, windows=True),
        SUMS: sums,
        SUMS + ".sig": key.sign(sums),
        release.PUBLIC: sig.read_small(build.ROOT / "packaging" / release.PUBLIC),
    }
    for name in files:
        with (folder / name).open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
            docs[name + ".sig"] = key.sign(data)
    require(not any(os.path.lexists(folder / name) for name in docs), "请勿覆盖已签名的发行物")
    for name, content in docs.items():
        with (folder / name).open("xb") as f:
            f.write(content)


def verify(folder, installed=None):
    manifest = sig.validate(sig.read_small(folder / MANIFEST))
    files = release.metadata(folder, VERSION, windows=True)
    require(manifest["version"] == VERSION and manifest["files"] == files, "Windows 发行摘要不一致")
    require(
        sig.read_small(folder / release.PUBLIC)
        == sig.read_small(build.ROOT / "packaging" / release.PUBLIC),
        "发布公钥不一致",
    )
    require(sig.read_small(folder / SUMS) == release.sums(files), "摘要表不一致")
    sig.detached(folder / SUMS)
    for name in files:
        require((folder / (name + ".sig")).is_file(), "缺少分离签名")
        result = safety41.local(folder / name)
        require(result["signed"] and result["commit"] == manifest["commit"], "客户端验证失败")
    payload(folder / build.ZIP, installed=installed)
    print("Ed25519 OK", VERSION, manifest["commit"], sig.fingerprint())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("audit", "sign", "verify"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--installed", type=Path, help="可选，逐一比对安装后的文件")
    args = parser.parse_args()
    if args.operation == "audit":
        payload(args.folder / build.ZIP, installed=args.installed)
    else:
        if args.operation == "sign":
            if not args.key:
                parser.error("sign requires --key")
            sign(args.folder, args.key, args.installed)
        verify(args.folder, args.installed)
