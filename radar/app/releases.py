"""Stable GitHub releases. Only signed data can select a package or a local destination."""

import hashlib
import os
import platform
import re
import shutil
import stat
import sys
import tempfile
import time
from contextlib import contextmanager
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from radar.app import diagnostics as safety41
from radar.base import host as host45
from radar.base import release_signature as sig

RELEASES = "https://github.com/agtaguero/StockRadar/releases"
ASSET = re.compile(r"/github-production-release-asset/1494884865/[0-9a-fA-F-]{36}")
DAY = 86400
CHUNK = 256 * 1024
LIMIT = 512 * 1024**2
PREFS = ".updates46.json"
CHANNELS = ("StockRadar-linux-amd64.json", "StockRadar-windows-x64.json")


class Cancelled(Exception):
    pass


def require(ok, message="发布文件不符合安全要求，已停止更新"):
    if not ok:
        raise ValueError(message)


def check_stop(stop, deadline):
    if stop.is_set():
        raise Cancelled
    require(time.monotonic() < deadline, "连接超时，请检查网络后重试")


def newer(version):
    return tuple(map(int, version.split("."))) > tuple(map(int, safety41.VERSION.split(".")))


def packages(version, windows):
    names = sig.filenames(version, windows=windows)
    # Keep installation and portable variants in the same order on both platforms.
    return (names[1], names[0]) if windows else names[:2]


def portable(windows):
    exe = Path(sys.executable).resolve()
    if windows:
        return not (exe.parent / "StockRadar.install").is_file()
    if getattr(sys, "frozen", False):
        return exe != Path("/opt/stockradar/StockRadar")
    return not Path("/etc/debian_version").is_file()


def read_manifest(raw, windows):
    doc = sig.validate(raw)
    require((doc.get("platform") == "windows") == windows, "签名清单与当前系统不匹配，已停止更新")
    return doc


class ReleaseRedirect(HTTPRedirectHandler):
    """The only permitted chain is latest → this repo's versioned asset → this repo's CDN."""

    def __init__(self, name, version=""):
        self.name = name
        self.version = version
        self.finished = False

    @property
    def url(self):
        route = f"download/v{self.version}" if self.version else "latest/download"
        return f"{RELEASES}/{route}/{self.name}"

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        allowed = "更新地址异常，已拒绝跳转"
        require(not self.finished and req.full_url == self.url and len(newurl) <= 4096, allowed)
        parts = urlsplit(newurl)
        require(parts.scheme == "https" and not parts.fragment and "\\" not in newurl, allowed)
        if not self.version:
            prefix = RELEASES + "/download/v"
            version = newurl.removeprefix(prefix).partition("/")[0]
            require(sig.VERSION.fullmatch(version), allowed)
            self.version = version
            require(newurl == self.url, allowed)
        else:
            require(
                parts.netloc == "release-assets.githubusercontent.com" and ASSET.fullmatch(parts.path),
                allowed,
            )
            self.finished = True
        # Do not propagate any request or proxy credentials to the redirected origin.
        return request(newurl)


def request(url):
    return Request(url, headers={"User-Agent": "StockRadar-Update", "Accept-Encoding": "identity"})


@contextmanager
def stream(route, stop, size=None):
    deadline = time.monotonic() + (35 if size is None else 1800)
    check_stop(stop, deadline)
    try:
        reply = build_opener(route).open(request(route.url), timeout=12)
    except HTTPError as exc:
        exc.close()
        raise ValueError("GitHub 暂时没有对应的正式版文件，请稍后重试") from None
    except (OSError, HTTPException):
        raise ValueError("无法连接 GitHub，请检查网络和系统时间后重试") from None
    with reply:
        require(reply.status == 200 and reply.headers.get("Content-Encoding", "identity") == "identity")
        length = reply.headers.get("Content-Length")
        if length is not None:
            require(length.isdecimal() and len(length) <= 10)
            require(int(length) == size if size is not None else 0 < int(length) <= 65536)

        def chunks():
            count = 0
            limit = size if size is not None else 65536
            while True:
                check_stop(stop, deadline)
                try:
                    block = reply.read1(min(CHUNK, limit + 1 - count))
                except (OSError, HTTPException):
                    raise ValueError("连接中断，请重新下载或打开发布页") from None
                check_stop(stop, deadline)
                if not block:
                    break
                count += len(block)
                require(count <= limit, "文件超过声明的大小，已停止更新")
                yield block
            if size is not None:
                require(count == size, "下载未完成，请重试")

        yield chunks()


