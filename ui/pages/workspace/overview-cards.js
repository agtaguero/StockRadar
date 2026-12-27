/* The two overview cards keep their input nodes through quote updates.
   Queries and unsaved drafts live only as long as this overview. */
'use strict';
RadarUI.makeHomeCards471 = function(deps) {
  const {state, stocks, quote, icon, esc, alertList, balance, editor, toast, call, update} = deps;
  const normal = s => String(s ?? '').normalize('NFKC').trim().toUpperCase();
  const records = new WeakMap();
  const rule = op => op === 'rule';
  const label = op => rule(op) ? '监测动态' : '持仓概览';
  const field = op => `<div class="home-browse">
    <div class="home-filter">${icon('search',16)}
      <input id="home-${op}-search" type="text" aria-label="搜索与筛选${label(op)}"
        placeholder="${rule(op)?'搜股票、简拼或提醒内容':'搜持仓，或输入股票添加'}"
        autocomplete="off" spellcheck="false" maxlength="48" role="combobox" aria-autocomplete="list"
        aria-expanded="false" aria-controls="home-${op}-choices">
      <button type="button" title="清空筛选" aria-label="清空${label(op)}筛选" data-clear-home>${icon('close',15)}</button>
    </div>
    <div class="home-choices" id="home-${op}-choices" role="listbox" aria-label="选择股票录入"></div>
    <div class="home-feedback" role="status"></div>
    <div class="home-summary"></div>
  </div><div class="home-entry"></div>`;

  function replace(node, markup) {
    if (node._markup !== markup) {
      node.innerHTML = markup;
      node._markup = markup;
    }
  }
  function highlight(s, code) {
    const el = s.choices.querySelector(`[data-choose-home="${code}"]`);
    s.selected = el?.dataset.chooseHome;
    s.choices.querySelector('[aria-selected=true]')?.setAttribute('aria-selected','false');
    s.input.removeAttribute('aria-activedescendant');
    if (el) {
      el.setAttribute('aria-selected','true');
      s.input.setAttribute('aria-activedescendant',el.id);
    }
  }
  function cached(s,data,needed){
    const scope=data.workBadge50?.scope;
    const stamp=scope?.observed||(!rule(s.op)&&scope?.listed?scope.date+' '+scope.listed:'');
    const key=needed&&stamp&&s.term&&data.mode==='live'?stamp+' '+s.term:'';
    if(s.key!==key){
      s.key=key;s.more=[];
      clearTimeout(s.timer);
      if(key)s.timer=setTimeout(async()=>{
        try{
          const d=await call('market50',{term:s.term});
          if(key!==s.key||!s.root.isConnected||state().mode!==data.mode)return;
          s.more=d.rows.filter(r=>!quote(r.code)&&(
            r.price&&!r.preview&&r.quality!=='报价冲突'||!rule(s.op)&&RadarUI.StockInput.marketCode(r.code)
          )).slice(0,4);
          draw(s);
        }catch{/* Keep the immediate local matches available if the market cache is busy. */}
      },90);
    }
    return s.more||[];
  }
  function draw(s) {
    if (s.draft) return;
    const {op,term} = s;
    const data = state();
    const base = rule(op) ? data.alerts : data.positions;
    const identity=code=>quote(code)||data.workBadge50?.unpriced?.[code];
    const rows = term ? base.filter(r=>{
      const q = identity(r.code);
      return [r.code, q?.name, q?.initials, r.message].some(x=>normal(x).includes(term));
    }) : base;
    // Make a matching holding editable even if many other names start the same way.
    const preferred = !term || rule(op) ? [] : rows.map(p=>identity(p.code)).filter(Boolean).slice(0,4);
    const candidates = term ? [...new Set([...preferred,...RadarUI.StockInput.find(stocks(),term,null,4)])] : [];
    for(const q of cached(s,data,candidates.length<3)){
      if(!quote(q.code)&&!candidates.some(item=>q.code===item.code))candidates.push(q);
    }
    s.codes = candidates.slice(0,3).map(q=>q.code);
    const choices = candidates.slice(0,3).map(q=>{
      const held = data.positions.some(p=>p.code===q.code);
      const action = rule(op) ? '设监测' : held ? '编辑持仓' : '添加持仓';
      return `<button type="button" role="option" tabindex="-1" id="home-${op}-${q.code}"
        aria-selected="false" data-choose-home="${q.code}"><span>${esc(q.name)}</span>
        <small>${q.code}</small><b>${action}${icon('right',13)}</b></button>`;
    }).join('');
    replace(s.choices, choices);
    s.input.setAttribute('aria-expanded',String(!!choices));
    highlight(s,s.selected);
    const pages = Math.ceil(rows.length/5);
    s.page = Math.max(0,Math.min(s.page,pages-1));
    const status = rule(op) ? `${rows.length} 条匹配动态` : `${rows.length} 只匹配持仓`;
    const paging = rule(op) && pages>1 ? `<span class="home-pages">
      <button type="button" data-home-step="-1" ${s.page?'':'disabled'}>上一页</button>
      ${s.page+1}/${pages}<button type="button" data-home-step="1" ${s.page+1<pages?'':'disabled'}>下一页</button></span>` : '';
    const load = data.mode==='live' && RadarUI.StockInput.marketCode(term) && !quote(term)&&!s.codes.includes(term);
    const manual = load&&!rule(op)?`　<button class="link" data-a="position" data-v="${term}">先记持仓</button>`:'';
    const hint = load ? `<button class="link" data-a="load" data-v="${term}">联网查询 ${term}</button>${manual}`
      : !stocks().length&&!data.workBadge50?.scope?.count&&!choices ? (!rule(op)&&data.mode==='live'?'可输入沪深六位代码先记持仓':'请先在沪深行情更新股票')
      : candidates.length>3 ? '继续输入缩小范围' : !choices && !rows.length ? '请换名称、代码或简拼' : '';
    replace(s.status,term ? `<span>${status}</span>${paging || (hint ? `<span>${hint}</span>` : '')}` : '');
    replace(s.summary,term && !rows.length ? '' : rule(op)
      ? alertList(rows,s.page*5) : balance(rows,!!term));
  }

  function position(code) {
    const p = state().positions.find(p=>p.code===code);
    return p && [p.cost,p.qty].join('/');
  }
  async function begin(s, code) {
    if (!s.codes.includes(code) || s.adopting || s.draft) return;
    if(!quote(code)){
      const cached=s.more?.find(q=>q.code===code);
      if(!cached?.price||cached.preview||cached.quality==='报价冲突'){
        if(!rule(s.op)&&state().mode==='live')editor(s.op,code);
        return;
      }
      const term=s.term,mode=state().mode;
      s.adopting=true;
      try{
        const r=await call('adopt50',{code});
        if(r.state.mode!==mode||mode!==state().mode||term!==s.term||!s.root.isConnected)return;
        update(r.state);
      }catch(err){toast(err.message);return;}
      finally{s.adopting=false;}
      if(!quote(code)||s.draft||!s.root.isConnected)return;
    }
    const body = editor(s.op,code,null,true);
    if (!body) return;
    s.draft = {code, position:position(code)};
    s.root.classList.add('home-editing');
    s.entry.innerHTML = body;
    const field = s.entry.querySelector('select,input[type=number]');
    field.focus();
    field.select?.();
    s.entry.scrollIntoView({block:'nearest'});
  }
  function finish(s, clear) {
    if (s.busy) return;
    s.draft = null;
    s.root.classList.remove('home-editing');
    s.entry.replaceChildren();
    if (clear) {
      s.term = s.input.value = '';
      s.selected = null;
      s.page = 0;
    }
    draw(s);
    if (!clear) {
      s.input.focus({preventScroll:true});
      s.input.select();
    }
  }
  async function save(form, params) {
    const s = records.get(form.closest('[data-home-card]'));
    if (!s?.draft || s.busy || s.draft.code!==params.code) return;
    if (!quote(params.code)) return toast('该股票已不在当前行情中，请取消后重新选择');
    if (!rule(s.op) && s.draft.position!==position(params.code))
      return toast('该持仓已更新，请取消后重新核对成本和数量');
    const mode = state().mode;
    s.busy = true;
    form.inert = true;
    try {
      const result = await call(s.op, params);
      if (mode!==state().mode) return;
      s.busy = false;
      finish(s,true);
      update(result, params.code+(rule(s.op)?' 监测已保存，触发后显示动态':' 手工持仓已保存'));
    } catch (err) {
      toast(err.message);
    } finally {
      s.busy = false;
      form.inert = false;
    }
  }

  function listen(root) {
    const s = {
      root,op:root.dataset.homeCard,term:'',page:0,codes:[],
      input:root.querySelector('.home-filter input'), choices:root.querySelector('.home-choices'),
      status:root.querySelector('.home-feedback'), summary:root.querySelector('.home-summary'),
      entry:root.querySelector('.home-entry')
    };
    records.set(root,s);
    s.input.addEventListener('input',()=>{
      s.term = normal(s.input.value);
      s.selected = null;
      s.page = 0;
      draw(s);
      if (s.term && document.activeElement===s.input) {
        requestAnimationFrame(()=>{
          if (s.input===document.activeElement && s.term)
            (s.codes.length ? s.choices : s.status).scrollIntoView({block:'nearest'});
        });
      }
    });
    const clear = ()=>{
      s.input.value = '';
      s.input.dispatchEvent(new Event('input',{bubbles:true}));
      s.input.focus({preventScroll:true});
    };
    root.addEventListener('click',ev=>{
      const el = ev.target.closest('button');
      if (!el) return;
      if (el.hasAttribute('data-clear-home')) clear();
      if (el.hasAttribute('data-cancel-home')) finish(s,false);
      if (el.dataset.chooseHome) begin(s,el.dataset.chooseHome);
      if (el.dataset.homeStep) { s.page += Number(el.dataset.homeStep); draw(s); }
    });
    root.addEventListener('keydown',ev=>{
      if (document.querySelector('#overlay > *,dialog[open]')) return;
      if (ev.key==='Escape') {
        ev.preventDefault();
        if (s.draft) finish(s,false);
        else if (s.input.value) clear();
        else s.input.blur();
      } else if (s.draft) {
        if (ev.key==='Enter' && ev.target.tagName==='INPUT') ev.preventDefault();
      } else if (ev.target===s.input && s.codes.length) {
        const i = s.codes.indexOf(s.selected), n = s.codes.length;
        if (ev.key==='ArrowUp' || ev.key==='ArrowDown') {
          ev.preventDefault();
          const j = ev.key==='ArrowDown' ? (i+1)%n : i<=0 ? n-1 : i-1;
          highlight(s,s.codes[j]);
        } else if (ev.key==='Enter') {
          ev.preventDefault();
          if (i>=0 || n===1) begin(s,s.codes[Math.max(0,i)]);
          else toast('有多只匹配股票，请用上下键选择后回车');
        }
      }
    });
    return s;
  }
  function refresh() {
    for (const root of document.querySelectorAll('main [data-home-card]')) {
      root.querySelector('.home-add').disabled = !stocks().length&&!state().workBadge50?.scope?.count&&
        (rule(root.dataset.homeCard)||state().mode!=='live');
      draw(records.get(root) || listen(root));
    }
  }
  return {field,refresh,save};
};
