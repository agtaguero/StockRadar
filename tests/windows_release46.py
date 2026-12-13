"""Windows Server runner only. Check a release with no credentials or publisher key."""

import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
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

    def run(*args, cwd=folder):
        print("Testing", Path(args[0]).name, str(args[-1])[:48], flush=True)
        result = subprocess.run(
            args,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=180,
        )
        print(result.stdout.decode("utf-8", errors="replace")[-5000:], flush=True)
        result.check_returncode()

    try:
        run(portable / "StockRadar.exe", "--self-test-quiet")
    except subprocess.CalledProcessError:
        run(
            portable / "runtime/python.exe",
            "-I",
            "-B",
            "-X",
            "utf8",
            "-c",
            """
from pathlib import Path
import os, stat
from radar import host45, channels34
probe = Path(os.environ['STOCKRADAR_HOME']) / 'private'
probe.mkdir(mode=0o700)
file = probe / 'check'
channels34.write(file, {'ok': True})
with host45.reader(file) as f:
    st = os.fstat(f.fileno())
    print('Probe regular, links, safe by path, safe by handle, safe directory',
          stat.S_ISREG(st.st_mode), st.st_nlink, host45.safe(file,file.lstat(),private=True),
          host45.safe(file,st,private=True,fd=f.fileno()),host45.safe(probe,probe.lstat(),private=True))
""",
            cwd=portable,
        )
        run(
            "powershell.exe",
            "-NoProfile",
            "-Command",
            """
$file = Join-Path $env:STOCKRADAR_HOME 'private/check'
$acl = Get-Acl -LiteralPath $file
$me = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$sid = $acl.GetOwner([System.Security.Principal.SecurityIdentifier])
Write-Output ('User owns file: ' + $sid.Equals($me.User))
Write-Output ('Group owns file: ' + $sid.IsWellKnown('BuiltinAdministratorsSid'))
foreach ($rule in $acl.GetAccessRules($true,$true,[System.Security.Principal.SecurityIdentifier])) {
  $who = $rule.IdentityReference
  $kind = if ($who.Equals($me.User)) {'User'} elseif ($who.Value -match '^S-1-5-21-') {'Other'} else {$who.Value}
  Write-Output ($kind + ' ' + $rule.FileSystemRights + ' ' + $rule.AccessControlType)
}
""",
        )
        run(
            portable / "runtime/python.exe",
            "-I",
            "-B",
            "-u",
            "-X",
            "utf8",
            "-c",
            "import launch,wincheck;launch.prepare();"
            "[(print(stage), print(check())) for stage,check in wincheck.checks(launch.ROOT)]",
            cwd=portable,
        )
        raise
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
    for test in ("desktop_release45", "desktop_update46", "desktop_chart451", "windows_payload45"):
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
    proof = event.get("client_payload") if event.get("action") == "stockradar-attach" else None
    if "release" in event:
        version = event["release"]["tag_name"].removeprefix("v")
    else:
        version = (event.get("client_payload") or event["inputs"])["version"]
    sig.filenames(version)
    with TemporaryDirectory(dir=os.environ["RUNNER_TEMP"]) as tmp:
        windows_test(Path(tmp), version, proof)


if __name__ == "__main__":
    main()
