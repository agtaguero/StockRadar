"""Check the UI registry and document listeners in a real desktop session."""

from unittest.mock import patch

from PySide6.QtWebEngineCore import QWebEngineScript

from radar.app import desktop_window
from tests.support.desktop_kit import run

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
    document.registryProbe = {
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
""",
    )
