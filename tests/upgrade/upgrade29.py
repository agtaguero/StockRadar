"""用历次已发布的可信源码生成演示库，逐表核验升级。默认离屏启动解包后的 DEB。

python -B -m tests.upgrade.upgrade29 --source    # 仅运行当前源码的 Core，无需桌面
python -B -m tests.upgrade.upgrade29             # 需要 dpkg-deb 和 Qt 离屏运行环境
"""

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event

ROOT = Path(__file__).resolve().parents[2]
TARGET = "7.0.0"
CST = timezone(timedelta(hours=8))
PREFS31 = dict(enabled=True, scope="positions", time="16:42", autoRetry=True)
# 运行历史代码前，同时核对原发布记录与随包清单。
BASELINES = {
    "4.1.0": "74039a2e5842b26d5f6d6bc7df1565140250fad5",
    "5.0.3": "e61739b174da05923c37565a9827ad2501e17202",
    "6.0.0": "fe23badd80e065ce4205383880132e8b6f084214",
    "6.0.2": "e1bfe47b1a88dd5bda4f4ad89112a9903b123916",
    "6.0.5": "8e7ae7a98a35eff73dbe20de08ed82ca0f9a853f",
    "6.0.6": "139e1f857694f05d4e52b977d3afef20d2f5ae96",
    "6.1.0": "d9c99273a18cc026655bed925d33acac80bfc631",
    "6.2.0": "33e096f00a3eb6e0f699b34fb65733e853697510",
    "6.3.0": "55ceb3207f195058318cdf4ef10c903b7d155b71",
    "6.6.0": "45e5deb91910df54f918b0e985a64bfaf7f2c9c9",
    "6.6.1": "7dd4fd11f2758361c0937fad4247fe39030d3403",
    "6.6.2": "688bd3a18d73cace715b4024b68a57e2416959bd",
}
SOURCES = {
    "6.6.2": "23000509f25ae43ed1603deff161908a607ab01531f9a3fea89550bdf1d19c74",
    "6.6.1": "a64012d3e85e8f94605ca3a7b5a4163b6ae21261729f5f35c2abc4f4f01ef86a",
    "6.6.0": "5fbda8991676ea2a81408766300b9b4d1cda1b37b0b180dc1a08a9b1f27ef6b4",
    "6.3.0": "881a4817e7fb2f47f048c7c4bf6f5d5f913de224b35a21c6575c43c8996b9be9",
    "6.2.0": "4f9c9bc7e514c1384c5f6f30c93805c6a70b8e92160b295ac3524ccbec08566e",
    "6.1.0": "9e1e294a12eee551b0a43e236d3f0be7d695e6264045b1c5fd28b6d0fd08ae88",
    "6.0.6": "cf18dcdb53e951dd62f8001653bd9a70cddf739074bf4a4e0cc4679b6a711abb",
    "6.0.5": "565128d3a7f91209e2b6c0c083471c734c448897913ee29478f54aeadcf24725",
    "6.0.2": "297eaaea699a47065ba1131161a2ab4cf8651d2c9999d0bef5fd2cab7084b2c0",
    "6.0.0": "84f432602631d81b85489b05a9d1e8e5e87266e104c9c5fa84ab5f5065fe13d6",
    "5.0.3": "0e9aad85a6460a08244633440cd31dc75d773852f6327b1cbc326cbee93d0d43",
    "4.7.1": "a169c46222e00949ee0dee85c64dc59e0aafb8baf60d98427381f75b4396fa58",
    "4.7.0": "2fe37a78ffc34360e117d5f9aca7c633e8f85ed01d14671637992ad4c26fc681",
    "4.6.1": "0e088a1fef725df98380e1dff87242fd7321365026e77e31121333f08ab3a3ff",
    "4.6.0": "375a847a83f9dcefd2f0ae42ce75f604afff69c324b7c18ffd6418b4e4a4fd14",
    "4.5.1": "a6cced3b6d2e1253739a7821167ecff4e688c8de93c0f2e43c79adb7d163c554",
    "4.5.0": "6a415f57aaf322464cda33e4ac2b2031f30707a4e0391b45e015872799339669",
    "4.1.0": "ecd58e11c9952de7df5b403441c3d2082c2a8370d075bfe25992ed3360c02b0b",
    "3.2.0": "1a43b7b46be7f7e3330dfd2fb8efbab50e174cf11c2ff38b464d9a7f2609550a",
    "3.1.0": "a3892e3e5336c4b3ca2fe5b05103c2d2a86909604c2544c9bf64d37c718d1cf8",
    "3.0.0": "2483f259a93b4a6a0445f2a499418e33d4e5cf40c7e22879e0471669904961f2",
    "2.9.0": "ffa6f98d26924dd14228b61fcf2b0e8d2c155451c12303b5cc2bd5cef68db210",
    "1.6.0": "da346705f5b643a9c428d217a651c08185d8079a0d32776091efd1758fc2ee87",
    "1.6.1": "2c0df2bdbbb65e404ae1089726faaa88503959d1ff4ba2eeec24b38adc201874",
    "1.9.0": "f5cf61afe982c1174b055d416c8e118db169242623cf6ad439f7bb96947bcd63",
    "2.0.0": "429e3c7ef70446d90c8232b881d43878dd6d5a09f7599be491d739c87a1d523f",
    "2.4.0": "19dcd60af1b7cee3ade794d737a1ac4a0d3a5fcdbe9b71dfd1d6c1905f18ee5c",
    "2.7.0": "87e8b7630482a39007dfd3b77358b5df38500e537e31a34fccd56917a50364fa",
}
REQUIRED = {
    (5, 0): "experiments50 evidence50 closes50 observations50 followed50",
    (4, 1): "batches37 fills37",
    (3, 2): "bars32 replay32_runs replay32_rows",
    (3, 1): "schedule31",
    (3, 0): "refresh30_runs refresh30_items history30 joint30_runs joint30_evidence",
    (1, 6): """quotes bars watch positions settings rules alerts records lifecycle_subscriptions
               reports archive_days archive_members archive_signals lab16_runs lab16_results
               paper16_accounts paper16_orders paper16_trades paper16_daily""",
    (1, 9): "watch18_subscriptions plans19",
    (2, 0): "diary20_manual reviews20 validation20_runs",
    (2, 4): "recipes21 study22_runs replay23_runs",
    (2, 9): "funds28 finance28 events29 model_settings29 research29",
    (2, 7): "minute25 states25 assets25 formulas26 alert_rules26 tester26_runs",
}


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify(path, expected=None):
    actual = digest(path)
    lines = (path.parent / "SHA256SUMS").read_text().splitlines()
    check(
        f"{actual}  {path.name}" in lines and (expected is None or actual == expected),
        f"SHA256 校验失败 {path}",
    )


