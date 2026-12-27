"""Multi-week comparison, copying a plan without credentials or authority, and navigation."""

from contextlib import ExitStack
from datetime import datetime
from unittest.mock import patch

from radar.ai import audit as audit50
from radar.ai import transport as transport29
from radar.app import core, web_bridge
from radar.base import timing
from radar.market import data_center as center17
from radar.market import quotes as feeds
from tests.support.desktop_kit import Core, run
from tests.unit.test_repeat50 import simulate

NOW = datetime(2026, 12, 14, 10, 12, 20)


def prepare(path):
    c = Core(path)
    try:
        c.switch("live")
        c.db.configure({"auto": False, "dailyBackup": False})
        db = c.db.connection
        center17.write(db, "review50", dict(enabled=False, network=False))
        audit50.setup(db)
        cfg = dict(capital=123000, maxPct=40, requests=42, strictCoverage=1)
        for i in range(12):
            plan = simulate("2026-03-02", config=cfg, early=i > 0)
            audit50.save(db, plan)
        audit50.save(db, simulate("2026-03-09", config=cfg, wait=True))
        audit50.save(db, simulate("2026-03-16", config=cfg))
        audit50.save(db, simulate("2026-03-23", config=cfg, early=True))
        audit50.save(db, simulate("2026-03-30", config=cfg))
    finally:
        c.db.close()


with ExitStack() as stack:
    for module in (web_bridge, core, feeds, timing):
        stack.enter_context(patch.object(module, "now", return_value=NOW))
    network = stack.enter_context(patch.object(feeds, "get_text", side_effect=AssertionError("network")))
    answer = stack.enter_context(
        patch.object(transport29, "chat", side_effect=AssertionError("cloud call"))
    )
    run(
        "repeat50",
        r"""
await open('cloud50');
const state=()=>RadarUI.call('cloud50');
const prior=await state();
check(prior.history.total===16&&prior.session.id===16,'archive');
await act('study');
check(visible().includes('同组 16 轮，其中 4 轮纳入')&&visible().includes('提前结束'),'complete, excluded');
check(visible().includes('3')&&visible().includes('跑赢沪深 300')&&visible().includes('每日覆盖'),'metrics');
check(!q('#c50-body').innerText.includes('paper.invalid'),'no endpoint on panel');
await shot('study');
await act('round','15');
const dates=q('.c50-days');
check(dates.querySelector('.current')?.innerText.includes('03-23')&&dates.innerText.includes('提前结束'),'archived stop date');
check((dates.innerText.match(/未进行/g)||[]).length===4&&!dates.innerText.includes('待开市'),'closed plans never wait');
await act('study');
q('#c50-body [data-do=reuse]').dispatchEvent(new KeyboardEvent('keydown',{key:'F1',bubbles:true}));
await until(()=>q('.help41 article h2')?.innerText.includes('同方案对照'),'same plan chapter');
await click('.help41 .guide-tools [data-a=close]');
await act('paginate','study|1');
check(q('#c50-body [data-do=round][data-value="1"]'),'last page');
await act('round','1');
check((await RadarUI.call('cloud50',{id:1})).session.id===1,'selected');
await act('archives');
await act('study');
await act('returnHistory');check(visible().includes('按独立实验比较'),'back to history');
await act('reuse');
check(visible().includes('已带入第 1 轮')&&visible().includes('原方案不同'),'changed service');
check(q('[name=full]').checked&&q('[name=capital]').value==='123000','next complete session, copied amount');
check(q('[name=maxPct]').value==='40'&&q('[name=requests]').value==='42'&&q('[name=strictCoverage]').checked,'limits');
check(!q('[name=costs]')&&q('main [type=submit]').disabled,'no implicit authorization');
await shot('copied');
enter('capital','210000');
await click('main [data-do=go][data-value*=model29]');
await until(()=>q('[data-m29=back]'));
await click('[data-m29=back]');await ready('cloud50');
check(q('[name=capital]')?.value==='210000'&&visible().includes('已带入第 1 轮'),'preserved new draft over previous archived plans');
await act('defaults');
check(q('[name=capital]').value==='100000'&&!q('[name=full]').checked&&!q('[name=strictCoverage]').checked,'default form');
const after=await state();
check(!after.active&&!after.authorized&&after.history.total===16,'never started');
""",
        prepare=prepare,
        configure=lambda win: win.updater.timer.stop(),
    )
    network.assert_not_called()
    answer.assert_not_called()
