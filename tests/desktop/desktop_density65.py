"""Keep the everyday pages compact without losing data, focus, or legacy routes."""

from tests.support.desktop_kit import offline_libraries, run

run(
    "density65",
    r"""
const measure=async(key,limit)=>{
  const main=q('main');
  await delay(100);
  const shown=el=>el.getClientRects().length&&getComputedStyle(el).visibility!=='hidden';
  const count=all('main button,main [role=button]').filter(shown).length;
  const views=main.scrollHeight/main.clientHeight;
  const report=key+'-'+count+'-'+views.toFixed(2);
  await shot(report);
  check(count<=limit,'button count '+report);
  check(all('main button').length<=limit,'defer closed actions '+report);
  check(views<=1.50,'height '+report);
  return main.getBoundingClientRect();
};
await until(()=>RadarUI.state().workBadge50?.close?.n,'demo close');
await open('review50');
const rect=await measure('review',20);
const brief=q('.brief65');
check(brief?.querySelectorAll('dd').length===4,'four sentences');
check(brief.getBoundingClientRect().bottom<=rect.bottom,'summary fully visible');
for(const label of ['市场','自选','持仓','下个交易日'])check(brief.innerText.includes(label),label);
const section=id=>q('main [data-more65="'+id+'"]');
const toggle=async id=>click('main [data-more65="'+id+'"] summary');
check(all('main [data-more65]').length>=5&&!q('main [data-more65][open]'),'closed by default');
await toggle('market');await toggle('portfolio');
check(section('market').open&&section('portfolio').open,'independent sections');
await act('moves','leaders');
check(section('market').open&&section('portfolio').open,'keep reading after table redraw');
await toggle('market');
await until(()=>RadarUI.state().preferences35?.reviewSections65?.join()==='portfolio','saved choice');
await open('ideas50');await open('review50');
check(!section('market').open&&section('portfolio').open,'restore only chosen folds');
const published=(await RadarUI.call('review50',{})).report.personal;
check(published.dayPnl&&visible().includes(RadarUI.Studio.n(published.dayPnl)),'reference daily profit on');
RadarUI.navigate('wallet');
await click('main [data-a=hide]');await until(()=>RadarUI.hideBalance());
await open('review50');
check(section('portfolio').open&&q('.brief65').innerText.includes('金额已隐藏'),'private summary');
await toggle('notes');
check(!visible().includes(RadarUI.Studio.n(published.dayPnl))&&!visible().includes('占已定价持仓')&&!visible().includes(RadarUI.Studio.n(published.subtotal)),'no balance or proportions');
await toggle('notes');await toggle('portfolio');
await until(()=>RadarUI.state().preferences35?.reviewSections65?.length===0,'cleared choice');
RadarUI.navigate('wallet');await click('main [data-a=hide]');await until(()=>!RadarUI.hideBalance());
await open('ideas50');
const frame=await measure('ideas',25);
const edition=(await RadarUI.call('review50',{})).report;
const board=()=>all('.ideas65 [data-do=ideaJump]');
check(board().length===15,'three groups of five candidates');
check(!q('.w50-candidate'),'details are opt-in');
const at=(k,i)=>all('.ideas65 [data-kind="'+k+'"] [data-do=ideaJump]')[i];
for(const k of ['short','swing','long']){
  const group=q('.ideas65 [data-kind="'+k+'"]');
  const records=edition.groups[k].picks;
  const stamp=group.querySelector('[data-do=open64]');
  check(stamp&&stamp.innerText.includes('证据不足')&&stamp.innerText.includes('0 天'),'insufficient evidence '+k);
  for(const [i,r] of records.entries()){
    const b=at(k,i);
    check(b.dataset.value===r.code&&b.textContent.includes(r.name),'publication order '+k);
    check(b.innerText.includes(RadarUI.Studio.n(r.price))&&b.innerText.includes(RadarUI.Studio.n(r.grade,1)),'price + grade');
    check(b.querySelector('.why65')?.innerText&&b.querySelector('.risk65')?.innerText,'reason and risk');
    for(const el of b.querySelectorAll('b,.why65,.risk65'))
      check(el.scrollWidth<=el.clientWidth+1,'demo name, reason or risk shortened '+el.textContent);
    check(b.getBoundingClientRect().bottom<=frame.bottom+1,'first screen '+k+' '+i);
  }
}
for (const k of ['short','swing','long']){
  for(const i of [4,1]){
    const p=at(k,i);
    p.focus();
    p.click();
    const code=p.dataset.value;
    await until(()=>q('#ideaCard-'+code)===document.activeElement,'keyboard follows '+k);
    check(all('.w50-candidate').length===1&&q('.w50-candidate .w50-name').dataset.v===code,'one candidate');
    check(q('.w50-candidate').textContent.includes(edition.groups[k].picks[i].risk),'original risk text');
  }
  await act('ideaBack');
  await until(()=>at(k,1)===document.activeElement,'return to same row');
  check(!q('.w50-candidate'),'closed detail');
}
// On a slower renderer the reader can focus the score before the first paint.
// A pending scroll request must not steal that focus or move the reading point.
const originalFrame=window.requestAnimationFrame,delayed=[];
window.requestAnimationFrame=callback=>delayed.push(callback);
try{
  at('long',2).click();
  await until(()=>q('.w50-candidate details summary')&&delayed.length,'new card before paint');
}finally{window.requestAnimationFrame=originalFrame;}
const proof=q('.w50-candidate details summary');
proof.click();proof.focus({preventScroll:true});proof.scrollIntoView({block:'center'});
const position=proof.getBoundingClientRect().top;
for(const callback of delayed)callback(performance.now());
check(document.activeElement===proof,'late frame never takes focus from evidence');
check(Math.abs(proof.getBoundingClientRect().top-position)<3,'late frame keeps reading location');
await open('market50');
const marketRows=()=>all('#marketRows50 tbody tr');
check(marketRows().length>=6,'loaded several quotes');
check(!q('#marketRows50 tbody :is(button,[role=button])'),'no row buttons, even hidden');
const marketButtons=all('main button,main [role=button]').length;
check(marketButtons<=32,'fixed count '+marketButtons);
await shot('market-start-'+marketButtons);
const activeQuote=()=>q('#marketRows50 [aria-current=true]');
const marketCode=row=>row.querySelector('[data-compare50]').dataset.compare50;
const key65=key=>document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
const verifyMarket=row=>{
  const code=marketCode(row),bar=q('#marketActions65');
  check(row===activeQuote()&&row.tabIndex===0&&bar.innerText.includes(code),'one target '+code);
  check(all('#marketRows50 tr[tabindex="0"]').length===1,'one row tab stop');
  for(const op of ['star','detail','position'])
    check(bar.querySelector('[data-op="'+op+'"]')?.dataset.v===code,'target '+code+' '+op);
};
verifyMarket(marketRows()[0]);
marketRows()[1].cells[3].click();
verifyMarket(marketRows()[1]);
check(document.activeElement===activeQuote(),'click then arrows');
key65('ArrowDown');
verifyMarket(marketRows()[2]);
key65(' ');
check(activeQuote().querySelector('input').checked,'space compares');
key65('End');verifyMarket(marketRows().at(-1));
for(let i=0;i<5;i++)key65('ArrowUp');
check(q('#marketRows50 thead th').getBoundingClientRect().bottom<=activeQuote().getBoundingClientRect().top+1,
  'arrow focus clear of sticky headings');
key65('Home');key65('ArrowDown');key65('ArrowUp');verifyMarket(marketRows()[0]);
check(marketRows()[2].querySelector('input').checked,'navigation is separate from comparison');
const detailCode=marketCode(marketRows()[2]);
await click('[data-market-fields=value]');
marketRows()[2].cells[1].click();verifyMarket(marketRows()[2]);
const snapshot=RadarUI.call;
try{
  RadarUI.call=async(op,...args)=>{
    const data=await snapshot(op,...args);
    if(op==='market50')data.rows.reverse();
    return data;
  };
  RadarUI.Studio.pages.market50.receive({viewportChanged50:true});
  await until(()=>marketCode(marketRows().at(-3))===detailCode,'fresh order');
  verifyMarket(marketRows().at(-3));
  check(document.activeElement===activeQuote()&&activeQuote().querySelector('input').checked,'focus follows ticker');
}finally{RadarUI.call=snapshot;}
await shot('market-'+all('main button').length);
activeQuote().focus();key65('Enter');await ready('profile50');
check(visible().includes(detailCode),'open selected profile');
await open('market50');
verifyMarket(marketRows()[2]);
q('#marketActions65 [data-op=detail]').focus();
const heldControl=document.activeElement;
try{
  let changed=false,drop=false;
  RadarUI.call=async(op,...args)=>{
    const data=await snapshot(op,...args);
    if(op==='market50'){
      if(drop)data.rows.splice(2,1);
      else data.rows[0].price=87.65;
      changed=true;
    }
    return data;
  };
  RadarUI.Studio.pages.market50.receive({viewportChanged50:true});
  await until(()=>changed&&marketRows()[0].innerText.includes('87.65'),'same order price tick');
  check(heldControl===document.activeElement,'focused toolbar survives a tick');
  drop=true;
  RadarUI.Studio.pages.market50.receive({viewportChanged50:true});
  await until(()=>!activeQuote()&&!q('#marketActions65 button'),'passive refresh cannot silently retarget');
  check(q('#marketActions65').innerText.includes('重新选'),'explain a lost row');
  marketRows()[1].cells[1].click();
  verifyMarket(marketRows()[1]);
}finally{RadarUI.call=snapshot;}
""",
    prepare=offline_libraries,
)
