/* Stock details, linked forms and chart cleanup share one dialog lifetime. */
'use strict';
RadarUI.makeStockDialog = ({model, controls, render, toast, call}) => {
  const {
    $, icon, esc, btn, top, tag, stateTag, score, fixed, live, empty, color, ratio, num,
    sourceLabel, quoteTime, warn, tab, starred, named, types, groups, field, options
  } = controls;
  let detailCode, currentDetail, chartCleanup;
  let detailRevision = 0;
  function closeModal() {
    RadarUI.StockInput.close();
    ++detailRevision;
    if (chartCleanup) chartCleanup();
    chartCleanup = null;
    detailCode = '';
    currentDetail = null;
    $('overlay').innerHTML = '';
    $('popup').innerHTML = '';
    if (model.deferredPage) requestAnimationFrame(() => {
      if (model.page === model.deferredPage && !$('overlay').firstChild) render();
    });
  }

  function modal(title, body, cls = '') {
    closeModal();
    $('overlay').innerHTML =
      `<div class="modal ${cls}" role="dialog" aria-modal="true">${top(title,btn('close',icon('close',20),'dim'))}<div class="pad">${body}</div></div>`;
  }

  function signalInfo(s) {
    return `<div class="stack"><div class="line"><h3>${esc(s.strategy)}</h3>${stateTag(s.status)}<span>${score(s.score)} 分</span></div>
 <div class="stack" style="gap:5px">${Object.entries(s.parts).map(([k,v])=>`<div class="flex small"><span style="min-width:45px">${esc(k)}</span><div class="meter"><i style="width:${v}%"></i></div>${v}</div>`).join('')}</div>
 <div class="levels">${[['支撑参考',s.support],['上方参考',s.resistance],['失效参考',s.stop]].map(([k,v])=>`<div><small>${k}</small>${fixed(v)}</div>`).join('')}</div>
 <div><h3>评分依据</h3><div class="evidence">${s.reasons.map(t=>`<p>${esc(t)}</p>`).join('')}</div></div>
 <div><h3>风险观察　${tag(s.risk+'风险',s.risk==='高'?'bad':s.risk==='中'?'wait':'good')}</h3>
 <div class="evidence">${(s.risks.length?s.risks:['暂未命中额外风险项，仍需留意市场波动。']).map(t=>`<p class="caution">${esc(t)}</p>`).join('')}</div></div></div>`;
  }
  async function detail(code, refresh = true, preference = '') {
    const need = live() && refresh;
    const revision = ++detailRevision;
    if (!model.quotes[code]) {
      if (model.data.opening?.rows.some(r=>r.code===code&&(r.time||r.close||r.halt||!refresh))) {
        return RadarUI.opening461.detail(code);
      }
      if (!need) return toast('未找到股票');
      modal('获取行情', empty('正在查询 ' + esc(code) + '…'));
      detailCode = code;
      await call('load', {
        code
      });
      return;
    }
    const data = await call('detail', {
        code
      }),
      q = data.quote;
    if (!refresh && detailCode === code) await chartCleanup?.dragEnd();
    if (revision !== detailRevision) return;
    const sameView = !refresh && detailCode === code;
    const scroll = sameView && $('overlay').querySelector('.modal')?.scrollTop;
    const focused = sameView && document.activeElement?.matches('#chart canvas');
    const isIndex = !/^\d{6}$/.test(code),
      p = model.data.positions.find(p => p.code === code);
    const chosen=preference||(!refresh&&detailCode===code?model.tabs.detail:'');
    const style=data.signals.find(s=>s.style===chosen)?.style||data.signals.slice().sort((a,b)=>b.score-a.score)[0]?.style;
    const title =
      `${esc(q.name)} <small class="num">${code}</small><span class="num ${color(ratio(q))}" style="font-size:20px">${fixed(q.price)}</span>${num(ratio(q))}`;
    const actions =
      `<div class="btns">${live()?btn('load','更新数据','btn','refresh',code):''}${!isIndex?
  btn('compare15','多策略','btn','spark',code)+btn('watch',starred(code)?'编辑自选':'加入自选','btn','star',code)+btn('position',p?'编辑持仓':'添加持仓','btn','wallet',code)+btn('rule','添加监测','primary','bell',code):''}</div>`;
    const info =
      `<div class="line"><small>${esc(q.quality)} · ${esc(sourceLabel(q.source))}　${esc(quoteTime(q))}　·　报价与评分不复权</small>${actions}</div>
 <div class="flex wrap" style="gap:22px">${[['今开',fixed(q.open)],['最高',fixed(q.high)],['最低',fixed(q.low)],['昨收',fixed(q.prev)],['成交额',q.amount?fixed(q.amount/1e8)+' 亿':'—'],['成交量',fixed(q.volume/10000)+' 万股']].map(([k,v])=>`<span><small>${k} </small> ${v}</span>`).join('')}</div>`;
    model.tabs.detail = style;
    modal(title, `<div class="stack">${info}<div class="${isIndex?'':'detailGrid'}">
 <div class="stack" style="align-content:start"><div id="chart"></div>
 ${isIndex?'':`<div class="btns wrap">${btn('profile50','个股资料','btn','profile50',code)+btn('stockFrom29','AI 投研','btn','ai29',code)}${btn('fundsFrom28','资金','btn','funds28',code)}${btn('financeFrom28','财务','btn','finance28',code)}${btn('eventsFrom29','公告','btn','events29',code)}${btn('reviewFrom20','个股诊断','btn','review20',code)}${btn('replayFrom23','盲盘训练','btn','replay23',code)}${btn('minuteFrom18','分钟 K','btn','minute18',code)}${btn('subscribe18','多策略提醒','btn','bell',code)}${btn('planFrom19','制定计划','btn','plan19',code)}</div>`}
 <small>日线按已有交易日显示。参考价和评分由技术规则计算，不代表上涨概率。</small>
 ${isIndex?'':`<div class="flex wrap smallGap"><small>行业与概念</small>${tag(data.industry||'未分类')}${(data.themes||[]).map(t=>tag(t,'violet')).join('')}${!data.themes?.length?'<small>暂无概念资料</small>':''}</div>`}
 ${starred(code)?.note?warn('我的笔记　'+esc(starred(code).note)):''}</div>
 ${isIndex?'':`<div class="stack" style="align-content:start"><div class="line"><div id="styleTab">${tab('detail',['短线','波段'])}</div>${btn('followDetail','策略提醒','link','bell')}</div>
 <div id="signal">${style?signalInfo(data.signals.find(s=>s.style===style)):warn('缺少有效日线或不符合评分条件。')}</div></div>`}
 </div></div>`, 'xl');
    detailCode = code;
    currentDetail = data;
    chartCleanup = RadarUI.renderAdjust17($('chart'), {
      ...data,
      prev: q.prev,
      cost: p?.cost,
      markers: model.data.records.filter(r => r.code === code).map(r => r.date)
    });
    if (scroll) $('overlay').querySelector('.modal').scrollTop = scroll;
    if (focused) $('chart').querySelector('canvas')?.focus({preventScroll:true});
    if (need) await call('load', {
      code
    });
  }

  function ideaAlert50(q,hint) {
    const reference=hint.value?`${hint.day} · ${hint.label} ${hint.value} 元 · 固定价，可改`:hint.issue;
    const choices=['below','above'].map(k=>[k,types[k]]);
    modal('设置股价提醒',`<form data-form="rule" data-idea-price>
      <input type="hidden" name="code" value="${esc(q.code)}">
      <div class="line">${named(q)}<strong>${fixed(q.price)} 元</strong></div>
      <small>打开时的报价 · ${esc(quoteTime(q))} · ${esc(sourceLabel(q.source))}</small>
      <div class="notice">${esc(reference)}</div>
      ${field('触发条件',`<select name="kind">${options(choices,'below')}</select>`)}
      ${field('提醒价（元）',`<input name="value" type="number" min="0.01" step="0.01" required value="${esc(hint.value||'')}">`)}
      ${field('冷却时间（分钟）','<input name="cooldown" type="number" min="1" max="1440" required value="30">')}
      <small>${live()?(model.data.config.auto?'程序运行时，按后续有效报价监测。':'自动刷新已关闭，需主动更新行情。'):'演示提醒只在示例库生效。'}不会买卖股票。</small>
      <div role="status" data-notice></div>
      <div class="btns"><div class="grow"></div><button type="button" data-a="close" class="btn">取消</button>
        <button type="submit" class="primary">保存提醒</button></div>
    </form>`);
    const form=$('overlay').querySelector('[data-idea-price]');
    const {kind,value}=form.elements;
    const change=()=>{
      const price=value.valueAsNumber;
      const existing=model.data.rules.find(r=>r.code===q.code&&r.kind===kind.value);
      const match=kind.value==='below'?q.price<=price:q.price>=price;
      const info=existing?`已有${existing.enabled?'':'已停用的'}同向提醒 · ${fixed(existing.value)} 元　`+
        btn('editRule','编辑原规则','link','',existing.id):match?'打开时的报价已满足条件，请核对方向和价格。':'';
      form.querySelector('[data-notice]').innerHTML=info;
      form.querySelector('[type=submit]').disabled=!!existing;
    };
    change();
    form.addEventListener('input',change);
    form.addEventListener('change',change);
    value.focus();
    value.select();
  }

  function editor(op, code, rule, inline = false) {
    const manual=live()&&['watch','position'].includes(op);
    if(!manual&&!model.stocks.length&&!model.data.workBadge50?.scope?.count)return toast('当前没有股票，请先在沪深行情更新全市场或在顶部输入代码查询');
    const pending=manual&&!!code&&!model.quotes[code]&&RadarUI.StockInput.marketCode(code);
    const q = model.quotes[code]||(pending?(model.data.workBadge50?.unpriced?.[code]||{code,name:'待补行情'}):null);
    if (code && !q) return toast('当前未载入这只股票，请先刷新行情');
    const p = model.data.positions.find(p => p.code === code), w = starred(code);
    let title, body;
    if (op === 'watch') {
      title = code && w ? '编辑自选' : '添加自选';
      body = field('分组', `<select name="group">${options(groups.map(g=>[g,g]),w?.group)}</select>`) +
        field('关注原因与计划',
          `<textarea name="note" maxlength="300" rows="4" placeholder="记录关注理由、风险或计划价位…">${esc(w?.note||'')}</textarea>`
          );
    } else if (op === 'position') {
      title = code && p ? '编辑持仓' : '添加持仓';
      body = field('每股成本（元）',
          `<input name="cost" type="number" min="0.0001" max="1000000000" step="any" required value="${p?.cost??q?.price??''}">`
          ) +
        field('持股数量（股）',
          `<input name="qty" type="number" min="1" max="1000000000" step="1" required value="${p?.qty??(pending?'':100)}">`) +
        '<small>保存后将替换该股票原有持仓，盈亏根据最新报价估算。</small>';
    } else {
      title = rule ? '编辑监测' : '添加监测';
      body = field('触发条件',
          `<select name="kind">${options(Object.entries(types).map(([k,v])=>[k,v+(['above','below'].includes(k)?'（元）':'（%）')]),rule?.kind)}</select>`
          ) +
        field('阈值（元或百分数，填正值）',
          `<input name="value" type="number" min=".0001" step="any" required value="${rule?.value??q?.price??''}">`) +
        field('冷却时间（分钟）',
          `<input name="cooldown" type="number" min="1" max="1440" required value="${rule?.cooldown??30}">`) +
        '<small>涨跌幅相对昨收，回撤从规则建立后观测到的最高价计算。相同股票与条件会更新原规则。</small>';
    }
    const removal = code && op === 'position' && p ? btn('clearPos', '移除持仓', 'danger', '', code) : code && op ===
      'watch' && w ? btn('clearWatch', '移除自选', 'danger', '', code) : '';
    const picker = code ?
      `<div class="line">${named(q)}<strong>${fixed(q.price)}</strong></div><input type="hidden" name="code" value="${q.code}">` :
      field('股票', RadarUI.StockInput.field(''))+(manual&&!model.stocks.length?'<small>暂无报价也可以输入沪深六位代码，从候选中选定后记录。</small>':'');
    const caution=manual?`${pending?`<input type="hidden" name="manualCode50" value="${q.code}">`:''}<small class="gold" data-manual-warning50 ${pending?'':'hidden'}>请核对代码，刷新时将查询行情。${op==='position'?'暂不计入市值和盈亏。':'暂不显示价格。'}</small>`:'';
    if (inline&&!pending) return `<form data-form="${op}" data-inline-home>
      <div class="home-stock"><strong>${esc(q.name)}</strong><small>${q.code}</small><span>${title}</span></div>
      <input type="hidden" name="code" value="${q.code}">${body}
      <div class="btns"><button type="button" class="btn" data-cancel-home>取消</button>
        <button type="submit" class="primary">保存</button></div></form>`;
    modal(title,
      `<form data-form="${op}">${rule?`<input type="hidden" name="id" value="${rule.id}">`:''}${picker}${caution}${body}<div class="btns">${removal}<div class="grow"></div><button type="button" data-a="close" class="btn">取消</button><button class="primary">保存</button></div></form>`
      );
    RadarUI.StockInput.focus($('overlay').querySelector('[data-stock-input]'));
    if(pending&&!model.data.workBadge50?.unpriced?.[code]&&model.data.workBadge50?.scope?.listed){
      const label=$('overlay').querySelector('.stockname');
      call('market50',{term:code}).then(result=>{
        const item=result.rows.find(row=>row.code===code);
        if(item?.name&&label?.isConnected)label.textContent=item.name;
      }).catch(()=>{}); // Keep the code if the local catalogue changes during editing.
    }
  }

  // Don't display an old stock's cost next to a new query. Keep edits if
  // the user cancels the change and selects the original code again.
  const previousInputs = new WeakMap();
  RadarUI.events.on('input', ({target:el}) => {
    const f=el.form;
    if (!f || el.name!=='code' || !el.dataset.chosen) return;
    const fields = f.dataset.form==='position' ? ['cost','qty'] :
      f.dataset.form==='rule' && ['above','below'].includes(f.elements.kind.value) ? ['value'] : [];
    if (!el.validity.valid && fields.length && !previousInputs.has(el)) {
      const prior = {code:el.dataset.chosen};
      for (const key of fields) {
        prior[key] = f.elements[key].value;
        f.elements[key].value = '';
      }
      previousInputs.set(el, prior);
    } else if (el.validity.valid && previousInputs.has(el)) {
      const prior = previousInputs.get(el);
      if (el.value===prior.code) for (const key of fields) f.elements[key].value = prior[key];
      previousInputs.delete(el);
    }
  });
  RadarUI.events.on('change', e => {
    const f = e.target.form;
    if (!f) return;
    const field = e.target.name;
    if (field === 'code' && e.target.dataset.stockInput) {
      if ((!model.quotes[e.target.value] && e.target.dataset.manualCode50!==e.target.value) || e.target.dataset.linked===e.target.value) return;
      e.target.dataset.linked = e.target.value;
    }
    if (f.dataset.form==='watch18' && ['code','strategy'].includes(field)) {
      const item=model.data.multiWatch.find(r=>r.code===f.elements.code.value&&r.strategy===f.elements.strategy.value);
      f.elements.closeOnly.checked=!!item?.closeOnly;
    }
    if(f.dataset.form==='subscribe' && ['code','style'].includes(field)){
      const r=model.data.subscriptions.find(s=>s.code===f.elements.code.value && s.style===f.elements.style.value);
      f.elements.closeOnly.checked=!!r?.closeOnly;
    }
    if (field === 'code' && f.dataset.form === 'position') {
      const p = model.data.positions.find(p => p.code === e.target.value);
      const q=model.quotes[e.target.value];
      f.elements.cost.value = p?.cost ?? q?.price ?? '';
      f.elements.qty.value = p?.qty ?? (q?100:'');
    }
    if (field === 'code' && f.dataset.form === 'watch') {
      const w = starred(e.target.value);
      f.elements.group.value = w?.group || '自选';
      f.elements.note.value = w?.note || '';
    }
    if ((field === 'kind' || field === 'code') && f.dataset.form === 'rule' && !f.hasAttribute('data-idea-price')) {
      f.elements.value.value = ['above', 'below'].includes(f.elements.kind.value) ? model.quotes[f.elements.code.value]?.price ?? '' : 3;
    }
  });

  function receive(msg) {
    const preview=$('overlay').querySelector('[data-op461]')?.dataset.op461;
    if (preview && msg.state && !RadarUI.opening461.detail(preview)) closeModal();
    if (!preview && msg.detail === detailCode && detailCode) detail(msg.detail, false).catch(e => toast(e.message));
    if (msg.message && detailCode && !model.quotes[detailCode] && !model.data.jobs.includes('detail')) closeModal();
  }

  return {
    modal, closeModal, signalInfo, editor, detail, ideaAlert50, receive,
    get code() { return detailCode; },
    pending(code) { detailCode = code; },
    selectStyle(val) {
      $('styleTab').innerHTML = tab('detail', ['短线', '波段']);
      const s = currentDetail.signals.find(s => s.style === val);
      if (s) $('signal').innerHTML = signalInfo(s);
    }
  };
};
