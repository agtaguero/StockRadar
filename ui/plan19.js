(() => {
  'use strict';

  const $ = id => document.getElementById(id);
  const ui = () => window.RadarUI;
  const esc = value => ui().esc(value);
  const fmt = (value, digits = 2) => ui().fmt(value, digits);
  const percent = value => value == null ? '—' : fmt(value) + '%';
  const symbol = key => ui().icon(key, 16);
  const statusList = ['观察中', '已确认', '持有中', '已结束'];
  const prices = { stop: '失效价', entry: '计划入场价', target: '目标价', zoneLow: '关注区间下限', zoneHigh: '关注区间上限', days: '持有天数（交易日）' };
  const rules = {
    riskPct: '单笔风险预算', maxStockPct: '单股仓位上限', maxSectorPct: '行业仓位上限',
    maxTotalPct: '总仓位上限', maxLosses: '连续亏损', maxDailyLossPct: '单日最大亏损',
    maxDrawdownPct: '最大回撤', corrPct: '持仓正相关系数', trailPct: '移动止盈回撤', marketDropPct: '沪深 300 跌幅'
  };
  const button = (action, title, cls = 'link', key = '', value = '') =>
    `<button type="button" data-p19="${action}" data-value="${esc(value)}" class="${cls}">${key ? symbol(key) : ''}${title}</button>`;
  const option = (id, name, selected) =>
    `<option value="${esc(id)}"${String(id) === String(selected) ? ' selected' : ''}>${esc(name)}</option>`;
  const title = (key, text) => `<h2>${symbol(key)}${text}</h2>`;
  const badge = s => ui().tag(s, ({ '观察中': 'wait', '持有中': 'good', '已结束': 'p19-ended' })[s] || '');
  const money = value => value == null ? '—' : fmt(value);
  const line = (label, value, cls = '') => `<div class="p19-line"><span>${label}</span><b class="num ${cls}">${value}</b></div>`;
  const list = lines => `<ul>${(lines || []).map(text => `<li>${esc(text)}</li>`).join('')}</ul>`;
  const empty = text => `<div class="empty">${esc(text)}</div>`;
  let data, plan, pane, dirty, query, filter, search, trial, generation = 0, sizing = 0, refreshing = 0, timer, busy, onConfirm;

  window.resetPlan19 = () => {
    generation++;
    sizing++;
    clearTimeout(timer);
    data = plan = onConfirm = null;
    pane = 'edit';
    dirty = busy = false;
    query = {};
    trial = {};
    filter = search = '';
  };
  window.resetPlan19();

  function numeric(key, label, value, unit, attrs = '') {
    const integer = key === 'days' || key === 'maxLosses';
    const max = key === 'days' ? 250 : key in rules ? 100 : key === 'equity' ? 1e10 : '';
    return `<label class="p19-field">${label}<span><input type="number" name="${key}" value="${esc(value)}"
      min="${integer ? 1 : 0.01}" ${max ? 'max="' + max + '"' : ''} step="${integer ? 1 : 0.01}" ${attrs}><i>${unit}</i></span></label>`;
  }

  function toolbar() {
    const warnings = data.risk.warnings.length;
    const accounts = data.accounts.map(a => option(a.id, (a.id ? '模拟 · ' : '') + a.name, data.account)).join('');
    return `<div class="p19-bar"><div class="seg" role="group" aria-label="计划视图">${[['edit', '计划卡'], ['book', '计划簿', data.plans.length], ['risk', '风险监控', warnings]]
      .map(([id, name, count]) => `<button type="button" data-p19="${id}" aria-pressed="${pane === id}" class="${pane === id ? 'on' : ''}">
        ${name}${count ? `<b class="${id === 'risk' ? 'gold' : ''}">${count}</b>` : ''}</button>`).join('')}</div>
      <div class="grow"></div><select id="p19Account" aria-label="切换风控账户">${accounts}</select>
      <small>${esc(data.risk.day || '日期未知')}</small>
      <button class="link" data-a="stressFrom24" data-v="${data.account}">压力测试</button>
      <button data-p19="refresh" title="重读本地持仓与风险" aria-label="重读本地持仓与风险">${symbol('refresh')}</button>
      ${button('settings', '风控设置', 'btn', 'settings')}${button('new', '新建计划', 'primary', 'add')}</div>`;
  }

  function lookup() {
    const selected = query.strategy || '';
    const choices = [...new Set(['自定义', ...data.strategies])];
    const pos = data.risk.positions, codes = new Set(pos.map(p => p.code));
    const watches = data.account ? [] : (ui().state().watch || []).filter(p => p.group !== '黑名单' && !codes.has(p.code));
    const names = new Map(ui().state().quotes.map(q => [q.code, q.name]));
    const shortcuts = pos.concat(watches).slice(0, 6).map(p => button('quick',
      `<span>${esc(p.name || names.get(p.code) || p.code)}<small>${esc(p.code)}</small></span><small>${codes.has(p.code) ? '持仓' : '自选'} ${symbol('right')}</small>`,
      'p19-quick', '', p.code)).join('');
    return `<section class="panel p19-pad p19-start">
      <div class="line">${title('select', '生成交易计划')}${ui().btn('nav', '前往多策略选股' + symbol('right'), 'link', '', 'multi')}</div>
      <p>选择策略后生成可编辑的计划卡。选择「自定义」可自行填写价格、条件和风险。</p>
      <form id="p19Lookup" autocomplete="off">
        <label class="p19-field">股票代码<input name="code" required list="p19Codes" pattern="[0-9]{6}" inputmode="numeric"
          placeholder="六位股票代码" maxlength="6" value="${esc(query.code)}"><datalist id="p19Codes"></datalist></label>
        <label class="p19-field">策略<select name="strategy">${option('', '自动匹配策略', selected)}${choices.map(s => option(s, s, selected)).join('')}</select></label>
        <button type="submit" class="primary">${symbol('spark')}生成计划</button>
      </form>
      <small>${data.account ? '模拟账户使用账户日及以前的数据。' : '按当前本地行情重算。'}自动匹配优先选择条件满足、评分较高的策略。</small>
      <div class="p19-error" id="p19LookupError" role="alert"></div>
      ${shortcuts ? `<div class="p19-shortcuts"><h3>从${data.account ? '持仓' : '持仓与自选'}生成</h3><div>${shortcuts}</div></div>` :
        `<div class="p19-shortcuts"><h3>从选股结果带入</h3><p>在多策略选股的依据页选择股票和策略，即可带入代码与策略名称。</p></div>`}
      <small>计划保存在当前账户，保存或修改状态均不会下单。</small>
    </section>`;
  }

  function priceRail() {
    const { stop, entry, target, zoneLow, zoneHigh } = plan;
    if (!(stop > 0 && stop < entry && entry < target))
      return '<small class="gold">请按失效价 &lt; 入场价 &lt; 目标价填写。</small>';
    const fraction = v => Math.min(100, Math.max(0, (v - stop) / (target - stop) * 100));
    const mid = fraction(entry), low = fraction(zoneLow), high = fraction(zoneHigh);
    return `<div class="line"><small class="dn">失效 ${ui().pct((stop / entry - 1) * 100)}</small>
      <span>毛盈亏比　<b class="num">${fmt((target - entry) / (entry - stop))}</b></span>
      <small class="up">目标 ${ui().pct((target / entry - 1) * 100)}</small></div>
      <div class="p19-rail" title="白线为入场价，蓝色区间为关注范围"><i style="width:${mid}%"></i>
        <span style="left:${low}%;width:${Math.max(0, high-low)}%"></span><b style="left:${mid}%"></b></div>`;
  }

  function editor() {
    const p = plan;
    const context = [p.source, p.time, p.price ? '参考价 ' + fmt(p.price) : '', p.signalStatus, p.score == null ? '' : p.score + ' 分'].filter(Boolean).join('  ·  ');
    return `<form id="p19Plan" class="panel p19-pad" autocomplete="off">
      <div class="p19-heading"><h2>${esc(p.name || p.code)}</h2><span class="num">${esc(p.code)}</span>
        ${ui().tag(p.strategy)}<div class="grow"></div><select aria-label="计划状态" name="status">${statusList.map(s => option(s, s, p.status)).join('')}</select></div>
      <small class="p19-source">${esc(context)}${p.id || p.strategy === '自定义' ? '' : '　·　按' + (data.account ? '账户日' : '当前行情') + '重算'}</small>
      <div id="p19Rail">${priceRail()}</div>
      <div class="p19-fields">${Object.entries(prices).map(([k, label]) =>
        numeric(k, label, p[k], k === 'days' ? '天' : '元', 'required')).join('')}</div>
      <div class="p19-notes">${[['confirm', '确认条件'], ['risks', '主要风险']].map(([k, label]) =>
        `<label class="p19-field">${label}<textarea name="${k}" rows="3" required maxlength="1000">${esc(p[k])}</textarea></label>`).join('')}</div>
      <label class="p19-field">备注<textarea name="note" rows="1" maxlength="1000" placeholder="选填，例如复查日期或执行记录">${esc(p.note)}</textarea></label>
      <div class="p19-error" id="p19PlanError" role="alert"></div>
      <div class="p19-actions"><small id="p19Changed">${esc(changedText())}</small><div class="grow"></div>
        ${p.id ? button('delete', '删除', 'p19-delete', '', p.id) : ''}
        <button type="submit" class="primary">${symbol('save')}保存计划</button></div>
    </form>`;
  }

  function changedText() {
    return dirty ? '修改尚未保存' : plan.id ? '已保存　' + (plan.updated || '') : '草稿 · 保存至计划簿，不会下单';
  }

  function budget() {
    const r = data.risk, s = data.settings;
    return `<section class="panel p19-pad p19-calc">
      <div class="line">${title('wallet', plan ? '仓位计算器' : '账户风险预算')}${button(plan ? 'budget' : 'settings', plan ? '保存试算参数' : '设置预算')}</div>
      ${plan ? `<div id="p19Trial">${numeric('equity', '总资产', trial.equity ?? r.equity, '元', data.account ? 'readonly' : 'required placeholder="请填写"')}
        ${numeric('riskPct', '单笔风险', trial.riskPct ?? s.riskPct, '%', 'required')}</div>
        <small>此处仅供试算。修改后可保存为账户参数。</small>
        <div id="p19Size" aria-live="polite"></div>${fees()}` :
      `<div class="p19-highlight"><small>账户剩余风险额度（元）</small><strong class="num">${money(r.remaining)}</strong>
        <span>单笔预算　${money(r.budget)} 元　·　${percent(s.riskPct)}</span></div>
        ${line('总资产', money(r.equity))}${line('持仓市值', money(r.marketValue))}${line('可用资金', money(r.cash))}
        ${line('持有中计划的已知风险', money(r.exposure))}
        ${r.equity == null ? '<div class="p19-warn">请在风控设置中填写总资产后试算仓位。</div>' : ''}
        <div class="p19-separator">${meter('总仓位', r.totalPct, s.maxTotalPct)}</div>
        <small>剩余额度取单日亏损与回撤额度的较小值，再扣除已知持仓风险。未覆盖的持仓可能增加损失。</small>`}
      ${button('risk', (r.warnings.length ? '<span class="gold">' + r.warnings.length + ' 项风险预警</span>' : '查看账户风险') + symbol('right'), 'link p19-risk-link')}
    </section>`;
  }

  function fees() {
    const c = data.costs;
    return `<details class="p19-fees"><summary>税费与滑点口径</summary>
      <p>佣金 ${esc(c.commissionBps)} 基点，每笔最低 ${money(c.minCommission)} 元。卖出印花税 ${esc(c.stampBps)} 基点，过户费 ${esc(c.transferBps)} 基点，单边滑点 ${esc(c.slippageBps)} 基点。1 基点 = 0.01%。</p>
      <p>买入支出包含费用和滑点。往返成本按失效价卖出估算，目标收益按目标价卖出估算。实际成交受跳空、涨跌停和 T+1 等限制，亏损可能超过预算。</p></details>`;
  }

  function sized(s) {
    return `<div class="p19-highlight"><div class="line"><small>可新增股数</small><small>新增仓位　${percent(s.weightPct)}</small></div>
      <strong class="num">${fmt(s.qty, 0)} <small>股</small></strong><span>${fmt(s.minimum, 0)} 股起，${fmt(s.step, 0)} 股递增</span></div>
      ${line('本次风险预算', money(s.budget))}${line('账户剩余风险额度', money(s.remaining))}
      ${line('买入支出（含费）', money(s.amount))}${line('失效预计亏损', money(s.loss), 'dn')}
      ${line('目标预计净收益', money(s.profit), s.profit > 0 ? 'up' : s.profit < 0 ? 'dn' : '')}
      ${line('净盈亏比', fmt(s.rr), 'blue')}${line('往返税费 / 滑点', money(s.fees) + ' / ' + money(s.slippage))}
      ${s.limits?.length ? `<small>限制因素　${esc(s.limits.join('、'))}</small>` : ''}
      ${s.warnings?.length ? `<div class="p19-warn">${list(s.warnings)}</div>` : ''}`;
  }

  // Ignore out-of-order replies after edits, mode changes or switching accounts.
  function calculate(delay = 0) {
    clearTimeout(timer);
    const token = ++sizing, output = $('p19Size');
    if (!output || !plan) return;
    const { code, entry, stop, target } = plan;
    const fields = $('p19Trial').querySelectorAll('input');
    if (![...fields].every(el => el.validity.valid) || !(stop > 0 && stop < entry && target > entry)) {
      output.innerHTML = '<div class="p19-warn">请检查总资产、单笔风险和三个计划价格。</div>';
      return;
    }
    const params = { account: data.account, code, entry, stop, target, riskPct: Number(fields[1].value) };
    if (!data.account) params.equity = Number(fields[0].value);
    output.innerHTML = '<small>正在计算仓位…</small>';
    timer = setTimeout(async () => {
      if (!output.isConnected) return;
      try {
        const result = await ui().call('size19', params);
        if (token === sizing) output.innerHTML = sized(result);
      } catch (e) {
        if (token === sizing) output.innerHTML = `<div class="p19-warn">${esc(e.message)}</div>`;
      }
    }, delay);
  }

  function book() {
    return `<section class="panel"><div class="p19-bar p19-pad">${title('archive', '已保存计划')}<div class="grow"></div>
      <input id="p19Find" type="search" aria-label="查找计划" placeholder="代码、名称或策略" value="${esc(search)}">
      <select id="p19Filter" aria-label="按计划状态筛选">${option('', '全部状态', filter)}${statusList.map(s => option(s,s,filter)).join('')}</select>
      </div><div id="p19Rows">${rows()}</div></section>`;
  }

  function rows() {
    const matches = data.plans.filter(p => (!filter || p.status === filter) && [p.name, p.code, p.strategy].join(' ').toLowerCase().includes(search.trim().toLowerCase()));
    if (!matches.length) return empty(data.plans.length ? '没有匹配的计划' : '当前账户暂无计划。可从多策略选股带入，或点击「新建计划」。');
    return table(['股票 / 策略', '计划状态', '关注区间', '入场价', '失效价', '目标价', '持有天数', '操作'], matches.map(p =>
      `<tr><td>${button('open', esc(p.name) + ' ' + esc(p.code), 'link', '', p.id)}<small>${esc(p.strategy)}</small></td>
        <td>${badge(p.status)}</td><td>${fmt(p.zoneLow)} – ${fmt(p.zoneHigh)}</td><td>${fmt(p.entry)}</td><td class="dn">${fmt(p.stop)}</td>
        <td class="up">${fmt(p.target)}</td><td>${fmt(p.days,0)}</td>
        <td><button class="link" data-a="diaryFrom20" data-v="${data.account}|${p.id}|${esc(p.code)}">日志</button>${button('open', '编辑', 'link', '', p.id)}${button('delete', '删除', 'p19-delete', '', p.id)}</td></tr>`));
  }

  function table(headers, body) {
    return `<div class="tablewrap"><table><thead><tr>${headers.map(s => `<th>${s}</th>`).join('')}</tr></thead>
      <tbody>${body.join('')}</tbody></table></div>`;
  }

  function meter(label, value, limit, unit = '%') {
    const format = n => n == null ? '—' : fmt(n, unit === '%' ? 2 : 0) + unit;
    const width = Math.min(100, Math.max(0, value / limit * 100)) || 0;
    return `<div class="p19-meter ${value == null ? 'p19-missing' : width >= 100 ? 'p19-hit' : ''}">
      <div class="line"><span>${label}</span><b>${format(value)} <small>/ ${format(limit)}</small></b></div>
      <div class="meter"><i style="width:${width}%"></i></div></div>`;
  }

  function risk() {
    const { risk: r, settings: s } = data;
    const maxWeight = a => a.length ? a.reduce((m, v) => v.weightPct == null ? m : Math.max(m ?? 0, v.weightPct), null) : r.equity && !r.positions.length ? 0 : null;
    const names = new Map(r.positions.map(p => [p.code, p.name]));
    const metrics = [
      ['最高单股仓位', maxWeight(r.positions), s.maxStockPct], ['最高行业仓位', maxWeight(r.sectors), s.maxSectorPct],
      ['总仓位', r.totalPct, s.maxTotalPct], ['连续亏损', r.losses, s.maxLosses, '笔'],
      ['单日亏损', r.dailyLossPct, s.maxDailyLossPct], ['当前回撤', r.drawdownPct, s.maxDrawdownPct]
    ];
    const kpis = [['总资产', r.equity], ['单笔预算', r.budget], ['已知持仓风险', r.exposure], ['剩余风险额度', r.remaining]];
    return `<section class="panel p19-kpis">${kpis.map(([label,value]) =>
      `<div><small>${label}（元）</small><strong class="num">${money(value)}</strong></div>`).join('')}</section>
    <div class="p19-split">
      <section class="panel p19-pad p19-thresholds"><div class="line">${title('tools','账户风险')}<small>当前值 / 预警线</small></div>
        <div>${metrics.map(t => meter(...t)).join('')}</div>
        <div class="p19-market"><span>历史最大回撤　<b>${percent(r.maxDrawdownPct)}</b></span>
          <span>沪深 300　<b class="${r.marketPct > 0 ? 'up' : r.marketPct < 0 ? 'dn' : ''}">${ui().pct(r.marketPct)}</b></span>
          <small>跌幅达到 ${percent(s.marketDropPct)} 预警</small></div>
      </section>
      <section class="panel p19-pad p19-alerts"><div class="line">${title('bell','风险预警')}${ui().tag(s.enabled ? '通知已开' : '通知已关', s.enabled ? 'good' : 'p19-ended')}</div>
        <div class="p19-log">${r.warnings.length ? `<div class="gold">${list(r.warnings)}</div>` : '<p>可计算项目暂无预警。</p>'}
          ${r.notes.length ? list(r.notes) : ''}</div>
        ${button('settings', '调整阈值与通知', 'link', 'settings')}
      </section>
    </div>
    <section class="panel"><div class="p19-pad p19-bar">${title('activity', '持仓与移动止盈')}<small>峰值回撤 ${percent(s.trailPct)} · 仅在止盈线高于成本时生效</small>
      <div class="grow"></div>${ui().btn('nav', data.account ? '模拟交易' : '持仓管理', 'link', 'right', data.account ? 'paper16' : 'wallet')}</div>
      ${!r.positions.length ? empty('当前账户暂无持仓') : table(['股票', '行业', '持股数', '仓位', '成本价', '参考价', '浮动收益', '峰值', '移动止盈线'],
        r.positions.map(p => `<tr><td>${esc(p.name)}<small>${esc(p.code)}</small></td><td>${esc(p.sector || '未分类')}</td><td>${fmt(p.qty,0)}</td>
          <td class="${p.weightPct >= s.maxStockPct ? 'gold' : ''}">${percent(p.weightPct)}</td><td>${fmt(p.cost)}</td><td>${fmt(p.price)}</td>
          <td class="${p.returnPct > 0 ? 'up' : p.returnPct < 0 ? 'dn' : ''}">${ui().pct(p.returnPct)}</td><td>${fmt(p.peak)}</td>
          <td class="${p.price != null && p.price <= p.trail ? 'gold' : ''}">${fmt(p.trail)}</td></tr>`))}</section>
    <div class="p19-notes">
      <section class="panel p19-pad p19-sectors">${title('sector','行业仓位')}
        ${r.sectors.length ? r.sectors.map(t => meter(esc(t.name), t.weightPct, s.maxSectorPct)).join('') : empty('暂无行业数据')}</section>
      <section class="panel"><div class="p19-pad p19-correlations">${title('grid','持仓相关性')}
        <small>近 60 个交易日，至少 20 对相邻日收益。正相关达到 ${percent(s.corrPct)} 时预警。</small></div>
        ${r.pairs.length ? table(['股票组合','样本数','相关系数'], r.pairs.map(p =>
          `<tr><td>${esc(names.get(p.a) || p.a)} · ${esc(names.get(p.b) || p.b)}</td>
          <td>${fmt(p.n,0)}</td><td class="${p.corrPct >= s.corrPct ? 'gold' : ''}">${percent(p.corrPct)}</td></tr>`)) : empty('暂无满足样本要求的持仓组合')}</section>
    </div>
    <details class="panel p19-pad p19-history"><summary>最近风险通知　<small>当前账户 · 最近 30 条</small></summary>
      ${data.notices?.length ? list(data.notices) : '<p>暂无风险通知记录。</p>'}</details>`;
  }

  function settings(keepTrial = false) {
    const s = keepTrial ? { ...data.settings, ...trial } : data.settings;
    const field = key => numeric(key, rules[key], s[key], key === 'maxLosses' ? '笔' : '%', 'required');
    const keys = Object.keys(rules);
    dialog('风控设置', `<form id="p19Settings" autocomplete="off">
      <p>仅用于当前账户 · ${esc(data.accounts.find(a => a.id === data.account)?.name)}</p>
      <div class="p19-notes">${numeric('equity', '总资产（含持仓）', data.account ? data.risk.equity : s.equity, '元', data.account ? 'readonly' : 'placeholder="选填，试算时必需"')}
        ${field('riskPct')}</div>
      <h3>仓位与亏损预警</h3><div class="p19-fields">${keys.slice(1, 7).map(field).join('')}</div>
      <h3>持仓与大盘预警</h3><div class="p19-fields">${keys.slice(7).map(field).join('')}</div>
      <label class="check"><input type="checkbox" name="enabled" ${s.enabled ? 'checked' : ''}>开启当前账户的风险通知</label>
      <small>预警仅作提示，不会自动下单。移动止盈线高于持仓成本时才生效。</small>
      <div class="p19-error" id="p19SettingsError" role="alert"></div>
      <div class="p19-actions">${button('close', '取消', 'btn')}<button type="submit" class="primary">保存设置</button></div>
    </form>`, 'md');
  }

  function dialog(name, content, cls = '') {
    const el = $('p19Dialog');
    el.className = 'modal ' + cls;
    el.innerHTML = `<div class="panelTop"><h2>${name}</h2><button type="button" aria-label="关闭" data-p19="close">${symbol('close')}</button></div><div class="pad">${content}</div>`;
    el.showModal();
  }

  function confirmAction(message, label, run) {
    onConfirm = run;
    dialog('请确认', `<p>${esc(message)}</p><div class="p19-actions">${button('close', '取消', 'btn')}${button('confirm', label, 'danger')}</div>`);
  }

  function replaceDraft(action) {
    if (dirty) confirmAction('当前计划有未保存的修改。继续操作将放弃这些修改。', '放弃修改', action);
    else action();
  }

  function content() {
    return toolbar() + (pane === 'book' ? book() : pane === 'risk' ? '<div class="p19-error" id="p19SyncError" role="status"></div>' + risk() :
      `<div class="p19-split">${plan ? editor() : lookup()}${budget()}</div>`) +
      '<dialog id="p19Dialog" aria-label="计划操作"></dialog>';
  }

  function draw() {
    if (!$('plan19View')) return;
    $('plan19View').innerHTML = content();
    $('main').scrollTop = 0;
    calculate();
    updateSymbols();
  }

  function selectPlan(value) {
    plan = value ? { ...value } : null;
    dirty = false;
    pane = 'edit';
    query = {};
  }

  function updateSymbols() {
    const form = $('p19Lookup');
    if (!form) return;
    const code = form.elements.code.value;
    const sources = data.account ? data.risk.positions : ui().state().quotes;
    $('p19Codes').innerHTML = sources.filter(q => /^\d{6}$/.test(q.code) && q.code.startsWith(code))
      .slice(0, 20).map(q => option(q.code, q.name)).join('');
  }

  async function request(op, args, done, errorId) {
    if (busy) return;
    const version = ++generation;
    busy = true;
    const root = $('plan19View');
    root?.setAttribute('aria-busy', 'true');
    if (errorId && $(errorId)) $(errorId).textContent = '';
    try {
      const result = await ui().call(op, args);
      if (version === generation) done(result);
    } catch (e) {
      if (version !== generation) return;
      if (errorId && $(errorId)) $(errorId).textContent = e.message;
      else if (root && !root.querySelector('.p19-bar')) root.innerHTML = empty(e.message) + button('refresh', '重试', 'btn', 'refresh');
      else ui().toast(e.message);
    } finally {
      if (version === generation) busy = false;
      root?.removeAttribute('aria-busy');
    }
  }

  function generate(code, strategy) {
    query = { code, strategy };
    return request('draft19', { account: data.account, code, strategy }, result => {
      selectPlan(result.plan);
      draw();
    }, 'p19LookupError');
  }

  async function load(account, prefill = {}) {
    const changed = !data || account !== data.account;
    await request('plan19', { account }, result => {
      data = result;
      if (changed) {
        trial = {};
        search = filter = '';
        const previous = pane;
        selectPlan(data.plans[0]);
        if (previous === 'risk') pane = previous;
      } else if (plan?.id && !dirty) {
        const current = data.plans.find(p => p.id === plan.id);
        plan = current ? { ...current } : null;
      }
      if (prefill.book) pane = 'book';
      if (prefill.code) {
        selectPlan(null);
        query = prefill;
      }
      draw();
    });
    if (data && prefill.code && query === prefill && $('p19Lookup')) {
      await generate(prefill.code, prefill.strategy || '');
    }
  }

  window.plan19Page = () => {
    // Global edits in the stock detail dialog can redraw the shell without a navigation event.
    queueMicrotask(() => {
      if (!busy && document.querySelector('#plan19View > .empty')) window.enterPlan19();
    });
    return '<div id="plan19View"><div class="empty">正在读取计划与账户风险…</div></div>';
  };
  window.enterPlan19 = (prefill = {}) => {
    if (busy) {
      generation++;
      busy = false;
    }
    const dest=prefill.account??data?.account??0;
    if (dirty && data && (prefill.code || dest!==data.account)) {
      draw();
      replaceDraft(() => load(dest, prefill));
    } else return load(dest, prefill);
  };

  window.refreshRisk19 = async () => {
    const marker = $('p19SyncError'), version = generation;
    const active = () => marker?.isConnected && !busy && pane === 'risk' && version === generation && !$('p19Dialog')?.open;
    if (!active()) return;
    const token = ++refreshing;
    try {
      const next = await ui().call('plan19', { account: data.account });
      if (token !== refreshing || !active()) return;
      marker.textContent = '';
      if (['risk', 'settings', 'notices'].every(key => JSON.stringify(next[key]) === JSON.stringify(data[key]))) return;
      const root = $('plan19View'), main = $('main');
      const top = main.scrollTop, opened = root.querySelector('.p19-history').open;
      const panels = '.p19-log,.p19-notes > .panel,.p19-history > ul,.tablewrap';
      const offsets = Array.from(root.querySelectorAll(panels), el => [el.scrollLeft, el.scrollTop]);
      data = next;
      root.innerHTML = content();
      root.querySelector('.p19-history').open = opened;
      root.querySelectorAll(panels).forEach((el, i) => { if (offsets[i]) el.scrollTo(...offsets[i]); });
      main.scrollTop = top;
    } catch (e) {
      if (token === refreshing && active()) marker.textContent = '风险数据暂未更新。' + e.message;
    }
  };

  function savePlan(form) {
    for (const key of Object.keys(prices)) plan[key] = form.elements[key].valueAsNumber;
    for (const key of ['confirm', 'risks', 'note', 'status']) plan[key] = form.elements[key].value.trim();
    const p = plan;
    if (!(p.stop < p.zoneLow && p.zoneLow <= p.entry && p.entry <= p.zoneHigh && p.zoneHigh < p.target)) {
      $('p19PlanError').textContent = '请核对价格，失效价 < 关注下限 ≤ 入场价 ≤ 关注上限 < 目标价。';
      return;
    }
    request('savePlan19', { account: data.account, plan: p }, result => {
      data = result;
      selectPlan(data.plans.find(t => t.id === data.savedId));
      draw();
    }, 'p19PlanError');
  }

  function saveSettings(form) {
    const s = { enabled: form.elements.enabled.checked };
    if (!data.account) s.equity = form.elements.equity.valueAsNumber || null;
    for (const key of Object.keys(rules)) s[key] = form.elements[key].valueAsNumber;
    request('saveRisk19', { account: data.account, settings: s }, result => {
      data = result;
      trial = {};
      draw();
    }, 'p19SettingsError');
  }

  function remove(id) {
    const p = data.plans.find(t => t.id === id);
    if (!p) return;
    confirmAction(`删除 ${p.name}（${p.code}）的「${p.strategy}」计划？此操作无法撤销，持仓记录将保留。`, '删除计划', () =>
      request('deletePlan19', { account: data.account, id }, result => {
        data = result;
        if (plan?.id === id) {
          const previous = pane;
          selectPlan(null);
          pane = previous;
        }
        draw();
      }));
  }

  document.addEventListener('click', e => {
    const target = e.target.closest('#plan19View [data-p19]');
    if (!target || busy) return;
    const { p19, value } = target.dataset;
    switch (p19) {
      case 'new':
        return replaceDraft(() => {
          selectPlan(null);
          draw();
          $('p19Lookup').elements.code.focus();
        });
      case 'edit':
      case 'book':
      case 'risk':
        pane = p19;
        return draw();
      case 'open':
        if (plan?.id === Number(value)) { pane = 'edit'; return draw(); }
        return replaceDraft(() => {
          selectPlan(data.plans.find(p => p.id === Number(value)));
          draw();
        });
      case 'quick':
        $('p19Lookup').elements.code.value = value;
        return $('p19Lookup').requestSubmit();
      case 'delete': return remove(Number(value));
      case 'settings': return settings();
      case 'budget': return settings(true);
      case 'refresh': return load(data?.account || 0);
      case 'close': return $('p19Dialog').close();
      case 'confirm':
        $('p19Dialog').close();
        return onConfirm?.();
    }
  });

  document.addEventListener('submit', e => {
    const form = e.target;
    if (!form.closest('#plan19View')) return;
    e.preventDefault();
    if (busy) return;
    if (form.id === 'p19Lookup') generate(form.elements.code.value, form.elements.strategy.value);
    if (form.id === 'p19Plan') savePlan(form);
    if (form.id === 'p19Settings') saveSettings(form);
  });

  document.addEventListener('change', e => {
    const el = e.target;
    if (el.id === 'p19Account') {
      const account = Number(el.value);
      el.value = data.account;
      if (!busy) replaceDraft(() => load(account));
    }
    if (el.id === 'p19Filter') {
      filter = el.value;
      $('p19Rows').innerHTML = rows();
    }
  });

  document.addEventListener('input', e => {
    const el = e.target;
    if (!el.closest('#plan19View')) return;
    if (el.form?.id === 'p19Plan') {
      dirty = true;
      plan[el.name] = el.type === 'number' ? (el.valueAsNumber || null) : el.value;
      $('p19Changed').textContent = changedText();
      $('p19PlanError').textContent = '';
      if (el.name in prices) $('p19Rail').innerHTML = priceRail();
      if (['entry','stop','target'].includes(el.name)) calculate(220);
    } else if (el.closest('#p19Trial')) {
      trial[el.name] = el.value;
      calculate(220);
    } else if (el.form?.id === 'p19Lookup') {
      query[el.name] = el.value;
      updateSymbols();
    } else if (el.id === 'p19Find') {
      search = el.value;
      $('p19Rows').innerHTML = rows();
    }
  });
})();
