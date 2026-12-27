"""Offline personal workflows in the native desktop, including delayed first prices."""

from contextlib import ExitStack
from unittest.mock import patch

from radar.app import core, web_bridge
from radar.base import timing
from radar.market import data_center as center17
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from tests.support.desktop_kit import Core, run
from tests.unit.test_daily50 import DATE, D, P, S, quote, snapshot


def prepare(path):
    (path / "mode").write_text("live")
    c = Core(path)
    try:
        c.db.configure(dict(auto=False, dailyBackup=False))
        center17.write(c.db.connection, "review50", dict(enabled=False, network=False))
    finally:
        c.db.close()


NAMES = {P: "平安银行", S: "贵州茅台", "600036": "招商银行"}
SCRIPT = r"""
const errors=[];
window.addEventListener('error',e=>errors.push(e.message));
window.addEventListener('unhandledrejection',e=>errors.push(String(e.reason)));
const edit=(el,v,ime=false)=>{el.value=v;el.dispatchEvent(new InputEvent('input',{bubbles:true,isComposing:ime}));};
const key=el=>el.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));
const row=()=>q('.stock-menu [role=option]');
const form=()=>q('#overlay form');
const save=async()=>{await click('#overlay form .primary');await until(()=>!form(),'save '+q('#toast').textContent)};
const state=()=>RadarUI.state();
await until(()=>RadarUI.live()&&q('#home-position-search'));
check(!state().quotes.length,'empty live library');
check(q('[data-home-card=rule] .home-add').disabled,'no rules without quotes');
await click('#homeHeat471 [data-a=watch]');
let input=form().elements.code;
edit(input,'６００５１９');
await until(()=>row()?.innerText.includes('先按代码记录'));
check(!input.validity.valid,'must explicitly choose');
key(input);
check(input.value==='600519'&&input.validity.valid&&!q('[data-manual-warning50]').hidden,'chosen manual code');
form().elements.note.value='待观察，等资料';
edit(input,'60051');
check(!input.validity.valid&&q('[data-manual-warning50]').hidden,'clear binding on partial code');
edit(input,'600519');key(input);
await save();
check(state().watch[0]?.note==='待观察，等资料'&&!state().jobs.length,'watch without automatic network');
await click('[data-w51=tab][data-id="mine.position"]');
const search=q('#home-position-search');
edit(search,'０００００１');
check(q('[data-home-card=position] [data-a=load]'),'separate network lookup');
await click('[data-home-card=position] [data-a=position][data-v="000001"]');
check(!form().elements.cost.value&&!form().elements.qty.value,'never invent a lot or cost');
form().elements.cost.value='12.35';form().elements.qty.value=500;
await shot('record');
await save();
check(state().positions.length===1&&!state().jobs.length&&!state().quotes.length,'position without automatic network');
check(q('[data-home-card=position]').innerText.includes('待补行情'),'pending balance');
await RadarUI.call('updateMarket50',{namesOnly:true});
await until(()=>state().workBadge50?.unpriced?.['000001']?.name==='平安银行'&&!state().workBadge50.progress.wide50);
edit(search,'payh');
await click('[data-home-card=position] [data-choose-home="000001"]');
check(form().elements.cost.value==='12.35'&&form().elements.qty.value==='500','edit from home');
form().elements.qty.value=300;await save();
await open('market50');
await click('#marketRows50 [data-market65="600036"] td:nth-child(2)');
await click('#marketActions65 [data-a=watch][data-v="600036"]');
await until(()=>form()?.querySelector('.stockname')?.textContent==='招商银行');
check(form().elements.manualCode50.value==='600036','fixed code from local listing');
await click('#overlay [data-a=close]');
RadarUI.navigate('wallet');
const term=q('#termPersonal50');
edit(term,'PAYH');check(visible().includes('平安银行')&&visible().includes('300'),'known pending identity');
check(q('#footer').innerText.includes('已估值 0/1')&&q('#footer').innerText.includes('暂无可用报价'),'pending without a fake time');
edit(term,'无此持仓');check(!q('#personalRows50 tbody tr')&&q('[data-personal50=clear]'),'filter pending');
edit(term,'');await click('#personalRows50 [data-a=hide]');
check(!q('#personalRows50').innerText.includes('12.35'),'no cost leak');
await shot('hidden');
await click('#personalRows50 [data-a=hide]');
await click('main [data-a=position][data-v=""]');
input=form().elements.code;
edit(input,'000001');key(input);
await until(()=>input.checkValidity()&&form().elements.cost.value==='12.35');
input.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}));
edit(input,'zhaoshang',true);await delay(140);
check(!row(),'do not process uncommitted IME');
edit(input,'招商',true);input.dispatchEvent(new CompositionEvent('compositionend',{data:'招商',bubbles:true}));
await until(()=>row()?.innerText.includes('招商银行'));
key(input);
check(input.value==='600036'&&!form().elements.cost.value&&!form().elements.qty.value,'do not reuse cost or qty');
form().elements.cost.value='21.456';form().elements.qty.value=200;
await save();
check(!state().quotes.length&&state().positions.length===2,'named selection never invents a quote');
await shot('pending');
RadarUI.navigate('star');
edit(q('#termPersonal50'),'GZMT');
check(visible().includes('贵州茅台')&&visible().includes('待观察'),'name and initials');
await click('main [data-a=watch][data-v="600519"]');
form().elements.note.value='新计划';
await RadarUI.call('updateMarket50',{});
await until(()=>state().quotes.length===2,'receive first validated quotes');
check(form().elements.note.value==='新计划','preserve draft during update');
await save();
check(state().watch[0].note==='新计划'&&visible().includes('10.23'),'renamed watch');
RadarUI.navigate('wallet');
check(visible().includes('3,069.00')&&visible().includes('1 只待补行情'),'partial valuation');
await shot('valued');
await click('[data-a=clearPos][data-v="600036"]');
await click('#overlay [data-a=confirm]');
await until(()=>state().positions.length===1);
check(state().positions[0].code==='000001'&&!visible().includes('待补行情'),'remove only pending after confirmation');
RadarUI.navigate('home');
await click('[data-home-card=rule] .home-add');
input=form().elements.code;
edit(input,'600036');await delay(270);
check(!input.validity.valid&&!row(),'rule requires quote');
await click('#overlay [data-a=close]');
check(!errors.length,errors.join(' / '));
"""

with ExitStack() as stack:
    for m in (web_bridge, core, feeds, timing):
        stack.enter_context(patch.object(m, "now", return_value=D))
    requests = stack.enter_context(
        patch.object(feeds, "get_text", side_effect=AssertionError("unexpected network"))
    )
    listing = stack.enter_context(
        patch.object(
            market50,
            "discover",
            side_effect=lambda *args: dict(
                names=NAMES.copy(), day=DATE, source="示例名录", complete=True
            ),
        )
    )
    fetch = stack.enter_context(
        patch.object(
            market50,
            "fetch",
            return_value=snapshot(quote(P, 10.23, name=NAMES[P]), quote(S, 10.23, name=NAMES[S])),
        )
    )
    run("personal50", SCRIPT, prepare=prepare, configure=lambda win: win.updater.timer.stop())
    requests.assert_not_called()
    assert listing.call_count == 2
    fetch.assert_called_once()
