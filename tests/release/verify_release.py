"""Check our Linux release in temporary directories, without installing it."""

import argparse
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

VERSION = "7.0.1"
PORTABLE = f"StockRadar-{VERSION}-linux-x86_64.tar.gz"
SOURCE = f"StockRadar-{VERSION}-source.tar.gz"
DEBIAN = f"stockradar_{VERSION}_amd64.deb"
DEFAULT = Path(__file__).resolve().parents[3] / "releases" / VERSION
TABLES = set(
    "price_ids43 conflicts42 peak_days42 adjustments42 holdings43 delivery43 qday44 qcode44 qsource44 rights33 focuslog34 pushed34 pref35 change35 note35 forward36 batches37 fills37 locks37 notices38 check38 reminded38 runs39 facts41 collect41 simulations47 experiments50 evidence50 scores50 closes50 market50 contrast50 observations50 followed50 paper_model50".split()
)
TABLES.update(
    "market52 strategy54 runs54 follows54 experiments55 contests56 runs57 shortlist58 scenarios59 frames59 drills59 day59".split()
)


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def check_hashes(folder):
    expected = []
    for name in (DEBIAN, PORTABLE, SOURCE):
        with (folder / name).open("rb") as f:
            expected.append(f"{hashlib.file_digest(f, 'sha256').hexdigest()}  {name}")
    actual = (folder / "SHA256SUMS").read_text().splitlines()
    if len(actual) == 4:
        pdf = folder / f"StockRadar-{VERSION}-Guide.pdf"
        with pdf.open("rb") as f:
            expected.append(f"{hashlib.file_digest(f, 'sha256').hexdigest()}  {pdf.name}")
    check(sorted(expected) == sorted(actual), "SHA256SUMS 文件不匹配")
    print("SHA256SUMS OK", flush=True)


def unpack(tarball, target):
    with tarfile.open(tarball, "r:gz") as tar:
        names = set()
        for item in tar:
            path = Path(item.name)
            check(path.parts[:1] == ("StockRadar",) and ".." not in path.parts, item.name)
            check(path not in names, f"压缩包路径重复 {path}")
            names.add(path)
            if tarball.name == SOURCE:
                check(item.isdir() or item.isfile(), item.name)
            check(
                not any(s in path.parts for s in (".venv", ".git", "__pycache__", ".ruff_cache")),
                item.name,
            )
            check(not path.name.endswith((".pyc", ".pyo", ".log", ".db")), item.name)
            check(".sqlite" not in path.name, item.name)
        tar.extractall(target, filter="data")
    return target / "StockRadar"


def verify_source(source, checkout=Path(__file__).resolve().parents[2]):
    """The archive must reproduce every approved source file, byte for byte."""
    files = {p.relative_to(source).as_posix() for p in source.rglob("*") if p.is_file()}
    for name in (
        "main.py",
        "AGENTS.md",
        "docs/ROADMAP.md",
        "docs/USER-GUIDE.md",
        "docs/UPGRADING.md",
        "docs/WINDOWS.md",
        "PRIVACY.md",
        "packaging/StockRadar-release.pem",
        "ui/index.html",
        "ui/icon.svg",
        "packaging/build-linux.sh",
        "packaging/windows/build.py",
    ):
        check(name in files and (source / name).stat().st_size, name)
    if (checkout / ".git").exists():
        command = ["git", "ls-files", "-z"]
    else:
        command = [sys.executable, "-IB", "packaging/layout.py"]
    expected = set(subprocess.check_output(command, cwd=checkout).decode().rstrip("\0").split("\0"))
    check(files == expected, f"源码与项目清单差异 {sorted(files ^ expected)[:12]}")
    for name in files:
        check((checkout / name).read_bytes() == (source / name).read_bytes(), f"源码内容不同 {name}")