def unpack(releases, version, folder, baseline=False):
    if baseline:
        # CI has the pinned Git tree. Local release checks use the immutable published archives.
        folder.mkdir(parents=True)
        path = folder / "prior.tar.gz"
        check(
            version in BASELINES
            and subprocess.check_output(
                ["git", "rev-parse", "v" + version + "^{commit}"], cwd=ROOT, text=True
            ).strip()
            == BASELINES[version],
            "基线标签不符",
        )
        subprocess.run(
            [
                "git",
                "archive",
                "--format=tar.gz",
                "--prefix=StockRadar/",
                "--output",
                path,
                BASELINES[version],
            ],
            cwd=ROOT,
            check=True,
        )
    else:
        path = releases / version / f"StockRadar-{version}-source.tar.gz"
        verify(path, SOURCES[version])
    with tarfile.open(path, "r:gz") as archive:
        for item in archive:
            parts = Path(item.name).parts
            check(parts[:1] == ("StockRadar",) and ".." not in parts, item.name)
            check(item.isdir() or item.isfile(), item.name)
        archive.extractall(folder, filter="data")
    return folder / "StockRadar"


def seed(core, version):
    """只在历史版本的隔离子进程内导入对应模块，所有数据通过该版接口写入。"""
    from radar import demo, lab16, paper16

    db = core.db.connection
    core.mutate("settings", dict(interval=60, dailyBackup=True, auto=False))
    core.db.watch("600519", "等待回调", "升级验证")
    core.db.position("600519", 210.4, 1100)
    core.mutate("subscribe", dict(code="600276", style="短线", closeOnly=True))
    scan = dict(date=demo.AS_OF[:10], status="complete", listed=True, total=2, scored=2)
    check(core.publish(scan, {"600519", "600276"}), "旧版扫描归档失败")

    def paper(op, **params):
        return paper16.request(db, "demo", op, params)

    paper("openPaper16", name="升级验证账户", capital=150000)
    paper("orderPaper16", account=1, side="buy", code="000001", qty=200)
    paper("stepPaper16", account=1, days=1)
    paper("orderPaper16", account=1, side="sell", code="000001", qty=100)

    def compute(module, params):
        return module.compute(core.home / "demo.sqlite3", params, Event(), lambda message: None)

    custom = dict(pool="custom", codes=["000001"])
    options = dict(lab16.options(core)["defaults"], strategies=["放量突破"], **custom)
    params = lab16.parameters(core, options)
    lab16.save(db, params, compute(lab16, params))
    if version >= (1, 9):
        from radar import plan19, watch18

        watch18.save(core, dict(code="600519", strategy="放量突破", closeOnly=True))
        plan = plan19.request(core, "draft19", dict(code="600519"))["plan"]
        plan19.request(core, "savePlan19", dict(plan=plan))
    if version >= (2, 0):
        from radar import brief20, diary20, review20, validation20

        entry = dict(
            code="000001",
            name="平安银行",
            qty=100,
            buyPrice=10,
            sellPrice=11,
            buyDate="2025-12-01",
            sellDate="2025-12-03",
            buyFees=5,
            sellFees=5.50,
            strategy="放量突破",
            note="存档检验",
        )
        diary20.request(core, "saveDiary20", dict(entry=entry))
        review = review20.stocks(core, [brief20.stock(core, "600519")])
        review20.save(db, review20.annotated(review, "升级前存档"))
        params = validation20.prepare(core, options)
        validation20.save(db, params, compute(validation20, params))
    if version >= (2, 4):
        from radar import replay23, rules21, study22

        defaults = study22.options(core)["defaults"]
        rules21.request(core, "saveRule21", dict(rule=defaults["rule"]))
        params = study22.prepare(core, dict(defaults, **custom))
        study22.save(db, params, compute(study22, params))
        replay23.request(core, "replayStart", dict(code="600519", days=5, cash=100000))
    if version >= (2, 7):
        from radar import alerts26, archive25, assets25, formula26, minute18, sim26, tester26

        assets25.request(core, "assetAdd25", dict(code="510300"))
        archive25.change_state(core, dict(code="600519", day="2001-08-27", kind="上市", source="演示"))
        archive25.record_minutes(core, [minute18.fetch("600519", {}, [], "demo")])
        rule = dict(formula26.TEMPLATES[0], name="升级验证策略")
        formula26.request(core, "saveFormula26", dict(rule=rule))
        alerts26.request(core, "addAlert26", dict(code="600276", rule=rule, side="buy"))
        defaults = tester26.options(core)["defaults"]
        params = tester26.prepare(
            core, dict(defaults, strategy=rule, grid=[dict(key="takeProfit", values=[3, 7])])
        )
        tester26.save(db, params, compute(sim26, params))
    if version >= (2, 9):
        from types import SimpleNamespace

        from radar import assistant29, events29, finance28, funds28, model29, reports29

        financials = [r for r in finance28._samples() if r["code"] == "600519"]
        finance28._save(db, financials)
        funds28._save(db, funds28._sample("stock", "600519")[:5], False)
        events29.request(core, "eventSave29", dict(title="模拟资料留存测试", code="600519"))
        b = SimpleNamespace(core=core, jobs={})
        models = model29.Desk(b)
        b.plus = SimpleNamespace(desks={model29: models})
        models.request("saveModel29", dict(provider="ollama", model="demo:8b", enabled=False))
        assistant = assistant29.Desk(b)
        assistant.report = dict(
            reports29.build(core, dict(kind="stock", code="600519")),
            mode="demo",
            code="600519",
            created="2025-12-17 15:05:00",
        )
        assistant.request("saveResearch29", {})
    if version >= (3, 0):
        from radar import center17, joint30, refresh30, sim30

        # 保留旧版日线自动维护的选择，核对新版归档不会继承该开关。
        center17.write(db, "auto17", True)
        report = next(r for r in financials if r["kind"] == "report")
        finance28._save(db, [dict(report, roe=report["roe"] + 1)])

        # 用旧版更新入口模拟中途停止的批次。空任务调度器不启动网络线程或打开联网库。
        updater = SimpleNamespace(mode="live", db=core.db, home=core.home)
        bridge = SimpleNamespace(core=updater, jobs={}, hub=SimpleNamespace(run=lambda *_: None))
        desk = refresh30.Desk(bridge)
        desk.request("refresh30", dict(scope="positions"))
        desk.detach()

        options = dict(joint30.options(core)["defaults"], pool="custom", codes=["600519"], capital=1e6)
        params = joint30.prepare(core, options)
        joint30.save(db, params, compute(sim30, params))
    if version >= (3, 1):
        from unittest.mock import Mock, patch

        from radar import schedule31, timing

        # 借用同一演示库，模拟已授权的定时批次启动失败。保留提醒及待重试时刻。
        clock = datetime.fromisoformat("2025-12-17 16:42:00")
        bridge.send = Mock()
        bridge.hub.run = Mock(side_effect=RuntimeError("离线演练"))
        with patch.object(timing, "now", return_value=clock):
            desk.request("saveSchedule31", PREFS31)
            desk.poll(clock)
        check(schedule31.alert(db, 2), "未生成旧版自动维护提醒")
    if version >= (3, 2):
        from radar import replay32, sim32

        form = replay32.options(core, {"start": "2025-12-09"})["defaults"]
        params = replay32.prepare(core, form)
        result = sim32.compute(core.home / "demo.sqlite3", params)
        replay32.save(db, params, replay32.archive(params, result))
    if version >= (4, 1):
        from radar import account37

        ledger = account37.Desk(SimpleNamespace(core=core))
        preview = ledger.request("sample37", {})
        ledger.request("commit37", dict(confirm=True, token=preview["token"]))
        check(account37.codes(db) == {"002463"}, "原账本未清仓样例不符")
    if version >= (5, 0):
        from radar import audit50, daily50, example50

        # Use the prior app's offline five-day case. No live account, network,
        # authorization, or test credential is necessary to seed an old book.
        ledger, _ = example50._build()
        audit50.save(db, ledger)
        # A normal 5.x desktop already ran its first demo close. Core alone
        # creates the tables but does not attach work50. Generate the report
        # with the historical release so the original hashes cover real rows.
        report, prices, extra = daily50.calculate(
            core.home / "demo.sqlite3",
            {},
            core.config,
            datetime.fromisoformat(demo.AS_OF),
            True,
            False,
            Event(),
            lambda _: None,
        )
        details = dict(trail=extra["trail"], archive59=extra["archive59"]) if version >= (6, 0) else {}
        saved, _ = daily50.record(db, report, prices, **details)
        check(saved["demo"] and saved["revision"] == 1, "旧版演示复盘未保存")
        if version >= (6, 0):
            from radar import strategy54

            spec = strategy54.build()
            first = strategy54.save(db, spec)
            strategy54.save(db, dict(spec, name="升级样本第二版"), first["id"])


