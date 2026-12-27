"""Local diagnostics and opt-in version checks. No error messages in exported logs."""

import json
import os
import re
import shutil
import ssl
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from radar.base import channels as ch
from radar.base import clock_check as clockcheck
from radar.base import database as sql41
from radar.base import error_log as errorlog
from radar.base import host as host45
from radar.base import release_signature as signature45
from radar.base import sessions as trading
from radar.base import timing
from radar.base import write_metrics as waits66
from radar.market import backup_media, maintenance
from radar.market import feed_policy as sources17
from radar.workers import collector as collector41
from radar.workers import monitor_worker as sentinel34

VERSION = "7.0.0"
OPTIONS = ".safe41.json"
TIMEOUTS = (0, 5, 10, 15, 30, 60)
PLATFORM = "amd64"
RELEASE = re.compile(r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}")
DIGEST = re.compile("[a-fA-F0-9]{64}")


def timeout(home):
    x = ch.read(Path(home) / OPTIONS).get("idle")
    return x if type(x) is int and x in TIMEOUTS else 15


def idle(home, minutes):
    if type(minutes) is not int or minutes not in TIMEOUTS:
        raise ValueError("请选择自动锁定时间")
    ch.write(Path(home) / OPTIONS, dict(idle=minutes))


def sizes(home):
    home = Path(home)
    db = scan = backups = others = 0
    for f in home.iterdir():
        if f.is_symlink():
            continue
        if f.is_file():
            size = f.stat().st_size
            if ".scan.sqlite3" in f.name:
                scan += size
            elif ".sqlite3" in f.name:
                db += size
            else:
                others += size
        elif f.name == "backups" and f.is_dir():
            for folder in f.iterdir():
                if folder.is_symlink() or not folder.is_dir():
                    continue
                backups += sum(
                    p.stat().st_size for p in folder.iterdir() if not p.is_symlink() and p.is_file()
                )
    free = shutil.disk_usage(home).free
    return dict(
        data=db, scan=scan, backups=backups, other=others, total=db + scan + backups + others, free=free
    )


def health(home):
    result = []

    def test(label, ok, yes, no):
        result.append(dict(name=label, ok=bool(ok), item=yes if ok else no))

    t = timing.now()
    test(
        "交易日历",
        trading.verified(t.date()),
        "已核验本年度",
        "手动录入，未经官网核验" if trading.manual(t.date()) else "当前按工作日估算，请核验日历",
    )
    try:
        ctx = ssl.create_default_context()
        trusted = (
            ctx.check_hostname
            and ctx.verify_mode == ssl.CERT_REQUIRED
            and (ctx.cert_store_stats().get("x509_ca", 0) > 0 or ssl.get_default_verify_paths().capath)
        )
    except (ssl.SSLError, OSError, ValueError):
        trusted = False
    test("HTTPS 信任链配置", trusted, "已启用证书与主机名验证", "请检查系统 CA 证书与安装包")
    try:
        storage = sizes(home)
        free = storage["free"] > max(128 * 1024**2, storage["data"] + storage["scan"])
    except OSError:
        free = False
    test("本机可用空间", free, "可容纳当前库的副本", "请先检查磁盘空间和目录权限")
    test("本机数据目录", os.access(home, os.W_OK | os.X_OK), "有写入权限", "请检查当前用户权限")
    clock = clockcheck.notice()
    known = clockcheck.offset() is not None
    test(
        "本机时间",
        not clock,
        "与行情服务器基本一致" if known else "联网更新行情后自动比对",
        clock.get("label", "") + "，请开启系统自动校时",
    )
    test("密钥状态", sql41.active() == sql41.protected(home), "与本机设置一致", "请退出并重新解锁")
    return result


def inspect(home, mode):
    rows = health(home)
    path = maintenance._database(home, mode)
    try:
        db = sql41.connect(path.as_uri() + "?mode=ro", uri=True, timeout=4)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            check = (
                db.execute("PRAGMA quick_check(1)").fetchone() == ("ok",)
                and not db.execute("PRAGMA foreign_key_check").fetchone()
            )
            if sql41.active():
                check = check and not db.execute("PRAGMA cipher_integrity_check").fetchone()
        finally:
            db.close()
    except sql41.Error:
        check = False
    rows.append(
        dict(
            name="当前库完整性",
            ok=check,
            item="页与关联检查通过" if check else "未通过，请保留原件并检查备份",
        )
    )
    copies = maintenance.list_backups(home, mode)
    valid = False
    if copies:
        folder = maintenance._folder(path, mode)
        try:
            valid = maintenance._matches(folder / copies[0]["name"])
        except OSError:
            pass
    rows.append(
        dict(
            name="最新本机备份",
            ok=valid,
            item="文件摘要一致" if valid else "没有可校验的备份，请新建一份",
        )
    )
    return rows