def check_files(folder, temp):
    source = unpack(folder / SOURCE, temp / "source")
    app = unpack(folder / PORTABLE, temp / "portable")
    deb = folder / DEBIAN
    root = temp / "debian"
    for field, value in (("Package", "stockradar"), ("Version", VERSION), ("Architecture", "amd64")):
        check(subprocess.check_output(["dpkg-deb", "-f", deb, field], text=True).strip() == value, field)
    subprocess.run(["dpkg-deb", "-x", deb, root], check=True)
    installed = root / "opt/stockradar"
    subprocess.run(["diff", "-qr", "--no-dereference", app, installed], check=True)
    check(os.readlink(root / "usr/bin/stockradar") == "/opt/stockradar/StockRadar", "启动链接")
    policy = "com.github.agtaguero.stockradar.policy"
    for member, original, mode in (
        ("usr/libexec/stockradar/install-update", "packaging/install-deb.py", 0o755),
        ("usr/libexec/stockradar/signature45.py", "radar/base/release_signature.py", 0o644),
        ("usr/share/polkit-1/actions/" + policy, "packaging/" + policy, 0o644),
    ):
        target = root / member
        check(not target.is_symlink() and target.stat().st_mode & 0o7777 == mode, member)
        check(target.read_bytes() == (source / original).read_bytes(), original)
    depends = subprocess.check_output(["dpkg-deb", "-f", deb, "Depends"], text=True)
    check(all(x in depends for x in ("python3-cryptography", "pkexec", "apt")), "安装更新依赖")
    desktop = root / "usr/share/applications/stockradar.desktop"
    if shutil.which("desktop-file-validate"):
        subprocess.run(["desktop-file-validate", desktop], check=True)
    check(desktop.read_bytes() == (source / "packaging/stockradar.desktop").read_bytes(), desktop)
    icon = root / "usr/share/icons/hicolor/scalable/apps/stockradar.svg"
    check(icon.read_bytes() == (source / "ui/icon.svg").read_bytes(), icon)
    for path in (app, installed):
        check(os.access(path / "StockRadar", os.X_OK), path)
        check(os.access(path / "_internal/PySide6/Qt/libexec/QtWebEngineProcess", os.X_OK), path)
        check((path / "_internal/pypinyin/stockradar-initials.json").is_file(), "缺少首字母索引")
        contexts = path / "_internal/PySide6/Qt/plugins/platforminputcontexts"
        plugin = contexts / "libibusplatforminputcontextplugin.so"
        check(plugin.is_file(), plugin)
        for link in path.rglob("*"):
            if link.is_symlink():
                check(link.resolve(strict=True).is_relative_to(path), link)
    verify_source(source)
    for name in ("LINUX.md", "THIRD-PARTY.md", "dependencies.txt"):
        check((source / "packaging" / name).read_bytes() == (app / name).read_bytes(), name)
    for name in ("packaging/README.md", "packaging/LINUX.md", "packaging/StockRadar-release.pem"):
        check((source / name).read_bytes() == (app / name).read_bytes(), name)
    for name in ("README.md", "LINUX.md", "licenses/VERSIONS.txt"):
        check(VERSION in (app / name).read_text(), name)
    for name in (
        "Python",
        "openpyxl",
        "et-xmlfile",
        "xlrd",
        "defusedxml",
        "SQLCipher",
        "sqlcipher3-binary",
        "cryptography",
        "cffi",
        "pycparser",
        "pypinyin",
        "pyinstaller",
        "pyinstaller-hooks-contrib",
        "Chromium",
        "ICU-73.2",
        "GPL-2",
        "GPL-3",
        "LGPL-3",
        "LGPL-2.1",
        "Apache-2.0",
    ):
        check((app / "licenses" / f"{name}.txt").stat().st_size > 0, name)
    for first, second in ((source / "ui", app / "_internal/ui"), (source / "docs", app / "docs")):
        subprocess.run(["diff", "-qr", "--no-dereference", first, second], check=True)
    print("源码、便携包、Debian 包及启动入口检查通过", flush=True)
    return app, installed


