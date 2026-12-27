"""Open every public route and its context help in both isolated libraries."""

from tests.support.desktop_kit import offline_libraries, run

run(
    "tour41",
    r"""
let route='';
const errors=[];
window.addEventListener('error',e=>errors.push(route+' '+e.message));
window.addEventListener('unhandledrejection',e=>errors.push(route+' '+String(e.reason)));
const topics=(await RadarUI.call('manual41')).chapters;
const routes=Object.entries(RadarUI.pages());
check(routes.length>=55,'navigation list');
for(const mode of ['demo','live']){
 if(mode==='live'){
   await click('[data-a=mode]');await click('[data-a=switch][data-v=live]');
   await until(()=>RadarUI.state().mode==='live');
 }
 for(const [k,title] of routes){
   route=k+' / '+mode;
   RadarUI.navigate(k);await delay(140);
   if(q('main .studio'))await ready(k);
   await until(()=>visible().trim().length>0,route);
   const embedded=k==='cockpit35';
   check(q('#title').textContent===(embedded?RadarUI.pages().home:title),route+' title');
   if(embedded){
     check(RadarUI.here()==='home'&&q('#tasks65 #cockpit35View')?.getClientRects().length,
       route+' tasks are visible in today');
   }
   check(!q('main .sr-alert')?.innerText,route+' alert '+q('main .sr-alert')?.innerText);
   check(!/undefined|NaN|\[object Object\]/.test(visible()),route+' invalid value');
   for(const el of all('main,#main>.stack,.studio,.sr-body,.sr-block,.sr-line,#shell>header,aside,#local,#nav')){
     if(el.clientWidth)check(el.scrollWidth<=el.clientWidth+2,route+' overflow '+el.tagName+'.'+el.className+' '+el.scrollWidth+' / '+el.clientWidth);
   }
   check(!q('path[d="undefined"]'),route+' icon');
   check(!q('#overlay>*'),route+' unsolicited dialog');
   document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'F1',bubbles:true,cancelable:true}));
   await until(()=>q('.help41 article h2'),route+' context');
   const ch=topics.find(c=>c.title===q('.help41 article h2').textContent);
   check(ch&&ch.pages.includes(title),route+' wrong topic '+ch?.title);
   check(q('.help41').clientWidth>=q('.help41').scrollWidth-2,route+' help overflow');
   RadarUI.closeModal();
   check(!errors.length,errors.join(' / '));
 }
 await shot(mode);
}
""",
    prepare=offline_libraries,
    timeout=170000,
)