def category(message):
    for name, keys in (
        ("网络与证书", ("联网", "网络", "DNS", "TLS", "HTTPS", "SSL", "证书", "超时", "请求")),
        ("存储与备份", ("磁盘", "备份", "目录", "权限", "存储", "数据库")),
        ("历史资料", ("档案", "日线", "资料", "股票池")),
        ("报价", ("行情", "报价")),
        ("策略计算", ("策略", "回测", "筛选")),
    ):
        if any(v in message for v in keys):
            return name
    return "其他"


def summary(b):
    c = b.core
    return dict(
        version=VERSION,
        windows=host45.WINDOWS,
        keyFingerprint=signature45.fingerprint(),
        mode=c.mode,
        protected=sql41.active(),
        idle=timeout(c.home),
        space=sizes(c.home),
        copies=maintenance.list_backups(c.home, c.mode),
        external=backup_media.info(c.home),
        checks=health(c.home),
        writeWait=waits66.snapshot(c.db.connection),
        active=sentinel34.running(c.home) or collector41.running(c.home),
        jobs=len(b.jobs),
    )


def reduced(b):
    """Positive allowlist. No original exception, query, endpoint, file name or security code."""
    counts = Counter(category(str(item.get("detail", ""))) for item in b.services.faults)
    c = b.core
    return dict(
        product="StockRadar",
        version=VERSION,
        python=".".join(map(str, sys.version_info[:2])),
        system="Windows" if host45.WINDOWS else "Linux",
        mode=c.mode,
        encrypted=sql41.active(),
        day=str(timing.now().date()),
        checks=[dict(name=r["name"], ok=r["ok"]) for r in inspect(c.home, c.mode)],
        issues=dict(counts),
        clock=clockcheck.offset(),
        errors=errorlog.recent(c.home),
        writeWait=waits66.snapshot(c.db.connection),
        sources=[
            dict(
                provider=i + 1,
                success=int(r["successes"]),
                failure=int(r["failures"]),
                retry=int(r["retries"]),
            )
            for i, r in enumerate(sources17.status())
        ],
    )