def smoke(app, home):
    """Only run explicitly trusted builds. The web channel writes the latest demo records."""
    from tests.release.frozen_window import disable_update_checks

    (home / "runtime").mkdir(mode=0o700, parents=True)
    env = dict(
        os.environ,
        HOME=str(home),
        STOCKRADAR_HOME=str(home),
        QT_QPA_PLATFORM="offscreen",
        XDG_CONFIG_HOME=str(home / "config"),
        XDG_DATA_HOME=str(home / "data"),
        XDG_CACHE_HOME=str(home / "cache"),
        XDG_STATE_HOME=str(home / "state"),
        XDG_RUNTIME_DIR=str(home / "runtime"),
    )
    tls = subprocess.run(
        [app / "StockRadar", "--check-https"], env=env, capture_output=True, text=True, timeout=20
    )
    check(tls.returncode == 0 and "HTTPS OK" in tls.stdout, f"HTTPS 初始化失败 {tls.stderr[-1500:]}")
    check(not (home / "demo.sqlite3").exists(), "HTTPS 自检不应访问行情库")
    print(f"{app.name} HTTPS 初始化与证书验证配置检查通过", flush=True)
    for option, expected in (("guide", "GUIDE OK"), ("security", "SECURITY OK SQLCipher")):
        result = subprocess.run(
            [app / "StockRadar", "--check-" + option],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        check(result.returncode == 0 and expected in result.stdout, f"{option} {result.stderr[-1500:]}")
        check(not any(home.glob("*.sqlite3")), "离线自检意外访问用户库")
        print(f"{app.name} {result.stdout.strip()}", flush=True)
    disable_update_checks(home)
    with (home / "console.log").open("w+") as log:
        proc = subprocess.Popen([app / "StockRadar"], env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            db = home / "demo.sqlite3"
            deadline = time.monotonic() + 20
            ready = False
            while time.monotonic() < deadline and proc.poll() is None:
                time.sleep(0.25)
                if db.exists():
                    try:
                        with closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)) as conn:
                            row = conn.execute(
                                "SELECT count(*) FROM records WHERE date='2025-12-17'"
                            ).fetchone()
                            if row[0] > 0:
                                names = {
                                    r[0]
                                    for r in conn.execute(
                                        "SELECT name FROM sqlite_master WHERE type='table'"
                                    )
                                }
                                check(not TABLES - names, f"缺少个人研究数据表 {sorted(TABLES - names)}")
                                check(
                                    {
                                        "archive_days",
                                        "archive_members",
                                        "archive_signals",
                                        "journal15_days",
                                        "journal15_signals",
                                        "journal15_blocks",
                                        "journal15_members",
                                        "auctions15",
                                        "lab16_runs",
                                        "lab16_results",
                                        "paper16_accounts",
                                        "paper16_daily",
                                        "paper16_orders",
                                        "paper16_trades",
                                        "actions17",
                                        "minute25",
                                        "funds28",
                                        "finance28",
                                        "events29",
                                        "model_settings29",
                                        "research29",
                                        "refresh30_runs",
                                        "refresh30_items",
                                        "history30",
                                        "joint30_runs",
                                        "joint30_evidence",
                                        "schedule31",
                                        "bars32",
                                        "pool32",
                                        "replay32_runs",
                                        "replay32_rows",
                                        "states25",
                                        "assets25",
                                        "asset_ticks25",
                                        "asset_bars25",
                                        "formulas26",
                                        "tester26_runs",
                                        "alert_rules26",
                                        "alert_events26",
                                        "recipes21",
                                        "study22_runs",
                                        "replay23_runs",
                                        "reviews20",
                                        "diary20_manual",
                                        "diary20_notes",
                                        "validation20_runs",
                                        "plans19",
                                        "risk19",
                                        "notices19",
                                        "peaks19",
                                        "watch18_subscriptions",
                                        "minute18_notices",
                                        "prefs17",
                                    }
                                    <= names,
                                    db,
                                )
                                check(conn.execute("PRAGMA integrity_check").fetchone() == ("ok",), db)
                                ready = True
                                break
                    except sqlite3.OperationalError:
                        continue  # still creating the database
            if ready:
                time.sleep(0.5)
            running = proc.poll() is None
        finally:
            if proc.poll() is None:
                proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        log.seek(0)
        output = log.read()
    check(
        ready and running and "Traceback" not in output and "Uncaught" not in output,
        f"{app} 离屏启动或模拟复盘检查失败\n{output[-2000:]}",
    )
    with closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)) as conn:
        check(not conn.execute("PRAGMA foreign_key_check").fetchall(), "演示库外键检查失败")
        pref = conn.execute("SELECT 1 FROM prefs17 WHERE key='schedule31'").fetchone()
        check(pref is None, "首次启动不应写入自动归档偏好")
        for name in ("fills37", "locks37", "batches37", "collect41", "runs39", "pushed34"):
            check(conn.execute(f"SELECT 1 FROM {name} LIMIT 1").fetchone() is None, f"不应预填 {name}")
        for table in ("schedule31", "refresh30_runs", "pool32", "replay32_runs", "replay32_rows"):
            row = conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
            check(row is None, f"首次启动意外生成记录 {table}")
        count = conn.execute("""SELECT COUNT(*) FROM bars b JOIN bars32 v ON v.code=b.code AND v.day=b.date
            WHERE b.finalized=1 AND v.version=1 AND v.kind='first' AND v.close=b.close
            AND v.data=b.data AND trim(v.source)<>''""").fetchone()[0]
        check(
            count == 8320 == conn.execute("SELECT COUNT(*) FROM bars32").fetchone()[0],
            "演示日线版本异常",
        )
    check(not (home / "live.sqlite3").exists(), "首次启动意外访问联网库")
    print(f"{app.name} 离屏启动、模拟复盘、日线版本、自动归档及 SQLite 完整性检查通过", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=DEFAULT)
    parser.add_argument(
        "--smoke", action="store_true", help="离屏启动两份本机可信程序，检查模拟库、页面和 F1"
    )
    args = parser.parse_args()
    check_hashes(args.folder)
    with TemporaryDirectory() as directory:
        temp = Path(directory).resolve()
        apps = check_files(args.folder, temp)
        if args.smoke:
            from tests.release.frozen_window import tour

            for index, bundle in enumerate(apps):
                smoke(bundle, temp / f"home{index}")
                tour(bundle, temp / f"tour{index}")
