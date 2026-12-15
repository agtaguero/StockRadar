/* Qt WebEngine can deliver the final input *before* compositionend.
   Let the IME handle its own keys and send one committed edit to the UI. */
(() => {
  'use strict';
  const composing = new WeakSet(), pending = new WeakSet();
  const text = el => el.matches?.('input,textarea,[contenteditable=true]');
  const ime = ev => ev.isComposing || ev.keyCode === 229 || composing.has(ev.target);
  function commit(el) {
    if (pending.delete(el) && el.isConnected && !composing.has(el)) {
      el.dispatchEvent(new InputEvent('input', {bubbles:true, inputType:'insertCompositionText'}));
    }
  }
  document.addEventListener('compositionstart', ev => {
    if (!text(ev.target)) return;
    composing.add(ev.target);
    pending.delete(ev.target);
    if (ev.target.id === 'query') document.getElementById('popup')?.replaceChildren();
    if (ev.target === active) close();
  }, true);
  document.addEventListener('keydown', ev => {
    // Do not preventDefault here: Enter, Space and Escape belong to the IME.
    if (ime(ev)) ev.stopPropagation();
    else commit(ev.target);
  }, true);
  document.addEventListener('input', ev => {
    if (!text(ev.target)) return;
    if (ime(ev)) ev.stopPropagation();
    else pending.delete(ev.target);
  }, true);
  document.addEventListener('compositionend', ev => {
    const el = ev.target;
    if (!text(el)) return;
    composing.delete(el);
    pending.add(el);
    // Other engines dispatch a normal input immediately afterwards.
    setTimeout(() => commit(el), 0);
  }, true);

  const selector = 'input[data-stock-input]';
  const market = /^(?:00[0123]|30[012]|60[0135]|68[89])\d{3}$/;
  const isStock = /^\d{6}$/;
  const ui = () => window.RadarUI;
  const esc = s => ui().esc(s);
  const indexes = new WeakMap();
  const normalize = value => String(value ?? '').normalize('NFKC').trim().toUpperCase();
  const pageSize = 12;
  let version=0, timer, loading=false, queued=false;
  let active, menu, ready, matches = [], index = -1, offset = 0;
  const pools = new Map();

  // Keep only the current array alive. Reuse the same search strings until
  // a new snapshot replaces it, without copying quote histories or charts.
  function lookup(rows) {
    if (!indexes.has(rows)) {
      const codes = new Map();
      const entries = rows.map(q => {
        codes.set(q.code, q);
        return {q, terms:[q.code, q.name, q.initials].map(normalize).join('\n')};
      });
      indexes.set(rows, {codes, entries});
    }
    return indexes.get(rows);
  }

  function find(rows, query, accept, limit = Infinity) {
    const term = normalize(query), found = [];
    for (const {q, terms} of lookup(rows).entries) {
      if (terms.includes(term) && (!accept || accept(q))) {
        found.push(q);
        if (found.length === limit) break;
      }
    }
    return found;
  }

  const source = el => pools.has(el.dataset.stockInput)
    ? pools.get(el.dataset.stockInput)() : ui().state().quotes;
  function allowed(kind, code) {
    if (kind === 'alerts') return market.test(code);
    if (kind === 'bars' && /^(sh|sz)\d{6}$/.test(code)) return true;
    return isStock.test(code);
  }
  const strict = el => ['loaded','alerts'].includes(el.dataset.stockInput);
  const personal=el=>el?.dataset.stockInput==='loaded'&&ui().live()&&['watch','position'].includes(el.form?.dataset.form);
  function selected(el) {
    const code = el.value;
    if(personal(el)&&code===el.dataset.manualCode50&&market.test(code))
      return {code,name:el.dataset.manualName50||'待补行情',unpriced50:true};
    return allowed(el.dataset.stockInput, code) && lookup(source(el)).codes.get(code);
  }

  // The visible control always owns the actual form value. A half-typed
  // name can never submit a previous hidden stock code.
  function field(code, label = '股票', kind = 'loaded') {
    const value = allowed(kind,code) && lookup(ui().state().quotes).codes.get(code);
    // An inline alert form can be repainted while a partial name is present.
    const input = kind === 'alerts' ? code : value?.code;
    const attr = kind === 'alerts' ? 'id="n26Code"' : 'name="code"';
    return `<span class="stock-field">
      <input ${attr} ${attrs(kind)} aria-label="${esc(label)}" required
        placeholder="输入名称、代码或首字母" value="${esc(input)}" data-chosen="${esc(value?.code)}">
      <span class="stock-selected" aria-hidden="true">${esc(value?.name)}</span></span>`;
  }
  function attrs(kind) {
    return `data-stock-input="${kind}" role="combobox" aria-expanded="false" aria-autocomplete="list"
      autocomplete="off" spellcheck="false" maxlength="40"`;
  }

  function prefix(value) {
    if (/^\d{0,6}$/.test(value)) return true;
    ui().toast('请选择匹配的股票，或直接输入 1 至 6 位代码前缀');
    return false;
  }

  function focus(el) {
    // A new dialog is ready for typing without covering the other fields.
    ready = el;
    el?.focus({preventScroll:true});
    ready = null;
  }

  function close() {
    clearTimeout(timer);version++;loading=false;queued=false;
    monitor.disconnect();
    if (active) {
      active.setAttribute('aria-expanded','false');
      active.removeAttribute('aria-controls');
      active.removeAttribute('aria-activedescendant');
    }
    menu?.remove();
    active = menu = null;
    matches = [];
  }
  // A view may be replaced by a job completion without a DOM blur event.
  const monitor = new MutationObserver(() => {
    if (active && !active.isConnected) close();
  });
  function place() {
    if (!active?.isConnected) return close();
    const box = active.getBoundingClientRect();
    const above = box.top - 10, below = innerHeight - box.bottom - 10;
    const up = below < 220 && above > below;
    const width = Math.min(innerWidth - 20, Math.max(282, box.width));
    Object.assign(menu.style, {
      width:width+'px', left:Math.max(10, Math.min(box.left, innerWidth-width-10))+'px',
      top:up ? 'auto' : box.bottom+4+'px', bottom:up ? innerHeight-box.top+4+'px' : 'auto',
      maxHeight:Math.min(332, up ? above : below)+'px'
    });
  }
  function paint() {
    const end = Math.min(offset+pageSize, matches.length);
    const choices = matches.slice(offset, end).map((q, i) =>
      `<div role="option" id="stk-${offset+i}" data-item="${offset+i}" aria-selected="false"
        aria-posinset="${offset+i+1}" aria-setsize="${matches.length}">
        <span>${esc(q.unpriced50?(q.name?q.name+' · 待补行情':'先按代码记录'):q.name||q.code)}</span><small>${esc(q.code)}</small></div>`);
    const hint = loading ? '正在检索沪深行情…' : personal(active)?'暂无匹配，可输入沪深股票六位代码后选择记录':strict(active) ? '未匹配已载入的股票，可换名称、代码或首字母' : '没有匹配，仍可直接输入代码';
    menu.innerHTML = `<div id="stock-choices" role="listbox" aria-label="匹配股票">${choices.join('')}</div>` +
      (!matches.length ? `<div class="stock-hint" role="status">${hint}</div>` : '') +
      (matches.length <= pageSize ? '' : `<div class="stock-pages">
        <button type="button" data-step="-1" tabindex="-1" ${offset ? '' : 'disabled'}>上一页</button>
        <small>${offset+1}–${end} / ${matches.length}</small>
        <button type="button" data-step="1" tabindex="-1" ${end===matches.length ? 'disabled' : ''}>下一页</button></div>`);
    menu.scrollTop = 0;
    active.removeAttribute('aria-activedescendant');
  }
  function open(el, query) {
    if (composing.has(el) || !el.isConnected) return;
    if (active !== el) {
      close();
      active = el;
      menu = document.createElement('div');
      menu.className = 'stock-menu';
      menu.dataset.stockList = '';
      menu.addEventListener('mousedown', ev => ev.preventDefault());
      menu.addEventListener('click', ev => {
        const item = ev.target.closest('[data-item]'), step = ev.target.closest('[data-step]');
        if (item) choose(Number(item.dataset.item));
        if (step && !step.disabled) {
          offset += Number(step.dataset.step) * pageSize;
          index = -1;
          paint();
        }
      });
      (el.closest('dialog[open]') || document.body).appendChild(menu);
      monitor.observe(document.body, {childList:true,subtree:true});
      el.setAttribute('aria-controls','stock-choices');
      el.setAttribute('aria-expanded','true');
      place();
    }
    const kind = el.dataset.stockInput;
    const digits = kind === 'prefix' && /^\d+$/.test(query);
    matches = find(source(el), query, q => allowed(kind, q.code) && (!digits || q.code.startsWith(query)));
    index = -1;
    offset = 0;
    const id=++version;
    clearTimeout(timer);
    const scope=ui().state().workBadge50?.scope;
    const more=kind==='loaded'&&['watch','rule','position'].includes(el.form?.dataset.form)&&
      ui().live()&&(scope?.count||personal(el)&&scope?.listed);
    const manualChoice=()=>{
      const code=normalize(query);
      if(personal(el)&&market.test(code)&&!matches.some(q=>q.code===code)){
        const name=ui().state().workBadge50?.unpriced?.[code]?.name||'';
        matches.push({code,name,unpriced50:true});
      }
    };
    loading=!!more&&matches.length<pageSize;
    queued=false;
    if(!loading)manualChoice();
    paint();
    if(loading)timer=setTimeout(async()=>{
      let result;
      try{result=await ui().call('market50',{term:query});}
      catch{ /* Keep existing choices available when the library changes. */ }
      if(id!==version||active!==el||!el.isConnected||composing.has(el))return;
      loading=false;
      const seen=new Set(matches.map(q=>q.code));
      for(const q of result?.rows||[]){
        if(seen.has(q.code))continue;
        if(q.price&&!q.preview&&q.quality!=='报价冲突')matches.push({...q,cached50:true});
        else if(personal(el)&&market.test(q.code))matches.push({code:q.code,name:q.name,unpriced50:true});
      }
      manualChoice();
      if(queued&&matches.length){choose(0);return;}
      // Do not take a keyboard selection away if the local menu was already in use.
      const y=menu.scrollTop;
      paint();place();
      if(index>=0){
        const choice=menu.querySelector('#stk-'+index);
        if(choice){choice.setAttribute('aria-selected','true');el.setAttribute('aria-activedescendant',choice.id);}
        menu.scrollTop=y;
      }
    },query?80:0);
  }
  async function choose(i) {
    const el = active, q = matches[i];
    if (!q) return;
    close();
    if (!el.isConnected) return;
    if(q.cached50){
      const id=version, original=el.value;
      try{
        if(!await ui().adopt50(q.code))return;
      }catch(err){if(el.isConnected)ui().toast(err.message);return;}
      if(id!==version||composing.has(el)||!el.isConnected||el.value!==original)return;
    }
    if(q.unpriced50&&personal(el)){
      el.dataset.manualCode50=q.code;
      el.dataset.manualName50=q.name||'';
    }else delete el.dataset.manualCode50;
    el.value = q.code;
    el.dispatchEvent(new Event('input',{bubbles:true}));
    if (!strict(el)) el.dispatchEvent(new Event('change',{bubbles:true}));
  }
  function validate(el) {
    const q = selected(el);
    if (strict(el)) {
      el.setCustomValidity(!q && el.value ? '请从候选中选择一只股票' : '');
      const warning=el.form?.querySelector('[data-manual-warning50]');
      if(warning)warning.hidden=!q?.unpriced50;
      const name = el.parentElement.querySelector('.stock-selected');
      if (name) name.textContent = q?.name || '';
    }
    return q;
  }

  document.addEventListener('focusin', ({target:el}) => {
    if (!el.matches(selector) || el === ready) return;
    const q = validate(el);
    if (q) el.select();
    open(el, q ? '' : el.value);
  });
  document.addEventListener('click', ({target:el}) => {
    if (el.matches(selector) && el !== active) open(el, selected(el) ? '' : el.value);
  });
  document.addEventListener('focusout', ({target:el}) => {
    commit(el);
    if (el === active) close();
  });
  document.addEventListener('input', ({target:el}) => {
    if (!el.matches(selector)) return;
    el.removeAttribute('aria-invalid');
    const code = normalize(el.value);
    if ((isStock.test(code) || (el.dataset.stockInput==='prefix' && /^\d{1,6}$/.test(code))) &&
        code !== el.value) el.value = code;
    if(el.value!==el.dataset.manualCode50)delete el.dataset.manualCode50;
    const q = validate(el);
    if (q && el.value === q.code) {
      if (active === el) close();
      if (strict(el) && q.code !== el.dataset.chosen) {
        el.dataset.chosen = q.code;
        el.dispatchEvent(new Event('change',{bubbles:true}));
      }
    } else if (document.activeElement === el) open(el, el.value);
  });
  document.addEventListener('invalid', ev => {
    const el = ev.target;
    const picker = el.form?.querySelector('[data-stock-input]:invalid');
    if (picker && picker !== el && strict(picker)) {
      ev.preventDefault();
      return;
    }
    if (!el.matches(selector) || !strict(el)) return;
    // A native validation balloon can obscure the first matching option.
    ev.preventDefault();
    el.setAttribute('aria-invalid','true');
    el.focus();
    ui().toast(personal(el)?'请选择匹配股票。无报价时请输入六位代码并选中记录项':'请先输入并选定一只已载入的股票');
  }, true);
  document.addEventListener('submit', ev => {
    const el = ev.target.querySelector(selector);
    if (composing.has(document.activeElement) || (el && strict(el) && !validate(el))) {
      ev.preventDefault();
      ev.stopImmediatePropagation();
      el?.reportValidity();
    }
  }, true);
  document.addEventListener('keydown', ev => {
    const el = ev.target;
    if (!el.matches?.(selector) || ime(ev)) return;
    if (ev.key === 'Enter' && strict(el) && active !== el) {
      // Confirming a typed code must never implicitly save a position.
      ev.preventDefault();
      if (!validate(el)) open(el,el.value);
      else el.form?.querySelector('select:not([disabled]),input[type=number],textarea')?.focus();
      return;
    }
    if (el.dataset.stockInput === 'prefix' && ev.key === 'Enter' && index < 0 && /^\d{0,6}$/.test(el.value)) {
      close();
      return;
    }
    const arrow = ev.key === 'ArrowDown' || ev.key === 'ArrowUp';
    if (!arrow && !(el === active && ['Escape','Enter'].includes(ev.key))) return;
    ev.preventDefault();
    ev.stopImmediatePropagation();
    if (ev.key === 'Escape') return close();
    if (ev.key === 'Enter') {
      if (index < 0 && (selected(el) || !el.value.trim())) return close();
      if (matches.length) choose(index < 0 ? offset : index);
      else if(loading)queued=true;
      else if (!strict(el)) {close();el.form?.requestSubmit();}
      return;
    }
    if (el !== active) open(el,selected(el) ? '' : el.value);
    if (!matches.length) return;
    const direction = ev.key === 'ArrowDown' ? 1 : -1;
    index = index < 0 ? (direction === 1 ? offset : Math.min(offset+pageSize,matches.length)-1)
      : (index + direction + matches.length) % matches.length;
    if (index < offset || index >= offset + pageSize) {
      offset = Math.floor(index/pageSize)*pageSize;
      paint();
    }
    const item = document.getElementById('stk-'+index);
    menu.querySelector('[aria-selected=true]')?.setAttribute('aria-selected','false');
    item.setAttribute('aria-selected','true');
    el.setAttribute('aria-activedescendant',item.id);
    item.scrollIntoView({block:'nearest'});
  });
  window.addEventListener('resize', close);
  document.addEventListener('scroll', ev => {
    if (menu && !menu.contains(ev.target) && ev.target !== active) close();
  }, true);
  window.StockInput = {field, attrs, find, close, focus, prefix,
    marketCode:code=>market.test(code), register:(name, get)=>pools.set(name,get)};
})();
