"""Check the UI registry and document listeners in a real desktop session."""

from unittest.mock import patch

from PySide6.QtWebEngineCore import QWebEngineScript

from radar.app import desktop_window
from tests.support.desktop_kit import offline_libraries, run

PROBE = r"""
(() => {
  // Start after Qt's own script. Keep the probe off the window being measured.
  const keys = () => Object.getOwnPropertyNames(window);
  const loaded = event => {
    if (!event.target.src?.startsWith('qrc:')) return;
    document.removeEventListener('load', loaded, true);
    const initial = new Set(keys());
    const listeners = new Map();
    for (const op of ['addEventListener', 'removeEventListener']) {
      const native = EventTarget.prototype[op];
      EventTarget.prototype[op] = function(type, handler, options) {
        const result = native.apply(this, arguments);
        if (this !== document && this !== window) return result;
        if (!handler || options?.once || options?.signal?.aborted) return result;
        const key = (this === document ? 'document.' : 'window.') + type;
        if (!listeners.has(key)) listeners.set(key, [new Set(), new Set()]);
        const capture = options === true || options?.capture;
        const handlers = listeners.get(key)[capture ? 1 : 0];
        if (op === 'addEventListener') {
          handlers.add(handler);
          options?.signal?.addEventListener('abort', () => handlers.delete(handler), {once:true});
        } else handlers.delete(handler);
        return result;
      };
    }
    const timers = new Set(), start = window.setInterval, stop = window.clearInterval;
    window.setInterval = (...args) => {
      const id = start(...args);
      timers.add(id);
      return id;
    };
    window.clearInterval = id => { timers.delete(id); stop(id); };
    document.registryProbe = {
      timers: () => timers.size,
      globals: () => keys().filter(k => !initial.has(k) && k !== 'keepWelcome'),
      counts: () => [...listeners].map(([name, sets]) => [name, sets[0].size + sets[1].size])
        .filter(([, count]) => count).sort()
    };
  };
  document.addEventListener('load', loaded, true);
})();
"""


class InstrumentedPage(desktop_window.LocalPage):
    def __init__(self, view):
        super().__init__(view)
        script = QWebEngineScript()
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setSourceCode(PROBE)
        self.scripts().insert(script)


