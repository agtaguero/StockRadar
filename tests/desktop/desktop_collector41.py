from unittest.mock import patch

from radar.app.core import Core
from radar.base import timing
from radar.market import data_center as center17
from tests.support.desktop_kit import run


def prepare(folder):
    c = Core(folder)
    c.switch("live")
    c.db.configure(dict(auto=False))
    c.db.watch("600036", "自选")
    db = c.db.connection
    with db:
        db.execute(
            "INSERT INTO collect41(target,code,kind,seq,tries,state,note) VALUES(?, '600036','bars',1,1,'missing','测试缺项')",
            (center17.latest(timing.now()),),
        )
    c.db.close()


with patch("radar.workers.monitor_worker.start"):
    run(
        "collector41",
        r"""
await open('collector41');check(visible().includes('已暂停'),'disabled by default');await shot('journal');
await act('filter','issues');check(visible().includes('测试缺项'),'issues');
check(!q('[data-submit=save]')&&!q('input[name=enabled]'),'one editor');
await click('[data-do=go][data-value*="schedule31"]');
await until(()=>q('#schedule31View:not([aria-busy]) #s31Editor'));
await click('#s31Enabled');await click('#s31Background');await click('[data-s31=scope][data-id=watch]');
await click('#s31Options');await click('#s31Minutes');await shot('settings');
check(q('[data-s31=save]').disabled&&visible().includes('确认联网'),'consent');
await click('#s31Consent');await click('[data-s31=save]');
await until(()=>q('#s31Note')?.innerText==='设置已保存');
await click('[data-s31=collector]');await ready('collector41');
check(visible().includes('补最近收盘'),'enable');await shot('enabled');
await act('retryday');await act('filter','pending');check(visible().includes('待获取'),'retry');
await act('pause');check(visible().includes('已暂停'),'stop');
RadarUI.navigate('schedule31');await until(()=>q('#schedule31View:not([aria-busy]) #s31Editor'));
check(!q('#s31Enabled').checked,'pause reflected in shared editor');
await click('[data-s31=collector]');await ready('collector41');
""",
        prepare=prepare,
    )
