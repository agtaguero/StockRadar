"""A dated reason survives reading, looking up another symbol, and anonymous updates."""

from tests.support.desktop_kit import run

run(
    "evidence58",
    r"""
await open('ideas50');
await act('horizon','short');
await until(()=>q('[data-do=audit58]'),'new archived report');
check(visible().includes('短线')&&visible().includes('上涨占比'),'context');
await shot('summary');
for(const k of ['short','swing','long']){
 await act('horizon',k);
 await click('.ideas65 [data-kind="'+k+'"] .w50-pick');
 const proof=q('.e58-saved');check(proof,'archived evidence '+k);
 if(proof){
   proof.open=true;proof.scrollIntoView({block:'start'});
   check(visible().includes('支持继续观察')&&visible().includes('需要留意的风险'),'both sides');
   if(k==='short')await shot('against');
 }
 await act('audit58');
 check(q('.e58-audit')&&visible().includes('首个未通过条件'),'evidence');
 await act('move58',1);
 check(visible().includes('2 / 4'),'page');
 await act('hide58');
}
await act('horizon','short');await act('audit58');
enter('term','招商');await submit('query58');
check(q('.e58-audit tbody').innerText.includes('600036'),'Chinese filter');
await shot('audit');
await click('.e58-audit [data-do=go]');await ready('profile50');
check(q('.e58-together')&&visible().includes('研究摘要')&&visible().includes('估值与同行'),'brief');
q('.e58-together').scrollIntoView({block:'start'});await shot('profile');
await click('.e58-row [data-do=kind][data-value=report]');await ready('profile50');
check(visible().includes('同行估值'),'detail');
await click('.w50-back');await ready('ideas50');
check(q('[name=term]').value==='招商'&&q('.e58-audit tbody').innerText.includes('600036'),'return');
const term=q('[name=term]');
term.focus();enter('term','平安');
const status=await RadarUI.call('audit64');
RadarUI.Studio.pages.ideas50.receive({audit64:status});
check(q('[name=term]')===term&&term.value==='平安'&&term===document.activeElement,'completed check leaves search undisturbed');
await RadarUI.call('refreshClose50',{online:false});
await until(()=>q('[data-do=new58]'),'new report');
check(q('[name=term]')===term&&term.value==='平安'&&term===document.activeElement,'typing survives');
await act('new58');check(!q('.e58-audit'),'latest');
""",
)