with patch.object(desktop_window, "LocalPage", InstrumentedPage):
    run(
        "registry",
        r"""
const probe = document.registryProbe;
check(probe, 'missing Qt channel load');
const checkGlobals = () => check(probe.globals().join() === 'RadarUI', 'globals ' + probe.globals());
checkGlobals();
const initial = probe.counts();
for (const [name, count] of initial) check(count === 1, name + ' has ' + count + ' listeners');
for (const type of ['click', 'submit', 'keydown']) {
  check(initial.some(([key]) => key === 'document.' + type), 'missing delegate for ' + type);
}
const entries = RadarUI.Studio.pages, titles = RadarUI.pages(), menu = RadarUI.Menu61;
for (const key of [...Object.keys(titles), ...menu.list.flatMap(menu.keys)]) {
  check(entries[key] && entries[key].title === titles[key], 'unregistered destination ' + key);
}
for (const [key, entry] of Object.entries(entries)) {
  check(!!entry.title && typeof (entry.page || entry.paint) === 'function', 'incomplete page ' + key);
  check(entry.inner ? !Object.hasOwn(titles, key) && entries[menu.parent(key)] : titles[key],
        'destination mismatch ' + key);
}
const calls = [], hooks = RadarUI.events;
const offHome = hooks.onPage('home', 'checkRoute', () => calls.push('home'));
const offWallet = hooks.onPage('wallet', 'checkRoute', () => calls.push('wallet'));
const send = () => document.body.dispatchEvent(new Event('checkRoute', {bubbles:true}));
for (let pass = 0; pass < 2; pass++) {
  send();
  RadarUI.navigate('wallet');
  send();
  await open('account37');
  send();
  RadarUI.navigate('home');
  await until(() => q('#home471'), 'return home');
}
offHome();
offWallet();
send();
check(calls.join() === 'home,wallet,home,wallet', 'inactive route or leaked handler ' + calls);
check(JSON.stringify(probe.counts()) === JSON.stringify(initial), 'listener changes ' + probe.counts());
checkGlobals();

// One background request may finish after the user opens the other page.
RadarUI.navigate('finance28');
await until(()=>q('#finance28View .f28-overview'),'sample fundamentals');
const financeStatus=q('#finance28View #f28-status');
check(financeStatus,'finance status');
entries.finance28.receive({financeProgress28:'读取报表'});
check(financeStatus.textContent==='读取报表','finance update');
entries.funds28.receive({fundsProgress28:'读取资金'});
check(financeStatus.textContent==='读取报表','hidden fund progress changed visible finance status');
RadarUI.navigate('funds28');
await until(()=>q('#funds28View #f28-chart'),'sample fund flows');
let fundsStatus=q('#funds28View #f28-status');
if(!fundsStatus) {
  entries.funds28.receive({fundsProgress28:'正在处理'});
  RadarUI.render();
  fundsStatus=q('#funds28View #f28-status');
}
check(fundsStatus,'funds status');
entries.funds28.receive({fundsProgress28:'读取流向'});
check(fundsStatus.textContent==='读取流向','funds update');
entries.finance28.receive({financeProgress28:'读取指标'});
check(fundsStatus.textContent==='读取流向','hidden finance progress changed visible funds status');

// Reopening a chart must dispose of its temporary window handlers on Escape.
RadarUI.navigate('home');
const key=(el,key)=>el.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
const first='600519', second='600000';
for(let pass=0;pass<2;pass++){
  key(document.body,'/');
  check(document.activeElement===q('#query'),'keyboard search');
  field('#query',first);
  await click('#popup [data-code="'+first+'"]');
  await until(()=>q('#chart canvas'));
  const canvas=q('#chart canvas');
  canvas.focus();
  key(canvas,'ArrowLeft');
  key(canvas,'Escape');
  await until(()=>!q('#overlay .modal'));
  check(JSON.stringify(probe.counts())===JSON.stringify(initial),'chart listener leak');
}

// Exercise the live-library bridge offline. Keep updates local and delay selected replies.
await click('[data-a=mode]');
await click('[data-a=switch][data-v=live]');
await until(()=>RadarUI.live()&&!q('#shell').inert);
const baseline=probe.timers(), original=RadarUI.call;
const watches=[], reads=[], requests=[];
let releaseRead, release, pending, fail=false;
const hold=op=>{pending=op;release=null;};
RadarUI.call=(op,args={})=>{
  requests.push(op);
  if(op==='watchQuotes50')watches.push(args.codes.join());
  if(op==='updateProfile50')return Promise.resolve(RadarUI.state().workBadge50);
  if(op==='readVisible50'){
    reads.push(args.code);
    if(reads.length===1)return new Promise(done=>{releaseRead=done;});
    return Promise.resolve({});
  }
  if(op==='profile50'&&fail&&args.code===second)return Promise.reject(Error('个股暂时不可用'));
  const value=original(op,args);
  if(op===pending){
    pending=null;
    return value.then(data=>new Promise(done=>{release=extra=>done({...data,...extra});}));
  }
  return value;
};
// Drive visibility deterministically regardless of the CI desktop or window manager.
const hide=value=>{
  Object.defineProperty(document,'hidden',{value,configurable:true});
  document.dispatchEvent(new Event('visibilitychange'));
  check(probe.timers()===baseline+(value?0:1),'timer leak on '+RadarUI.here());
};
const count=op=>requests.filter(item=>item===op).length;
async function resume(op,message){
  const before=count(op), page=entries[RadarUI.here()];
  hide(true);
  page.receive(message);
  page.receive(message);
  await delay(250);
  check(count(op)===before,'hidden query '+op);
  hide(false);
  await until(()=>count(op)>before,'resume '+op);
  hide(false);
  await delay(200);
  check(count(op)===before+1,'duplicate resume '+op);
}
RadarUI.state().workBadge50.autoProfile=true;
await open('profile50',{code:first});
await until(()=>releaseRead,'visible column read');
await resume('profileTicks50',{viewportChanged50:true});
check(watches.join('|')===first+'||'+first,'one watch per visit '+watches);
releaseRead({wait:1});
await until(()=>reads.length>=2,'restored column read');
await delay(900);
check(reads.length===2,'stale read scheduled an extra retry');

hold('profileTicks50');
entries.profile50.receive({viewportChanged50:true});
await until(()=>release,'delayed quote');
const profiles=count('profile50');
hide(true);
release({day:'1900-01-02'});
await delay(100);
check(count('profile50')===profiles,'stale quote triggered a hidden reload');
hide(false);
await until(()=>count('profile50')===profiles+1,'deferred profile reload');

fail=true;
RadarUI.navigate('profile50',{code:second});
await until(()=>q('#profile50View .sr-alert')?.innerText.includes('暂时不可用'));
check(!watches.at(-1)&&probe.timers()===baseline,'previous stock still subscribed after failure');
fail=false;
await act('retry');
check(watches.at(-1)===second,'retry did not follow second stock');
async function switchBeforeReply(label,extra){
  await until(()=>release,'delayed '+label);
  RadarUI.navigate('home');
  await open('profile50',{code:second});
  const accepted=watches.length, n=count('profile50');
  release(extra);
  await delay(100);
  check(watches.length===accepted&&watches.at(-1)===second&&count('profile50')===n,
        'late '+label+' changed subscription');
  check(visible().includes(second),'late '+label+' replaced the title');
  // The next user action must operate on the stock in the title, even without a cached quote.
  await act('kind',q('[data-do=kind][data-value=report].on')?'trend':'report');
  check(visible().includes(second)&&watches.at(-1)===second,
        'late '+label+' changed the stock behind the displayed title');
}
hold('profile50');
RadarUI.navigate('profile50',{code:first});
await switchBeforeReply('profile');
hold('market50');
enter('term','合成名称');
q('main [data-submit=lookup] button[type=submit]').click();
await switchBeforeReply('name search',{total:1,rows:[{code:first}]});
enter('term',first);
await submit('lookup');
check(watches.at(-1)===first&&visible().includes(first),'same-page stock lookup');
hold('profile50');
q('#profile50View [data-do=quick]').click();
await switchBeforeReply('manual refresh');

await open('market50');
const marketWatches=watches.length;
await resume('market50',{viewportChanged50:true});
check(watches.length===marketWatches+2,'expected a single pause and resume for market quotes');
RadarUI.navigate('assets25');
await until(()=>q('#a25-query'));
q('#a25-query').focus();
field('#a25-query','5103');
await resume('assets25',{assetDone25:true});
check(document.activeElement===q('#a25-query')&&q('#a25-query').value==='5103','lost ETF query');
const before=count('assets25');
field('#a25-query','510300');
RadarUI.navigate('home');
RadarUI.navigate('assets25');
await until(()=>q('#a25-query')?.value==='510300');
await delay(250);
check(count('assets25')===before+1,'search ran again after leaving');

RadarUI.navigate('schedule31');
await until(()=>q('#schedule31View:not([aria-busy]) #s31Editor'));
await click('#s31Enabled');
const minute=q('#s31Minute');
minute.focus();
field('#s31Minute','31');
await resume('schedule31',{scheduleChanged31:true});
check(document.activeElement===minute&&minute.value==='31'&&!q('[data-s31=save]').disabled,
      'restoring window replaced unsaved settings');
RadarUI.navigate('home');
delete document.hidden;
RadarUI.call=original;
check(probe.timers()===baseline,'background polling after leaving');
check(JSON.stringify(probe.counts())===JSON.stringify(initial),'listeners left behind');
checkGlobals();
""",
        prepare=offline_libraries,
    )
