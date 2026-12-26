"""Keep the everyday pages compact without losing data, focus, or legacy routes."""

from desktop_kit import offline_libraries, run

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
    check(b.innerText.includes(Studio.n(r.price))&&b.innerText.includes(Studio.n(r.grade,1)),'price + grade');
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
""",
    prepare=offline_libraries,
)
