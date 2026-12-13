(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const ui = () => window.RadarUI;
  const esc = s => ui().esc(s);
  const icon = (key, size = 16) => ui().icon(key, size);
  const fmt = (n, d = 2) => ui().fmt(n, d);
  const pct = n => n == null ? '—' : fmt(n, 1) + '%';
  const tone = n => n > 0 ? 'up' : n < 0 ? 'dn' : '';
  const signed = n => (n > 0 ? '+' : '') + fmt(n);
  const pnl = n => `<b class="num ${tone(n)}">${signed(n)}</b>`;
  const option = (id, label, selected) => `<option value="${esc(id)}" ${id === selected ? 'selected' : ''}>${esc(label)}</option>`;
  const button = (key, text, cls = 'link', symbol = '', value = '') =>
    `<button type="button" class="${cls}" data-d20="${key}" data-value="${esc(value)}">${symbol ? icon(symbol) : ''}${text}</button>`;
  const heading = (key, text) => `<h2>${icon(key, 18)}${text}</h2>`;
  const groups = {strategy: '策略', month: '月份', holding: '持有期', tags: '标签'};
  const perPage = 20;
  let data, filters, group, page, editing, busy, version = 0;

  window.resetDiary20 = () => {
    ++version;
    data = editing = null;
    group = 'strategy';
    filters = {};
    page = 0;
    busy = false;
  };
  window.resetDiary20();

  function filter(key, title, values) {
    const current = filters[key] || '';
    const options = new Set([...values, current]);
    options.delete('');
    return `<select name="${key}" aria-label="${title}" title="${esc(current || title)}">${option('', title, current)}
      ${Array.from(options, value => option(value, value, current)).join('')}</select>`;
  }

  function accountName(a) {
    if (!a.id) return '手工日志';
    return a.name.startsWith('模拟') ? a.name : '模拟 · ' + a.name;
  }

  function toolbar() {
    const accounts = data.accounts.map(a => option(a.id, accountName(a), data.account));
    const extra = Object.entries({holding: '持有期', tag: '标签', deviation: '执行情况', planId: '计划编号'})
      .filter(([key]) => filters[key]).map(([key, title]) =>
        button('clear', `<span>${title} · ${esc(filters[key])}</span>${icon('close', 13)}`, 'tag', '', key));
    return `<form class="toolbar" id="d20Filters" autocomplete="off">
      <button type="button" class="btn" data-a="diaryFrom29">行为分析</button>
      <select id="d20Account" aria-label="选择日志账户" title="${esc(data.accounts.find(a => a.id === data.account)?.name)}">${accounts.join('')}</select>
      ${filter('month', '全部月份', data.months)}${filter('strategy', '全部策略', data.strategies)}
      <label class="d20-find">${icon('search')}<input type="search" name="query" value="${esc(filters.query)}" maxlength="60"
        aria-label="按代码、名称、标签或笔记筛选" title="输入代码、名称、标签或笔记后按回车查询" placeholder="代码、标签或笔记"></label>
      <button type="submit" class="link">查询</button>
      ${Object.values(filters).some(Boolean) ? button('reset', '重置') : ''}
      <div class="grow"></div><button type="button" data-d20="refresh" aria-label="刷新日志" title="刷新日志">${icon('refresh')}</button>
      <button type="button" data-d20="export" class="btn" title="导出当前筛选的全部记录，含笔记和关联计划快照" ${data.entries.length ? '' : 'disabled'}>${icon('save')}导出 CSV</button>
      ${data.account ? button('account', '模拟交易', 'primary', 'paper16') : button('new', '记一笔', 'primary', 'add')}
    </form>${extra.length ? `<div class="d20-chips">${extra.join('')}</div>` : ''}`;
  }

  function start() {
    const paper = data.account > 0;
    const plans = data.plans.slice(0, 5);
    const accounts = data.accounts.filter(a => a.id !== data.account);
    return `<div class="d20-grid">
      <section class="panel d20-start">
        ${heading(paper ? 'paper16' : 'diary20', paper ? '这个模拟账户还没有成交' : '记录第一笔已完成的交易')}
        <p>${paper ? '成交后，买卖记录自动出现在这里。可为每笔成交补充标签与笔记，卖出后查看盈亏。' :
          '填入实际买卖日期、价格、股数和费用，查看税费后的盈亏。也可以从计划簿带入股票与策略。'}</p>
        <div class="btns">${paper ? button('account', '前往模拟交易', 'primary', 'paper16') :
          button('new', '新增手工日志', 'primary', 'add') + button('plans', '打开计划簿', 'btn', 'plan19')}</div>
        <small>${paper ? '这里只能编辑复盘内容，成交数据只读。' : '手工日志独立保存在本机，不会下单或修改持仓。'}</small>
      </section>
      <section class="panel d20-start">
        ${!paper && plans.length ? heading('plan19', '从近期计划带入') + plans.map(p => button('from',
          `<span>${esc(p.name)}　${esc(p.code)}</span><small>${esc(p.strategy)}</small>${icon('right')}`, 'd20-choice', '', p.id)).join('') :
          heading('archive', '切换日志') + '<p>各账户分别统计。按策略、月份、持有期或标签查看已实现盈亏，并回看执行偏差。</p>' +
          (accounts.length ? accounts.slice(0, 4).map(a => button('switch',
            `<span>${esc(accountName(a))}</span>${icon('right')}`, 'd20-choice', '', a.id)).join('') :
            button('account', '前往模拟交易', 'btn', 'paper16'))}
      </section></div>`;
  }

  function metrics() {
    const s = data.summary;
    const metric = (label, value, sub, color = '') =>
      `<div><small>${label}</small><strong class="num ${color}">${value}</strong><small>${sub}</small></div>`;
    return `<section class="panel d20-metrics">
      ${metric('已实现净盈亏（元）', s.count ? signed(s.pnl) : '—', '成本收益率　' + ui().pct(s.returnPct), tone(s.pnl))}
      ${metric('胜率 · ' + fmt(s.count, 0) + ' 笔卖出', pct(s.winRate), `${s.wins} 盈　${s.losses} 亏　${s.flat} 平`)}
      ${metric('平均盈亏比', fmt(s.ratio), '均盈 ' + fmt(s.avgWin) + ' / 均亏 ' + fmt(s.avgLoss))}
      ${metric('最大连亏（笔）', s.count ? fmt(s.maxLosses, 0) : '—', '当前连亏　' + (s.count ? fmt(s.streak, 0) : '—'))}
      ${metric('已实现税费（元）', fmt(s.fees), '实际支付　' + fmt(s.paidFees))}
    </section>`;
  }

  function attribution() {
    const rows = data.groups[group];
    const max = rows.reduce((v, row) => Math.max(v, Math.abs(row.pnl)), 0);
    const tabs = Object.entries(groups).map(([key, label]) => `<button type="button" data-d20="group" data-value="${key}"
      aria-pressed="${key === group}" class="${key === group ? 'on' : ''}">${label}</button>`).join('');
    return `<div class="panelTop">${heading('lab16', '绩效归因')}<div class="seg" aria-label="归因维度">${tabs}</div></div>
      ${rows.length ? `<div class="d20-attribution d20-head"><span>${groups[group]}</span><span>笔数</span><span>净盈亏（元）</span><span>胜率</span><span>盈亏比</span></div>
      <div class="d20-scroll">${rows.map(r => {
        const width = max ? 50 * Math.abs(r.pnl) / max : 0;
        return `<button class="d20-attribution" data-d20="drill" data-key="${group === 'tags' ? 'tag' : group}" data-value="${esc(r.label)}"
          title="${esc(r.label)} · ${r.wins} 盈 ${r.losses} 亏 ${r.flat} 平 · 点击筛选">
          <span>${esc(r.label)}</span><span>${fmt(r.count, 0)}</span>
          <i aria-hidden="true"><i class="${tone(r.pnl)}" style="width:${width}%;left:${r.pnl < 0 ? 50 - width : 50}%"></i></i>
          ${pnl(r.pnl)}<span>${pct(r.winRate)}</span><span>${fmt(r.ratio)}</span></button>`;
      }).join('')}</div>
      <small class="d20-caption">${({tags:'同一笔可有多个标签，各组金额不可相加。', holding:'持有期按买卖间隔的自然日计算。', month:'按卖出月份归集净盈亏。', strategy:'净盈亏已扣除买卖税费。'})[group]}点击分组查看明细。</small>` :
        `<div class="empty">${data.summary.count ? '为已卖出的交易添加标签后可查看分组表现' : '卖出后可查看分组表现'}</div>`}`;
  }

  function execution() {
    const rows = data.groups.deviation;
    const count = label => rows.find(r => r.label === label)?.count || 0;
    const total = data.summary.count;
    const planned = count('按计划执行'), unknown = count('未标注');
    const errors = total - planned - unknown;
    const statuses = [['按计划执行', '按计划', planned], ['', '有偏差', errors], ['未标注', '未标注', unknown]];
    const mistakes = rows.filter(r => !['按计划执行', '未标注'].includes(r.label)).sort((a, b) => b.count - a.count);
    return `<section class="panel d20-execution">
      <div class="panelTop">${heading('tools', '执行复盘')}<small>仅统计卖出</small></div>
      <div class="d20-breakdown">
        <div class="d20-track">${statuses.map(([, , n]) => `<i style="width:${100 * n / (total || 1)}%"></i>`).join('')}</div>
        <div class="line">${statuses.map(([key, label, n]) =>
          `<button data-d20="drill" data-key="deviation" data-value="${key}" ${key && n ? '' : 'disabled'}><i class="dot"></i>${label} ${n}</button>`).join('')}</div>
      </div>
      ${mistakes.length ? `<div class="d20-scroll">${mistakes.map(row =>
        `<button class="d20-mistake" data-d20="drill" data-key="deviation" data-value="${esc(row.label)}">
          <span>${esc(row.label)}</span><small>${row.count} 笔</small>${pnl(row.pnl)}</button>`).join('')}</div>` :
        `<div class="empty">${unknown ? '在明细中标注执行情况，查看常见偏差。' : '暂无已标注的执行偏差'}</div>`}
    </section>`;
  }

  function entryRow(r, i) {
    const buy = r.side === 'buy';
    const price = (n, day) => `<td>${fmt(n)}<small>${esc(day || '—')}</small></td>`;
    const detail = [...r.tags, r.note].filter(Boolean).join(' · ');
    const deviation = r.deviation || '未标注';
    const planLink = r.plan ? ` · <button class="link" data-d20="drill" data-key="planId"
      data-value="${r.plan.id}" title="筛选关联计划 #${r.plan.id} 的全部记录">计划 #${r.plan.id}</button>` : '';
    return `<tr><td title="${esc(r.name)}"><span class="stockname">${esc(r.name || r.code)}</span>
      <small>${esc(r.code)}${data.account ? ' · ' + (buy ? '买入' : '卖出') : ''}</small></td>
      <td class="left" title="${esc(r.strategy)}"><span>${esc(r.strategy || '未分类')}</span>
        <small>${r.days == null ? '—' : r.days + ' 天'}${planLink}</small></td>
      ${price(r.buyPrice, r.buyDate)}${price(r.sellPrice, r.sellDate)}
      <td>${fmt(r.qty, 0)}<small>${fmt(r.fees)} 元</small></td>
      <td>${buy ? '<small>仅买入</small>' : pnl(r.pnl) + `<small class="${tone(r.pnl)}">${ui().pct(r.returnPct)}</small>`}</td>
      <td class="left" title="${esc(detail)}"><span class="${r.deviation ? r.deviation === '按计划执行' ? 'blue' : 'gold' : 'dim'}">${esc(deviation)}</span>
        <small>${esc(detail || '—')}</small></td>
      <td>${button('edit', data.account ? '复盘' : '编辑', 'link', '', i)}
        ${data.account ? '' : button('delete', '删除', 'd20-delete', '', i)}</td></tr>`;
  }

  function ledger() {
    const n = data.entries.length;
    const pages = Math.ceil(n / perPage);
    page = Math.max(0, Math.min(page, pages - 1));
    const offset = page * perPage;
    return `<div class="panelTop">${heading('diary20', '交易明细')}<small>${fmt(n, 0)} 条</small>
      <small class="d20-source">${data.account ? '模拟成交只读 · 账户日 ' + esc(data.accounts.find(a => a.id === data.account)?.day) : '手工记录 · 不影响实际持仓'}</small>
      <div class="grow"></div>${button('rules', '统计口径')}${data.account ? '' : button('plans', '计划簿', 'link', 'plan19')}</div>
      ${n ? `<table><thead><tr><th>股票</th><th class="left">策略 / 持有期</th><th>${data.account ? '买入均价' : '买入价'} / 日期</th>
      <th>卖出价 / 日期</th><th>股数 / 税费</th><th>净盈亏 / 收益率</th><th class="left">执行 / 标签与笔记</th><th>操作</th></tr></thead>
      <tbody>${data.entries.slice(offset, offset + perPage).map((r, i) => entryRow(r, i + offset)).join('')}</tbody></table>` :
        '<div class="empty">没有匹配的交易' + button('reset', '重置筛选') + '</div>'}
      ${pages > 1 ? `<div class="line pagination"><small>每页 ${perPage} 条</small><div class="grow"></div>
      <button class="btn" data-d20="prev" ${page ? '' : 'disabled'}>上一页</button><span>${page + 1} / ${pages}</span>
      <button class="btn" data-d20="next" ${page < pages - 1 ? '' : 'disabled'}>下一页</button></div>` : ''}`;
  }

  function draw() {
    const root = $('diary20View');
    const empty = !data.entries.length && !Object.values(filters).some(Boolean);
    root.innerHTML = toolbar() + (empty ? start() :
      `${metrics()}<div class="d20-grid"><section class="panel" id="d20Chart">${attribution()}</section>${execution()}</div>
       <section class="panel" id="d20Ledger">${ledger()}</section>`) +
      '<dialog id="d20Dialog" class="modal" aria-labelledby="d20Title"></dialog>';
  }

  function dialog(title, body, wide = false) {
    const el = $('d20Dialog');
    el.classList.toggle('d20-wide', wide);
    el.innerHTML = `<div class="panelTop"><h2 id="d20Title">${title}</h2>
      <button type="button" aria-label="关闭" data-d20="close">${icon('close')}</button></div><div class="pad">${body}</div>`;
    el.showModal();
  }

  function rules() {
    dialog('统计口径', `<div class="stack help">
      <p>筛选条件对整页及 CSV 生效。每笔卖出计一次，按卖出日归属月份。仅买入的记录不计入已实现盈亏和胜率。</p>
      <p>净盈亏为卖出净收入减去含费买入成本。成本收益率用合计净盈亏除以合计买入成本，不代表账户收益率。</p>
      <p>胜率为盈利笔数占全部卖出的比例。盈亏比为平均盈利除以平均亏损的绝对值。缺少盈利或亏损样本时显示横线。</p>
      ${data.account ? '<p>模拟卖出按移动平均分摊成本，持有期从本轮首次买入算起。卖出策略为空时沿用买入策略。已实现税费含分摊的买费，实际支付按当次成交计费。</p>' : ''}
      <p>执行偏差由你标注。分组金额是相关交易的实际净盈亏，不能据此推断偏差造成的损失。</p></div>`);
  }

  function manualFields(r) {
    const input = (key, label, attrs = '') => `<label class="field">${label}
      <input name="${key}" value="${esc(r[key])}" ${attrs}></label>`;
    const side = (key, title) => input(key + 'Date', title + '日期',
      `type="date" min="1990-01-01" max="${esc(data.today)}" required`) +
      input(key + 'Price', title + '价（元）', 'type="number" min="0.01" step="0.01" required') +
      input(key + 'Fees', title + '税费（元）', 'type="number" min="0" step="0.01" required');
    return `<div class="d20-fields">
      ${input('code', '股票代码', 'inputmode="numeric" list="d20Codes" required maxlength="6" pattern="[0-9]{6}" placeholder="六位代码"')}
      ${input('name', '股票名称', 'maxlength="32" placeholder="选填"')}
      ${input('qty', '成交股数', 'type="number" min="1" max="1000000000" required')}
      ${side('buy', '买入')}${side('sell', '卖出')}</div>
      <datalist id="d20Codes"></datalist>
      <output class="d20-preview" id="d20Preview"></output>`;
  }

  function preview() {
    const form = $('d20Entry');
    const box = $('d20Preview');
    if (!box) return;
    const f = form.elements;
    const cents = key => Math.round(f[key].valueAsNumber * 100);
    const qty = f.qty.valueAsNumber;
    const cost = cents('buyPrice') * qty + cents('buyFees');
    const received = cents('sellPrice') * qty - cents('sellFees');
    if (f.sellDate.value && f.buyDate.value && f.buyDate.value >= f.sellDate.value) {
      box.textContent = '卖出日期须晚于买入日期。';
    } else if (![cost, received].every(Number.isSafeInteger) || !cost ||
      [...form.querySelectorAll('input[type=number]')].some(el => !el.validity.valid)) {
      box.textContent = '请填写实际成交价格和股数，买卖税费合计后计入净盈亏。';
    } else {
      box.innerHTML = `<span>含费成本　${fmt(cost / 100)}</span><span>卖出净收入　${fmt(received / 100)}</span>
        <span>净盈亏　${pnl((received - cost) / 100)}　${ui().pct(100 * (received - cost) / cost)}</span>`;
    }
  }

  function paperFields(r) {
    const sell = r.side === 'sell';
    return `<section class="d20-fill"><div class="line"><h3>${esc(r.name)}　${esc(r.code)}</h3>
      <span>${esc(r.strategy || '未分类')}</span><small>模拟成交只读</small></div>
      <div class="d20-fields">
        <span>${sell ? '首次买入' : '买入日期'}　${esc(r.buyDate)}</span>
        <span>${sell ? '买入均价' : '买入价'}　${fmt(r.buyPrice, sell ? 4 : 2)}</span>
        <span>${sell ? '分摊买费' : '买入税费'}　${fmt(r.buyFees)}</span>
        ${sell ? `<span>卖出日期　${esc(r.sellDate)}</span><span>卖出价　${fmt(r.sellPrice)}</span>
          <span>卖出税费　${fmt(r.sellFees)}</span>` : ''}
        <span>成交股数　${fmt(r.qty, 0)}</span><span>含费成本　${fmt(r.cost)}</span>
        ${sell ? `<span>净盈亏　${pnl(r.pnl)}</span>` : '<span>买单不计盈亏</span>'}
      </div><small>本次佣金 ${fmt(r.commission)}　印花税 ${fmt(r.stamp)}　过户费 ${fmt(r.transfer)}　滑点 ${fmt(r.slippage)}（已计入成交价）</small></section>`;
  }

  function planPicker(r) {
    const plans = data.plans.filter(p => (!data.account || p.code === r.code) && p.id !== r.plan?.id);
    if (r.plan) plans.unshift(r.plan);
    const choices = plans.map(p => option(p.id,
      `#${p.id}　${p.name} ${p.code} · ${p.strategy}${r.plan?.id === p.id ? '（存档）' : ''}`, r.planId));
    return `<label class="field">关联计划<select name="planId">
      ${option('', plans.length ? '不关联' : '暂无可关联的计划', '')}${choices.join('')}</select></label>`;
  }

  function updatePlan(fill) {
    const f = $('d20Entry').elements;
    const id = Number(f.planId.value);
    const p = editing.plan?.id === id ? editing.plan : data.plans.find(t => t.id === id);
    if (!data.account) {
      if (p && fill) {
        f.code.value = p.code;
        f.name.value = p.name;
        f.strategy.value = p.strategy;
      }
      f.code.readOnly = Boolean(p);
    }
    $('d20Plan').innerHTML = p ? `<details><summary>计划入场 ${fmt(p.entry)}　失效 ${fmt(p.stop)}　目标 ${fmt(p.target)}　持有 ${p.days} 个交易日</summary>
      <p>确认条件　${esc(p.confirm)}</p><p>主要风险　${esc(p.risks)}</p>
      ${p.note ? `<p>备注　${esc(p.note)}</p>` : ''}
      <small>${p.linkedAt ? '事后关联快照 · ' + esc(p.linkedAt) : '事后关联，保存当前计划快照，不代表成交时已有计划。'}</small></details>` : '';
  }

  function symbols() {
    const f = $('d20Entry').elements;
    const code = f.code.value;
    const quotes = ui().state().quotes.filter(q => /^\d{6}$/.test(q.code) && q.code.startsWith(code));
    $('d20Codes').innerHTML = quotes.slice(0, 18).map(q => option(q.code, q.name)).join('');
    if (f.name.value === f.name.dataset.auto) f.name.value = '';
    if (code.length === 6 && quotes.length) {
      f.name.value = quotes[0].name;
      f.name.dataset.auto = f.name.value;
    }
  }

  function editor(row, planId = null, code = '') {
    const stock = code && ui().state().quotes.find(q => q.code === code);
    const r = editing = row || {planId, code, name:stock?.name, buyDate:data.prevDay, sellDate:data.day,
      buyFees:0, sellFees:0, tags:[], deviation:''};
    const title = data.account ? '模拟' + (r.side === 'buy' ? '买入' : '卖出') + '复盘' : row ? '编辑手工日志' : '新增手工日志';
    const choices = new Set([...data.allStrategies, ...data.strategies]);
    dialog(title, `<form id="d20Entry" autocomplete="off">
      ${data.account ? paperFields(r) : ''}
      <div class="${data.account ? '' : 'd20-two'}">${planPicker(r)}
      ${data.account ? '' : `<label class="field">交易策略<input name="strategy" value="${esc(r.strategy)}" list="d20Options"
        maxlength="30" placeholder="选择或填写策略"></label>
      <datalist id="d20Options">${Array.from(choices, s => option(s, s)).join('')}</datalist>`}</div>
      <div id="d20Plan"></div>
      ${data.account ? '' : manualFields(r)}
      <div class="d20-two">
        <label class="field">执行情况<select name="deviation">${option('', '未标注', r.deviation)}
          ${data.deviations.map(s => option(s, s, r.deviation)).join('')}</select></label>
        <label class="field">标签<input name="tags" value="${esc(r.tags.join('，'))}" placeholder="用逗号分隔，最多 10 个" maxlength="220"></label></div>
      <label class="field">复盘笔记<textarea name="note" maxlength="2000" rows="3"
        placeholder="记录买卖依据、实际执行与下次要调整的地方">${esc(r.note)}</textarea></label>
      <div id="d20Error" role="alert"></div>
      <div class="btns"><small>${data.account ? '只保存复盘信息，原始成交保持不变。' : '一笔记录对应一次卖出，不会下单或修改持仓。'}</small>
        <div class="grow"></div>${button('close', '取消', 'btn')}
        <button type="submit" class="primary">${icon('check')}${data.account ? '保存复盘' : '保存日志'}</button></div></form>`, true);
    updatePlan(!row);
    if (!data.account) {
      preview();
      const f = $('d20Entry').elements;
      if (!f.code.value) symbols();
      else f.name.dataset.auto = f.name.value;
      (f.code.value ? f.qty : f.code).focus();
    } else $('d20Entry').elements.deviation.focus();
  }

  function save(form) {
    const f = form.elements;
    const entry = {id:editing.id ?? null, planId:Number(f.planId.value) || null, note:f.note.value.trim(),
      deviation:f.deviation.value, tags:f.tags.value.split(/[,，、]/).map(s => s.trim()).filter(Boolean)};
    if (!data.account) {
      for (const key of ['code','name','strategy','buyDate','sellDate']) entry[key] = f[key].value.trim();
      for (const key of ['qty','buyPrice','sellPrice','buyFees','sellFees']) entry[key] = f[key].valueAsNumber;
      if (entry.buyDate >= entry.sellDate) {
        $('d20Error').textContent = '卖出日期须晚于买入日期。';
        return;
      }
    }
    return request('saveDiary20', {entry, account:data.account, filters:editing.id ? filters : {}});
  }

  function remove(row) {
    editing = row;
    dialog('删除手工日志', `<div class="stack"><p>确认删除 ${esc(row.name)}（${esc(row.code)}）在 ${esc(row.sellDate)} 卖出的记录和复盘笔记？删除后无法恢复。</p>
      <div id="d20Error" role="alert"></div><div class="btns"><div class="grow"></div>
      ${button('close', '取消', 'btn')}${button('confirm', '确认删除', 'danger')}</div></div>`);
  }

  async function request(op, args, prefill = {}) {
    if (busy) return;
    const root = $('diary20View');
    if (!root) return;
    const token = ++version;
    root.setAttribute('aria-busy', 'true');
    busy = true;
    if ($('d20Error')) $('d20Error').textContent = '';
    try {
      const result = await ui().call(op, op === 'diary20' ? args : {...args, mode:data.mode});
      if (token !== version || !root.isConnected || op === 'exportDiary20') return;
      data = result;
      filters = args.filters;
      const index = result.entries.findIndex(r => r.id === result.savedId);
      if (index >= 0) page = Math.floor(index / perPage);
      else if (op === 'diary20') page = 0;
      $('d20Dialog')?.close();
      draw();
      if (op === 'diary20') $('main').scrollTop = 0;
      if (op === 'saveDiary20' && index >= 0) {
        const row = $('d20Ledger')?.querySelectorAll('tbody tr')[index % perPage];
        row?.scrollIntoView({block:'nearest'});
      }
      if (op === 'saveDiary20' && index < 0) ui().toast('记录已保存，不在当前筛选范围内');
      if (prefill.planId && data.account) {
        ui().toast('已按股票筛选。打开成交复盘，可事后关联计划 #' + prefill.planId);
      } else if (prefill.planId) {
        if (data.plans.some(p => p.id === Number(prefill.planId))) editor(null, Number(prefill.planId));
        else ui().toast('没有找到该计划，请重新选择。');
      } else if (!data.account && prefill.code) editor(null, null, prefill.code);
    } catch (e) {
      if (token !== version || !root.isConnected) return;
      if ($('d20Dialog')?.open && $('d20Error')) $('d20Error').textContent = e.message;
      else if (!$('d20Filters')) root.innerHTML = `<div class="panel empty">${esc(e.message)}${button('refresh', '重试')}</div>`;
      else {
        $('d20Account').value = data.account;
        for (const key of ['month','strategy']) $('d20Filters').elements[key].value = filters[key] || '';
        ui().toast(e.message);
      }
    } finally {
      if (token === version) {
        busy = false;
        root.removeAttribute('aria-busy');
      }
    }
  }

  function load(account, next = {}, prefill) {
    return request('diary20', {account, filters:next}, prefill);
  }

  window.diary20Page = () => {
    queueMicrotask(() => {
      if (document.querySelector('#diary20View > .empty') && !$('diary20View').hasAttribute('aria-busy')) window.enterDiary20();
    });
    return '<div class="stack" id="diary20View"><div class="empty">正在读取交易日志…</div></div>';
  };

  window.enterDiary20 = (params = {}) => {
    ++version;
    busy = false;
    const account = Number(params.account ?? (params.planId || params.code ? 0 : data?.account || 0));
    const next = params.account != null || params.planId || params.code ? {} : filters;
    if (account && params.code) next.query = params.code;
    else if (account && params.planId) next.planId = Number(params.planId);
    return load(account, next, params);
  };

  window.receiveDiary20 = msg => {
    // 行情推送不影响已保存的成交，避免打断正在编辑的复盘。
    if (ui().here() === 'diary20' && msg.state && !data && !busy) window.enterDiary20();
  };

  function currentFilters() {
    const next = {...filters};
    for (const [key, value] of new FormData($('d20Filters'))) {
      if (value.trim()) next[key] = value.trim();
      else delete next[key];
    }
    return next;
  }

  document.addEventListener('submit', e => {
    const form = e.target;
    if (!form.closest('#diary20View')) return;
    e.preventDefault();
    if (busy) return;
    if (form.id === 'd20Entry') save(form);
    if (form.id === 'd20Filters') load(data.account, currentFilters());
  });
  document.addEventListener('change', e => {
    const el = e.target;
    if (!el.closest('#diary20View') || busy) return;
    if (el.id === 'd20Account') return load(Number(el.value));
    if (el.form?.id === 'd20Filters' && el.tagName === 'SELECT') load(data.account, currentFilters());
    if (el.form?.id === 'd20Entry' && el.name === 'planId') updatePlan(true);
  });
  document.addEventListener('input', e => {
    const el = e.target;
    if (el.form?.id !== 'd20Entry' || busy) return;
    $('d20Error').textContent = '';
    if (el.name === 'code') symbols();
    if (el.type === 'number' || el.type === 'date') preview();
  });

  document.addEventListener('click', async e => {
    const el = e.target.closest('#diary20View [data-d20]');
    if (!el || busy) return;
    const {d20, key, value} = el.dataset;
    switch (d20) {
      case 'refresh': return load(data?.account || 0, filters);
      case 'switch': return load(Number(value));
      case 'export': return request('exportDiary20', {account:data.account, filters});
      case 'new': return editor(null);
      case 'from': return editor(null, Number(value));
      case 'close': return $('d20Dialog').close();
      case 'edit': return editor(data.entries[Number(value)]);
      case 'delete': return remove(data.entries[Number(value)]);
      case 'confirm': return request('deleteDiary20', {account:0, id:editing.id, filters});
      case 'rules': return rules();
      case 'group':
        group = value;
        $('d20Chart').innerHTML = attribution();
        return;
      case 'drill': return load(data.account, {...filters, [key]:key === 'planId' ? Number(value) : value});
      case 'clear': {
        const next = {...filters};
        delete next[value];
        return load(data.account, next);
      }
      case 'reset': return load(data.account);
      case 'prev':
      case 'next':
        page += d20 === 'prev' ? -1 : 1;
        $('d20Ledger').innerHTML = ledger();
        return $('d20Ledger').scrollIntoView();
      case 'plans': return ui().navigate('plan19', {account:0, book:true});
      case 'account': {
        if (!data.account) return ui().navigate('paper16');
        const token = version;
        try {
          const result = await ui().loadPaper('paper16', {account:data.account});
          if (result && version === token && el.isConnected) ui().navigate('paper16');
        } catch (err) { ui().toast(err.message); }
      }
    }
  });
})();
