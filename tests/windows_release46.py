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


def fetch(version, folder, proof=None, *, installer_only=False):
    names = sig.filenames(version, windows=True)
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
    for name in names[1:] if installer_only else names:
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
    """Shared 5.0–6.0 tests, excluding older patch numbers like chart451."""
    return [
        module.stem
        for module in sorted(tests.glob(kind + "_*.py"))
        if re.search(r"(?<!\d)(5[0-9]|60)$", module.stem)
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


def windows_test(folder, version, proof):
    archive, installer = fetch(version, folder, proof)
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

    def run(*args, cwd=folder, timeout=180, label=None):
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
                    env=env,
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

    # Additional manual replay only. Compare both published ZIPs using the *same*
    # tagged script, runner and display. The actual release installs are separate
    # jobs on the default branch and always include the full assertions.
    if (
        os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
        and os.environ.get("GITHUB_REF") == "refs/heads/verification/stockradar-6-navigation"
        and version == "6.0.2"
        and not proof
    ):
        old = "6.0.0"
        previous, _ = fetch(old, folder)
        with zipfile.ZipFile(previous) as z:
            z.extractall(folder / "previous")
        paths = {version: portable, old: folder / "previous/StockRadar"}
        order = (old, version, version, old)
        print("Compare verified public archives, order:", order, flush=True)
        for seq, build in enumerate(order, 1):
            app = paths[build]
            run(
                app / "runtime/python.exe",
                "-I", "-B", "-u", "-X", "utf8", "-c",
                "import launch,os,runpy,sys;launch.prepare();sys.path.insert(0,os.environ['SR_TESTS']);"
                "runpy.run_module('input_performance471',run_name='__main__')",
                cwd=app,
                label=f"input {build} round {seq}",
            )
        for scale in ("1.5", "1.25", "1"):
            env.update(SR_TEST_SCALE=scale, SR_FRAMES="60")
            for entry in ("market", "profile"):
                for seq, build in enumerate(order, 1):
                    app = paths[build]
                    run(
                        app / "runtime/python.exe",
                        "-I", "-B", "-u", "-X", "utf8",
                        tests / "chart_performance451.py",
                        "--baseline",
                        *(["--profile"] if entry == "profile" else []),
                        cwd=app,
                        timeout=310,
                        label=f"charts {build} {entry} scale {scale} round {seq}",
                    )
        print("Completed signed package comparison", flush=True)
        return

    # This branch is for a manual comparison. The installer and original release
    # checks continue to run from the normal release ref, with their tagged tests.
    if (
        os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
        and os.environ.get("GITHUB_REF") == "refs/heads/verification/stockradar-6-navigation"
        and version == "6.0.0"
        and not proof
    ):
        print("Timing only. Compare minute charts on the verified 6.0.0 ZIP.", flush=True)
        for scale in ("1.25", "1", "1.5", "1.75", "2"):
            env.update(SR_TEST_SCALE=scale, SR_FRAMES="54")
            run(
                portable / "runtime/python.exe",
                "-I",
                "-B",
                "-u",
                "-X",
                "utf8",
                ROOT / "tests/chart_performance451.py",
                cwd=portable,
                timeout=320,
                label=f"minute comparison at {scale}",
            )
        print("Signed ZIP minute measurements finished", flush=True)
        return

    run(portable / "StockRadar.exe", "--self-test-quiet")
    marker = home / "probe.txt"
    marker.write_text("keep", encoding="ascii")
    if version != BASELINE:
        _, old = fetch(BASELINE, folder, installer_only=True)
        run(old, "/S")
        check((installed / "StockRadar.install").exists(), "升级前安装失败")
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
    run(installed / "StockRadar.exe", "--self-test-quiet")
    run_units(tests, installed, run)
    for test in (
        "desktop_release45",
        "desktop_update46",
        "desktop_chart451",
        "desktop_opening461",
        "desktop_quant47",
        "desktop_input471",
        *recent_suites(tests, "desktop"),
        "desktop_replay23",
        "desktop_language29",
        # These replays use only synthetic records. Keep native frame and input
        # measurements in the runner log. Hardware differs across runners.
        *(
            ["chart_performance451", "input_performance471"]
            if (tests / "desktop_runtime60.py").is_file()
            else []
        ),
        "windows_payload45",
    ):
        if not (tests / (test + ".py")).is_file():
            continue
        print("Testing", test, flush=True)
        code = (
            "import os,sys,runpy,launch;launch.prepare();sys.path.insert(0,os.environ['SR_TESTS']);"
            f"runpy.run_module('{test}',run_name='__main__')"
        )
        args = ["flow"] if test == "windows_payload45" else []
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
        windows_test(Path(tmp), version, proof)


if __name__ == "__main__":
    main()
