"""Windows Server runner only. Check a release with no credentials or publisher key.

The opt-in stockradar-check-windows payload uses compare_daily=true and a
published version. For 7.x, omit daily_baseline to compare both old ZIPs in
one session or select "6.3.0" or "6.6.2" for a shorter, four-process run.
"""

import ctypes
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from unittest.mock import patch
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
# publish.py bootstraps the checkout when run as a script. An installed test
# process importing this verifier must keep its own app before that checkout.
with patch.object(sys, "path", [str(ROOT / "packaging"), *sys.path, str(ROOT)]):
    from publish import REPO, check, command, pointer

    from radar.base import release_signature as sig
    from tests.release.windows_selection import TagTests, installed_script
    from tests.release.windows_selection import recent_suites as recent_suites

RELEASES = "https://github.com/" + REPO + "/releases/download/v"
BASELINE = "4.5.1"
UPGRADE_BASELINE = "6.0.0"
DAILY_BASELINE = "6.3.0"
DAILY_RECENT = "6.6.2"
# Larger first windows can be silently clamped by the hosted desktop.
DAILY_VIEWPORT = (1024, 720)


def fetch(version, folder, proof=None, *, only=None):
    names = sig.filenames(version, windows=True)
    requested = {None: names, "installer": names[1:], "zip": names[:1]}[only]
    base = RELEASES + version + "/"
    if proof:
        raw = proof["manifests"][1]
    else:
        with urlopen(Request(base + "StockRadar-windows-x64.json"), timeout=40) as f:
            raw = f.read(65537)
    doc = sig.validate(raw)
    commit = command("git", "rev-parse", "--verify", f"refs/tags/v{version}^{{commit}}").decode().strip()
    check(
        doc.get("platform") == "windows" and doc["version"] == version and doc["commit"] == commit,
        "签名、版本与标签不一致",
    )
    for name in requested:
        item = doc["files"][name]
        target = folder / name
        with target.open("xb") as output:
            if proof:
                subprocess.run(
                    ["git", "lfs", "smudge", "--", name],
                    cwd=ROOT,
                    input=pointer(item),
                    stdout=output,
                    check=True,
                    timeout=240,
                )
            else:
                with urlopen(Request(base + name), timeout=90) as f:
                    shutil.copyfileobj(f, output)
        check(
            target.stat().st_size == item["bytes"] and sig.digest(target) == item["sha256"], "文件不完整"
        )
        print("Signature and hash OK", name, flush=True)
    return tuple(folder / name for name in names)


@contextmanager
def runner_file_owner():
    """Only on the disposable runner. Use the current user as owner for newly created files.

    The elevated hosted runner defaults to the local Administrators group. StockRadar
    rejects group-owned private data. Preserve that rule and restore the original
    default on exit. No existing file, ACL, group membership or privilege is changed.
    """
    from ctypes import byref, c_void_p, create_string_buffer, sizeof
    from ctypes.wintypes import DWORD, HANDLE

    security = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    token = HANDLE()
    if not security.OpenProcessToken(HANDLE(-1), 0x8 | 0x80, byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())

    def query(kind):
        size = DWORD()
        security.GetTokenInformation(token, kind, None, 0, byref(size))
        data = create_string_buffer(size.value)
        if not security.GetTokenInformation(token, kind, data, size, byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        return data, c_void_p.from_buffer(data)

    def default_owner(sid):
        if not security.SetTokenInformation(token, 4, byref(sid), sizeof(sid)):
            raise ctypes.WinError(ctypes.get_last_error())

    try:
        user_data, user = query(1)  # TokenUser
        owner_data, owner = query(4)  # TokenOwner
        if security.EqualSid(user, owner):
            yield
            return
        check(security.IsWellKnownSid(owner, 26), "Unexpected default owner on Windows runner")
        default_owner(user)
        try:
            print("Hosted runner: new files owned by current user", flush=True)
            yield
        finally:
            default_owner(owner)
    finally:
        kernel.CloseHandle(token)


def run_units(tests, installed, run):
    """Each windows_suite45 invocation creates a private STOCKRADAR_HOME. Keep UI tests serial."""
    tree = TagTests(tests)
    modules = tree.release_units()
    if not modules:
        return
    check(tree.has("release", "windows_suite45"), "缺少 Windows 测试运行器")
    # Bound each process separately. A single timeout for the entire growing suite
    # hid which test was running on Windows. The job retains its overall deadline.
    groups = [modules[i : i + 6] for i in range(0, len(modules), 6)]

    def exercise(group):
        run(
            installed / "runtime/python.exe",
            "-I",
            "-B",
            "-u",
            "-X",
            "utf8",
            tree.path("release", "windows_suite45"),
            *group,
            cwd=installed,
            timeout=600,
            label=", ".join(group),
        )

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(exercise, groups))
    print(f"Passed {len(modules)} shared test modules in {len(groups)} groups", flush=True)


