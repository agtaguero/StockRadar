"""Run both packaged workers concurrently in a fresh, encrypted profile.

Offline by default. --sample requests the most recent close for a public symbol from a synthetic ledger.
No message delivery channel is present, and no user information is accessed.
"""

import argparse
import os
import secrets
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from radar.app import schedule_settings as updates63
from radar.app import vault as vault41
from radar.app.core import Core
from radar.base import channels as channels34
from radar.base import database as sql41
from radar.base import host as host45
from radar.base import monitor_state, timing
from radar.market import collection_settings
from radar.market import data_center as center17
from radar.market import refresh_schedule as schedule31
from radar.portfolio import account as account37
from radar.workers import collector as collector41
from radar.workers import monitor_worker as sentinel34
from tests.release.verify_release import DEBIAN, DEFAULT, check


def child(exe, home, flag):
    proc = subprocess.Popen(
        [exe, flag],
        env=dict(os.environ, HOME=str(home), STOCKRADAR_HOME=str(home), XDG_DATA_HOME=str(home)),
        stdin=subprocess.PIPE,
    )
    with proc.stdin as pipe:
        pipe.write(sql41.key())
    return proc


def switch_worker(exe, home):
    """Exercise both editor transitions against the encrypted, empty package profile."""
    core = Core(home)
    desk = collector41.Desk(SimpleNamespace(core=core, jobs={}))

    def apply(background, consent):
        state = collection_settings.preview(core, schedule31.settings(core.db))
        check(state["protected"], "未识别加密资料")
        request = dict(
            revision=state["revision"],
            selection=dict(state["selection"], enabled=True, background=background, time="18:42"),
            consent=consent,
        )
        updates63.save(desk, request)
        check(schedule31.settings(core.db)["enabled"] != background, "两种任务未正确切换")
        check(collection_settings.configured(home) == background, "独立任务配置不符")

    try:
        check(not collector41.pool(core, collector41.DEFAULT), "应当使用空范围离线检查")
        with patch.object(host45, "command", return_value=[str(exe)]):
            apply(True, True)
        proc = desk.proc
        check(proc is not None, "收盘更新未启动独立进程")
        until = time.monotonic() + 20
        while proc.poll() is None and time.monotonic() < until:
            state = channels34.read(home / collector41.HEART)
            if state.get("beat") and state["status"] != "已停止" and collector41.running(home):
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("切换到独立更新后未收到新心跳")
        apply(False, False)
        check(proc.wait(timeout=15) == 0 and not collector41.running(home), "切回窗口后未停止")
        check(schedule31.settings(core.db)["time"] == "18:42", "切换后丢失时间")
        check(channels34.read(home / collector41.HEART)["status"] == "已停止", "暂停未写入")
        print("统一更新设置 · 已验证加密库授权、进程启动、切回窗口和独立任务停止")
    finally:
        if desk.proc and desk.proc.poll() is None:
            desk.proc.terminate()
            desk.proc.wait(timeout=10)
        core.db.close()


