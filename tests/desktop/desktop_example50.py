"""The offline teaching example and a real experimental account must never mix."""

from unittest.mock import patch

from radar.ai import transport as transport29
from radar.market import quotes as feeds
from tests.support.desktop_kit import offline_libraries, run

with (
    patch.object(feeds, "get_text", side_effect=AssertionError("unexpected network")) as quotes,
    patch.object(transport29, "chat", side_effect=AssertionError("unexpected cloud call")) as chat,
):
    run(
        "example50",
        r"""
await open('cloud50');
const state=()=>RadarUI.call('cloud50');
check((await state()).demo,'demo first');
check(q('#date').textContent.includes('不调用云端模型'),'no unrelated market date on teaching report');
enter('capital','123000');enter('rebalance',true);
await act('example');
const scene=()=>q('main .c50-example-day');
check(scene()?.innerText.includes('521.75')&&scene().innerText.includes('-343.10'),'profitable early exit');
check(!q('main [data-do=go]')&&!q('main [data-do=export]')&&!q('main form'),'read-only tutorial');
check(visible().includes('人工预设')&&!/沪深 300|腾讯证券|新浪财经/.test(visible()),'clearly synthetic');
await shot('lesson');
await click('main [data-help41]');
await until(()=>q('.help41 article h2')?.innerText.includes('云端 AI 操盘'));
await click('.help41 .guide-tools [data-a=close]');
await act('exampleDay','2');
check(scene().innerText.includes('观望')&&scene().innerText.includes('教学乙'),'no order');
await act('exampleDay','4');
check(scene().innerText.includes('卖出亏了钱')&&scene().innerText.includes('+255.17'),'loss limited');
scene().querySelector('details').open=true;
scene().scrollIntoView({block:'start'});
check(scene().innerText.includes('示例数据')&&!q('main').innerHTML.includes('模拟行情')&&!scene().querySelector('[data-a=profile50]'),'invented close');
await shot('sale');
await click('[data-curve-act=trough]');
const chart=()=>q('[data-path50]'),trough=chart().ariaValueText;
check(trough.includes('示例指数'),'offline benchmark');
await click('[data-curve-act=prev]');
// The old SVG and the new one can both receive a move before the next paint.
const move=(to,type='mouse')=>chart().dispatchEvent(new PointerEvent('pointermove',
 {bubbles:true,clientX:chart().getBoundingClientRect()[to],pointerType:type}));
const out=()=>chart().dispatchEvent(new PointerEvent('pointerout',{bubbles:true}));
for(let i=0;i<6;i++){
  move('right');
  q('[data-curve-act=trough]').click();
  const end=chart().ariaValueText;
  move('right');move('left');
  await new Promise(requestAnimationFrame);
  check(chart().ariaValueNow==='1','first movement on replacement chart');
  out();
  check(chart().ariaValueText===end&&end===trough,'restore original pin');
  move('left','touch');
  await new Promise(requestAnimationFrame);
  check(chart().ariaValueText===end,'touch scroll does not replace selected mark');
  move('right');
  q('[data-curve-act=scope][data-day="2026-03-12"]').click();
  move('left');
  await new Promise(requestAnimationFrame);
  check(chart().ariaValueNow==='1'&&chart().ariaValueText.startsWith('2026-03-12'),'switch to one day during move');
  out();
}
q('[data-curve-act=trough]').click();
await click('[data-curve-act=prev]');
const pinned=chart().ariaValueText;
q('[data-curve50]').scrollIntoView({block:'center'});await shot('curve');
const link=q('.t50-events [data-do=number]'),id=link.dataset.value;
const read=el=>[el.ariaValueText,el.ariaValueNow,el.querySelector('.t50-pointer').getAttribute('transform'),
  el.querySelector('.t50-pointer circle').getAttribute('cy'),q('[data-curve-act=prev]').disabled,q('[data-curve-act=next]').disabled];
const original=chart(),expected=read(original);
check(expected[0]===pinned&&expected[2]&&expected[3],'complete chart on entry');
// Observe insertion, before the first animation frame can fix up an incomplete chart.
let inserted;
const observer=new MutationObserver(()=>{
  const current=chart();
  if(current&&current!==original){inserted=read(current);observer.disconnect();}
});
observer.observe(q('main'),{childList:true,subtree:true});
await click('.t50-events [data-do=number]');
await until(()=>inserted&&scene().innerText.includes('判断 #'+id),'open linked example');
check(JSON.stringify(inserted)===JSON.stringify(expected),'first render preserved cursor, values and controls');
check(chart().ariaValueText===pinned,'drill-down and preserve chart');
await act('leaveExample');
check(q('main [name=rebalance]').checked&&q('[name=capital]').value==='123000','kept draft');
check(!(await state()).session,'demo account untouched');
await click('main [data-a=switchDesk50]');
await until(()=>RadarUI.live()&&!q('#shell').inert);await ready('cloud50');
check(q('[name=capital]').value==='100000'&&!q('[name=rebalance]').checked,'library isolation');
await act('example');await shot('live');
await act('leaveExample');
const d=await state();
check(!d.session&&!d.active&&!d.authorized&&!d.history.total&&!d.settings.ready,'no active account, no permission');
check(q('[type=submit]').disabled,'no paid action after leaving demonstration');
""",
        prepare=offline_libraries,
        configure=lambda win: win.updater.timer.stop(),
    )
    quotes.assert_not_called()
    chat.assert_not_called()
