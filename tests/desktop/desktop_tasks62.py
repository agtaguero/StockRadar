"""Start common tasks via real menus. Keep drafts, paper accounts and cloud consent separate."""

from tests.support.desktop_kit import offline_libraries, run

run(
    "tasks62",
    r"""
const errors=[];
window.addEventListener('error',e=>errors.push(e.message));
window.addEventListener('unhandledrejection',e=>errors.push(String(e.reason)));
const side=k=>click('aside [data-section="'+k+'"]');
const mode=k=>click('#subnav [data-mode62][data-v="'+k+'"]');
const task=k=>click('#subnav [data-a=nav]:not([data-mode62])[data-v="'+k+'"]');
const fields=(root='main')=>all(root+' :is(input:not([type=hidden]),select,textarea)').filter(el=>
   !el.closest('details:not([open])')&&el.getClientRects().length&&el.clientHeight);
function inspect(key,min=1,root='main'){
  const count=fields(root).length;
  check(RadarUI.here()===key&&count>=min&&count<=6,'fields '+key+' '+count);
  for(const el of all('#subnav,main,.fold62,.editor62,.q21-line,.s54-split,.s54-save,.j30-row,.t26-row')){
    check(!el.clientWidth||el.scrollWidth<=el.clientWidth+2,'overflow '+key+' '+el.className);
  }
}
// Pages using toggleAttribute set aria-busy="" and may render a disabled preview.
const interactive=selector=>{
  const el=q(selector);
  return el&&!el.closest('[inert]')&&!q('main [aria-busy]:not([aria-busy=false])');
};
const loaded=async(key,selector)=>{
  await until(()=>interactive(selector),key);
  inspect(key);
};
const back=()=>side('today');
await side('market');await ready('market50');
check(RadarUI.here()==='market50','quotes in one click');
for(const k of ['watch','rule']){
  await back();
  const add='main [data-a="'+k+'"][data-v=""]';
  if(!q(add)?.getClientRects().length){await side('watch');if(k==='rule')await task('radar');}
  check(q(add)?.getClientRects().length,'add button '+k);
  await click(add);await until(()=>q('#overlay form[data-form='+k+'] [role=combobox]'));
  RadarUI.closeModal();
}
await back();await side('review');await ready('review50');
check(RadarUI.here()==='review50','close report in one click');
await back();await side('pick');await ready('factor53');inspect('factor53',3);
check(all('#subnav button.on')[0].innerText==='内置策略','pick task');
await task('rules21');await loaded('rules21','.q21-result');
const first='[data-line="0"] [name=value]';
field(first,'2.75');await click('[data-r21=expand]');
check(q('[data-line="0"] [name=metric]').clientHeight&&q(first).value==='2.75','full editor, same threshold');
field('[data-line="0"] [name=days]',3);
await click('[data-r21=expand]');
check(visible().includes('3 日')&&q(first).value==='2.75','updated label');inspect('rules21',6);
await shot('conditions');
await mode('language29');await loaded('language29','#l29Text');
const query='主力净流入大于0元，ROE大于0%，止损6%';
field('#l29Text',query);
await mode('rules21');await loaded('rules21','.q21-result');
check(q(first).value==='2.75'&&q('.q21-line[data-line] [name=days]').value==='3','typed rule retained');
await mode('language29');await loaded('language29','#l29Text');
check(q('#l29Text').value===query,'language draft retained');
await task('strategy54');await ready('strategy54');inspect('strategy54',4);
await click('[data-fold62=weights54] summary');enter('factors.0.weight',19);
await click('[data-fold62=weights54] summary');
check(visible().includes('19%')&&visible().includes('合计 99%'),'draft summary recalculated');
// Observe the real first scan before dispatch, even if the runner completes it in one frame.
const originalCall=RadarUI.call;
let pendingBlocked=false;
RadarUI.call=(op,...args)=>{
  if(op==='screen26')pendingBlocked=!!q('#f26Picker')&&!interactive('#f26Picker');
  return originalCall(op,...args);
};
try{
  await mode('formula26');await loaded('formula26','#f26Picker');
}finally{RadarUI.call=originalCall;}
check(pendingBlocked&&q('#f26Results .f26-stock'),'only edit after initial scan');
await click('[data-fold62=formula26] summary');
check(q('[data-path] [name=metric]').clientHeight>0,'technical rules expandable');
await mode('strategy54');await ready('strategy54');
check(q('main [name="factors.0.weight"]').value==='19','factor draft retained');
await back();await side('lab');await loaded('lab16','#lab16Form');
for(const [key,selector] of [['tester26','#tester26Form'],['joint30','#joint30Form'],['replay32','.r32-params'],['lab39','[data-submit=run]']]){
  await mode(key);await loaded(key,selector);
  check(all('main .step62').map(el=>el.innerText).join('')==='123','steps '+key);
  const run=q('main [type=submit].primary,main [data-r32=run]');
  check(run&&run.getBoundingClientRect().bottom<=q('main').getBoundingClientRect().bottom+1,
    'run button needs scroll '+key+' '+run?.getBoundingClientRect().bottom);
  await shot(key);
  if(key==='replay32'){
    const start=q('#interval62 [name=start]').value;
    field('#interval62 [name=start]',q('#interval62 [name=end]').value);
    await click('[data-r32=run]');
    check(!q('#range62').hidden&&document.activeElement?.name==='end','invalid range was not submitted');
    field('#interval62 [name=start]',start);
    await click('[data-fold62=facts32] summary');
    field('select[name=facts]','strict');await delay(60);
    check(q('[data-fold62=facts32]').open&&q('#interval62 [name=start]').value===start,'keep dates when changing settings');
  }
}
const paper=()=>RadarUI.call('paper16');
check(!(await paper()).account,'no practice account created by a visit');
await task('paper16');await until(()=>q('[data-paper-open]'));
await click('[data-paper-open]');inspect('paper16',3,'#paper16Open');
await click('#paper16Open [data-paper-close]');check(!(await paper()).account,'cancel account');
await click('[data-paper-open]');field('#paper16Open [name=capital]',120000);
await click('[data-fold62=paper16] summary');field('#paper16Open [name=slippageBps]',7.5);
await click('[data-fold62=paper16] summary');
check(q('#paper16Open').innerText.includes('7.5'),'new fee reflected');
await click('#paper16Open [type=submit]');await until(()=>q('#paper16Order'));
const original=await paper();
check(original.account.capital===120000&&original.costs.slippageBps===7.5,'own capital and fee');
await mode('replay23');await loaded('replay23','#replay23View [name=days]');
await mode('challenge59');await ready('challenge59');
await task('cloud50');await ready('cloud50');inspect('cloud50',4);
check(+q('[name=capital]').value===100000,'cloud uses its own defaults');
await click('[data-fold62=model50] summary');enter('rebalance',true);await click('[data-fold62=model50] summary');
check(visible().includes('分批调仓已选'),'selection disclosed');
await mode('lab55');await ready('lab55');inspect('lab55');
await mode('arena56');await ready('arena56');inspect('arena56');
const cloud=await RadarUI.call('cloud50'),account=await paper();
check(!cloud.active&&!cloud.session,'no implicit model consent');
check(original.account.id===account.account.id&&account.summary.cash===120000&&!account.orders.length,'unchanged practice book');
await task('paper16');await until(()=>q('#paper16Order'));
check(q('#query').disabled,'isolated practice controls');
check(errors.length===0,errors.join(' | '));
""",
    prepare=offline_libraries,
    timeout=100000,
)
