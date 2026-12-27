"""Cross-platform .srb exercise. Run each leg in its own OS with a fresh test directory."""

import argparse
import os
import secrets
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

if os.name != "nt":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from radar.app import migration_archive as portable41
from radar.app import vault as vault41
from radar.app.core import Core
from radar.base import channels as channels34
from radar.base import database as sql41
from radar.market import maintenance

SYMBOL = "600036"


def check(value, label):
    if not value:
        raise RuntimeError(label)


def profile(home, mode, note):
    home.mkdir(mode=0o700)
    (home / "mode").write_text(mode, encoding="ascii")
    core = Core(home)
    try:
        core.db.watch(SYMBOL, "自选", note)
    finally:
        core.db.close()
    channels34.write(home / channels34.PRIVATE, {"local": note})
    maintenance.create_backup(home, mode)
    password = secrets.token_urlsafe(28)
    vault41.transition(home, password, enable=True)
    sql41.activate(None)
    vault41.unlock(home, password)
    return password


def transfer(folder, leg, mode, token):
    with TemporaryDirectory(prefix="sr-") as work:
        home = Path(work) / "加密 资料"
        first = folder / f"Linux 导出 {mode}.srb"
        back = folder / f"Windows 返回 {mode}.srb"
        note = {"send": "来自 Linux", "exchange": "Windows 原有", "receive": "Linux 原有"}[leg]
        password = profile(home, mode, note)
        if leg != "send":
            src = first if leg == "exchange" else back
            try:
                portable41.restore(home, mode, src, token + "-wrong")
            except ValueError:
                pass
            else:
                raise AssertionError("不应接受错误口令")
            safety = portable41.restore(home, mode, src, token)
            check(safety.is_file(), "未创建恢复前的安全副本")
            check(channels34.read(home / channels34.PRIVATE) == {"local": note}, "本机设置被覆盖")
            core = Core(home)
            try:
                before = "来自 Linux" if leg == "exchange" else "来自 Windows"
                row = core.db.connection.execute("SELECT note FROM watch WHERE code=?", (SYMBOL,))
                check(row.fetchone()[0] == before, "自选备注不匹配")
                check(core.db.connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "损坏")
                if leg == "exchange":
                    core.db.watch(SYMBOL, "自选", "来自 Windows")
            finally:
                core.db.close()
        if leg != "receive":
            target = first if leg == "send" else back
            portable41.export(home, mode, target, token)
            check(b"SQLite format 3" not in target.read_bytes(), "明文载荷")
        vault41.transition(home, password, enable=False)
        check(len(maintenance.list_backups(home, mode)) >= 1, "备份未保留")
        print(sys.platform, mode, leg, "OK", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("leg", choices=("send", "exchange", "receive"))
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    check((os.name == "nt") == (args.leg == "exchange"), "请使用当前阶段对应的系统")
    if args.leg == "send":
        args.folder.mkdir(mode=0o700)
        (args.folder / "test-only").write_text(secrets.token_urlsafe(28), encoding="ascii")
    for mode in ("demo", "live"):
        try:
            transfer(
                args.folder, args.leg, mode, (args.folder / "test-only").read_text(encoding="ascii")
            )
        finally:
            sql41.activate(None)
