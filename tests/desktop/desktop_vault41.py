import json
import os
import tempfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from radar.app import diagnostics as safety41
from radar.app import native_dialogs as native41
from radar.base import database as sql41
from tests.support.desktop_kit import run


def prepare(path):
    from radar.app.core import Core

    c = Core(path)
    c.db.configure(dict(dailyBackup=False))
    c.db.close()


with tempfile.TemporaryDirectory() as h, ExitStack() as stack:
    base = Path(h)
    folder = base / "分盘"
    folder.mkdir()
    pack = base / "one.srb"
    log = base / "diagnostics.json"
    future = f"{int(safety41.VERSION.split('.')[0]) + 1}.0.0"
    if os.name == "nt":
        # Windows must reject Linux metadata, including the old unsigned
        # manifest used to test the Linux upgrade notice below.
        from tests.unit.test_windows45 import WindowsRelease

        release = WindowsRelease()
        stack.callback(release.doCleanups)
        release.version = future
        release.setUp()
        latest = release.manifest
    else:
        latest = base / "new.json"
        latest.write_text(
            json.dumps(dict(product="StockRadar", version=future, arch="amd64", sha256="a" * 64))
        )

    def save(parent, title, default, ext):
        return str(log if ext == ".json" else pack)

    def choose(parent, title, *a):
        return str(pack if "迁移" in title else latest), ""

    with (
        patch.object(native41, "answer", return_value="dummy-protection-411"),
        patch.object(native41, "confirm"),
        patch.object(native41, "file_name", side_effect=save),
        patch.object(native41.QFileDialog, "getOpenFileName", side_effect=choose),
        patch.object(native41.QFileDialog, "getExistingDirectory", return_value=str(folder)),
    ):
        run(
            "vault41",
            r"""
await open('vault41');check(visible().includes('未加密'),'default');await shot('default');
await act('protect41');check(visible().includes('已加密'),'encrypt '+visible().slice(0,120));await shot('protected');
enter('idle','30');await submit('idle');check(q('main [name=idle]').value==='30','idle');
await act('rotate41');await act('lock41');await delay(500);
await act('tab','backup');await act('directory41');check(visible().includes('分盘'),'dir');
await act('backupLocal');await until(()=>visible().includes('迁移包')&&visible().includes('.srb')&&!q('main [data-do=backupLocal]').disabled,'local copy');
await shot('backup');
await act('portable41');await act('restore41');await ready('vault41');check(visible().includes('安全副本'),'restored');
await act('forget41');await act('tab','check');await act('inspect41');check(visible().includes('文件摘要一致'),'inspect');
check(visible().includes('写入等待')&&visible().includes('200 毫秒'),'write metrics visible');
await act('logs41');await act('update41');check(visible().includes('有更高版本'),'update');await shot('checks');
await act('tab','layout');enter('home','cockpit35');enter('quick0','profile40');enter('finder','j');enter('compact',true);enter('prioritize',true);
await submit('layout');check(document.body.classList.contains('compact35')&&RadarUI.state().preferences35.finder==='j','preferences');
await shot('prefs');
document.body.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,key:'j',ctrlKey:true}));await until(()=>q('#find35'),'custom finder');
RadarUI.closeModal();document.body.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,key:'1',code:'Digit1',altKey:true}));await ready('profile40');
await open('vault41',{tab:'layout'});await act('reset');
check(RadarUI.state().preferences35.finder==='k'&&!document.body.classList.contains('compact35'),'reset');
await act('tab','guard');await act('unprotect41');check(visible().includes('未加密'),'unprotected');
""",
            prepare=prepare,
            timeout=100000,
        )
    assert not sql41.active()
    assert pack.exists() and log.is_file() and list(folder.glob("*.srb"))
    assert json.loads(log.read_text())["writeWait"]["calls"] > 0
    assert "dummy-protection" not in log.read_text() and "600036" not in log.read_text()