def use_core(version, prepare):
    sys.path.insert(0, str(Path.cwd()))
    import radar

    check(Path(radar.__file__).resolve().parent == Path.cwd() / "radar", "未加载指定版本")
    # Seeding runs in the unpacked historical release. Verification uses this release.
    if prepare:
        from radar.core import Core

        from radar import maintenance
    else:
        from radar.app.core import Core
        from radar.backtest import daily as lab16

    home = Path(os.environ["STOCKRADAR_HOME"])
    check(prepare == (not (home / "demo.sqlite3").exists()), "测试库状态异常")
    core = Core(home)
    try:
        check(core.mode == "demo", "应使用演示库")
        if prepare:
            seed(core, version)
        state = core.state(record=True)
        check(state["records"] and state["subscriptions"], "未加载历史记录或订阅")
        if prepare:
            maintenance.create_backup(home, "demo")
        else:
            from radar.market import bar_versions as bars32
            from radar.market import refresh_schedule as schedule31
            from radar.market import universe_versions as pool32

            db = core.db.connection
            pool = pool32.request(core, "pool32", dict(day="2025-12-15", pool="watch"))
            if version >= (3, 2):
                from radar.backtest import historical_universe as replay32

                old = replay32.report(db, 1)
                check(
                    old["params"]["version"] == ("sr-4.1" if version >= (4, 1) else "sr-3.2"),
                    "旧版历史池参数被改写",
                )
                same = replay32.page(
                    db, dict(id=1, day="2025-12-10", code="600519", filter="signalChanged")
                )
                check(len(same["rows"]) == 1 and same["rows"][0]["version"] == 1, "旧版逐日依据未保留")
            bars = bars32.request(core, "bars32", dict(day="2025-12-10", code="600519"))
            check(pool["source"] == "合成演示" and len(pool["versions"]) == 2, "演示股票池版本异常")
            check(
                bars["total"] == 2 and [v["source"] for v in bars["rows"]] == ["合成演示"] * 2,
                "演示日线修订未与升级基线隔离",
            )
            prefs = schedule31.settings(db)
            if version >= (3, 1):
                check(prefs == PREFS31, "自动维护设置有变")
                check(schedule31.alert_count(db) == 1 and schedule31.alert(db, 2), "未读提醒有变")
            else:
                check(
                    prefs["enabled"] is False and prefs["autoRetry"] is False,
                    "升级后自动归档或重试已开启",
                )
            lab16.report(db, 1)
            if version >= (2, 0):
                from radar.backtest import validation as validation20

                validation20.report(db, 1)
            if version >= (2, 4):
                from radar.backtest import event_study as study22

                study22.report(db, 1)
            if version >= (2, 7):
                from radar.backtest import strategy_grid as tester26
                from radar.market import minute_archive as archive25
                from radar.strategy import strategy_alerts as alerts26

                panel = alerts26.panel(core)
                check(panel["rows"] and panel["rules"], "无法读取策略或提醒")
                check(archive25.minutes(core, dict(code="600519"))["count"] == 240, "无法读取分钟归档")
                tester26.report(db, 1)
            if version >= (3, 0):
                from radar.backtest import joint as joint30
                from radar.market import data_center as center17
                from radar.market import watchlist_refresh as refresh30

                check(center17.read(db, "auto17") is True, "旧版日线维护开关有变")
                _, run = refresh30._history(db, 1)
                check(run["state"] == "stopped" and run["skipped"] == len(run["items"]), "更新记录异常")
                result = joint30.report(db, 1)
                check(result["run"]["trades"], "旧版联合回测缺少成交")
                page = joint30.page(db, dict(id=1, filter="all", code="600519"))
                check(page["rows"] and page["total"] == result["coverage"]["total"], "联合回测证据异常")
    finally:
        core.db.close()