def latest(windows, stop):
    require(
        platform.machine().lower() in {"amd64", "x86_64"} and sys.maxsize > 2**32,
        "当前仅提供 Windows x64 和 Linux amd64 更新",
    )
    route = ReleaseRedirect(CHANNELS[windows])
    with stream(route, stop) as blocks:
        raw = b"".join(blocks)
    doc = read_manifest(raw, windows)
    require(route.version == doc["version"], "标签与签名版本不符，已停止更新")
    return raw.decode("utf-8")


def destination(home, raw, windows, index, *, create=False):
    doc = read_manifest(raw, windows)
    version = doc["version"]
    require(newer(version), "仅支持下载比当前版本新的正式版")
    require(type(index) is int and index in (0, 1), "请选择安装版或免安装版")
    name = packages(version, windows)[index]
    item = doc["files"][name]
    require(0 < item["bytes"] <= LIMIT, "安装包超出下载限制")
    folder = Path(home).resolve(strict=True)
    for directory in (folder / "updates", folder / "updates" / version):
        if create:
            directory.mkdir(mode=0o700, exist_ok=True)
        info = directory.lstat()
        require(
            stat.S_ISDIR(info.st_mode)
            and directory.resolve(strict=True) == directory
            and host45.safe(directory, info, private=True),
            "更新目录权限不安全，请使用本机的个人资料目录",
        )
        folder = directory
    return folder / name, version, item


@contextmanager
def verified_file(path, item):
    """Keep the inspected inode open across a desktop authorization prompt."""
    with host45.reader(path) as file:
        info = os.fstat(file.fileno())
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1
            and info.st_size == item["bytes"]
            and host45.safe(path, info, private=True, fd=file.fileno())
            and hashlib.file_digest(file, "sha256").hexdigest() == item["sha256"]
            and os.path.samestat(info, path.lstat()),
            "安装包已变动或不完整，请重新下载",
        )
        file.seek(0)
        yield file


def verify_file(path, item):
    with verified_file(path, item):
        pass


@contextmanager
def staged_file(folder):
    # A failed or cancelled Windows transfer must release its handle before
    # removing the partial file. Otherwise WinError 32 hides the real failure.
    handle = tempfile.NamedTemporaryFile(dir=folder, prefix=".sr-", suffix=".part", delete=False)
    temp = Path(handle.name)
    try:
        with handle:
            yield handle, temp
    finally:
        temp.unlink(missing_ok=True)


def seal(handle):
    handle.flush()
    os.fsync(handle.fileno())
    handle.close()


def atomic_write(folder, name, raw):
    with staged_file(folder) as (handle, temp):
        handle.write(raw)
        seal(handle)
        host45.replace(temp, folder / name)


def download(home, raw, windows, index, stop, progress):
    path, version, item = destination(home, raw, windows, index, create=True)
    folder = path.parent
    size = item["bytes"]
    manifest = f"StockRadar-{version}" + ("-windows-x64" if windows else "") + ".json"
    if os.path.lexists(path):
        require(not path.is_symlink() and path.is_file(), "更新目录中存在同名链接或目录")
        try:
            verify_file(path, item)
        except ValueError:
            pass  # Preserve the damaged copy until its verified replacement is complete.
        else:
            if stop.is_set():
                raise Cancelled
            atomic_write(folder, manifest, raw.encode("utf-8"))
            return path
    require(shutil.disk_usage(folder).free >= size + 16 * 1024**2, "磁盘空间不足，请清理后重试")
    route = ReleaseRedirect(path.name, version)
    with staged_file(folder) as (f, temp):
        digest = hashlib.sha256()
        total = 0
        with stream(route, stop, size) as blocks:
            for block in blocks:
                f.write(block)
                digest.update(block)
                total += len(block)
                progress(total)
        seal(f)
        require(
            total == size and digest.hexdigest() == item["sha256"],
            "校验失败，已丢弃下载内容，请重试",
        )
        verify_file(temp, item)
        if stop.is_set():
            raise Cancelled
        atomic_write(folder, manifest, raw.encode("utf-8"))
        host45.replace(temp, path)
        host45.sync_directory(folder)
    return path