def _daily_baselines(version, selected):
    choices = (DAILY_BASELINE, DAILY_RECENT) if version.startswith("7.") else (DAILY_BASELINE,)
    if selected is None:
        return choices
    check(selected in choices, "日常对照基线不受支持")
    return (selected,)


def _check_daily_times(report):
    """Check report completeness and ordering without imposing speed thresholds."""
    for action in ("ideas50", "review50", "market50", "value", "tape"):
        for phase in ("layout", "next"):
            try:
                values = [report[action][phase][field] for field in ("median", "p95", "max")]
            except (KeyError, TypeError) as exc:
                raise ValueError(f"缺少窗口耗时 {action} {phase}") from exc
            check(
                all(type(t) in (float, int) and math.isfinite(t) for t in values)
                and 0 <= values[0] <= values[1] <= values[2],
                f"窗口耗时无效 {action} {phase}",
            )


def compare_daily(folder, tests, portable, version, run, *, baseline=None):
    """Use the target's measurement code with each signed ZIP's own runtime."""
    tree = TagTests(tests)
    check(
        version != DAILY_BASELINE and tree.has("tools", "daily_performance65"),
        "目标版本需包含日常页面对照脚本",
    )
    order = []
    for release in _daily_baselines(version, baseline):
        earlier = folder / f"earlier-{release}"
        earlier.mkdir()
        archive, _ = fetch(release, earlier, only="zip")
        with zipfile.ZipFile(archive) as z:
            z.extractall(earlier)
        order.append((release, earlier / "StockRadar"))
    order.append((version, portable))
    code = installed_script(tree.module("tools", "daily_performance65"))
    # Both baselines get an old/new/new/old comparison with the same two target runs.
    for trial, (target, app) in enumerate((*order, *reversed(order)), 1):
        home = folder / f"daily-{trial}"
        home.mkdir()
        log = run(
            app / "runtime/python.exe",
            "-I",
            "-B",
            "-u",
            "-X",
            "utf8",
            "-c",
            code,
            cwd=app,
            label=f"Daily comparison {trial} · {target}",
            timeout=300,
            overrides=dict(
                STOCKRADAR_HOME=str(home),
                SR_TEST_WIDTH=str(DAILY_VIEWPORT[0]),
                SR_TEST_HEIGHT=str(DAILY_VIEWPORT[1]),
                SR_TEST_SCALE="1",
                QT_SCALE_FACTOR="1",
                SR_DAILY_ROUNDS="60",
                SR_TESTS=str(tests),
            ),
        )
        rows = [json.loads(line) for line in log.splitlines() if line.startswith('{"platform"')]
        check(len(rows) == 1, "缺少窗口测量")
        item = rows[0]
        check(
            item["version"] == target
            and item["platform"] == "Windows"
            and item["rounds"] == 60
            and item["viewport"] == list(DAILY_VIEWPORT)
            and item["scale"] == 1,
            "窗口版本、视口或采样数不符",
        )
        if version.startswith("7."):
            _check_daily_times(item)


def comparison_requested(event):
    """Only the explicit portable benchmark may bypass installation checks."""
    data = event.get("client_payload") or {}
    return (
        event.get("action") == "stockradar-check-windows"
        and "release" not in event
        and "manifests" not in data
        and data.get("compare_daily") is True
    )


def upgrade_source(event):
    """Only a separate hosted 7.x acceptance run may change the intermediate installer."""
    payload = event.get("client_payload") or {}
    check(
        "upgrade_from" not in event and "upgrade_from" not in (event.get("inputs") or {}),
        "upgrade_from 仅限 client_payload",
    )
    if "upgrade_from" not in payload:
        return UPGRADE_BASELINE
    target = payload.get("version")
    check(
        event.get("action") == "stockradar-check-windows"
        and "release" not in event
        and "inputs" not in event
        and "compare_daily" not in payload
        and payload["upgrade_from"] == "6.6.2"
        and isinstance(target, str)
        and target.startswith("7.")
        and sig.VERSION.fullmatch(target),
        "upgrade_from 仅支持单独验证从 6.6.2 升级到 7.x",
    )
    return payload["upgrade_from"]