def run(exe, home, sample, minutes=False):
    home.mkdir(mode=0o700)
    (home / "mode").write_text("live")
    core = Core(home)
    try:
        if sample:
            # The only source of the public code is an isolated synthetic opening balance.
            item = dict(side="opening", code="600036", date="2025-12-01", qty=100, price=10, fee=0)
            preview, stage = account37.preview(core, {}, [(1, item)], "合成期初")
            check(not preview["errors"], "合成账本预览")
            account37.commit(core, stage, dict(token=stage["token"], confirm=True, acceptUnknown=True))
            check(not sentinel34.resolve(core.db.connection, monitor_state.DEFAULT), "未授权的重点监测")
            check(not collector41.pool(core, collector41.DEFAULT), "未授权的独立积累")
    finally:
        core.db.close()
    vault41.transition(home, secrets.token_urlsafe(24), enable=True)
    now = timing.now()
    target = center17.latest(now)
    settings = dict(
        collector41.DEFAULT,
        enabled=True,
        ledger=sample,
        minutes=minutes,
        retry=False,
        manual=target,
        requested=str(now.date()),
    )
    channels34.write(home / collector41.CONFIG, settings)
    channels34.write(
        home / sentinel34.CONFIG, dict(monitor_state.DEFAULT, enabled=True, background=True, ledger=sample)
    )
    procs = []
    try:
        for module, flag in ((sentinel34, "--monitor"), (collector41, "--archive")):
            proc = child(exe, home, flag)
            procs.append((proc, module))
            until = time.monotonic() + 20
            while proc.poll() is None and time.monotonic() < until:
                if channels34.read(home / module.HEART).get("beat"):
                    break
                time.sleep(0.1)
            check(module.running(home), "服务未能启动 " + flag)
            check(channels34.read(home / module.HEART)["beat"], "未写入加密心跳")
            check(child(exe, home, flag).wait(timeout=15) == 2, "重复运行未阻止")
        check(
            channels34.read(home / sentinel34.HEART).get("codes", []) == (["600036"] if sample else []),
            "独立进程监测范围不符",
        )
        if sample:
            total = 6 if minutes else 5
            until = time.monotonic() + 180
            with closing(sql41.connect(home / "live.sqlite3")) as db:
                while time.monotonic() < until:
                    rows = db.execute(
                        "SELECT kind,state,tries,note FROM collect41 WHERE target=? AND code='600036' ORDER BY seq",
                        (target,),
                    ).fetchall()
                    if len(rows) == total and all(r[2] for r in rows):
                        break
                    check(all(p.poll() is None for p, _ in procs), "服务提前退出")
                    time.sleep(0.5)
                print(target, rows, flush=True)
                check(
                    db.execute("SELECT code FROM holdings43").fetchall() == [("600036",)], "加密账本持仓"
                )
                check(len(rows) == total and all(row[2] == 1 for row in rows), "任务未完成")
                check([r[1] for r in rows[:2]] == ["ok", "ok"], "公开报价或收盘日线未取得")
                if minutes:
                    check(rows[-1][:2] == ("minutes", "ok"), "公开分钟线不完整")
                    stamps = [
                        r[0][11:16]
                        for r in db.execute(
                            "SELECT stamp FROM minute25 WHERE code='600036' AND day=? ORDER BY stamp",
                            (target,),
                        )
                    ]
                    check(
                        len(stamps) in (238, 240) and stamps[0] == "09:31" and stamps[-1] == "15:00",
                        "分钟记录时间",
                    )
                    if len(stamps) == 238:
                        check(stamps[-2] == "14:57", "集合竞价之外的缺口")
                check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "完整性")
    finally:
        for proc, module in procs:
            channels34.write(home / module.CONFIG, module.DEFAULT)
        for proc, _ in procs:
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait(timeout=10)
        for proc, module in procs:
            check(proc.returncode == 0 and not module.running(home), "服务未停止")
            check(channels34.read(home / module.HEART)["status"] == "已停止", "停止状态未记录")
            check(b"600036" not in (home / module.HEART).read_bytes(), "心跳披露代码")
        try:
            if not sample:
                switch_worker(exe, home)
        finally:
            sql41.activate(None)
    print("Windows" if os.name == "nt" else "DEB", "· 加密库独立监测、积累、心跳、防重入和暂停通过")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=DEFAULT)
    parser.add_argument("--sample", action="store_true", help="联网积累 600036 的行情、日线、资金和财务")
    parser.add_argument("--minutes", action="store_true", help="配合 --sample 另行下载并检查分钟线")
    args = parser.parse_args()
    if args.minutes and not args.sample:
        parser.error("--minutes 需要明确启用 --sample")
    with tempfile.TemporaryDirectory(prefix="stockradar-workers-") as tmp:
        root = Path(tmp)
        subprocess.run(["dpkg-deb", "-x", args.folder / DEBIAN, root], check=True)
        run(root / "opt/stockradar/StockRadar", root / "profile", args.sample, args.minutes)
