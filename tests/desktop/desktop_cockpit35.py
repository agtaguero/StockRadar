from radar.app import core
from radar.portfolio import workspace as cockpit35
from tests.support.desktop_kit import run


def saved_home(folder):
    c = core.Core(folder)
    try:
        cockpit35.save(
            c.db.connection, {"guide41": True, "home": "cockpit35", "pins": ["cockpit35", "star"]}
        )
    finally:
        c.db.close()


run(
    "cockpit35",
    r"""
await ready('cockpit35');
const host=()=>q('#home471 #cockpit35View');
const inside=()=>check(RadarUI.here()==='home'&&host()&&q('#subnav').hidden,'legacy address opens within Today');
inside();
check(q('#tomorrow35')&&q('[data-do=tab].on')?.dataset.value==='after','saved home follows period');
const search=q('#s51watch');
field('#s51watch','贵州');
await act('collapse65');check(!host()&&q('#s51watch')===search&&search.value==='贵州','close preserves watch draft');
await click('.s51-favs [data-id=cockpit35]');await ready('cockpit35');inside();
await act('home');
await act('collapse65');
document.body.focus();
document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'1',code:'Digit1',altKey:true,bubbles:true}));
await ready('cockpit35');inside();
await act('collapse65');
await click('#s51today [data-v=cockpit35]');await ready('cockpit35');inside();
await open('cockpit35',{tab:'before'});
inside();
check(visible().includes('短线候选')&&visible().includes('波段候选'),'candidates');
await shot('before');
await act('tab','during');await shot('during');
check(q('#cockpit35View .sr-body').innerText.includes('交易条件与持仓'),'intraday risks');
const normal=RadarUI.call;
let wake;
const paused=new Promise(done=>{wake=done});
let refreshing=false;
RadarUI.call=async(op,x)=>{
  if(op==='cockpit35'&&!refreshing){refreshing=true;await paused;}
  return normal(op,x);
};
document.activeElement?.blur();
RadarUI.Studio.pages.cockpit35.receive({state:RadarUI.state()});
await until(()=>refreshing,'read in progress');
await act('tab','after');
const editor=q('#tomorrow35');
check(editor.getBoundingClientRect().top<q('main').getBoundingClientRect().bottom,'after-session plan in view');
editor.focus();
enter('body','明日观察 <样例>');
editor.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}));
wake();RadarUI.call=normal;
RadarUI.Studio.pages.cockpit35.receive({state:RadarUI.state()});RadarUI.render();await delay(180);
check(q('#tomorrow35')===editor&&editor===document.activeElement&&editor.value==='明日观察 <样例>','refresh preserves IME and draft');
editor.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true}));
await act('tab','before');await act('tab','after');
check(q('#tomorrow35').value==='明日观察 <样例>','switch back keeps draft');
await submit('memo');
await act('home');
check(visible().includes('恢复总览首页'),'home');
document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'k',ctrlKey:true,bubbles:true}));
await until(()=>q('#find35'));
field('#find35','分红');await click('[data-pin35=rights33]');
await until(()=>q('[data-pin35=rights33].chosen'));await shot('finder');
q('#find35').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
await ready('rights33');
await open('cockpit35');
check(q('#tomorrow35').value==='明日观察 <样例>','note kept');
await click('#cockpit35View [data-reading50=task-market] summary');
check(visible().includes('分红与送转'),'pinned');
await shot('after');
await click('main [data-a=inbox]');await until(()=>RadarUI.here()==='radar');
await click('#local [data-a=finder35]');await until(()=>q('#find35'));
await click('[data-find35=cockpit35]');await ready('cockpit35');inside();
await act('home');
check(RadarUI.state().preferences35.home==='home','restore');
await act('collapse65');
check(!host()&&q('#home471'),'ordinary home restored');
const hidden=RadarUI.Workspace51.preferences().hidden;
await RadarUI.Workspace51.save({hidden:[...hidden,'today']});
check(!q('#s51today').getClientRects().length,'slot intentionally hidden');
await click('.s51-favs [data-id=cockpit35]');await ready('cockpit35');inside();
check(host().getClientRects().length&&RadarUI.Workspace51.preferences().hidden.includes('today'),'temporary opening keeps layout');
await act('collapse65');
check(!q('#s51today').getClientRects().length,'preserve custom layout on return');
await RadarUI.Workspace51.save({hidden});
await open('review50');await click('.brief65 [data-do=go]');await ready('cockpit35');inside();
check(q('#tomorrow35').value==='明日观察 <样例>','close links to the same saved note');
""",
    prepare=saved_home,
)