def verify_profile(output, release, step):
    lines = set(output.splitlines())
    check(f"Windows profile {release} {step} OK" in lines, "升级资料未核验")
    check(f"Windows upgrade cleanup {step} OK" in lines, "升级文件归属未核验")


def verify_uninstall(installed, portable, home, run):
    """Remove only the application just installed by this job on a clean hosted runner."""
    marker = home / "probe.txt"
    db = home / "迁移样本" / "live.sqlite3"
    before = sig.digest(db)
    probe = installed / "app" / "保留用户文件.txt"
    with probe.open("x", encoding="ascii") as stream:
        stream.write("keep")
    files = [installed / p.relative_to(portable) for p in portable.rglob("*") if p.is_file()]
    uninstaller = installed / "Uninstall.exe"
    files += [uninstaller, installed / "StockRadar.install"]
    run(uninstaller, "/S")
    # NSIS may start a temporary copy of itself and return before that copy finishes.
    end = time.monotonic() + 60
    while any(path.exists() for path in files):
        check(time.monotonic() < end, "卸载后仍有安装包文件")
        time.sleep(0.25)
    check(probe.read_text() == marker.read_text() == "keep", "卸载改变了其它文件")
    check(sig.digest(db) == before, "卸载改变了模拟资料")
    print("Windows uninstall OK", flush=True)