def environment(home):
    return dict(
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


def run_core(source, home, version, prepare):
    entry = "radar/core.py" if prepare else "radar/app/core.py"
    check((source / entry).is_file(), source)
    program = f"import runpy, sys; runpy.run_path(sys.argv[1])['use_core']({version!r}, {prepare!r})"
    subprocess.run(
        [sys.executable, "-I", "-B", "-c", program, Path(__file__).resolve()],
        env=environment(home),
        cwd=source,
        check=True,
        timeout=90,
    )


def snapshot(path):
    """核对完整性与外键。逐表摘要包含列名、类型可区分的行值、重复行及二进制报告。"""
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], f"完整性检查失败 {path}")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), f"外键检查失败 {path}")
        tables = db.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT GLOB 'sqlite_*'"
        )
        result = {}
        for (name,) in tables:
            cursor = db.execute('SELECT * FROM "' + name.replace('"', '""') + '"')
            columns = tuple(item[0] for item in cursor.description)
            rows = sorted(cursor, key=repr)
            result[name] = len(rows), hashlib.sha256(repr((columns, rows)).encode()).hexdigest()
        return result


def launch(exe, home):
    # init() 完成演示库快照后才启动每日备份。2.7 的库已经包含大部分表，单看表名不足以证明已启动。
    backups = home / "backups/demo"
    check(not list(backups.glob("demo-daily-*.sqlite3")), "不应预先存在每日备份")
    daily = None
    with (home / "startup.log").open("w+") as log:
        proc = subprocess.Popen(
            [exe], cwd=home, env=environment(home), stdout=log, stderr=subprocess.STDOUT
        )
        try:
            deadline = time.monotonic() + 30
            while proc.poll() is None and time.monotonic() < deadline:
                daily = next(backups.glob("demo-daily-*.sqlite3"), None)
                if daily:
                    time.sleep(0.5)
                    break
                time.sleep(0.1)
            ready = proc.poll() is None and daily is not None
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
        ready and "Traceback" not in output and "Uncaught" not in output,
        f"离屏启动失败\n{output[-2000:]}",
    )
    return daily


