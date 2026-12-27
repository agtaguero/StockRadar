"""A changed annual notice, manual recovery, live replacement and a visible calendar diff."""

from datetime import datetime
from unittest.mock import patch

from radar.base import sessions as trading
from radar.base import timing
from radar.market import calendar_updates as calendar17
from tests.support.desktop_kit import offline_libraries, run
from tests.unit.test_calendar17 import ARTICLE, INDEX

frozen = datetime(2026, 12, 12, 10)
with (
    patch.object(timing, "now", return_value=frozen),
    patch("radar.app.web_bridge.now", return_value=frozen),
    patch.object(trading, "BUILTIN_END", 2025),
    patch.object(trading, "_RANGES", {y: trading._RANGES[y] for y in (2024, 2025)}),
    patch.object(trading, "_calendar", trading._calendar),
    patch.object(
        calendar17,
        "_fetch",
        side_effect=[INDEX, ARTICLE.replace("上证公告", "变更编号"), INDEX, ARTICLE],
    ) as fetch,
    patch("radar.market.quotes.urlopen", side_effect=AssertionError("network")) as net,
):
    run(
        "holidays66",
        r"""
const center=async()=>{
  RadarUI.navigate('center17');
  await until(()=>q('[data-c17=calendar17]'),'center ready');
};
const target='[data-year66="2026"]';
await center();
check(!q(target)&&q('[data-c17=calendar17]').disabled,'demo has no calendar mutation');
await click('#tools [data-a=mode]');await click('[data-a=switch][data-v=live]');
await until(()=>RadarUI.state().mode==='live');
await center();await until(()=>q(target),'provisional calendar entry');
await click('[data-c17=calendar17]');
await until(()=>!RadarUI.state().jobs.includes('calendar17')&&q(target),'failed official lookup');
check(!RadarUI.state().calendar.verified,'no accidental verification');
await click(target);
const pick=(i,name)=>'#dates66 [data-interval="'+i+'"] [name='+name+']';
await until(()=>q(pick(1,'start')),'date editor');
check(!q('#dates66 [name=workers]').checked&&q('#dates66').innerText.includes('未经官网核验'),'private by default');
const periods=[['01-01','01-03'],['02-15','02-22'],['04-04','04-06'],['05-01','05-05'],
  ['06-19','06-21'],['09-25','09-27'],['10-01','10-07']];
for(const [i,[first,last]] of periods.entries()){
  field(pick(i,'start'),first);field(pick(i,'end'),last);
}
field('#dates66 [name=combined]','国庆节、中秋节');
check(!q(pick(5,'start')).getClientRects().length,'combined festival');
field('#dates66 [name=combined]','');
check(q(pick(5,'start')).value==='09-25','restore separate intervals');
const input=q(pick(1,'end'));input.focus();
RadarUI.Studio.pages.center17.receive({centerReady:true});await delay(350);
check(input.isConnected&&document.activeElement===input&&input.value==='02-22','no refresh loss');
field(pick(1,'end'),'02-29');
await click('#preview66');await until(()=>q('#error66')?.innerText.includes('日期不存在'));
check(q(pick(1,'end')).value==='02-29','invalid draft retained');
field(pick(1,'end'),'02-22');
check(!q('#error66').textContent,'clear validation message on correction');
check(q('#dates66').innerText.includes('01-01 星期四'),'weekday example matches selected year');
await shot('dates');
await click('#preview66');
await until(()=>q('#apply66'),'preview ready');
check(!RadarUI.state().calendar.manual,'preview is read only');
check(q('#dates66').innerText.includes('01-05 星期一'),'first Monday after weekend');
await shot('verify');
await click('#edit66');
check(q(pick(1,'end')).value==='02-22','back to editing');
await click('#dates66 [name=workers]');
// Hold the actual refreshed stats until we have checked what a slow window shows.
const send=RadarUI.call;
let release,reads=0;
const held=new Promise(resolve=>{release=resolve});
RadarUI.call=async(op,...args)=>{
  const reply=await send(op,...args);
  if(op==='center17'){reads++;await held}
  return reply;
};
await click('#preview66');await click('#apply66');
await until(()=>reads&&RadarUI.state().calendar.manual,'saved but waiting for current statistics');
check(q('#dates66')&&q('#apply66').disabled,'do not expose stale configuration while saving');
release();RadarUI.call=send;
await until(()=>RadarUI.state().calendar.manual&&q(target)&&!q('#dates66'),'calendar saved');
check(!RadarUI.state().calendar.verified&&visible().includes('手动录入，未经官网核验'),'manual status');
check(visible().includes('已授权的独立'),'worker status');
check(reads===1,'one fresh set of statistics per confirmation');
q(target).scrollIntoView({block:'center'});await shot('active');
await click(target);
await click('#remove66');await click('#apply66');
await until(()=>!RadarUI.state().calendar.manual&&q(target)&&!q('#dates66'),'manual withdrawal');
check(q(target).textContent.includes('录入')&&!visible().includes('可供已授权的独立'),'withdrawal already rendered');
await click(target);
for(const [i,[first,last]] of periods.entries()){
  field(pick(i,'start'),first);field(pick(i,'end'),last);
}
await click('#preview66');await click('#apply66');
await until(()=>RadarUI.state().calendar.manual&&!q('#dates66'),'rescoped');
await click('[data-c17=calendar17]');
await until(()=>RadarUI.state().calendar.verified&&!q(target)&&q('.differences66 summary'),'verified replacement');
check(!RadarUI.state().calendar.manual,'official wins');
await click('.differences66 summary');
const diff=q('.differences66');
check(['春节','02-22','02-23'].every(t=>diff.innerText.includes(t)),'both intervals');
diff.scrollIntoView({block:'center'});
await shot('replaced');
""",
        prepare=offline_libraries,
    )
    net.assert_not_called()
    assert fetch.call_count == 4