def windows_test(
    folder, version, proof, *, compare=False, daily_baseline=None, upgrade_from=UPGRADE_BASELINE
):
    if compare:
        check(proof is None, "对照仅使用正式公开的 ZIP")
        print("Windows ZIP comparison only · separate from release verification", flush=True)
    archive, installer = fetch(version, folder, proof, only="zip" if compare else None)
    tests = folder / "source" / "tests"
    # Always use the tests that belong to the tag, including when main has advanced.
    command("git", "archive", f"v{version}", "--format=zip", "--output", str(folder / "source.zip"))
    with zipfile.ZipFile(folder / "source.zip") as z:
        z.extractall(tests.parent)
    tree = TagTests(tests)
    check(tree.has("desktop", "desktop_release45"), "标签缺少桌面检查")
    with zipfile.ZipFile(archive) as z:
        z.extractall(folder / "中文 路径")
    portable = folder / "中文 路径/StockRadar"
    installed = Path(os.environ["LOCALAPPDATA"]) / "Programs/StockRadar"
    check(not installed.exists(), "检测到已有程序，停止试装")
    home = folder / "profile"
    home.mkdir()
    env = dict(
        os.environ,
        STOCKRADAR_HOME=str(home),
        SR_TESTS=str(tests),
        SR_TEST_WIDTH="1024",
        SR_TEST_HEIGHT="720",
    )
    env.pop("QTWEBENGINE_DISABLE_SANDBOX", None)

    def run(*args, cwd=folder, timeout=180, label=None, overrides=None):
        name = label or f"{Path(args[0]).name} {str(args[-1])[:48]}"
        print("Testing", name, flush=True)
        start = time.monotonic()
        # Windows may not return partial PIPE output on timeout. Retain a bounded
        # tail for diagnosis even after an exception. No log goes into a release.
        with TemporaryFile(dir=folder) as output:
            try:
                subprocess.run(
                    args,
                    cwd=cwd,
                    env=env if overrides is None else env | overrides,
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    timeout=timeout,
                    check=True,
                )
            finally:
                output.seek(max(0, output.seek(0, os.SEEK_END) - 5000))
                tail = output.read(5000).decode("utf-8", errors="replace")
                print(f"{name} · {time.monotonic() - start:.1f}s\n{tail}", flush=True)
        return tail

    if compare:
        compare_daily(folder, tests, portable, version, run, baseline=daily_baseline)
        print("Windows ZIP comparison OK", version, flush=True)
        return

    def profile(step, release):
        output = run(
            installed / "runtime/python.exe",
            "-I",
            "-B",
            "-u",
            "-X",
            "utf8",
            tree.path("upgrade", "windows_upgrade60"),
            step,
            release,
            home / "迁移样本",
            cwd=installed,
            label=f"Windows profile {release} {step}",
        )
        if version.startswith("7."):
            verify_profile(output, release, step)

    verify_upgrade = tree.has("upgrade", "windows_upgrade60") and version != upgrade_from
    check(verify_upgrade or upgrade_from == UPGRADE_BASELINE, "标签缺少升级验证")
    run(portable / "StockRadar.exe", "--self-test-quiet")
    marker = home / "probe.txt"
    marker.write_text("keep", encoding="ascii")
    if version != BASELINE:
        _, old = fetch(BASELINE, folder, only="installer")
        run(old, "/S")
        check(
            (installed / "StockRadar.install").read_text() == "StockRadar " + BASELINE, "升级前安装失败"
        )
        if verify_upgrade:
            _, previous = fetch(upgrade_from, folder, only="installer")
            run(previous, "/S")
            check(
                (installed / "StockRadar.install").read_text() == "StockRadar " + upgrade_from,
                "中间版本安装失败",
            )
            profile("seed", upgrade_from)
        # Model a live StockRadar desktop releasing its mutex after the installer starts.
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        mutex = kernel.CreateMutexW(None, 0, r"Local\StockRadar.Windows.Desktop")
        check(mutex, "Mutex")
        with subprocess.Popen([str(installer), "/S", "/WAITFORSTOCKRADAR"], env=env, cwd=folder) as proc:
            try:
                proc.wait(timeout=1.5)
                raise RuntimeError("安装程序未等待运行中的进程")
            except subprocess.TimeoutExpired:
                pass
            finally:
                kernel.CloseHandle(mutex)
            check(proc.wait(timeout=180) == 0, "升级失败")
    else:
        run(installer, "/S")
    check(marker.read_text() == "keep", "用户目录改变")
    check((installed / "StockRadar.install").read_text() == "StockRadar " + version, "安装版本不符")
    for name in portable.rglob("*"):
        if not name.is_file():
            continue
        target = installed / name.relative_to(portable)
        with name.open("rb") as left, target.open("rb") as right:
            check(
                hashlib.file_digest(left, "sha256").digest()
                == hashlib.file_digest(right, "sha256").digest(),
                str(target),
            )
    print("ZIP / installation match", flush=True)
    if verify_upgrade:
        profile("verify", version)
    run(installed / "StockRadar.exe", "--self-test-quiet")
    run_units(tests, installed, run)
    for test, args in tree.release_desktop():
        print("Testing", test, *args, flush=True)
        run(
            installed / "runtime/python.exe",
            "-I",
            "-B",
            "-u",
            "-X",
            "utf8",
            "-c",
            installed_script(test),
            *args,
            cwd=installed,
            label=" ".join([test, *args]),
            timeout=360 if "_performance" in test else 180,
        )
    for script, scale, entry in tree.chart_runs():
        run(
            installed / "runtime/python.exe",
            "-I",
            "-B",
            "-u",
            "-X",
            "utf8",
            script,
            *(["--profile"] if entry == "profile" else []),
            label=f"chart_performance451 · {entry} × {scale}",
            overrides={"SR_TEST_SCALE": scale},
            cwd=installed,
            timeout=360,
        )
    if version.startswith("7."):
        verify_uninstall(installed, portable, home, run)
    print("Windows x64 release OK", version, flush=True)


def main():
    check(
        os.name == "nt"
        and os.environ.get("GITHUB_REPOSITORY") == REPO
        and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
        and os.environ.get("GITHUB_ACTIONS") == "true",
        "仅允许在官方 GitHub 托管的临时 Windows 运行器试装",
    )
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    source = upgrade_source(event)
    payload = event.get("client_payload") or {}
    proof = None
    if event.get("action") == "stockradar-attach" or (
        event.get("action") == "stockradar-check-windows" and "manifests" in payload
    ):
        # A signed draft can be retested without uploading or modifying any assets.
        proof = payload
    if "release" in event:
        version = event["release"]["tag_name"].removeprefix("v")
    else:
        version = (event.get("client_payload") or event["inputs"])["version"]
    sig.filenames(version)
    with runner_file_owner(), TemporaryDirectory(dir=os.environ["RUNNER_TEMP"]) as tmp:
        windows_test(
            Path(tmp),
            version,
            proof,
            compare=comparison_requested(event),
            daily_baseline=payload.get("daily_baseline"),
            upgrade_from=source,
        )


if __name__ == "__main__":
    main()
