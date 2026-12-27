(() => {
  'use strict';

  const costs = [
    ['commissionBps', '佣金'], ['minCommission', '最低佣金（元）'],
    ['stampBps', '卖出印花税'], ['transferBps', '过户费'], ['slippageBps', '滑点']
  ];
  const states = { pending: ['待撮合', 'wait'], filled: ['已成交', 'good'], cancelled: ['已撤单', ''], rejected: ['已拒单', 'bad'] };
  const tabs = { positions: '当前持仓', orders: '委托记录', trades: '成交记录', curve: '每日权益' };
  const $ = id => document.getElementById(id);
  const tone = n => n > 0 ? 'up' : n < 0 ? 'dn' : 'dim';
  const signed = n => (n > 0 ? '+' : '') + window.RadarUI.fmt(n);
  const direction = side => side === 'buy' ? '买入' : '卖出';
  let data, draft, symbols, byCode, curve, active, lastPrefill, busy = false;

  function welcome() {
    const { icon, esc, tag } = window.RadarUI;
    const live = data.mode === 'live';
    const steps = [
      ['wallet', '设置账户', live ? '按北京时间从今天开始，可自定本金和交易费率。' : '选择模拟起点，设置本金和交易费率。'],
      ['clock', '收盘后预约', live ? '仅在收盘后或休市日接受下一交易日的开盘委托。' : '按当日收盘数据下单，下一交易日开盘撮合。'],
      ['activity', '逐日结算', live ? '补齐已收盘日线后推进，查看成交、持仓和权益。' : '推进一个或多个交易日，核对成交、费用和权益变化。']
    ];
    return `<section class="panel pm-welcome">
      <div>${tag(live ? '联网行情 · 模拟资金' : '离线回放 · 模拟资金', live ? '' : 'wait')}
        <h2>开立第一个模拟账户</h2>
        <p>不同策略可以分账户练习。资金和持仓独立记在本机，不连接券商，也不改变「持仓管理」里的记录。</p>
        ${draft.code ? `<p class="pm-carry">开户后预填代码　${esc(draft.code)}</p>` : ''}
        ${!data.starts.length ? '<p class="gold">请先补齐模拟日线，再选择开户日期。</p>' : ''}
        <div class="flex"><button class="primary" data-paper-open>${icon('add', 17)}新建模拟账户</button>
          <button class="link" data-paper-rules>交易规则 ${icon('right', 14)}</button></div>
      </div>
      <div class="pm-steps">${steps.map(([key, title, body]) => `
        <div><span>${icon(key, 20)}</span><div><h3>${title}</h3><p>${body}</p></div></div>`).join('')}</div>
    </section>`;
  }

  function toolbar() {
    const { icon, esc } = window.RadarUI;
    const { accounts, account, clock } = data;
    const options = accounts.map(a => `<option value="${a.id}" ${a.id === account.id ? 'selected' : ''}>${esc(a.name)}</option>`).join('');
    const steps = ['1', '5', '20', 'latest'].map(day => {
      const label = day === 'latest' ? '至最新' : day + ' 日';
      return `<button data-paper-step="${day}" class="${day === '1' ? 'primary' : 'btn'}" aria-label="推进${label}"
        title="推进${label}，最多结算至 ${esc(clock.latest || '最新收盘日')}" ${clock.canStep ? '' : 'disabled'}>${label}</button>`;
    }).join('');
    return `<section class="panel pm-bar">
      <select aria-label="切换模拟账户" data-paper-account title="${esc(account.name)}">${options}</select>
      <button class="link" data-paper-open>${icon('add', 16)}新账户</button>
      <button data-paper-rules>规则与费率</button>
      <button class="link" data-a="diaryFrom20" data-v="${account.id}">交易日志</button>
      <button class="link" data-a="stressFrom24" data-v="${account.id}">压力测试</button>
      <button data-paper-refresh title="刷新模拟账户" aria-label="刷新模拟账户">${icon('refresh', 16)}</button>
      <div class="grow"></div>
      <div class="pm-day">${icon('clock', 16)}${data.mode === 'live' ? '账户日' : '模拟日'} <b class="num">${esc(clock.day)}</b></div>
      <div class="pm-forward"><small>推进</small>${steps}</div>
    </section>`;
  }

  function notices() {
    const { esc, icon } = window.RadarUI;
    const b = data.blocked;
    const warning = data.clock.warning ? `<div class="notice pm-block" role="alert">${esc(data.clock.warning)}</div>` : '';
    if (!b) return warning;
    return warning + `<div class="notice pm-block" role="alert"><span><b>${esc(b.day)} 暂停结算</b>　缺少 ${b.codes.map(esc).join('、')} 的有效日线，可补齐后重新推进。</span>
      <button class="btn" data-paper-skip>${icon('right', 14)}按缺失处理</button></div>`;
  }

  function chart() {
    const { fmt, esc, icon } = window.RadarUI;
    const last = curve.length - 1;
    const values = curve.map(p => p.equity);
    const low = Math.min(...values), high = Math.max(...values);
    const points = values.map((v, i) => [100 * i / (last || 1), high === low ? 50 : 94 - 88 * (v - low) / (high - low)]);
    const path = points.map(([x, y]) => x.toFixed(3) + ',' + y.toFixed(3)).join(' ');
    const [x, y] = points.at(-1);
    return `<div class="pm-chart">
      <div class="line"><small>${icon('activity', 15)} 权益曲线</small>
        <output class="num" id="paper16Value">${esc(curve[last].day)}　${fmt(values[last])}</output></div>
      <div class="pm-area">
        ${high !== low ? `<div class="pm-axis num" aria-hidden="true">
          <span>${fmt(high)}</span><span>${fmt((high + low) / 2)}</span><span>${fmt(low)}</span>
        </div>` : ''}
        <div class="pm-plot" id="paper16Curve">
        <svg preserveAspectRatio="none" viewBox="0 0 100 100" width="100%" height="100%" aria-hidden="true">
          <defs><linearGradient id="paper16Fill" x2="0" y2="1">
            <stop stop-color="#4d99ff" stop-opacity=".31"/><stop offset="1" stop-color="#4d99ff" stop-opacity=".02"/>
          </linearGradient></defs>
          <path d="M0 6H100 M0 50H100 M0 94H100" stroke="#263951" vector-effect="non-scaling-stroke" fill="none"/>
          ${last ? `<path d="M0 100 L${path} L100 100 Z" fill="url(#paper16Fill)"/>
          <polyline points="${path}" stroke="#68a8ff" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round" fill="none"/>` : ''}
        </svg>
        <i style="left:${x}%;top:${y}%"></i>
        ${last ? `<input type="range" aria-label="按交易日查看账户权益" aria-valuetext="${esc(curve[last].day)} 权益 ${fmt(values[last])} 元"
          min="0" max="${last}" value="${last}" data-paper-curve data-low="${low}" data-high="${high}">` :
          '<small>推进交易日后查看权益变化</small>'}
        </div>
      </div>
      <div class="line"><small>起点　${esc(curve[0].day)}</small><small>${last ? esc(curve[last].day) : '本金　' + fmt(data.account.capital)}</small></div>
    </div>`;
  }

  function inspectPoint(el, index) {
    const { fmt } = window.RadarUI;
    const p = curve[index], low = Number(el.dataset.low), high = Number(el.dataset.high);
    const marker = $('paper16Curve').querySelector('i');
    marker.style.left = 100 * index / (curve.length - 1) + '%';
    marker.style.top = (high === low ? 50 : 94 - 88 * (p.equity - low) / (high - low)) + '%';
    $('paper16Value').textContent = p.day + '　' + fmt(p.equity);
    el.value = index;
    el.setAttribute('aria-valuetext', p.day + ' 权益 ' + fmt(p.equity) + ' 元');
  }

  function balances() {
    const { fmt, pct, icon } = window.RadarUI;
    const s = data.summary;
    return `<section class="panel pm-balances">
      <div class="pm-total">
        <div><small>总权益（元）</small><strong class="num">${fmt(s.equity)}</strong></div>
        <div><small>累计盈亏　/　收益率</small><b class="num ${tone(s.pnl)}">${signed(s.pnl)}　${pct(s.returnPct)}</b></div>
        <button class="link" data-paper-funds>资金明细 ${icon('right', 13)}</button>
      </div>
      ${chart()}
      <div class="pm-funds">${[['可用资金', s.available], ['冻结资金', s.frozen], ['持仓市值', s.marketValue]]
        .map(([label, value]) => `<div><small>${label}</small><b class="num">${fmt(value)}</b></div>`).join('')}</div>
    </section>`;
  }

  // 只读取账户日及以前的收盘快照。代码或策略预填不会带入其他页面的价格。
  function symbol() {
    const query = draft.code.trim();
    return byCode.get(query) || (query && symbols.find(item => item.name === query)) || undefined;
  }

  function complement(q) {
    return q ? (q.name === draft.code.trim() ? q.code : q.name) : '';
  }

  function selectStock(value) {
    draft.code = value;
    const q = symbol();
    if (q && draft.sourceCode !== q.code && draft.strategy === draft.autoLabel) {
      draft.strategy = '';
      $('paper16Order').elements.strategy.value = '';
    }
    return q;
  }

  function orderInfo(q) {
    const { fmt, esc } = window.RadarUI;
    const sell = draft.side === 'sell';
    const holding = data.positions.find(p => p.code === q?.code);
    const available = holding?.available || 0;
    const { minimum = 100, step = 100 } = q || {};
    const clear = sell && available > 0 && available < minimum;
    const qty = Number(draft.qty);
    const units = clear ? '零股一次卖清' : `${minimum} 股起，${step} 股递增`;
    const rule = sell && qty > available && q ? '可卖股数不足' : units;
    const validSize = qty >= minimum && qty % step === 0 || sell && qty === available && qty > 0;
    const valid = q && validSize && (!sell || qty <= available);
    const price = q ? `<span>${esc(q.day.slice(5))} 收盘　<b class="num">${fmt(q.price)}</b></span>` :
      `<span>${draft.code.trim() ? '未选择有效股票' : '可选 ' + fmt(symbols.length, 0) + ' 只股票'}</span>`;
    const quote = `${price}<span>次日可卖　${fmt(available, 0)} 股</span>`;
    const estimate = `<span>${rule}</span><span title="按账户日收盘价计算，不含费用和滑点">参考金额　${q && qty > 0 ? fmt(qty * q.price) : '—'}</span>`;
    const enabled = data.clock.canOrder && valid;
    return { quote, estimate, enabled, minimum: clear ? available : minimum, step };
  }

  function ticket() {
    const { esc, icon } = window.RadarUI;
    const { clock } = data;
    const q = symbol();
    const info = orderInfo(q);
    const switches = ['buy', 'sell'].map(s => `<button type="button" data-paper-side="${s}" aria-pressed="${draft.side === s}">${direction(s)}</button>`).join('');
    const note = data.blocked ? '请先处理缺失日线，再预约下一笔委托。' :
      !clock.canOrder && clock.reason ? clock.reason :
      data.mode === 'live' ? '仅收盘后或休市日可预约下一交易日开盘。' : '按次日开盘价加减滑点撮合，有可能被拒单。';
    return `<form class="panel pm-ticket" id="paper16Order" autocomplete="off">
      <div class="line"><h2>模拟委托</h2><div class="seg">${switches}</div></div>
      <div class="pm-lookup">
        ${icon('search', 16)}
        <input name="code" type="search" role="combobox" aria-label="股票代码或名称" aria-expanded="false" aria-controls="paper16Choices"
          aria-autocomplete="list" placeholder="输入代码或名称" required maxlength="40" value="${esc(draft.code)}">
        <b id="paper16Name">${esc(complement(q))}</b>
        <div id="paper16Choices" role="listbox" aria-label="账户日可选股票" hidden></div>
      </div>
      <div id="paper16Quote" class="line">${info.quote}</div>
      <div class="pm-fields">
        <label class="field">数量（股）
          <input required type="number" name="qty" min="${info.minimum}" step="${info.step}" value="${esc(draft.qty)}" max="1000000000000000"></label>
        <label class="field">策略标签
          <input name="strategy" placeholder="可选" maxlength="30" value="${esc(draft.strategy)}"></label>
      </div>
      <div id="paper16Estimate" class="line">${info.estimate}</div>
      <button class="primary" type="submit" ${info.enabled ? '' : 'disabled'}>${clock.canOrder ?
        '预约' + direction(draft.side) + '　·　' + esc(clock.next) + ' 开盘' : '暂不可预约'}</button>
      <small class="gold" id="paper16Ahead" ${ahead(q) ? '' : 'hidden'}>代码来自 ${esc(draft.sourceDay || "")}，晚于账户日，仅供练习。</small>
      <small class="${clock.canOrder ? '' : 'gold'}">${esc(note)}</small>
    </form>`;
  }

  function ahead(q) {
    return draft.sourceDay > data.clock.day && (q?.code || draft.code) === draft.sourceCode;
  }

  function refreshTicket(adjust = false) {
    const form = $('paper16Order');
    const q = symbol();
    const info = orderInfo(q);
    if (adjust && Number(draft.qty) < info.minimum) draft.qty = info.minimum;
    if (adjust) {
      form.outerHTML = ticket();
      return;
    }
    $('paper16Name').textContent = complement(q);
    $('paper16Ahead').hidden = !ahead(q);
    $('paper16Quote').innerHTML = info.quote;
    $('paper16Estimate').innerHTML = info.estimate;
    form.elements.qty.min = info.minimum;
    form.elements.qty.step = info.step;
    form.querySelector('[type=submit]').disabled = !info.enabled;
  }

  function choices(input, show = true) {
    const { fmt, esc } = window.RadarUI;
    const box = $('paper16Choices');
    input.removeAttribute('aria-activedescendant');
    input.setAttribute('aria-expanded', show);
    box.hidden = !show;
    if (!show) return;
    const text = input.value.trim().toLowerCase();
    const items = StockInput.find(symbols,text,null,8);
    box.innerHTML = items.map((q, i) => `<button type="button" role="option" tabindex="-1" data-paper-symbol="${esc(q.code)}"
      id="paper16Opt${i}" aria-selected="false"><span class="num">${esc(q.code)}</span>${esc(q.name)}<b class="num">${fmt(q.price)}</b></button>`).join('') ||
      '<small>账户日没有匹配的收盘数据</small>';
  }

  function pick(code) {
    const q = selectStock(code);
    draft.qty = orderInfo(q).minimum;
    refreshTicket(true);
    $('paper16Order').elements.qty.select();
  }

  function stock(row) {
    const { esc } = window.RadarUI;
    return `<td><div class="stockname">${esc(row.name)}</div><span class="stockcode">${esc(row.code)}</span></td>`;
  }

  function sideCell(row) {
    const { fmt } = window.RadarUI;
    return `<td><span class="${row.side === 'buy' ? 'up' : 'dn'}">${direction(row.side)}</span><small>${fmt(row.qty, 0)} 股</small></td>`;
  }

  function strategyCell(row) {
    const label = window.RadarUI.esc(row.strategy || '—');
    return `<td><span class="pm-strategy" title="${label}">${label}</span></td>`;
  }

  function positionRow(row) {
    const { fmt, pct, esc } = window.RadarUI;
    const allowed = data.clock.canOrder && byCode.has(row.code);
    const actions = ['buy', 'sell'].map(side => `<button class="link" data-paper-stock="${esc(row.code)}" data-paper-side="${side}"
      ${!allowed || (side === 'sell' && !row.available) ? 'disabled' : ''}>${direction(side)}</button>`).join('');
    return `<tr>${stock(row)}
      <td class="num">${fmt(row.qty, 0)}<small>${fmt(row.available, 0)}</small></td>
      <td class="num">${fmt(row.todayQty, 0)}<small>${fmt(row.frozen, 0)}</small></td>
      <td class="num">${fmt(row.cost, 4)}<small title="估值日 ${esc(row.day)}">${fmt(row.price)}</small></td>
      <td class="num">${fmt(row.marketValue)}<small class="${row.stale ? 'gold' : ''}">${row.stale ? '沿用 ' : ''}${esc(row.day)}</small></td>
      <td class="num ${tone(row.pnl)}">${signed(row.pnl)}<small class="${tone(row.pnl)}">${pct(row.returnPct)}</small></td>
      <td><div class="pm-actions">${actions}</div></td></tr>`;
  }

  function orderRow(row) {
    const { fmt, esc, tag } = window.RadarUI;
    const frozen = row.side === 'buy' ? fmt(row.reserved) + ' 元' : fmt(row.qty, 0) + ' 股';
    return `<tr><td class="num">${esc(row.day)}<small>${esc(row.target)}</small></td>${stock(row)}${sideCell(row)}
      ${strategyCell(row)}<td>${tag(...states[row.status])}</td>
      <td class="left pm-reason">${esc(row.reason || (row.status === 'pending' ? '冻结 ' + frozen : '—'))}</td>
      <td>${row.canCancel ? `<button class="btn" data-paper-cancel="${row.id}">撤单</button>` : '—'}</td></tr>`;
  }

  function tradeRow(row, i) {
    const { fmt, esc } = window.RadarUI;
    return `<tr><td class="num">${esc(row.day)}</td>${stock(row)}${sideCell(row)}
      <td class="num">${fmt(row.price)}<small>${fmt(row.open)}</small></td>
      <td class="num">${fmt(row.amount)}<small>${fmt(row.fees)}</small></td>
      <td class="num">${signed(row.cashFlow)}<small class="${tone(row.realized)}">${row.side === 'sell' ? signed(row.realized) : '—'}</small></td>
      ${strategyCell(row)}<td><button class="link" data-paper-trade="${i}">明细</button></td></tr>`;
  }

  function dayRow(row) {
    const { fmt, pct, esc } = window.RadarUI;
    const missing = row.missing?.length ? `<small class="gold" title="${row.missing.map(esc).join('、')}">${row.missing.length} 只缺日线</small>` : '';
    return `<tr class="num"><td>${esc(row.day)}${missing}</td><td>${fmt(row.equity)}</td><td>${fmt(row.cash)}</td>
      <td>${fmt(row.marketValue)}</td><td class="${tone(row.pnl)}">${signed(row.pnl)}</td><td class="${tone(row.pnl)}">${pct(row.returnPct)}</td></tr>`;
  }

  function ledger() {
    const { fmt, icon } = window.RadarUI;
    const sets = {
      positions: [data.positions, ['股票 / 代码', '持仓 / 次日可卖', '今买 / 冻结', '成本 / 收盘', '市值 / 估值日', '浮盈 / 收益率', '预约买卖'], positionRow,
        data.summary.pending ? '尚无持仓，推进至委托开盘日后可查看撮合结果。' : '暂无持仓。预约买入并在次日开盘成交后，持仓会显示在这里。'],
      orders: [data.orders, ['委托日 / 开盘日', '股票 / 代码', '方向 / 数量', '策略标签', '状态', '说明', '操作'], orderRow, '暂无委托。待撮合的委托可以在允许时段内撤销。'],
      trades: [data.trades, ['成交日', '股票 / 代码', '方向 / 数量', '成交价 / 开盘', '金额 / 税费', '现金变动 / 实现盈亏', '策略标签', '成交详情'], tradeRow, '尚无成交。已撤单和被拒绝的委托可在「委托记录」查看。'],
      curve: [curve.slice().reverse(), ['结算日', '总权益', '现金余额', '持仓市值', '累计盈亏', '收益率'], dayRow]
    };
    const [rows, headings, render, empty] = sets[active];
    const buttons = Object.entries(tabs).map(([key, label]) => `<button data-paper-tab="${key}" aria-pressed="${key === active}">
      ${label}<span>${fmt(sets[key][0].length, 0)}</span>${key === 'orders' && data.summary.pending ? `<small>${data.summary.pending} 待撮合</small>` : ''}</button>`).join('');
    return `<div class="pm-tabs">${buttons}<div class="grow"></div><small>${icon('tools', 14)} 仅本地模拟，不涉及真实资金</small></div>
      ${rows.length ? `<div class="tablewrap pm-table" tabindex="0" aria-label="${tabs[active]}，金额单位为元">
        <table><thead><tr>${headings.map(h => `<th class="${h === '说明' ? 'left' : ''}">${h}</th>`).join('')}</tr></thead>
        <tbody>${rows.map(render).join('')}</tbody></table></div>` : `<div class="empty">${empty}</div>`}`;
  }

  window.paper16Page = next => {
    const { esc, icon } = window.RadarUI;
    if (!next) return '<div id="paper16View" class="panel empty" role="status">正在读取模拟账户…</div>';
    if (next.error) return `<div id="paper16View" class="panel empty" role="alert">${esc(next.error)}
      <button class="link" data-paper-refresh>${icon('refresh', 15)} 重试</button></div>`;
    if (!data || data.mode !== next.mode || data.account?.id !== next.account?.id) {
      const carry = data && data.mode === next.mode && !data.account && next.account;
      if (!carry) draft = { side: 'buy', code: '', qty: 100, strategy: '' };
      active = 'positions';
    }
    data = next;
    symbols = data.account ? data.symbols.filter(s => s.day <= data.clock.day) : [];
    byCode = new Map(symbols.map(item => [item.code, item]));
    if (data.prefill && data.prefill !== lastPrefill) {
      const { code, day, strategy } = data.prefill;
      draft = { side: 'buy', code: code || '', qty: 100, strategy: '', sourceCode: code, sourceDay: day, label: strategy || '' };
    }
    lastPrefill = data.prefill;
    if (!data.account) return `<div id="paper16View">${welcome()}</div>`;
    if ('label' in draft) {
      draft.autoLabel = draft.strategy = ahead(symbol()) ? '' : draft.label;
      delete draft.label;
    }
    const q = symbol();
    if (q && Number(draft.qty) < q.minimum && draft.side === 'buy') draft.qty = q.minimum;
    curve = data.curve.filter(p => p.day <= data.clock.day);
    if (!curve.length) curve = [{ day: data.account.start, equity: data.account.capital, cash: data.account.capital, marketValue: 0, pnl: 0, returnPct: 0 }];
    return `<div id="paper16View">${toolbar()}${notices()}
      <div class="pm-work">${balances()}${ticket()}</div>
      <section class="panel pm-ledger" id="paper16Ledger">${ledger()}</section>
    </div>`;
  };

  function modal(title, body) {
    const { icon } = window.RadarUI;
    const dialog = document.createElement('dialog');
    dialog.id = 'paper16Dialog';
    dialog.className = 'modal';
    dialog.setAttribute('aria-labelledby', 'paper16Title');
    dialog.innerHTML = `<div class="panelTop"><h2 id="paper16Title">${title}</h2>
      <button type="button" data-paper-close aria-label="关闭">${icon('close', 19)}</button></div>
      <div class="pad">${body}<div class="up" id="paper16Error" role="alert"></div></div>`;
    dialog.addEventListener('cancel', e => { if (busy) e.preventDefault(); });
    dialog.addEventListener('close', () => dialog.remove(), { once: true });
    dialog.addEventListener('click', e => {
      if (busy) return;
      if (e.target.closest('[data-paper-close]')) return dialog.close();
      if (e.target !== dialog) return;
      const rect = dialog.getBoundingClientRect();
      if (e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom) dialog.close();
    });
    document.body.append(dialog);
    dialog.showModal();
    return dialog;
  }

  function openAccount() {
    const { esc, icon } = window.RadarUI;
    const live = data.mode === 'live';
    const start = data.starts.map(day => `<option ${day === data.defaultStart ? 'selected' : ''}>${esc(day)}</option>`).join('');
    const fields = costs.map(([key, label]) => `<label class="field">${label}
      <input type="number" required name="${key}" min="0" max="${key === 'minCommission' ? 1000000 : 10000}"
        step="${key === 'minCommission' ? '0.01' : 'any'}" value="${data.defaultCosts[key]}"></label>`).join('');
    modal('新建模拟账户', `<form id="paper16Open" autocomplete="off">
      <div class="pm-fields">
        <label class="field">账户名称<input name="name" required maxlength="24" placeholder="如　波段练习"
          autofocus value="模拟账户 ${data.accounts.length + 1}"></label>
        <label class="field">初始资金（元）<input type="number" required name="capital" min="100" max="100000000" step="0.01" value="100000"></label>
        <label class="field">${live ? '开户日（北京时间）' : '模拟起点'}
          <select name="start" required ${live ? 'disabled' : ''}>${start}</select></label>
        <p>${live ? '联网行情只可从今天开始，收盘后或休市日预约下一交易日开盘。' :
          '从所选交易日收盘后开始。日期只能向前推进，可新开账户重新演练。'}</p>
      </div>
      ${Forms62.fold('paper16','高级 · 交易费用与滑点',
        '<small>费率和滑点按基点填写，1 基点 = 0.01%</small><div class="pm-costs">'+fields+'</div>',Forms62.fees(data.defaultCosts))}
      <small>每笔佣金不低于设定下限。开户后费率固定，资金与交易记录仅保存在本机。</small>
      <div class="pm-dialog-actions"><button type="button" class="btn" data-paper-close>取消</button>
        <button class="primary" type="submit">${icon('add', 16)}创建模拟账户</button></div>
    </form>`);
    $('paper16Open').elements.namedItem('name').select();
  }

  function breakdown(items) {
    return `<div class="pm-breakdown textselect">${items.map(([label, value]) =>
      `<div><small>${label}</small><b class="num">${value}</b></div>`).join('')}</div>`;
  }

  function rules() {
    const { esc } = window.RadarUI;
    const config = data.costs || data.defaultCosts;
    modal('交易规则与费率', `<div class="pm-guide textselect">
      <h3>${data.account ? esc(data.account.name) + ' · 当前费率' : '默认费率'}</h3>
      ${breakdown(costs.map(([key, label]) => [label, esc(config[key]) + (key === 'minCommission' ? '' : ' 基点')]))}
      <small>1 基点 = 0.01%。佣金和过户费双向收取，印花税只在卖出时收取。</small>
      <h3>委托与结算</h3>
      <p>${data.mode === 'live' ?
        '仅收盘后或休市日接受下一交易日开盘的委托。进入目标交易日后不可撤单，日线收盘确认后再推进结算。' :
        '按模拟日收盘数据预约下一交易日开盘，推进后逐日结算，不能回退。示例数据为合成数据。'}</p>
      <p>主板和创业板 100 股起，按 100 股递增。科创板 200 股起，按 1 股递增。剩余零股可以一次卖清。</p>
      <p>买入按平开估算并冻结含费资金，卖出冻结股数。实行 T+1，当日买到的股票可在收盘后预约下一交易日卖出。</p>
      <p>按开盘价买入加滑点、卖出减滑点。主板按 10%、创业板和科创板按 20% 估算涨跌停。开盘涨停不买、跌停不卖，资金不足等情况会整笔拒单。</p>
      <small>不复权日线无法还原盘口和实际成交。所有记录仅用于本地模拟，不连接券商。</small>
    </div>`);
  }

  function funds() {
    const { fmt, esc, pct } = window.RadarUI;
    const { account: a, summary: s } = data;
    modal('资金明细', `<div class="pm-guide">
      <h3>${esc(a.name)}　<small>${esc(a.start)} 至 ${esc(a.day)}　·　金额单位为元</small></h3>
      ${breakdown([
        ['初始资金', fmt(a.capital)], ['总权益', fmt(s.equity)], ['累计收益率', pct(s.returnPct)],
        ['现金余额', fmt(s.cash)], ['可用资金', fmt(s.available)], ['冻结资金', fmt(s.frozen)],
        ['持仓市值', fmt(s.marketValue)], ['浮动盈亏', signed(s.unrealized)], ['已实现盈亏', signed(s.realized)],
        ['累计盈亏', signed(s.pnl)], ['累计税费', fmt(s.fees)], ['累计滑点金额', fmt(s.slippage)]
      ])}
      <small>总权益 = 现金余额 + 持仓市值。冻结资金仍计入现金余额。滑点已反映在成交价中。</small>
    </div>`);
  }

  function trade(row) {
    const { fmt, esc } = window.RadarUI;
    modal('成交明细', `<div class="pm-guide textselect">
      <h3>${esc(row.name)}　${esc(row.code)}　<small>${esc(row.day)} 开盘　·　金额单位为元</small></h3>
      ${breakdown([
        [direction(row.side) + '数量（股）', fmt(row.qty, 0)], ['开盘价', fmt(row.open)], ['成交价', fmt(row.price)],
        ['成交金额', fmt(row.amount)], ['滑点金额', fmt(row.slippage)], ['成交税费', fmt(row.fees)],
        ['佣金', fmt(row.commission)], ['印花税', fmt(row.stamp)], ['过户费', fmt(row.transfer)],
        ['现金变动', signed(row.cashFlow)], ['已实现盈亏', row.side === 'sell' ? signed(row.realized) : '—'],
        ['策略标签', esc(row.strategy || '—')]
      ])}
      <small>滑点已计入成交价。成交税费为佣金、印花税和过户费之和。</small>
    </div>`);
  }

  function confirmStep(missing) {
    const { esc, fmt } = window.RadarUI;
    const b = data.blocked;
    const body = missing ? `<p>仅处理 ${esc(b.day)} 当天。以下股票缺少日线，相关委托会被拒单，持仓沿用最近估值。</p>
      <p class="gold">${b.codes.map(esc).join('、')}</p><p>完成结算后，补齐数据也不会重算当天。可取消并先补齐日线。</p>` :
      `<p>从 ${esc(data.clock.day)} 推进至 ${esc(data.clock.latest)}，逐日结算 ${fmt(data.summary.pending, 0)} 笔待撮合委托及持仓。</p>
       <p>推进后不能回退到中间日期下单。需要逐日操作时，可取消并选择推进 1 日。</p>`;
    const dialog = modal(missing ? '按缺失处理当日' : '推进至最新交易日', `<div class="pm-guide">${body}
      <div class="pm-dialog-actions"><button class="btn" data-paper-close autofocus>取消</button>
        <button class="primary" data-paper-confirm>${missing ? '按缺失拒单并沿用最近估值' : '确认推进'}</button></div></div>`);
    const params = missing ? { days: 1, skipMissing: b.day } : { days: 0 };
    dialog.querySelector('[data-paper-confirm]').onclick = () => request('stepPaper16', { ...accountDay(), ...params }, dialog);
  }

  const accountDay = () => ({ account: data.account.id, day: data.clock.day });

  async function request(op, params, dialog) {
    if (busy) return;
    busy = true;
    const owner = dialog || $('paper16View');
    owner.setAttribute('aria-busy', 'true');
    const previous = active;
    if (op === 'orderPaper16') active = 'orders';
    if (dialog) $('paper16Error').textContent = '';
    try {
      await window.RadarUI.loadPaper(op, params);
      dialog?.close();
    } catch (err) {
      if (op === 'orderPaper16' && active === 'orders') active = previous;
      if (dialog?.open) {
        $('paper16Error').textContent = err.message;
        $('paper16Error').scrollIntoView({ block: 'nearest' });
      } else window.RadarUI.toast(err.message);
      if (op === 'paper16' && owner.querySelector('[data-paper-account]')) {
        owner.querySelector('[data-paper-account]').value = data.account.id;
      }
    } finally {
      owner.removeAttribute('aria-busy');
      busy = false;
    }
  }

  document.addEventListener('submit', e => {
    const form = e.target;
    if (!['paper16Order', 'paper16Open'].includes(form.id)) return;
    e.preventDefault();
    if (busy) return;
    const fields = form.elements;
    if (form.id === 'paper16Open') {
      const config = Object.fromEntries(costs.map(([key]) => [key, fields[key].valueAsNumber]));
      return request('openPaper16', {
        name: fields.namedItem('name').value.trim(), capital: fields.capital.valueAsNumber, start: fields.start.value, costs: config
      }, form.closest('dialog'));
    }
    draft.code = fields.code.value;
    draft.qty = fields.qty.valueAsNumber;
    draft.strategy = fields.strategy.value.trim();
    const q = symbol();
    if (orderInfo(q).enabled) request('orderPaper16', {
      ...accountDay(), side: draft.side, code: q.code, qty: draft.qty, strategy: draft.strategy
    });
  });

  document.addEventListener('click', e => {
    const el = e.target.closest('#paper16View button');
    if (!el) return;
    const ds = el.dataset;
    // Changing the visible ledger is local, even while a day is settling.
    if (ds.paperTab) {
      active = ds.paperTab;
      $('paper16Ledger').innerHTML = ledger();
      $('paper16Ledger').querySelector('[aria-pressed=true]').focus({ preventScroll: true });
      return;
    }
    if (busy) return;
    if ('paperOpen' in ds) return data.starts.length ? openAccount() : window.RadarUI.toast('暂无可选开户日，请先补齐模拟日线。');
    if ('paperRules' in ds) return rules();
    if ('paperRefresh' in ds) return request('paper16', data?.account ? { account: data.account.id } : {});
    if ('paperFunds' in ds) return funds();
    if ('paperSkip' in ds) return confirmStep(true);
    if (ds.paperTrade) return trade(data.trades[Number(ds.paperTrade)]);
    if (ds.paperCancel) return request('cancelPaper16', { ...accountDay(), id: Number(ds.paperCancel) });
    if (ds.paperStep === 'latest') return confirmStep(false);
    if (ds.paperStep) return request('stepPaper16', { ...accountDay(), days: Number(ds.paperStep) });
    if (ds.paperSymbol) return pick(ds.paperSymbol);
    if (ds.paperSide) {
      draft.side = ds.paperSide;
      if (ds.paperStock) {
        draft.code = ds.paperStock;
        draft.strategy = '';
      }
      const q = symbol();
      const pos = data.positions.find(p => p.code === q?.code);
      if (ds.paperStock || draft.side === 'sell') draft.qty = draft.side === 'sell' && pos?.available || q?.minimum || 100;
      refreshTicket(true);
      $('paper16Order').elements[draft.code ? 'qty' : 'code'].focus();
    }
  });

  document.addEventListener('change', e => {
    if (e.target.matches('[data-paper-account]')) request('paper16', { account: Number(e.target.value) });
  });

  const lookup = '#paper16Order [name=code]';
  document.addEventListener('input', e => {
    const el = e.target;
    if(el.closest('#paper16Open .pm-costs')){
      Forms62.describe('paper16',Forms62.fees(Object.fromEntries(new FormData(el.form))));
      return;
    }
    if (el.matches('[data-paper-curve]')) return inspectPoint(el, el.valueAsNumber);
    if (!el.matches('#paper16Order input')) return;
    if (el.name === 'code') {
      const q = selectStock(el.value);
      const minimum = orderInfo(q).minimum;
      if (q && (Number(draft.qty) < minimum || minimum < q.minimum)) el.form.elements.qty.value = draft.qty = minimum;
      choices(el, !q);
    } else draft[el.name] = el.value;
    refreshTicket();
  });
  document.addEventListener('focusin', e => {
    if (e.target.matches(lookup)) choices(e.target);
  });
  document.addEventListener('focusout', e => {
    if (e.target.matches(lookup) && $('paper16Choices')) choices(e.target, false);
  });
  document.addEventListener('mousedown', e => {
    if (e.target.closest('[data-paper-symbol]')) e.preventDefault();
  });
  document.addEventListener('keydown', e => {
    const input = e.target;
    if (!input.matches(lookup) || e.isComposing) return;
    const box = $('paper16Choices');
    if (!['ArrowDown', 'ArrowUp', 'Escape', 'Enter'].includes(e.key)) return;
    if (e.key === 'Escape' && box.hidden) return;
    e.preventDefault();
    if (e.key === 'Escape') return choices(input, false);
    if (box.hidden) choices(input);
    const items = [...box.children].filter(el => el.matches('button'));
    if (!items.length) return;
    const index = items.findIndex(el => el.getAttribute('aria-selected') === 'true');
    if (e.key === 'Enter') return pick(items[Math.max(0, index)].dataset.paperSymbol);
    const next = e.key === 'ArrowDown' ? (index + 1) % items.length : (index <= 0 ? items.length : index) - 1;
    items[index]?.setAttribute('aria-selected', 'false');
    items[next].setAttribute('aria-selected', 'true');
    items[next].scrollIntoView({ block: 'nearest' });
    input.setAttribute('aria-activedescendant', items[next].id);
  });

  document.addEventListener('pointermove', e => {
    const el = e.target;
    if (!el.matches('[data-paper-curve]')) return;
    const r = el.getBoundingClientRect();
    const pos = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
    inspectPoint(el, Math.round(pos * (curve.length - 1)));
  });
  document.addEventListener('pointerout', e => {
    if (e.target.matches('[data-paper-curve]')) inspectPoint(e.target, curve.length - 1);
  });
})();
