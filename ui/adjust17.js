/* Individual-stock chart wrapper. Quotes, trade markers and minutes are always sourced from detail. */
(() => {
  'use strict';
  let current, pending = '', saved;
  const header = 'kind,date,cash,bonus,transfer,resume,source';
  const labels = {raw:'不复权', qfq:'前复权', hfq:'后复权'};
  const escapeCell = value => '"' + String(value || '').replaceAll('"', '""') + '"';
  const nav = '<div class="aj-tabs" role="group" aria-label="日线和周线复权方式">' +
    Object.entries(labels).map(([k,v]) => `<button type="button" data-adjust="${k}">${v}</button>`).join('') + '</div>';

  window.receiveAdjust17 = function(msg) {
    const jobs = msg.jobs || msg.state?.jobs;
    if (pending && (msg.adjust17 === pending || (jobs && !jobs.includes('syncAdjust17')))) {
      pending = '';
      current?.controls();
    }
    if (current && msg.adjust17 === current.code) current.refresh();
  };

  window.renderAdjust17 = function(container, data) {
    const code = data.quote?.code;
    if (!/^\d{6}$/.test(code)) return window.renderChart(container, data);
    const {esc, call, toast, live} = window.RadarUI;
    const key = code + '-' + live();
    const state = (saved?.key === key ? saved : null);
    const root = document.createElement('section');
    root.className = 'adjust17';
    root.innerHTML = `
      <div class="aj-nav">${nav}
        <button type="button" class="aj-more" data-aj="show" aria-expanded="false">公司行动 <span></span> ▾</button>
        ${live()?'<button type="button" data-aj="sync">同步复权资料</button>':''}
      </div>
      <div class="aj-note" aria-live="polite"></div>
      <div class="aj-body" hidden>
        <div class="aj-summary"></div>
        <details class="aj-edit">
          <summary>补录公司行动或导入 CSV</summary>
          <form>
            <label>事项<select name="kind"><option>分红送转</option><option>上市</option><option>停牌</option></select></label>
            <label><span class="aj-date">除权除息日</span><input name="date" type="date" required></label>
            <label data-only="停牌" hidden>复牌日（可空）<input name="resume" type="date"></label>
            <label data-only="分红送转">每 10 股派息（元）<input name="cash" type="number" min="0" step="any" placeholder="税前"></label>
            <label data-only="分红送转">每 10 股送股<input name="bonus" type="number" min="0" step="any" placeholder="股"></label>
            <label data-only="分红送转">每 10 股转增<input name="transfer" type="number" min="0" step="any" placeholder="股"></label>
            <label class="aj-source">来源<input name="source" maxlength="80" required placeholder="公告标题或出处"></label>
            <button type="submit" class="btn">保存记录</button>
          </form>
          <div class="aj-hint">记录仅用于 ${esc(code)}。同类同日更新本地项，上市日只保留一条本地记录。分配方案按每 10 股填写。</div>
          <details><summary>批量导入本股 CSV</summary>
            <div class="aj-hint">按下列表头粘贴或选择 UTF-8 文件。事项填分红送转、上市或停牌，空列保留逗号。最多 500 条。</div>
            <textarea rows="4" spellcheck="false" aria-label="公司行动 CSV">${header}\n</textarea>
            <div class="aj-nav"><input type="file" accept=".csv,text/csv" aria-label="选择 CSV"><button type="button" class="btn" data-aj="import">导入本股记录</button></div>
          </details>
        </details>
        <div class="aj-events"></div>
        <div class="aj-factors"></div>
        <div class="aj-hint">新浪财经累计因子优先，同日分红不重复计算。缺因子时，仅用区间内已知分红送转及前收盘推算，可能遗漏配股等事项。上市和停牌资料仅作标注，不据缺失日线推断停牌。请核对公告。</div>
      </div>`;
    container.before(root);
    const get = selector => root.querySelector(selector);
    const form = get('form'), fields = form.elements;
    let cleanup = window.renderChart(container, data), dead = false, revision = 0;
    let mode = 'raw', requested = state?.mode || 'raw', events = [], minute = false, status = '';
    const note = get('.aj-note'), body = get('.aj-body'), sync = get('[data-aj=sync]');
    const chartBtn = k => container.querySelector(`[data-sr-chart="${k}"]`);
    const active = () => container.querySelector('[data-sr-chart][aria-pressed=true]')?.dataset.srChart;

    function controls() {
      for (const button of root.querySelectorAll('[data-adjust]')) {
        button.setAttribute('aria-pressed', button.dataset.adjust === mode);
        button.disabled = minute;
      }
      if (sync) {
        sync.disabled = !!pending;
        sync.textContent = pending === code ? '同步中…' : '同步复权资料';
      }
      note.textContent = minute ? '分时按原始报价显示。复权仅应用于日 K 和周 K。' : status;
    }
    function show(open) {
      body.hidden = !open;
      get('[data-aj=show]').setAttribute('aria-expanded', open);
    }
    function kind() {
      const choice = fields.kind.value;
      get('.aj-date').textContent = choice === '分红送转' ? '除权除息日' : choice+'日';
      for (const group of root.querySelectorAll('[data-only]')) {
        group.hidden = choice !== group.dataset.only;
        group.querySelector('input').disabled = group.hidden;
      }
    }
    fields.kind.onchange = kind;
    kind();
    if (state) {
      show(state.open);
      for (const [k,v] of state.fields) fields[k].value = v;
      kind();
      get('.aj-edit').open = state.edit;
      get('textarea').value = state.csv;
      get('.aj-edit details').open = state.batch;
      if (state.period) chartBtn(state.period)?.click();
    }
    function describe(info) {
      const last = data.bars.at(-1)?.date || '';
      events = info.events;
      const listed = events.find(a => a.kind==='上市' && a.manual) || events.find(a=>a.kind==='上市');
      const stops = events.filter(a=>a.kind==='停牌').length;
      const pairs = Object.entries(info.factors);
      get('.aj-more span').textContent = events.length || '';
      const stamps = Object.entries(info.fetched).map(([k,t]) =>
        `${({factors:'因子',listing:'上市',bonus:'分红'})[k]} ${esc(t)}`).join(' · ');
      get('.aj-summary').innerHTML = `<b>上市日 ${esc(listed?.date || '未知')}</b> · 停牌 ${stops ? '已录 '+stops+' 段':'未录入'} ·
        ${pairs.length ? '累计因子 '+pairs.length+' 条':'尚无在线因子'}
        <div class="aj-hint">${stamps?'新浪财经获取时间　'+stamps:'可手动补录。'+(live()?'同步将查询新浪财经的因子、分红和上市日期。':'模拟行情仅使用本地资料。')}</div>`;
      get('.aj-events').innerHTML = events.length ? `
        <table><thead><tr><th>生效日</th><th>事项</th><th>来源</th><th></th></tr></thead><tbody>
          ${events.map((a,i)=>{
            const detail = a.kind==='分红送转' ? '10 股'+
              (a.cash?' 派 '+a.cash+' 元':'')+(a.bonus?' 送 '+a.bonus+' 股':'')+(a.transfer?' 转 '+a.transfer+' 股':'') :
              a.kind==='停牌' ? (a.resume?'停牌至 '+a.resume+' 复牌':'停牌，复牌日未知') : '上市';
            const caption = a.kind==='分红送转' ? (a.register?'登记日 '+a.register+' · ':'')+'除权除息日 '+a.date : a.kind;
            return `<tr><td title="${esc(caption)}">${esc(a.date)}${last&&a.date>last?'<small>超出日线末日</small>':''}</td>
              <td>${esc(detail)}</td><td>${esc((a.manual?'本地 · ':'')+a.source)}</td>
              <td>${a.manual?`<button type="button" data-aj="edit" data-index="${i}">编辑</button><button type="button" data-aj="delete" data-index="${i}">移除</button>`:''}</td></tr>`;
          }).join('')}</tbody></table>` : '<div class="aj-hint">暂无公司行动资料。</div>';
      get('.aj-factors').innerHTML = pairs.length ? `<details><summary>查看新浪财经累计因子 · ${esc(pairs[0][0])} 起</summary>
        <div>${pairs.reverse().map(([d,f])=>`<p>${esc(d)}　× ${esc(f)}</p>`).join('')}</div></details>` : '';
    }
    function redraw(info, next) {
      if (mode === 'raw' && next === 'raw') return;
      const period = active() || 'day';
      const toggles = ['5','10','20','macd','avg'].map(k => [k, chartBtn(k)?.getAttribute('aria-pressed')]);
      cleanup();
      cleanup = window.renderChart(container, next==='raw' ? data : {...data,bars:info.bars,cost:null});
      for (const [k,on] of toggles) if (on && (on==='true') !== (k!=='macd')) chartBtn(k).click();
      if (period !== 'day') chartBtn(period)?.click();
      mode = next;
    }
    async function refresh(next = requested) {
      requested = next;
      const id = ++revision;
      controls();
      try {
        const info = await call('adjust17',{code,mode:next});
        if (dead || id !== revision) return;
        describe(info);
        redraw(info, next);
        const cache = info.fetched.factors;
        status = next === 'raw' ? (cache?'新浪财经因子 · 获取于 '+cache:'') :
          `${labels[next]} · 基准 ${info.anchor} · ${cache?'新浪财经 '+cache:'仅按本地记录'}${info.estimated.length?' · 推算 '+info.estimated.length+' 次':''} · 量额不变，隐藏成本线`;
        if (next!=='raw' && cache && cache.slice(0,10) < data.bars.at(-1)?.date) status += ' · 因子缓存早于最新行情，请同步';
      } catch (error) {
        if (dead || id !== revision) return;
        requested = 'raw';
        redraw(null,'raw');
        if (next !== 'raw') {
          const info = await call('adjust17', {code,mode:'raw'}).catch(() => null);
          if (dead || id !== revision) return;
          if (info) describe(info);
        }
        const issue = !live() && error.message.includes('暂无可用因子')
          ? '模拟行情可手动补录区间内的分红送转' : error.message;
        status = issue + '。当前显示不复权。';
        show(true);
        toast(issue);
      }
      controls();
    }
    async function save(csv) {
      await call('importActions17',{code,csv});
      if (!dead) await refresh();
    }
    form.onsubmit = async e => {
      e.preventDefault();
      const values = new FormData(form);
      try {
        await save(header+'\n'+header.split(',').map(k=>escapeCell(values.get(k))).join(','));
        form.reset();
        kind();
      } catch (err) {toast(err.message);}
    };
    get('input[type=file]').onchange = async e => {
      const file = e.target.files[0];
      if (!file) return;
      try {
        if (file.size > 512000) throw Error('文件过大，请分批导入');
        get('textarea').value = new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
      } catch (err) {toast('读取失败，请核对 UTF-8 编码和文件大小');}
    };
    root.onclick = async e => {
      const button = e.target.closest('button');
      if (!button) return;
      const {aj, adjust, index} = button.dataset;
      try {
        if (adjust) return refresh(adjust);
        if (aj==='show') show(body.hidden);
        if (aj==='sync' && !pending) {
          pending = code;
          controls();
          try { await call('syncAdjust17',{code}); }
          catch (error) {pending=''; controls(); throw error;}
        }
        if (aj==='import') await save(get('textarea').value);
        if (aj==='edit') {
          const a = events[index];
          get('.aj-edit').open = true;
          for (const k of header.split(',')) fields[k].value = a[k] ?? '';
          kind();
          fields.source.focus();
        }
        if (aj==='delete') {button.textContent='确认移除'; button.dataset.aj='confirm';}
        if (aj==='confirm') {
          const a = events[index];
          await call('deleteAction17',{code,kind:a.kind,date:a.date});
          if (!dead) await refresh();
        }
      } catch (err) {toast(err.message);}
    };
    function periodChange(e) {
      const period = e.target.closest('button')?.dataset.srChart;
      if (!['minute','day','week'].includes(period)) return;
      minute = period==='minute';
      controls();
    }
    container.addEventListener('click',periodChange);
    current = {code,refresh,controls};
    minute = state?.period==='minute' || (!data.bars.length && !!data.intraday?.length);
    refresh();
    return () => {
      dead = true;
      saved = {key, mode:requested, open:!body.hidden, period:active(), fields:[...new FormData(form)],
        edit:get('.aj-edit').open, csv:get('textarea').value, batch:get('.aj-edit details').open};
      queueMicrotask(()=>{saved=null;});
      current = null;
      container.removeEventListener('click',periodChange);
      cleanup();
      root.remove();
    };
  };
})();
