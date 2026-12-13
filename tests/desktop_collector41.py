from unittest.mock import patch

from desktop_kit import run

from radar import center17, timing
from radar.core import Core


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


with patch("radar.sentinel34.start"):
    run(
        "collector41",
        r"""
await open('collector41');check(visible().includes('已暂停'),'disabled by default');await shot('journal');
await act('filter','issues');check(visible().includes('测试缺项'),'issues');
await act('tab','settings');enter('minutes',true);enter('enabled',true);enter('scope','watch');await shot('settings');
await submit('save');check(visible().includes('确认允许'),'consent');
enter('consent',true);await submit('save');check(visible().includes('补最近收盘'),'enable');await shot('enabled');
await act('retryday');await act('filter','pending');check(visible().includes('待获取'),'retry');
await act('pause');check(visible().includes('已暂停'),'stop');
await open('schedule31');await click('[data-s31=collector]');await ready('collector41');
""",
        prepare=prepare,
    )
