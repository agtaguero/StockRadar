"""Check our Linux release in temporary directories, without installing it."""

import argparse
import hashlib
import os
import shutil
import sqlite3
import subprocess
import tarfile
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

VERSION = "6.6.2"
PORTABLE = f"StockRadar-{VERSION}-linux-x86_64.tar.gz"
SOURCE = f"StockRadar-{VERSION}-source.tar.gz"
DEBIAN = f"stockradar_{VERSION}_amd64.deb"
DEFAULT = Path(__file__).resolve().parents[2] / "releases" / VERSION
PAGES = "rights33 focus34 cockpit35 forward36 account37 calendar38 lab39 profile40 facts41 collector41 vault41 manual41 quant47".split()
EXTRA = "rights42 coverage43 gaps43 delivery43 quality44 broker37 channels34 engine39 ledger37 native41 portable41 safety41 sentinel34 sql41 check41".split()
TABLES = set(
    "price_ids43 conflicts42 peak_days42 adjustments42 holdings43 delivery43 qday44 qcode44 qsource44 rights33 focuslog34 pushed34 pref35 change35 note35 forward36 batches37 fills37 locks37 notices38 check38 reminded38 runs39 facts41 collect41 simulations47 experiments50 evidence50 scores50 closes50 market50 contrast50 observations50 followed50 paper_model50".split()
)
TABLES.update("market52 strategy54 runs54 follows54 experiments55 contests56 runs57 shortlist58 scenarios59 frames59 drills59 day59".split())
MODULES60 = """
behavior59 blind55 book54 companion51 contest56 day59 drill59 evidence58 exchange60 experiment55 expr54
factors53 learning57 log54 merge60 point52 research52 runtime60 shortlist58 strategy54 study59 trial55
""".split()
VIEWS60 = """
arena56 evidence58 factors53 guide51 lab55 learn57 ledger54 research52 runtime60 strategy54 study59
workspace51
""".split()
STYLES60 = """
evidence58 lab55 research52 runtime60 strategy54 study59 workspace51
""".split()
TESTS60 = """
ablation57 desktop_arena56 desktop_evidence58 desktop_factors53 desktop_lab55 desktop_learn57
desktop_research52 desktop_runtime60 desktop_strategy54 desktop_study59 desktop_workspace51 scale52
scale57 scale59 test_contest56 test_evidence58 test_exchange60 test_experiment55 test_factors53
test_learning57 test_point52 test_portability60 test_runtime60 test_strategy54 test_study59 test_workspace51
""".split()
MODULES50 = """
annual50 audit50 basket50 batchtrial50 board50 closeplan50 cloud50 contrast50 daily50 depth50 dossier50 entries50 evaluate50 example50 picklesson50
expand50 feedback50 flow50 frames50 holding50 ideas50 impact50 initials50 lessons50 levels50 listings50 liveflow50 lots50 market50
modelprofile50 notice50 observations50 paper50 personal50 pilot50 practice50 press50 proof50 ratings50
recap50 recommend50 repeat50 report50 research50 score50 scout50 sector50 supplement50 thesis50 timeline50 trace50
track50 tray50 trial50 usage50 value50 viewport50 volume50 work50
""".split()
TESTS50 = """
cloud_transport50 desktop_basket50 desktop_board50 desktop_cloud50 desktop_dailysetup50 desktop_dense50 desktop_entries50
desktop_example50 desktop_picklesson50 desktop_expand50 desktop_faults50 desktop_history50 desktop_ideas50 desktop_marks50 desktop_personal50 desktop_planning50 desktop_pool50 desktop_practice50 desktop_press50
desktop_preview50 desktop_ratings50 desktop_repeat50 desktop_return50 desktop_runtime50 desktop_ticks50 desktop_work50 soak_cloud50
soak_desktop50 soak_ledger50 soak_transport50 test_activity50 test_annual50 test_basket50 test_batchquotes50 test_batchtrial50 test_board50 test_checkpool50 test_closeplan50
test_cloud50 test_contrast50 test_daily50 test_depth50 test_disclosure50 test_entries50 test_example50 test_picklesson50 test_expand50 test_feedback50 test_flow50
test_ideas50 test_impact50 test_initials50 test_ledger50 test_levels50 test_listings50 test_liveflow50 test_lots50 test_market50 test_modelprofile50 test_notice50
test_observations50 test_openquotes50 test_papermodel50 test_personal50 test_practice50
test_press50 test_preview50 test_proof50 test_ratings50 test_repeat50 test_report50 test_restart50 test_resume50 test_sector50
test_supplement50 test_thesis50 test_timeline50 test_trace50 test_tradeunits50 test_trial50 test_universe50
test_value50 test_viewport50 test_volume50 test_vwap50 test_widesweep50 test_wire50
""".split()
VIEWS50 = """
basket50 cloud50 dailysetup50 dossier50 entries50 ideas50 lesson50 picklesson50 portfolio50 return50 review50 timeline50 trace50 work50
""".split()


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
        for item in tar:
            path = Path(item.name)
            check(path.parts[:1] == ("StockRadar",) and ".." not in path.parts, item.name)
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
        ("usr/libexec/stockradar/signature45.py", "radar/signature45.py", 0o644),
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
    for name in (
        "main.py",
        "AGENTS.md",
        "docs/ROADMAP.md",
        "docs/plan-4.1.md",
        "docs/plan-4.5.md",
        "docs/plan-4.6.md",
        "docs/plan-4.6.1.md",
        "docs/plan-4.7.md",
        "docs/plan-4.7.1.md",
        "docs/plan-5.0.md",
        "docs/plan-6.0.md",
        "docs/plan-6.3.md",
        "docs/plan-6.6.md",
        "docs/architecture-7.0.md",
        "docs/plan-6.6.2.md",
        "docs/checks-6.6.2.md",
        "radar/signin662.py",
        "radar/subscription662.py",
        "radar/responses662.py",
        "radar/agent662.py",
        "radar/tools662.py",
        "ui/plan662.js",
        "ui/research662.js",
        "ui/research662.css",
        "docs/checks-6.0.md",
        "docs/checks-6.3.md",
        "docs/checks-6.6.md",
        "radar/clockcheck.py",
        "radar/errorlog.py",
        "tests/test_clockcheck.py",
        "tests/test_errorlog.py",
        "tests/desktop_clock606.py",
        "ui/menu.js",
        "ui/menu.css",
        "tests/desktop_menu61.py",
        "tests/desktop_firstlive61.py",
        "docs/validation-57.md",
        *(f"radar/{name}.py" for name in MODULES60),
        *(f"ui/{name}.js" for name in VIEWS60),
        *(f"ui/{name}.css" for name in STYLES60),
        *(f"tests/{name}.py" for name in TESTS60),
        "ui/cloud50.css",
        "ui/work50.css",
        *(f"radar/{name}.py" for name in MODULES50),
        *(f"tests/{name}.py" for name in TESTS50),
        *(f"ui/{name}.js" for name in VIEWS50),
        "ui/input471.js",
        "ui/home471.js",
        "ui/input471.css",
        "tests/test_input471.py",
        "tests/desktop_input471.py",
        "tests/input_performance471.py",
        "docs/quant47.md",
        "tests/soak_quant47.py",
        "radar/session47.py",
        "radar/learning47.py",
        "radar/ledger47.py",
        "radar/review47.py",
        "radar/replay47.py",
        "ui/quant47.css",
        "radar/opening461.py",
        "ui/opening461.js",
        "ui/opening461.css",
        "tests/test_opening461.py",
        "tests/desktop_opening461.py",
        "tests/opening_samples461.py",
        "docs/RELEASING.md",
        "docs/images/overview.png",
        "docs/images/assistant.png",
        "docs/images/tools.png",
        "tests/capture_showcase60.py",
        "docs/images/picker.png",
        "docs/images/ideas.png",
        "docs/images/review.png",
        "docs/images/scorecard.png",
        "docs/images/practice.png",
        "docs/images/week.png",
        "docs/images/curve.png",
        "packaging/publish.py",
        "packaging/check_tree.py",
        ".github/workflows/windows.yml",
        ".github/workflows/release.yml",
        "tests/windows_release46.py",
        "tests/test_update46.py",
        "tests/test_deb603.py",
        "tests/desktop_deb603.py",
        "radar/deb603.py",
        "tests/desktop_update46.py",
        "radar/update46.py",
        "radar/updater46.py",
        "ui/update46.js",
        "ui/update46.css",
        "docs/plan-windows-4.5.md",
        "docs/WINDOWS.md",
        "radar/host45.py",
        "radar/win45.py",
        "tests/test_windows45.py",
        "tests/windows_suite45.py",
        "tests/windows_payload45.py",
        "tests/migrate_windows45.py",
        "tests/file_permissions45.py",
        *(
            f"packaging/windows/{name}"
            for name in (
                "build.py",
                "distribute.py",
                "runtime.py",
                "launch.py",
                "wincheck.py",
                "launcher.c",
                "StockRadar.rc",
                "StockRadar.manifest",
                "system.txt",
                "setup.nsi",
                "lock.json",
                "README.txt",
                "NOTICE.txt",
            )
        ),
        "packaging/ci-linux.sh",
        ".github/workflows/ci.yml",
        "packaging/release.py",
        "packaging/StockRadar-release.pem",
        "radar/signature45.py",
        "tests/test_signature45.py",
        "tests/desktop_release45.py",
        "tests/sample44.py",
        "tests/test_reliability42.py",
        "tests/test_monitor43.py",
        "tests/test_quality44.py",
        "tests/desktop_quality44.py",
        "ui/quality44.js",
        "docs/TODO.md",
        "docs/USER-GUIDE.md",
        "packaging/licenses/SQLCipher.txt",
        "tests/test_safety41.py",
        "tests/desktop_tour41.py",
        "tests/desktop_gate41.py",
        "tests/desktop_switch41.py",
        "tests/test_switch41.py",
        "tests/package_flow41.py",
        "tests/package_workers41.py",
        "tests/desktop_kit.py",
        "tests/capture_guide41.py",
        "packaging/print-guide.py",
        "tests/scale41.py",
        "ui/manual41.css",
        "ui/studio.css",
        "ui/studio.js",
        *(f"radar/{page}.py" for page in PAGES + EXTRA),
        *(f"ui/{page}.js" for page in PAGES),
        *(f"tests/{kind}_{page}.py" for page in PAGES for kind in ("test", "desktop")),
        "docs/plan-3.2.md",
        *(
            f"{folder}/{prefix}{page}32.{ext}"
            for page in ("bars", "pool", "sim", "replay")
            for folder, prefix, ext in (
                ("radar", "", "py"),
                ("docs", "", "md"),
                ("tests", "test_", "py"),
            )
        ),
        *(f"ui/{page}32.{ext}" for page in ("ledger", "replay") for ext in ("js", "css")),
        *(f"docs/{page}-ui32.md" for page in ("ledger", "replay")),
        *(f"tests/desktop_{page}32.py" for page in ("ledger", "replay")),
        "docs/plan-3.1.md",
        *(f"ui/{page}31.{ext}" for page in ("calendar", "schedule") for ext in ("js", "css")),
        *(
            f"{folder}/{prefix}{page}31.{ext}"
            for page in ("calendar", "schedule", "range")
            for folder, prefix, ext in (
                ("radar", "", "py"),
                ("docs", "", "md"),
                ("tests", "test_", "py"),
                ("tests", "desktop_", "py"),
            )
        ),
        "docs/plan-3.0.md",
        "radar/quality30.py",
        "radar/refresh30.py",
        "radar/sim30.py",
        "radar/joint30.py",
        "radar/history30.py",
        "tests/test_joint30.py",
        "tests/test_history30.py",
        "tests/test_quality30.py",
        "tests/test_refresh30.py",
        *(f"ui/{page}30.{ext}" for page in ("history", "joint", "quality") for ext in ("js", "css")),
        *(f"tests/desktop_{page}30.py" for page in ("history", "joint", "quality")),
        *(f"docs/{page}30.md" for page in ("history", "joint", "quality", "refresh")),
        "docs/plan-2.8-2.9.md",
        "radar/flowfeeds28.py",
        "radar/statements28.py",
        "radar/parse29.py",
        "radar/news29.py",
        "radar/transport29.py",
        "radar/assistant29.py",
        "radar/reports29.py",
        "ui/ai29.js",
        "ui/ai29.css",
        "docs/reports29.md",
        "docs/assistant29.md",
        "tests/upgrade29.py",
        "tests/test_assistant29.py",
        "tests/test_reports29.py",
        "tests/test_release_assets.py",
        "tests/desktop_ai29.py",
        "radar/core.py",
        "radar/service27.py",
        "radar/archive25.py",
        "radar/history25.py",
        "radar/health25.py",
        "radar/indicators26.py",
        "radar/sim26.py",
        "radar/ladder27.py",
        "radar/alerts26.py",
        "ui/alerts26.js",
        "ui/alerts26.css",
        "docs/alerts26.md",
        "docs/history25.md",
        "docs/health25.md",
        "tests/test_health25.py",
        "tests/test_alerts26.py",
        "radar/service24.py",
        "tests/test_service24.py",
        *(
            f"{folder}/{prefix}{key}.{ext}"
            for key in (
                "rules21",
                "study22",
                "replay23",
                "stress24",
                "data25",
                "assets25",
                "formula26",
                "tester26",
                "cycle27",
                "funds28",
                "finance28",
                "events29",
                "language29",
                "model29",
            )
            for folder, prefix, ext in (
                ("radar", "", "py"),
                ("ui", "", "js"),
                ("ui", "", "css"),
                ("docs", "", "md"),
                ("tests", "test_", "py"),
                ("tests", "desktop_", "py"),
            )
        ),
        "radar/review20.py",
        "radar/brief20.py",
        "radar/service20.py",
        "radar/validation20.py",
        "radar/diary20.py",
        "radar/attribution20.py",
        "radar/local20.py",
        "ui/diary20.js",
        "ui/validation20.js",
        "ui/review20.js",
        "docs/review20.md",
        "ui/review20.css",
        "ui/diary20.css",
        "ui/validation20.css",
        "docs/brief20.md",
        "docs/local20.md",
        "docs/diary20.md",
        "docs/validation20.md",
        "tests/desktop20.py",
        "tests/desktop_diary20.py",
        "tests/desktop_validation20.py",
        "tests/test_review20.py",
        "tests/test_local20.py",
        "tests/test_diary20.py",
        "tests/test_brief20.py",
        "tests/test_validation20.py",
        "radar/plan19.py",
        "radar/risk19.py",
        "ui/plan19.js",
        "ui/plan19.css",
        "docs/plan19.md",
        "tests/desktop17.py",
        "tests/desktop18.py",
        "tests/desktop19.py",
        "radar/minute18.py",
        "radar/metric18.py",
        "radar/watch18.py",
        "radar/service18.py",
        "ui/minute18.js",
        "ui/minute18.css",
        "radar/center17.py",
        "radar/calendar17.py",
        "radar/service17.py",
        "radar/adjust17.py",
        "radar/sources17.py",
        "ui/center17.js",
        "ui/adjust17.js",
        "docs/center17.md",
        "radar/mood.py",
        "radar/panorama.py",
        "radar/services.py",
        "radar/quality.py",
        "radar/archive.py",
        "radar/trading.py",
        "radar/maintenance.py",
        "radar/crosscheck.py",
        "radar/sectors.py",
        "tests/verify_release.py",
        "tests/desktop14.py",
        "tests/desktop15.py",
        "docs/execution16.md",
        "docs/paper16.md",
        "docs/portfolio16.md",
        "docs/signals16.md",
        "radar/execution16.py",
        "radar/lab16.py",
        "radar/paper16.py",
        "radar/portfolio16.py",
        "radar/service16.py",
        "radar/signals16.py",
        "tests/desktop16.py",
        "tests/test_execution16.py",
        "tests/test_paper16.py",
        "tests/test_portfolio16.py",
        "tests/test_signals16.py",
        "ui/lab16.css",
        "ui/lab16.js",
        "ui/paper16.css",
        "ui/paper16.js",
        "ui/report16.css",
        "ui/report16.js",
        "tests/test_lab16.py",
        "docs/lab16.md",
        "tests/scale15.py",
        "docs/multi15.md",
        "radar/screen15.py",
        "radar/multi15.py",
        "radar/workbench15.py",
        "radar/factors15.py",
        "radar/history15.py",
        "radar/journal15.py",
        "radar/short15.py",
        "radar/swing15.py",
        "ui/picks15.js",
        "ui/workbench15.js",
        "ui/history15.js",
        "ui/journal15.js",
        "packaging/build-linux.sh",
        "docs/sectors.md",
        "docs/maintenance.md",
    ):
        check((source / name).is_file(), name)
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
    parser.add_argument("--smoke", action="store_true", help="离屏启动两份本机可信程序并检查模拟库")
    args = parser.parse_args()
    check_hashes(args.folder)
    with TemporaryDirectory() as directory:
        temp = Path(directory).resolve()
        apps = check_files(args.folder, temp)
        if args.smoke:
            for index, bundle in enumerate(apps):
                smoke(bundle, temp / f"home{index}")