def export(path, home, report):
    path = Path(path)
    if (
        path.suffix.lower() != ".json"
        or path.resolve().is_relative_to(home.resolve())
        or os.path.lexists(path)
    ):
        raise ValueError("请选择数据目录以外的新 JSON 文件名")
    with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as out:
        tmp = Path(out.name)
        try:
            json.dump(report, out, ensure_ascii=False, allow_nan=False, indent=2)
            out.flush()
            os.fsync(out.fileno())
            out.close()
            maintenance._publish(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def _version(text):
    if not isinstance(text, str) or not RELEASE.fullmatch(text):
        raise ValueError("版本号需要三段数字")
    return tuple(map(int, text.split(".")))


def compare(version, sha, verified=False):
    other, current = _version(version), _version(VERSION)
    if not isinstance(sha, str) or not DIGEST.fullmatch(sha):
        raise ValueError("缺少有效的安装包 SHA-256 校验值")
    return dict(
        version=version,
        result="有更高版本" if other > current else "版本相同" if other == current else "所选版本较旧",
        sha256=sha.lower(),
        verified=verified,
        signed=False,
        artifact="manifest",
        direction="newer" if other > current else "same" if other == current else "older",
    )


def manifest(raw):
    data = signature45.validate(raw, legacy=True)
    if host45.WINDOWS and data.get("platform") != "windows":
        raise ValueError("当前是 Windows 版，请选择文件名以 -windows-x64.json 结尾的签名清单")
    result = compare(data["version"], data["sha256"])
    result.update(
        signed="signature" in data, commit=data.get("commit", ""), platform=data.get("platform", "linux")
    )
    return result


def remote(url):
    try:
        parsed = urlsplit(url)
        if not (
            isinstance(url, str)
            and len(url) <= 512
            and url.isascii()
            and parsed.scheme == "https"
            and parsed.hostname
            and not (parsed.username or parsed.password or parsed.query or parsed.fragment)
            and not any(ch.isspace() for ch in url)
            and "\\" not in url
            and parsed.port in (None, 443)
        ):
            raise ValueError
        req = Request(url, headers={"Accept": "application/json", "User-Agent": "StockRadar-Update"})
    except (TypeError, ValueError, AttributeError):
        raise ValueError("请提供可信的 HTTPS 清单地址，不要包含账号、密钥或查询参数") from None
    try:
        with build_opener(ch.NoRedirect()).open(req, timeout=8) as reply:
            raw = reply.read(65537)
        if len(raw) > 65536:
            raise ValueError
    except Exception:
        raise ValueError("无法读取版本清单，请检查来源、证书、网络和大小") from None
    return manifest(raw)


def _windows(path):
    """Verify a ZIP or EXE without opening it as code or trusting a PE version string."""
    match = re.fullmatch(r"StockRadar-([0-9.]+)-windows-x64(?:-setup\.exe|\.zip)", path.name)
    if not match:
        raise ValueError("请保留 Windows 安装包或 ZIP 的原文件名")
    version = match[1]
    names = signature45.filenames(version, windows=True)
    original = path.stat()
    if not 0 < original.st_size <= 2 * 1024**3 or path.name not in names:
        raise ValueError("Windows 发行文件名或大小无效")
    sibling = path.with_name(Path(names[0]).with_suffix(".json").name)
    if not os.path.lexists(sibling):
        raise ValueError(f"请将签名清单 {sibling.name} 和所选文件放在同一目录后再核验")
    data = signature45.validate(signature45.read_small(sibling))
    if data.get("platform") != "windows" or data["version"] != version:
        raise ValueError("清单不属于该 Windows 版本，请勿安装")
    digest = signature45.digest(path)
    if data["files"][path.name] != {"bytes": original.st_size, "sha256": digest}:
        raise ValueError("Windows 发行文件与签名清单不一致，请勿安装")
    if os.path.lexists(str(path) + ".sig"):
        signature45.detached(path)
    _unchanged(path, original)
    return compare(version, digest, True) | dict(
        artifact=path.suffix[1:], signed=True, commit=data["commit"], platform="windows"
    )


def local(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("请选择本地普通文件")
    if path.suffix.lower() == ".json" and path.stat().st_size <= 65536:
        return manifest(signature45.read_small(path))
    if path.suffix.lower() in {".zip", ".exe"}:
        return _windows(path)
    if host45.WINDOWS:
        raise ValueError("请选择 Windows 安装程序、免安装 ZIP 或签名清单")
    if path.suffix.lower() != ".deb" or path.stat().st_size > 2 * 1024**3:
        raise ValueError("请选择不超过 2 GiB 的 DEB 或 64 KiB 的版本清单")
    original = path.stat()
    signed = False
    if os.path.lexists(str(path) + ".sig"):
        signature45.detached(path)
        signed = True
    try:
        info = subprocess.run(
            [
                "/usr/bin/dpkg-deb",
                "--show",
                "--showformat=${Package} ${Version} ${Architecture}",
                str(path.resolve()),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=15,
            text=True,
            env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"},
        )
        name, version, arch = info.stdout.strip().split()
        if name != "stockradar" or arch != PLATFORM or not signature45.VERSION.fullmatch(version):
            raise ValueError
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ValueError("无法确认观潮 amd64 安装包，请检查 dpkg-deb 与文件完整性") from None
    digest = signature45.digest(path)
    verified = signed
    commit = ""
    sibling = path.parent / f"StockRadar-{version}.json"
    if os.path.lexists(sibling):
        package = signature45.validate(signature45.read_small(sibling), legacy=True)
        if "platform" in package or package["version"] != version or package["sha256"] != digest:
            raise ValueError("安装包与版本清单不一致，请勿安装")
        verified = True
        if "signature" in package:
            if package["files"][signature45.filenames(version)[0]]["bytes"] != original.st_size:
                raise ValueError("安装包大小与签名清单不一致，请勿安装")
            signed = True
            commit = package["commit"]
    sums = path.parent / "SHA256SUMS"
    signed_sums = os.path.lexists(str(sums) + ".sig")
    if signed_sums or os.path.lexists(sums):
        raw_sums = signature45.read_small(sums)
        if signed_sums:
            signature45.verify_bytes(raw_sums, signature45.read_small(str(sums) + ".sig", 64))
        entries = [
            line[:64].lower()
            for line in raw_sums.decode("utf-8").splitlines()
            if line[64:66] in ("  ", " *") and line[66:] == path.name
        ]
        if entries:
            if entries != [digest]:
                raise ValueError("安装包与同目录 SHA256SUMS 不一致，请勿安装")
            verified = True
            signed = signed or signed_sums
        elif signed_sums and not signed:
            raise ValueError("已签名的校验表缺少当前安装包，请核对文件名")
    _unchanged(path, original)
    return compare(version, digest, verified) | dict(artifact="deb", signed=signed, commit=commit)


def _unchanged(path, original):
    final = path.stat()
    if (final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns, final.st_ctime_ns) != (
        original.st_dev,
        original.st_ino,
        original.st_size,
        original.st_mtime_ns,
        original.st_ctime_ns,
    ):
        raise ValueError("文件在检查期间发生变化，请重新核验")