def check_archives(database, version, before, after, started, ended):
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        if version >= (5, 0):
            check(after["closes50"][0] == 1, "旧版收盘复盘丢失或被重复生成")
            if version >= (6, 0):
                check(all(after[t][0] > 0 for t in ("shortlist58", "day59")), "选股与个人复盘依据丢失")
                check(after["strategy54"][0] == 2, "自定义策略版本丢失")
            else:
                check(
                    all(after[t][0] == 0 for t in ("shortlist58", "day59")),
                    "不得追补历史版本没有记录的选股和个人复盘依据",
                )
            status, raw = db.execute("SELECT status,body FROM experiments50").fetchone()
            ledger = json.loads(raw)
            check(status == "finished" and len(ledger["daily"]) == 5, "五日实验未完整保留")
            check(ledger["weekly"] and len(ledger["book"]["trades"]) == 4, "周报或成交不完整")
            check(all(t["evidence"] for t in ledger["book"]["trades"]), "云端模拟成交依据丢失")
        pref = db.execute("SELECT value FROM prefs17 WHERE key='schedule31'").fetchone()
        if version >= (3, 1):
            check(pref and json.loads(pref[0]) == PREFS31, "自动维护偏好未保留")
            alerts = db.execute("""SELECT day, run, attempt, state, allow_retry, retry_at FROM schedule31
                JOIN refresh30_runs ON id=run WHERE issue=1 AND dismissed=0""").fetchall()
            check(
                alerts == [("2025-12-17", 2, "auto", "failed", 1, "2025-12-17 17:12:00")],
                "自动维护提醒或重试时刻有变",
            )
        else:
            check(pref is None, "升级不应写入自动归档偏好")
            check(after["schedule31"][0] == 0, "升级意外产生自动归档任务")
        if version >= (3, 0):
            revisions = db.execute("""SELECT COUNT(*) FROM history30 a JOIN history30 b
                USING(code,kind,period,reason) WHERE a.code='600519' AND a.kind='report'
                AND a.version=1 AND b.version=2 AND a.data<>b.data""").fetchone()[0]
            check(revisions == 1, "缺少同一报告期的原始版本和修订版")

        if version >= (3, 2):
            for table in ("bars32", "pool32", "replay32_runs", "replay32_rows"):
                check(after[table] == before[table], f"原有版本或历史报告发生变化 {table}")
            return
        # 历史演示样本按需生成。更早的库只在升级期间建立日线基线。
        count = db.execute(
            """SELECT COUNT(*) FROM bars b JOIN bars32 v ON v.code=b.code AND v.day=b.date
               WHERE b.finalized=1 AND v.version=1 AND v.kind='baseline' AND v.close=b.close
               AND v.data=b.data AND trim(v.source)<>'' AND v.seen BETWEEN ? AND ?""",
            (started, ended),
        ).fetchone()[0]
        check(count == after["bars32"][0] == before["bars"][0], f"升级日线基线异常，仅匹配 {count} 根")
        for table in ("pool32", "replay32_runs", "replay32_rows"):
            check(after[table][0] == 0, f"升级不应填充 {table}")


