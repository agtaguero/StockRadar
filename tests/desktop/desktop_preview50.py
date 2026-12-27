"""A delayed public discovery should not interrupt typing or publish a partial snapshot."""

from contextlib import ExitStack
from time import sleep
from unittest.mock import patch

from radar.app import core, web_bridge
from radar.base import timing
from radar.market import data_center as center17
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from tests.support.desktop_kit import Core, run
from tests.unit.test_daily50 import DATE, D, P, S, quote

NAMES = {P: "平安银行", S: "贵州茅台", **{f"{i:06d}": "模拟股票" + str(i) for i in range(2, 80)}}


def prepare(path):
    (path / "mode").write_text("live")
    c = Core(path)
    try:
        c.db.configure(dict(auto=False, dailyBackup=False))
        center17.write(c.db.connection, "review50", dict(enabled=False, network=False))
    finally:
        c.db.close()


def listing(*args):
    sleep(0.62)
    return dict(names=NAMES, day=DATE, source="示例名录", complete=True)


def pages(codes, token, spacing):
    yield [quote(c, 10.23, name=n) for c, n in NAMES.items()]
    token.wait(15)


with ExitStack() as stack:
    for m in (web_bridge, core, feeds, timing):
        stack.enter_context(patch.object(m, "now", return_value=D))
    stack.enter_context(patch.object(feeds, "get_text", side_effect=AssertionError("unexpected network")))
    ask = stack.enter_context(patch.object(market50, "discover", side_effect=listing))
    fetch = stack.enter_context(patch.object(market50, "_pages", side_effect=pages))
    run(
        "preview50",
        r"""
await until(()=>RadarUI.live());
const text=q('#query'),box=q('#popup');
const press=key=>text.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
const compose=name=>text.dispatchEvent(new CompositionEvent(name,{bubbles:true,data:'银行'}));
text.focus();field('#query','平安银行');
await until(()=>q('[data-a=loadNames50]'));
press('Enter');await delay(100);
check(!RadarUI.state().workBadge50.progress.wide50,'unintentional network');
await click('[data-a=loadNames50]');
await until(()=>q('[data-a=stopNames50]'));
check(text.value==='平安银行','preserve search');
await until(()=>q('#popup [data-a=cached50]'));
check(box.innerText.includes('平安银行')&&!box.innerText.includes('10.23'),'cached name, no price');
await shot('names');
press('Escape');
await open('market50');
text.focus();field('#query','银行');
await RadarUI.call('updateMarket50',{namesOnly:true});
compose('compositionstart');
await delay(1100);check(!box.firstElementChild,'no interrupting IME');
compose('compositionend');
await until(()=>q('#popup [data-a=cached50]'));
press('Escape');
await act('names');await delay(1100);check(!box.firstElementChild,'no reopening popup');
const row=()=>q('#marketRows50 tbody tr');
const select=q('[name=sort50]');field('[name=sort50]','code');await delay(180);
await act('wide');
await until(()=>q('#wideStatus50 [data-do=stop50]'));
const box1=q('#marketRows50 input[type=checkbox]');box1.click();
const list=q('#marketRows50 .tablewrap');list.scrollLeft=80;const left=list.scrollLeft;
const search=q('[name=search50]');search.focus();
await until(()=>row().innerText.includes('10.23')&&row().innerText.includes('核对中'));
check(q('#marketActions65').innerText.includes('单独核对')&&!q('#marketActions65 [data-a=direct50]'),'preview actions');
check(box1.checked&&box1.isConnected&&list.scrollLeft===left,'ticks reset selection');
check(document.activeElement===search,'focus lost');
check(!RadarUI.state().workBadge50.scope.count,'preview count');
await shot('preview');
await act('stop50','wide50');
await until(()=>!q('#marketRows50').innerText.includes('10.23'));
check(!q('#marketRows50').innerText.includes('核对中'),'residual preview');
check(q('#marketRows50 input[type=checkbox]').checked,'selection after stop');
await shot('stop',true);
""",
        prepare=prepare,
        configure=lambda win: win.updater.timer.stop(),
    )
    assert ask.call_count == 4, ask.call_count
    assert fetch.call_count == 1, fetch.call_count
