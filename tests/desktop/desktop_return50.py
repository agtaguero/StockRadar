"""A one-level return from security details should preserve lists, never replay side effects."""

from contextlib import ExitStack
from unittest.mock import patch

from radar.app import core, web_bridge
from radar.base import timing
from radar.market import data_center as center17
from radar.market import quotes as feeds
from tests.support.desktop_kit import Core, run
from tests.unit.test_daily50 import D, quote


def prepare(path):
    (path / "mode").write_text("live")
    c = Core(path)
    try:
        c.db.configure(dict(auto=False, dailyBackup=False))
        center17.write(c.db.connection, "review50", dict(enabled=False, network=False))
        symbols = [str(n) for n in range(600001, 600086)]
        c.db.save_quotes(
            [quote(code, 10 + i / 100, t=D, name=f"示例{i:02d}") for i, code in enumerate(symbols)]
        )
        for code in symbols:
            c.db.watch(code, "自选", "重点回看")
            c.db.position(code, 9.3, 100)
    finally:
        c.db.close()


with ExitStack() as stack:
    for module in (web_bridge, core, timing, feeds):
        stack.enter_context(patch.object(module, "now", return_value=D))
    network = stack.enter_context(
        patch.object(feeds, "get_text", side_effect=AssertionError("offline test"))
    )
    run(
        "return50",
        r"""
const back=()=>q('.w50-back');
const send=(el,other={})=>el.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,cancelable:true,altKey:true,key:'ArrowLeft',...other}));
const list=()=>q('#marketRows50 .tablewrap');
await open('market50');
const firstCode=()=>q('#marketRows50 .w50-name')?.dataset.v;
check(q('[data-quote-sort=volume]')&&q('[data-quote-sort=open]'),'trading columns');
await click('[data-quote-sort=price]');
await until(()=>firstCode()==='600085'&&q('th[aria-sort=descending] [data-quote-sort=price]'),'all pages by latest');
await click('[data-market-order]');
await until(()=>firstCode()==='600001'&&q('th[aria-sort=ascending] [data-quote-sort=price]'),'reverse');
enter('sort50','peHint');
await until(()=>q('[data-market-fields=value].on')&&q('th[aria-sort=descending] [data-quote-sort=peHint]'),'reveal valuation');
await click('[data-quote-sort=peHint]');
check(q('th[aria-sort=ascending] [data-quote-sort=peHint]'),'reverse by header');
enter('sort50','volume');await until(()=>q('[data-market-fields=tape].on'),'show share units');
enter('sort50','code');enter('search50','示例');
await until(()=>q('#jump50 input')&&all('#marketRows50 tbody tr').length===30);
await delay(250);enter('to','2');await submit('jump');
await until(()=>q('#marketRows50 .w50-name')?.dataset.v==='600031');
await click('[data-compare50="600032"]');await click('[data-compare50="600036"]');
enter('to','3');list().scrollTop=160;list().scrollLeft=100;
const saved=list(),box=q('[data-compare50="600032"]'),input=q('#jump50 input'),pos=saved.scrollTop;
await click('[data-market-fields=value]');
check(saved===list()&&box.isConnected&&box.checked&&input.isConnected&&input.value==='3'&&list().scrollTop===pos,'local column switch');
check(q('th[aria-sort=ascending] [data-quote-sort=code]')&&q('[data-quote-sort=capYi]'),'sort retained on column switch');
const scroll=list().scrollTop,x=list().scrollLeft;
await click('#marketRows50 .w50-name[data-v="600036"]');await ready('profile50');
check(back().innerText.includes('沪深行情'),'right source');
await shot('return');
const search=q('main [name=term]');search.focus();enter('term','正在输入');
send(search);send(document.body,{isComposing:true});await delay(120);
check(search.isConnected&&search.value==='正在输入','ignore forms and IME');
await click('[data-a=dailySettings50]');send(document.body);
check(back()&&q('.w50-options'),'ignore open modal');
await click('#overlay [data-a=close]');
send(document.body);await ready('market50');
const verify=()=>{
 check(q('main [name=search50]').value==='示例'&&q('[name=sort50]').value==='code','market search and sort');
 check(q('#marketRows50 .w50-name').dataset.v==='600031'&&q('#jump50 input').value==='3','actual page and unsubmitted page');
 check(q('[data-compare50="600036"]').checked,'compare selection');
 check(q('[data-market-fields=value].on')&&q('[data-quote-sort=peHint]'),'retained valuation columns');
 check(list().scrollTop===scroll&&list().scrollLeft===x,'same table position');
};
verify();await shot('preserved');
await act('compare');await ready('profile50');
check(q('.w50-compare')&&back(),'compare origin');
await click('th .w50-name');await until(()=>q('#price50'));
await click('.w50-back');await ready('market50');verify();
for(const page of ['star','wallet']){
 const term=page==='star'?'重点回看':'示例';
 RadarUI.navigate(page);
 await until(()=>q('#termPersonal50'));
 field('#termPersonal50',term);field('#sortPersonal50','code');await click('[data-personal50="1"]');
 check(q('#personalRows50').innerText.includes('第 2 / 3 页'),'second page');
 const select='#personalRows50 [data-a=profile50][data-v="600033"]';
 q('#main').scrollTop=115;
 const y=q('#main').scrollTop;
 await click(select);await ready('profile50');
 await click('.w50-back');await until(()=>q(select));
 check(q('#termPersonal50').value===term&&q('#sortPersonal50').value==='code','restored '+page);
 check(q('#main').scrollTop===y,'vertical position restored '+page);
}
// Repeat a query and apply independent updates to the same temporary records.
RadarUI.navigate('star');
await until(()=>q('#termPersonal50'));
{
 const edit=text=>field('#termPersonal50',text);
 const code='600001',name='示例00',book=RadarUI.state();
 const item=book.watch.find(w=>w.code===code),quote=book.quotes.find(w=>w.code===code);
 const original={name:quote.name,initials:quote.initials,price:quote.price,quality:quote.quality,time:quote.time,source:quote.source};
 const body=()=>q('#personalRows50 tbody');
 const first=()=>body()?.rows[0];
 const btn=()=>q('#personalRows50 [data-a=profile50][data-v="600001"]');
 field('#sortPersonal50','code');edit('６');
 const row=first(),second=body().rows[1];
 edit('6000');check(first()===row&&row.dataset.code===code,'same visible rows are reused');
 item.note='新备注 <img src=demo>';edit('重点回看');
 check(first()===second&&first().dataset.code==='600002'&&!btn(),'old note removed, matching stock preserved');
 edit('新备注');
 check(body().rows.length===1&&first().innerText.includes('<img')&&!first().querySelector('img'),'changed escaped note');
 item.note='重点回看';edit(name);
 check(body().rows.length===1&&btn(),'restored note and name');
 quote.name='新名称';quote.initials='XMC';
 edit(name);check(!body(),'old name gone');edit('ｘｍｃ');
 check(first().innerText.includes('新名称'),'new name and initials');
 edit('');btn().focus();quote.price=10.99;
 field('#sortPersonal50','up');
 check(first().dataset.code===code&&first().innerText.includes('10.99'),'latest price controls sort order');
 check(btn()===document.activeElement,'keyboard focus follows the action on the same stock');
 const savedRow=first(),savedBtn=btn();
 quote.price=10.97;quote.time='2026-12-15 14:33:16';quote.quality='补价测试';quote.source='甲 <乙>';edit('');
 const stamp=first().cells[2].querySelector('.stamp');
 check(first()===savedRow&&btn()===savedBtn&&btn()===document.activeElement,'stable stock and keyboard action');
 check(first().innerText.includes('10.97')&&first().cells[3].innerText.includes('9.70%'),'price and percent');
 check(stamp.classList.contains('gold')&&stamp.innerText.includes('补价测试')&&
   stamp.title.includes(quote.time)&&stamp.title.includes(quote.source),'source, quality and time changed');
 quote.price=10.01;edit('');
 check(first().dataset.code==='600085'&&!btn(),'reordered to next page');
 check(!document.activeElement.closest('tbody'),'never give another stock the previous focus');
 Object.assign(quote,original);
}
RadarUI.navigate('wallet');
await until(()=>q('#termPersonal50'));
{
 const book=RadarUI.state(),code='600001',holding=book.personal50.positions[code];
 const quote=book.personal50.quotes?.[code]||book.quotes.find(x=>x.code===code);
 const previous={...holding},price=quote.price;
 field('#sortPersonal50','code');
 const list=()=>q('#personalRows50 .tablewrap'),first=()=>list().querySelector('tbody tr');
 const action=()=>first().querySelector('[data-a=position]');
 const values=()=>all('#personalRows50 .stat').map(n=>Number(n.textContent.replace(/,/g,'')));
 const before=values(),table=list(),button=action();
 button.focus();table.scrollLeft=113;
 const left=table.scrollLeft;
 quote.price=11.51;
 Object.assign(holding,{value:1151,dayPnl:151,floating:221});
 field('#termPersonal50','');
 const row=first(),after=values();
 check(list()===table&&table.scrollLeft===left&&button===action()&&button===document.activeElement,'wallet position and focus');
 check(row.dataset.code===code&&button.dataset.v===code,'stable action for position');
 check(row.cells[2].innerText.includes('11.51')&&row.cells[3].innerText.includes('1,151.00')&&
   row.cells[4].innerText.includes('+151.00')&&row.cells[5].innerText.includes('+221.00'),'price, weight and both changes');
 check(Math.round(after[0]-before[0])===151&&Math.round(after[2]-before[2])===151,'whole portfolio updated');
 check(q('#personalRows50').lastElementChild.innerText.includes('示例00'),'concentration refreshed');
 field('#sortPersonal50','gain');
 check(action()===button&&button===document.activeElement,'keep matching button while sorting');
 quote.price=price;
 Object.assign(holding,previous);
 field('#termPersonal50','');
 check(!document.activeElement.closest('tbody')&&!q('#personalRows50').lastElementChild.innerText.includes('示例00'),'off-page security removed');
 check(values().join()==before.join(),'previous totals after undo');
}
RadarUI.navigate('home');
await open('profile50',{code:'600001'});
check(back()?.innerText.includes('市场总览'),'home shortcut');
RadarUI.navigate('wallet');await until(()=>q('#personal50'));
await open('profile50',{code:'600001'});
check(back()?.innerText.includes('持仓管理'),'personal bookmark before switch');
await click('[data-a=mode]');await click('[data-a=switch][data-v=demo]');
await until(()=>!RadarUI.live()&&!q('#shell').inert);
check(RadarUI.here()==='home','mode switch to fresh home');
await open('profile50',{code:'600519'});
check(!q('.personal-filters50')&&back()?.innerText.includes('市场总览'),'no cross-library return');
await open('ideas50');
await open('market50');await open('profile50',{code:'600519'});
await open('review50');await open('profile50',{code:'600519'});
check(back()?.innerText.includes('收盘复盘'),'latest reading position wins');
""",
        prepare=prepare,
        configure=lambda win: win.updater.timer.stop(),
    )
    network.assert_not_called()
