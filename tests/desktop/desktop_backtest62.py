"""The three-step view must send the same parameters as the original backtest service."""

from tests.support.desktop_kit import run

run(
    "backtest62",
    r"""
const api=RadarUI,call=(op,x={})=>api.call(op,x);
const defaults=(await call('lab16')).defaults;
const body='#lab16Form',more=body+' [data-fold62]',field16=k=>body+' [name='+k+']';
const shown=el=>el.getClientRects().length>0&&!el.closest('details:not([open])');
const form=()=>until(()=>q(body)&&!q('#run16').disabled,body);
const results=()=>until(()=>q('#compare16Table'),'comparison');
const latest=async()=>call('batch16',{id:(await call('runs16')).runs[0].id});
const reports=async batch=>Promise.all(batch.items.map(async item=>{
  const {id,created,run,...report}=await call('report16',{id:item.id});
  return report;
}));
await click('aside [data-section=lab]');await form();
check(all('main input,main select,main textarea').filter(shown).length===4,'only pool, dates and money');
check(!q(more).open&&all('.step62').map(s=>s.innerText).join('')==='123','three steps');
check(all('[data-l16-strategy][aria-pressed=true]').length===12,'same strategy universe');
check(q('#run16').getBoundingClientRect().bottom<=q('main').getBoundingClientRect().bottom+1,'run without scrolling');
await shot('steps');
await click('#run16');await results();
const first=await latest(),fromUi=await reports(first);
check(fromUi.length===12&&fromUi.some(r=>r.orders.some(x=>x.ok)),'actual transactions');
await shot('results');

// Submit the original request independently and compare every order, fill and point in each curve.
await call('run16',defaults);
let old;
for(let n=0;n<350;n++){
  await delay(55);
  if(!(await call('lab16')).busy){old=await latest();break;}
}
check(old&&old.id!==first.id,'independent reference run');
const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
check(equal(first.params,old.params),'default parameters including fees');
check(equal(fromUi,await reports(old)),'whole report, including orders and net return');
await click('[data-a=new16]');await form();
await click(more+' summary');check(q(more).open,'advanced');
field(field16('slippageBps'),9.25);field(field16('maxPositions'),3);
field(field16('pool'),'watch');check(q(more).open,'advanced stayed open');
check(q(field16('slippageBps')).value==='9.25','preserve fee on pool change');
await click(more+' summary');check(q(more).innerText.includes('9.25'),'changed fee shown');
field(field16('pool'),defaults.pool);
await click('[data-l16-set=split][data-value=false]');
await click('#run16');await until(()=>q('#report16View'),'combined result');
const custom=await latest();
check(custom.params.costs.slippageBps===9.25&&custom.params.maxPositions===3&&!custom.params.split,'custom values submitted');
await click('[data-a=reuse16]');await form();
check(q(field16('slippageBps')).value==='9.25'&&q(field16('pool')).value==='custom','reused inputs');
await click(more+' summary');
field(field16('commissionBps'),-1);
await click(more+' summary');
await click('#run16');
check(q(more).open&&document.activeElement===q(field16('commissionBps')),'invalid field revealed');
await click('[data-a=reset16]');
check(+q(field16('commissionBps')).value===defaults.costs.commissionBps,'restore defaults');
await click('[data-l16-set=source][data-value=journal]');check(visible().includes('暂无档案'),'archive explanation');
await click('[data-l16-set=source][data-value=history]');
q('#run16').click();
await until(()=>q('[data-a=cancel16]'),'cancel available');
q('[data-a=cancel16]').click();await form();
check((await latest()).id===custom.id,'no partial history');
await click('#run16');await results();
check((await latest()).id>custom.id,'retry after cancel');
await click('[data-a=saved16]');await until(()=>q('[data-l16-run]'));
check(all('[data-l16-run]').length===4,'reports available after retry');
""",
    timeout=120000,
)
