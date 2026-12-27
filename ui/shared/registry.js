/* Local scripts share one application namespace. Qt supplies QWebChannel separately. */
(() => {
  'use strict';
  const pages = Object.create(null);
  const Studio = {pages, register, prepare};

  // Local expiry checks belong to the visible view. The desktop owns scheduled work.
  function pollVisible(key, entry, check) {
    const {enter, leave} = entry;
    let timer;
    function stop() {
      clearInterval(timer);
      timer = null;
    }
    function start() {
      if (timer || document.hidden) return false;
      timer = setInterval(check, 60000);
      return true;
    }
    entry.enter = (...args) => { start(); return enter?.(...args); };
    entry.leave = (...args) => { stop(); return leave?.(...args); };
    RadarUI.events.onPage(key, 'visibilitychange', () => {
      if (document.hidden) stop();
      else if (start()) check();
    });
  }

  // A page can supply its own markup, update an existing list in place, or use
  // the managed form, request state and error controls provided by Studio.
  function register(key, spec) {
    if (pages[key]) throw Error('重复登记页面 ' + key);
    const managed = spec.view ? Studio.manage(key, spec) : null;
    const entry = managed ? managed.entry : spec;
    if (!entry.paint && !entry.page) throw Error('页面缺少绘制方法 ' + key);
    if (spec.onMinute) pollVisible(key, entry, spec.onMinute);
    pages[key] = entry;
    // Keep private form data, job state and write helpers with the owning module.
    return managed ? managed.controller : entry;
  }

  // Persisted destinations, dependent receivers and resets have separate orders.
  // Ordinary pages use registration order. New entries can carry their own title.
  function prepare(titles) {
    const last = [
      'ledger32', 'replay32', 'schedule31', 'calendar31', 'quality30', 'joint30', 'history30',
      'ai29', 'model29', 'funds28', 'finance28', 'language29', 'events29', 'data25',
      'assets25', 'formula26', 'tester26', 'alerts26', 'cycle27', 'rules21', 'study22',
      'replay23', 'stress24', 'review20', 'validation20', 'diary20', 'minute18', 'center17'
    ];
    for (const key of Object.keys(titles)) {
      if (!pages[key]) throw Error('未登记页面 ' + key);
    }
    for (const [key, entry] of Object.entries(pages)) {
      entry.title ??= titles[key];
      if (!entry.title) throw Error('页面缺少标题 ' + key);
      if (!entry.inner) titles[key] = entry.title;
    }
    const order = [...Object.keys(pages).filter(k => !last.includes(k)), ...last];
    const receivers = order.map(k => pages[k]).filter(p => p.receive);
    const resets = [...new Set(['center17', 'minute18', 'plan19', ...order])]
      .map(k => pages[k]).filter(p => p.reset);
    Object.freeze(pages);
    return {
      titles: () => ({...titles}),
      receive(msg) {
        // Hidden pages can own pending jobs. Preserve their results across visits.
        for (const entry of receivers) entry.receive(msg);
      },
      reset() {
        for (const entry of resets) entry.reset();
      }
    };
  }

  window.RadarUI = {Studio, state: () => undefined};
})();