def upgrade(args, release, folder, exe):
    version = tuple(map(int, release.split(".")))
    source = unpack(args.releases, release, folder, args.baseline)
    if release in {"6.6.0", "6.6.1", "6.6.2"} and exe is None and args.source.resolve() == ROOT:
        from tests.upgrade.upgrade_cloud66 import check_restarts

        # 6.6.0 and 6.6.1 predate the restart fixture. Only load the two test
        # helpers from a verified 6.6.2 tree, never its application modules.
        fixtures = (
            source
            if release == "6.6.2"
            else unpack(args.releases, "6.6.2", folder / "fixtures", args.baseline)
        )
        check_restarts(folder, source, release, ROOT, TARGET, environment, fixtures / "tests")
        if release == "6.6.2":
            from tests.upgrade.behavior_parity import check_behavior
            from tests.upgrade.lot_recovery import check_lot_upgrade

            check_behavior(folder, source, ROOT, environment)
            check_lot_upgrade(folder, source, ROOT, environment)
    home = folder / "home"
    (home / "runtime").mkdir(mode=0o700, parents=True)
    run_core(source, home, version, True)
    database = home / "demo.sqlite3"
    before = snapshot(database)
    required = {table for v, names in REQUIRED.items() if version >= v for table in names.split()}
    empty = sorted(k for k in required if k not in before or not before[k][0])
    check(not empty, f"{release} 演示库缺少非空样例 {empty}")
    check(before["bars"][0] == 8320, "演示日线数异常")
    if version >= (2, 7):
        check(before["minute25"][0] == 240, "演示分钟数异常")
    if version >= (3, 0):
        check(
            before["history30"][0] == before["finance28"][0] + before["funds28"][0] + 1,
            "旧版档案应包含原始版本和一次财报修订",
        )
    check(before["paper16_orders"][0] == 2, "模拟订单数异常")
    (manual,) = (home / "backups/demo").glob("demo-manual-*.sqlite3")
    original = digest(manual)
    started = datetime.now(CST).replace(tzinfo=None).isoformat(" ", timespec="microseconds")
    if exe:
        daily = launch(exe, home)
    else:
        run_core(args.source, home, version, False)
    ended = datetime.now(CST).replace(tzinfo=None).isoformat(" ", timespec="microseconds")
    after = snapshot(database)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        held = db.execute("SELECT code FROM holdings43 ORDER BY code").fetchall()
        check(held == ([("002463",)] if version >= (4, 1) else []), "旧账本的未清仓代码迁移错误")
    check(
        not any((home / cfg).exists() for cfg in (".focus34.json", ".collector41.json")),
        "不得自动开启监测或积累",
    )
    if version >= (2, 9):
        check(
            after.get("history30", (0,))[0] >= before["funds28"][0] + before["finance28"][0],
            "升级后历史档案缺少原始快照",
        )
    if exe:
        check(
            after["closes50"][0] == 1 and after["observations50"][0] > 0 and after["followed50"][0] > 0,
            "首次演示复盘、收盘观察或候选跟踪未入库",
        )
        backup = snapshot(daily)
        delta = sorted(k for k in backup.keys() | after.keys() if after.get(k) != backup.get(k))
        check(not delta, f"新版每日备份与升级后的数据库不符 {delta}")
    else:
        run_core(args.source, home, version, False)
        check(snapshot(database) == after, f"{release} 升级后重启改变了数据库内容")
    changed = sorted(k for k, value in before.items() if after.get(k) != value)
    check(not changed, f"{release} 升级后原表丢失或内容有变 {changed}")
    tables = {table for names in REQUIRED.values() for table in names.split()}
    extra = set(
        "price_ids43 conflicts42 peak_days42 adjustments42 holdings43 delivery43 qday44 qcode44 qsource44 pool32 rights33 focuslog34 pushed34 pref35 change35 note35 forward36 batches37 fills37 locks37 notices38 check38 reminded38 runs39 facts41 collect41 simulations47 experiments50 evidence50 scores50 closes50 market50 contrast50 observations50 followed50 paper_model50".split()
    )
    extra.update(
        "market52 strategy54 runs54 follows54 experiments55 contests56 runs57 shortlist58 scenarios59 frames59 drills59 day59".split()
    )
    missing = (tables | extra) - after.keys()
    check(not missing, f"{release} 升级后缺表 {sorted(missing)}")
    check_archives(database, version, before, after, started, ended)
    check(original == digest(manual), "升级前的手动备份已变动")
    check(
        (home / "mode").read_text().strip() == "demo" and not (home / "live.sqlite3").exists(),
        "演示库隔离失败",
    )
    target = TARGET if exe else "当前源码"
    print(
        f"{release} → {target} · {len(before)} 张原表摘要一致（{sum(n > 0 for n, _ in before.values())} 张非空）"
        f" · 升级日线基线 {after['bars32'][0]} · 分钟 {before.get('minute25', (0,))[0]}"
        f" · 档案 {after['history30'][0]} · 自动维护提醒 {after['schedule31'][0]}"
        f" · 成交 {before['paper16_trades'][0]} · 订单 {before['paper16_orders'][0]} · 账本持仓 {len(held)}"
        " · 完整性、外键及备份核验通过",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--releases", type=Path, default=ROOT.parent / "releases", help="可信发布目录")
    parser.add_argument("--deb-dir", type=Path, help="带 SHA256SUMS 的目标 DEB 所在目录")
    parser.add_argument(
        "--source", type=Path, nargs="?", const=ROOT, help="改用当前源码或指定的源码目录"
    )
    parser.add_argument(
        "--baseline", action="store_true", help="用固定提交的已发布 Git 标签逐一核对资料升级"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="stockradar-upgrade-") as temp:
        root = Path(temp).resolve()
        exe = None
        if args.source is None:
            deb = (args.deb_dir or args.releases / TARGET) / f"stockradar_{TARGET}_amd64.deb"
            verify(deb)
            version = subprocess.check_output(["dpkg-deb", "-f", deb, "Version"], text=True).strip()
            check(version == TARGET, f"DEB 版本异常 {version}")
            subprocess.run(["dpkg-deb", "-x", deb, root / "debian"], check=True)
            exe = root / "debian/opt/stockradar/StockRadar"
        print(f"升级目标 {exe or args.source}", flush=True)
        for release in BASELINES if args.baseline else SOURCES:
            upgrade(args, release, root / release, exe)


if __name__ == "__main__":
    main()
