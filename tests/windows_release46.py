"""Windows Server runner only. Check a release with no credentials or publisher key."""

import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
from publish import REPO, check, command, pointer

from radar import signature45 as sig

ROOT = Path(__file__).resolve().parents[1]

RELEASES = "https://github.com/" + REPO + "/releases/download/v"
BASELINE = "4.5.1"
DAILY_BASELINE = "6.3.0"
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


def recent_suites(tests, kind):
    """Shared 5.0–6.6 tests, excluding older patch numbers like chart451."""
    return [
        module.stem
        for module in sorted(tests.glob(kind + "_*.py"))
        if re.search(r"(?<!\d)(5[0-9]|6[0-6]|631|662)$", module.stem)
    ]


def run_units(tests, installed, run):
    """Each windows_suite45 invocation creates a private STOCKRADAR_HOME. Keep UI tests serial."""
    if not (tests / "test_update46.py").is_file():
        return
    modules = [
        "test_update46",
        "test_publishing46",
        *(
            name
            for name in ("test_opening461", "test_quant47", "test_input471")
            if (tests / (name + ".py")).is_file()
        ),
        *recent_suites(tests, "test"),
        *(["test_replay23", "test_language29"] if (tests / "test_cloud50.py").is_file() else []),
    ]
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
            tests / "windows_suite45.py",
            *group,
            cwd=installed,
            timeout=600,
            label=", ".join(group),
        )

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(exercise, groups))
    print(f"Passed {len(modules)} shared test modules in {len(groups)} groups", flush=True)


def compare_daily(folder, tests, portable, version, run):
    """Opt-in, read-only replay of two signed Windows ZIPs on the same hosted desktop."""
    check(
        version != DAILY_BASELINE and (tests / "daily_performance65.py").is_file(),
        "目标版本需包含日常页面对照脚本",
    )
    earlier = folder / "earlier"
    earlier.mkdir()
    archive, _ = fetch(DAILY_BASELINE, earlier, only="zip")
    with zipfile.ZipFile(archive) as z:
        z.extractall(earlier)
    old = DAILY_BASELINE, earlier / "StockRadar"
    new = version, portable
    code = (
        "import os,sys,runpy,launch;launch.prepare();sys.path.insert(0,os.environ['SR_TESTS']);"
        "runpy.run_module('daily_performance65',run_name='__main__')"
    )
    for trial, (target, app) in enumerate((old, new, new, old), 1):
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


def comparison_requested(event):
    """Only the explicit portable benchmark can request the two-ZIP path."""
    data = event.get("client_payload") or {}
    return (
        event.get("action") == "stockradar-check-windows"
        and "release" not in event
        and "manifests" not in data
        and data.get("compare_daily") is True
    )


def windows_test(folder, version, proof, *, compare=False):
    if compare:
        check(proof is None, "对照仅使用正式公开的两份 ZIP")
        print("Windows ZIP comparison only · separate from release verification", flush=True)
    archive, installer = fetch(version, folder, proof, only="zip" if compare else None)
    tests = folder / "source" / "tests"
    # Always use the tests that belong to the tag, including when main has advanced.
    command("git", "archive", f"v{version}", "--format=zip", "--output", str(folder / "source.zip"))
    with zipfile.ZipFile(folder / "source.zip") as z:
        z.extractall(tests.parent)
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
        compare_daily(folder, tests, portable, version, run)
        print("Windows ZIP comparison OK", version, flush=True)
        return

    def profile(step, release):
        run(
            installed / "runtime/python.exe",
            "-I", "-B", "-u", "-X", "utf8",
            tests / "windows_upgrade60.py", step, release, home / "迁移样本",
            cwd=installed,
            label=f"Windows profile {release} {step}",
        )

    verify_upgrade = (tests / "windows_upgrade60.py").is_file() and version != "6.0.0"
    run(portable / "StockRadar.exe", "--self-test-quiet")
    marker = home / "probe.txt"
    marker.write_text("keep", encoding="ascii")
    if version != BASELINE:
        _, old = fetch(BASELINE, folder, only="installer")
        run(old, "/S")
        check((installed / "StockRadar.install").exists(), "升级前安装失败")
        if verify_upgrade:
            _, previous = fetch("6.0.0", folder, only="installer")
            run(previous, "/S")
            check((installed / "StockRadar.install").read_text() == "StockRadar 6.0.0", "中间版本安装失败")
            profile("seed", "6.0.0")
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
    for test in (
        "desktop_release45",
        "desktop_update46",
        *(["desktop_clock606"] if (tests / "desktop_clock606.py").is_file() else []),
        "desktop_chart451",
        "desktop_opening461",
        "desktop_quant47",
        "desktop_input471",
        *recent_suites(tests, "desktop"),
        *(
            ["desktop_quality30", "desktop_schedule31", "desktop_collector41", "desktop_replay32",
             *(["desktop_cockpit35"] if (tests / "desktop_density65.py").is_file() else [])]
            if (tests / "desktop_options63.py").is_file()
            else []
        ),
        "desktop_replay23",
        "desktop_language29",
        # These replays use only synthetic records. Keep native frame and input
        # measurements in the runner log. Hardware differs across runners.
        *(["chart_performance451", "input_performance471"] if (tests / "desktop_runtime60.py").is_file() else []),
        "assistant_performance662",
        "windows_payload45",
    ):
        if not (tests / (test + ".py")).is_file():
            continue
        print("Testing", test, flush=True)
        code = (
            "import os,sys,runpy,launch;launch.prepare();sys.path.insert(0,os.environ['SR_TESTS']);"
            f"runpy.run_module('{test}',run_name='__main__')"
        )
        cases = [()]
        if test == "windows_payload45":
            cases = [("flow",)]
            if (tests / "test_updates63.py").is_file():
                cases.append(("workers",))
        for args in cases:
            run(
                installed / "runtime/python.exe",
                "-I",
                "-B",
                "-u",
                "-X",
                "utf8",
                "-c",
                code,
                *args,
                cwd=installed,
                timeout=360 if "_performance" in test else 180,
            )
    if (tests / "desktop_navigation60.py").is_file():
        # The legacy quote table at 100% ran above. Exercise both sides of
        # the CSS resolution threshold from both entry points.
        for scale in ("1", "1.25", "1.5"):
            env["SR_TEST_SCALE"] = scale
            for entry in ("profile", "market"):
                if scale == "1" and entry == "market":
                    continue
                run(
                    installed / "runtime/python.exe",
                    "-I", "-B", "-u", "-X", "utf8",
                    tests / "chart_performance451.py",
                    *(["--profile"] if entry == "profile" else []),
                    label=f"chart_performance451 · {entry} × {scale}",
                    cwd=installed,
                    timeout=360,
                )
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
        windows_test(Path(tmp), version, proof, compare=comparison_requested(event))


if __name__ == "__main__":
    main()
