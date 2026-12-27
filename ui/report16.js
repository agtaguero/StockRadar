(() => {
  'use strict';

  const pageSize = 20;
  const tabs = { trades: '交易明细', positions: '期末持仓', orders: '委托记录', curve: '每日净值' };
  const modes = { return: '收益率', nav: '净值', drawdown: '回撤' };
  const get = id => document.getElementById(id);
  const tone = n => n > 0 ? 'up' : n < 0 ? 'dn' : '';
  const rate = n => n == null ? '—' : ui.fmt(n) + '%';
  const signed = n => (n > 0 ? '+' : '') + ui.fmt(n);
  const shortAmount = n => Math.abs(n) >= 1e8 ? ui.fmt(n / 1e8) + '亿'
    : Math.abs(n) >= 1e5 ? ui.fmt(n / 1e4) + '万' : ui.fmt(n);
  const change = (n, money = false) =>
    `<span class="num ${tone(n)}">${money ? signed(n) : ui.pct(n)}</span>`;
  const nav = row => report.metrics.initial > 0 && row.equity != null ? row.equity / report.metrics.initial : null;
  let ui, report, state, plot, visibleRows;

  function rules() {
    const { fmt, esc, icon } = ui;
    const { params: p, metrics: m, info = {}, skipped = {}, curve } = report;
    const c = p.costs || {};
    const warnings = [...new Set([...(info.warnings || []), ...(report.warnings || [])])];
    const reasons = Object.entries(skipped).map(([key, n]) => `${esc(key)} ${fmt(n, 0)}`).join('、');
    const journal = p.source === 'journal';
    const strategies = (p.strategies || []).map(name => esc(name) +
      (info.available?.[name] === 0 ? '（无可评分记录）' : '')).join('、');
    const weights = Object.entries(p.weights || {}).map(([key, value]) =>
      `${esc(key)} ${fmt(value, 0)}%`).join('、');
    const limit = n => n === 0 ? '关闭' : rate(n);
    return `<details id="r16Rules">
      <summary>
        <span>${icon('database', 14)} ${journal ? '档案回放' : '历史重算'}</span>
        <span>${fmt(info.dayCount ?? curve.length, 0)} 个交易日</span>
        <span>${esc(p.poolName || '股票池')} · ${fmt(info.symbolCount, 0)} 只</span>
        <span>${fmt(info.signalCount, 0)} 条信号</span>
        <span>初始资金 ${fmt(m.initial)} 元</span>
        <span class="grow"></span>
        ${warnings.length ? `<span class="gold">${warnings.length} 项提示</span>` : ''}
        <span class="r16-expand">参数与口径 ${icon('down', 14)}</span>
      </summary>
      <div class="r16-notes textselect" tabindex="0">
        ${warnings.map(w => `<p class="gold">${esc(w)}</p>`).join('')}
        <p><b>策略</b> ${strategies || '全部策略'}　最低 ${fmt(p.minScore, 0)} 分</p>
        ${journal ? `<p><b>档案覆盖</b> ${fmt(info.journalDays, 0)} 个交易日有归档，${p.pickedOnly ? '仅原入选信号' : '全部条件满足信号'}参与筛选。股票数仅计本报告有达标信号的股票。日线覆盖提示按整次回测统计。</p>` : ''}
        ${weights ? `<p><b>评分权重</b> ${weights}</p>` : ''}
        <p><b>组合</b> 等额分仓，最多持有 ${fmt(p.maxPositions, 0)} 只。持有期 ${fmt(p.holdingDays, 0)} 个交易日（含买入日）。按收盘价与买入成交价比较，止损 ${limit(p.stopLoss)}，止盈 ${limit(p.takeProfit)}。下一交易日开盘撮合，先卖后买。</p>
        <p><b>费率</b> 佣金 ${esc(c.commissionBps)} 基点，单笔最低 ${fmt(c.minCommission)} 元，卖出印花税 ${esc(c.stampBps)} 基点，过户费 ${esc(c.transferBps)} 基点，滑点 ${esc(c.slippageBps)} 基点。1 基点为 0.01%。</p>
        <p><b>成交</b> ${fmt(m.filled, 0)} 笔成交，${fmt(m.rejected, 0)} 笔拒绝。已平仓盈亏 ${signed(m.realizedPnl)} 元，期末浮动盈亏 ${signed(m.unrealizedPnl)} 元。</p>
        ${reasons ? `<p><b>跳过信号</b> ${reasons}。这些信号未进入委托记录。</p>` : ''}
        <p><b>交易成本</b> 佣金 ${fmt(m.commission)} 元，印花税 ${fmt(m.stamp)} 元，过户费 ${fmt(m.transfer)} 元。滑点 ${fmt(m.slippage)} 元已计入成交价。</p>
        <p><b>业绩</b> 净值为当日权益除以本金，超额收益为累计收益率减沪深300同期涨跌幅。回撤幅度按此前最高权益计算。年化收益与夏普比率按 250 个交易日折算，夏普比率采用日收益率样本标准差，无风险利率为 0。</p>
        <p><b>平仓统计</b> 盈利因子 ${fmt(m.profitFactor)}，按盈利总额除以亏损总额的绝对值计算。盈亏比 ${fmt(m.payoffRatio)}，按平均盈利除以平均亏损的绝对值计算。无法计算的指标显示为“—”。</p>
        ${p.codes?.length ? `<p><b>${esc(p.poolName || '股票池')}</b> ${p.codes.map(esc).join('、')}</p>` : ''}
        <p>历史回测仅供研究，结果受样本范围、数据缺口和成交假设影响。</p>
      </div>
    </details>`;
  }

  function summary() {
    const { fmt, pct } = ui;
    const m = report.metrics;
    const active = m.filled !== 0;
    const items = [
      ['累计收益率', active ? pct(m.totalReturn) : '未成交', active ? tone(m.totalReturn) : 'gold'],
      ['沪深300', pct(m.benchmarkReturn), tone(m.benchmarkReturn)],
      ['超额（百分点）', active && m.excessReturn != null ? signed(m.excessReturn) : '—', active ? tone(m.excessReturn) : ''],
      ['最大回撤', active ? rate(m.maxDrawdown) : '—', m.maxDrawdown > 0 ? 'dn' : ''],
      ['平仓胜率', rate(m.winRate), ''],
      ['期末权益（元）', fmt(m.final), '']
    ];
    return `<section class="panel r16-overview">
      <div class="r16-kpis">${items.map(([label, value, cls]) =>
        `<div><small>${label}</small><strong class="num ${cls}" title="${value}">${value}</strong></div>`
      ).join('')}</div>
      ${rules()}
    </section>`;
  }

  function regimes() {
    const { esc, fmt, icon } = ui;
    const items = report.regimes || [];
    const rows = items.map((r, i) => `<tr data-r16-regime="${i}" class="${state.regime === r.label ? 'r16-selected' : ''}">
      <td><button ${r.trades ? '' : 'disabled'} aria-pressed="${state.regime === r.label}"
        aria-label="查看${esc(r.label)}环境下的已平仓交易">${esc(r.label)} ${r.trades ? icon('right', 12) : ''}</button></td>
      <td class="num">${fmt(r.trades, 0)}</td>
      <td><span class="${r.trades ? 'r16-rate' : ''} num" style="--r16-p:${Number(r.winRate) || 0}%">${rate(r.winRate)}</span></td>
      <td>${change(r.avgReturn)}</td>
      <td class="num ${tone(r.pnl)}" title="${signed(r.pnl)} 元">${r.trades ? (r.pnl > 0 ? '+' : '') + shortAmount(r.pnl) : '—'}</td>
    </tr>`).join('');
    return `<div class="r16-heading">
      <h2>${icon('sector', 17)} 市场环境</h2>
      <small>信号日沪深300近 20 日涨跌幅</small>
    </div>
    <div class="tablewrap">
      <table aria-label="不同市场环境下的平仓表现"><thead><tr><th>环境</th><th>笔数</th><th>胜率</th><th>平均收益</th><th>盈亏（元）</th></tr></thead>
        <tbody>${rows}</tbody></table>
      ${rows ? '' : '<div class="empty">暂无市场环境数据</div>'}
    </div>
    <small class="r16-caption">上涨 ≥ 5%，下跌 ≤ −5%，其余为震荡</small>`;
  }

  // Work in data coordinates. The SVG scales with the panel while labels stay in CSS pixels.
  function chartScale() {
    const drawdown = state.mode === 'drawdown';
    const normalized = state.mode === 'nav';
    const base = normalized ? 1 : 0;
    let low = base, high = base;
    const rows = report.curve.map(r => {
      const strategy = drawdown ? (r.drawdown == null ? null : -r.drawdown) : normalized ? nav(r) : r.returnPct;
      const benchmark = drawdown || r.benchmarkPct == null ? null : normalized ? 1 + r.benchmarkPct / 100 : r.benchmarkPct;
      for (const n of [strategy, benchmark]) {
        if (!Number.isFinite(n)) continue;
        low = Math.min(n, low);
        high = Math.max(n, high);
      }
      return { strategy, benchmark };
    });
    if (high === low) {
      low -= normalized ? 0.01 : 1;
      if (!drawdown) high += normalized ? 0.01 : 1;
    }
    // Keep distinct axis labels at the displayed precision even with a near-flat balance.
    const minimum = normalized ? 0.0002 : 0.02;
    if (high - low < minimum * 2) {
      low = Math.min(low, base - minimum);
      if (!drawdown) high = Math.max(high, base + minimum);
    }
    const raw = (high - low) / 4;
    const unit = 10 ** Math.floor(Math.log10(raw));
    const step = unit * [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find(v => v >= raw / unit);
    const min = Math.floor((low - base) / step);
    const max = Math.ceil((high - base) / step);
    const ticks = [];
    for (let i = min; i <= max; i++) {
      const n = base + i * step;
      const digits = Math.min(6, Math.max(0, 1 - Math.floor(Math.log10(step))));
      const label = normalized ? n.toFixed(Math.max(2, digits)) : Number(n.toFixed(digits)) + '%';
      ticks.push(`<div class="r16-gridline ${i === 0 ? 'r16-base' : ''}" style="bottom:${100 * (i - min) / (max - min)}%"><span>${label}</span></div>`);
    }
    const y = n => 100 * (max - (n - base) / step) / (max - min);
    const x = i => rows.length === 1 ? 50 : 100 * i / (rows.length - 1);
    return { rows, y, x, ticks: ticks.join('') };
  }

  // A missing index quote breaks the path. Do not infer a return across a gap.
  function trace(key) {
    const { rows, x, y } = plot;
    const lines = [], fills = [], points = [];
    let start;
    for (let i = 0; i < rows.length; i++) {
      const value = rows[i][key];
      if (!Number.isFinite(value)) continue;
      const px = (x(i) * 10).toFixed(2), py = (y(value) * 2).toFixed(2);
      if (start == null) start = i;
      lines.push(`${i === start ? 'M' : 'L'}${px} ${py}`);
      if (!Number.isFinite(rows[i + 1]?.[key])) {
        if (i === start || i === rows.length - 1) {
          points.push(`<i class="r16-point r16-${key}" style="left:${x(i)}%;top:${y(value)}%"></i>`);
        }
        if (key === 'strategy') {
          const bottom = state.mode === 'drawdown' ? 0 : 200;
          fills.push(lines.slice(-(i - start + 1)).join('') + `L${px} ${bottom}L${x(start) * 10} ${bottom}Z`);
        }
        start = null;
      }
    }
    return { lines: lines.join(''), fills: fills.join(''), points: points.join('') };
  }

  function chart() {
    const { esc, icon, fmt, pct } = ui;
    const { curve, metrics: m } = report;
    if (!curve.length) return '<div class="empty">暂无可展示的每日净值</div>';
    plot = chartScale();
    const drawdown = state.mode === 'drawdown';
    const primary = trace('strategy'), index = trace('benchmark');
    const count = Math.min(5, curve.length);
    const dates = Array.from({ length: count }, (_, n) => {
      const i = count === 1 ? 0 : Math.round(n * (curve.length - 1) / (count - 1));
      const date = curve[i].date;
      const short = curve[0].date.slice(0, 4) === curve.at(-1).date.slice(0, 4);
      return `<span style="left:${plot.x(i)}%">${esc(i === 0 || i === curve.length - 1 ? date : date.slice(short ? 5 : 2))}</span>`;
    }).join('');
    const stats = [
      ['年化收益', m.filled === 0 ? '—' : pct(m.annualized), tone(m.annualized)],
      ['夏普比率', fmt(m.sharpe)],
      ['盈亏比', fmt(m.payoffRatio)],
      ['税费（元）', shortAmount(m.fees), '', fmt(m.fees)],
      ['滑点（元）', shortAmount(m.slippage), '', fmt(m.slippage)]
    ];
    return `<div class="r16-heading">
      <h2>${icon('activity', 18)} ${drawdown ? '回撤曲线' : state.mode === 'nav' ? '净值曲线' : '收益曲线'}</h2>
      <div class="r16-key">
        <span class="r16-strategy">${drawdown ? '距权益峰值' : m.filled === 0 ? '现金' : '策略'}</span>
        ${drawdown ? '' : `<span class="r16-benchmark">沪深300${index.lines ? '' : ' 缺失'}</span>`}
      </div>
      <div class="seg" role="group" aria-label="选择曲线指标">${Object.entries(modes).map(([key, label]) =>
        `<button data-r16-mode="${key}" aria-pressed="${state.mode === key}" class="${state.mode === key ? 'on' : ''}">${label}</button>`
      ).join('')}</div>
    </div>
    <div id="r16Chart" class="${drawdown ? 'r16-dd' : ''}" role="slider" tabindex="0"
      aria-label="查看各交易日数据，按左右方向键选日，回车定位每日净值"
      aria-valuemin="1" aria-valuemax="${curve.length}" aria-valuenow="${curve.length}">
      ${plot.ticks}
      <svg width="100%" height="100%" viewBox="0 0 1000 200" preserveAspectRatio="none" aria-hidden="true">
        <defs><linearGradient id="r16Fill" x1="0" y1="${drawdown ? 1 : 0}" x2="0" y2="${drawdown ? 0 : 1}">
          <stop stop-color="currentColor" stop-opacity="0.3"/><stop offset="1" stop-color="currentColor" stop-opacity="0.01"/>
        </linearGradient></defs>
        <path d="${primary.fills}" fill="url(#r16Fill)"/>
        <path d="${index.lines}" fill="none" class="r16-benchmark" stroke="currentColor" stroke-dasharray="5 4" stroke-width="1.5" vector-effect="non-scaling-stroke"/>
        <path d="${primary.lines}" fill="none" class="r16-strategy" stroke="currentColor" stroke-linejoin="round" stroke-width="2" vector-effect="non-scaling-stroke"/>
      </svg>
      ${primary.points}${index.points}
      <div class="r16-dates">${dates}</div>
      <div id="r16Cursor" hidden></div><div id="r16Tooltip" hidden></div>
    </div>
    <div class="r16-chartstats">${stats.map(([label, value, color, full]) =>
      `<div><small>${label}</small><b class="num ${color || ''}" title="${full || value}">${value}</b></div>`
    ).join('')}</div>`;
  }

  function inspect(i) {
    const { curve } = report;
    const { esc, pct, fmt } = ui;
    const chart = get('r16Chart'), cursor = get('r16Cursor'), tooltip = get('r16Tooltip');
    if (i == null) {
      cursor.hidden = tooltip.hidden = true;
      plot.current = null;
      return;
    }
    if (i === plot.current) return;
    plot.current = i;
    const r = curve[i];
    const left = plot.x(i);
    cursor.style.left = left + '%';
    cursor.innerHTML = Object.entries(plot.rows[i]).map(([key, n]) =>
      Number.isFinite(n) ? `<i class="r16-point r16-${key}" style="top:${plot.y(n)}%"></i>` : ''
    ).join('');
    tooltip.style.left = `calc(${left}% ${left < 50 ? '+' : '-'} 13px)`;
    tooltip.style.transform = left < 50 ? '' : 'translateX(-100%)';
    const indexNav = r.benchmarkPct == null ? null : 1 + r.benchmarkPct / 100;
    const showNav = state.mode === 'nav';
    const values = [
      ['权益（元）', fmt(r.equity)],
      [showNav ? '策略净值' : '累计收益', showNav ? fmt(nav(r), 4) : pct(r.returnPct)],
      ['沪深300', showNav ? fmt(indexNav, 4) : pct(r.benchmarkPct)],
      ['回撤幅度', rate(r.drawdown)]
    ];
    tooltip.innerHTML = `<div><strong class="num">${esc(r.date)}</strong><small>持仓 ${fmt(r.positions, 0)} 只</small></div>`
      + values.map(([label, value]) => `<div>${label}<b class="num">${value}</b></div>`).join('');
    cursor.hidden = tooltip.hidden = false;
    chart.setAttribute('aria-valuenow', i + 1);
    chart.setAttribute('aria-valuetext', tooltip.innerText);
  }

  const heads = {
    trades: ['股票 / 代码', '策略', '买入日 / 价格', '卖出日 / 价格', '持有天数', '股数', '净盈亏（元）', '收益率', '平仓原因'],
    positions: ['股票 / 代码', '策略', '买入日 / 价格', '持有天数', '股数', '估值价', '市值（元）', '浮动盈亏（元）', '收益率'],
    orders: ['股票 / 代码', '策略', '执行日', '方向', '成交价', '股数', '税费（元）', '状态', '触发 / 拒绝原因'],
    curve: ['日期', '单位净值', '权益（元）', '现金（元）', '市值（元）', '持仓数', '累计收益', '沪深300', '回撤幅度']
  };

  function cells(r) {
    const { fmt, esc, tag } = ui;
    if (state.tab === 'curve') return [
      esc(r.date), fmt(nav(r), 4), fmt(r.equity), fmt(r.cash), fmt(r.marketValue),
      fmt(r.positions, 0), change(r.returnPct), change(r.benchmarkPct), rate(r.drawdown)
    ];
    const common = [
      `<span class="stockname" title="${esc(r.name)}">${esc(r.name || '—')}</span><span class="stockcode">${esc(r.code)}</span>`,
      esc(r.strategy)
    ];
    const qty = fmt(r.qty, 0);
    if (state.tab === 'orders') return [
      ...common, esc(r.date), r.side === 'buy' ? '<span class="up">买入</span>' : '<span class="dn">卖出</span>',
      r.ok ? fmt(r.price) : '—', r.ok ? qty : '—', r.ok ? fmt(r.fees) : '—',
      r.ok ? tag('成交', 'good') : tag('拒绝', 'wait'),
      `<span class="r16-reason ${r.ok ? '' : 'gold'}" title="${esc(r.reason)}">${esc(r.reason)}</span>`
    ];
    const entry = `${esc(r.entryDate)}<small class="num">${fmt(r.entryPrice)}</small>`;
    const holding = fmt(r.holdingDays, 0);
    const pnl = [change(r.pnl, true), change(r.returnPct)];
    return state.tab === 'trades' ? [
      ...common, entry, `${esc(r.exitDate)}<small class="num">${fmt(r.exitPrice)}</small>`,
      holding, qty, ...pnl, esc(r.reason)
    ] : [
      ...common, entry, holding, qty, fmt(r.price), fmt(r.marketValue), ...pnl
    ];
  }

  function rowsForTab() {
    let rows = report[state.tab];
    if (state.tab === 'orders' && state.filter !== 'all') {
      rows = rows.filter(r => r.ok === (state.filter === 'filled'));
    } else if (state.tab === 'trades' && state.regime) {
      rows = rows.filter(r => r.regime === state.regime);
    }
    return rows;
  }

  function filters() {
    const { esc, icon, fmt } = ui;
    if (state.tab === 'trades' && state.regime) {
      return `<button class="tag" data-r16-clear>环境 · ${esc(state.regime)} ${icon('close', 13)}</button>`;
    }
    if (state.tab !== 'orders') return '';
    const m = report.metrics;
    const list = [['all', '全部'], ['filled', '成交 ' + fmt(m.filled, 0)], ['rejected', '拒绝 ' + fmt(m.rejected, 0)]];
    return `<div class="seg" role="group" aria-label="按成交状态筛选">${list.map(([key, label]) =>
      `<button data-r16-filter="${key}" aria-pressed="${state.filter === key}" class="${state.filter === key ? 'on' : ''}">${label}</button>`
    ).join('')}</div>`;
  }

  function records() {
    const { esc, icon, fmt } = ui;
    const rows = rowsForTab();
    const pages = Math.max(1, Math.ceil(rows.length / pageSize));
    state.page = Math.max(1, Math.min(pages, state.page));
    const end = rows.length - (state.page - 1) * pageSize;
    visibleRows = rows.slice(Math.max(0, end - pageSize), end).reverse();
    const head = heads[state.tab].map((v, i) =>
      `<th class="${i === 1 && state.tab !== 'curve' ? 'left' : ''}">${v}</th>`
    ).join('');
    const body = visibleRows.map((r, i) => {
      const label = state.tab === 'curve' ? r.date : (r.name || r.code);
      const selected = state.tab === 'curve' && state.date === r.date;
      return `<tr data-r16-row="${i}" class="${selected ? 'r16-selected' : ''}">
        ${cells(r).map((v, col) => `<td class="${col === 1 && state.tab !== 'curve' ? 'left' : ''}">${v}</td>`).join('')}
        <td><button class="link" data-r16-detail="${i}" aria-label="查看${esc(label)}详情">${icon('right', 15)}</button></td>
      </tr>`;
    }).join('');
    const empty = {
      trades: report.metrics.filled === 0
        ? ui.esc(report.info?.signalCount === 0 ? report.info.warnings?.[0] || '没有达标信号。' : '全程持有现金，可查看委托记录和跳过信号的原因。')
        : '暂无已平仓交易，可查看期末持仓和委托记录。',
      positions: '期末没有未平仓股票。',
      orders: state.filter === 'all' ? '本次回测没有进入撮合的委托。' : '没有符合筛选条件的委托。',
      curve: '暂无每日净值。'
    };
    return `<div class="r16-toolbar">
      <div class="r16-tabs" role="group" aria-label="选择回测明细">${Object.entries(tabs).map(([key, label]) =>
        `<button data-r16-tab="${key}" aria-pressed="${state.tab === key}">${label}<small class="num">${fmt(report[key].length, 0)}</small></button>`
      ).join('')}</div>
      ${filters()}
      <div class="grow"></div>
      ${pages > 1 ? `<div class="r16-pager">
        <button class="btn" aria-label="上一页" data-r16-page="-1" ${state.page <= 1 ? 'disabled' : ''}>${icon('right', 14)}</button>
        <input data-r16-jump type="number" min="1" max="${pages}" value="${state.page}" aria-label="跳至页码">
        <small>/ ${pages}</small>
        <button class="btn" aria-label="下一页" data-r16-page="1" ${state.page >= pages ? 'disabled' : ''}>${icon('right', 14)}</button>
      </div>` : ''}
    </div>
    ${body ? `<div class="tablewrap r16-table" tabindex="0" aria-label="${tabs[state.tab]}">
      <table><thead><tr>${head}<th aria-label="详情"></th></tr></thead><tbody>${body}</tbody></table>
    </div>` : `<div class="empty" role="status">${empty[state.tab]}</div>`}`;
  }

  function details(r) {
    const { esc, fmt, icon, pct } = ui;
    const { tab } = state;
    const order = tab === 'orders', closed = tab === 'trades', daily = tab === 'curve';
    const title = daily ? esc(r.date) : `${esc(r.name)} <small class="num">${esc(r.code)}</small>`;
    let values = [];
    if (daily) {
      values = [
        ['当日权益', fmt(r.equity)], ['单位净值', fmt(nav(r), 4)], ['可用现金', fmt(r.cash)], ['持仓市值', fmt(r.marketValue)],
        ['持仓数', fmt(r.positions, 0)], ['回撤幅度', rate(r.drawdown)], ['累计收益', change(r.returnPct)],
        ['沪深300', change(r.benchmarkPct)], ['超额（百分点）', r.benchmarkPct == null ? '—' : signed(r.returnPct - r.benchmarkPct)],
        ['当日委托', fmt(report.orders.filter(o => o.date === r.date).length, 0) + ' 笔']
      ];
    } else {
      values.push(['策略', esc(r.strategy)], ['入场评分', fmt(r.score, 0)], ['入场环境', esc(r.regime)]);
      if (order) {
        values.push(
          ['状态', r.ok ? '成交' : '<span class="gold">拒绝</span>'], ['信号日', esc(r.signalDate)], ['执行日', esc(r.date)],
          ['方向', r.side === 'buy' ? '买入' : '卖出'], ['触发原因', esc(r.trigger)]
        );
        if (r.ok) values.push(
          ['开盘价', fmt(r.open)], ['成交价', fmt(r.price)], ['股数', fmt(r.qty, 0)], ['成交金额', fmt(r.amount)],
          ['现金变动', signed(r.cashFlow)]
        );
      } else {
        values.push(
          ['买入信号日', esc(r.signalDate)], ['买入日期', esc(r.entryDate)], ['买入成交价', fmt(r.entryPrice)],
          ['股数', fmt(r.qty, 0)], ['买入总成本', fmt(r.cost)], ['持有天数', fmt(r.holdingDays, 0)]
        );
        if (closed) {
          values.push(['平仓原因', esc(r.reason)], ['卖出信号日', esc(r.exitSignalDate)], ['卖出日期', esc(r.exitDate)], ['卖出成交价', fmt(r.exitPrice)]);
        } else {
          values.push(['持仓市值', fmt(r.marketValue)], ['估值日期', esc(r.priceDate)], ['估值价', fmt(r.price)]);
          if (r.pendingReason) values.push(['待卖原因', esc(r.pendingReason)], ['触发日期', esc(r.pendingDate)]);
        }
        values.push([closed ? '净盈亏' : '浮动盈亏', change(r.pnl, true)], ['收益率', change(r.returnPct)]);
      }
      if (!order || r.ok) values.push(
        ['佣金', fmt(r.commission)], ['印花税', fmt(r.stamp)], ['过户费', fmt(r.transfer)],
        ['税费合计', fmt(r.fees)], ['滑点成本', fmt(r.slippage)]
      );
    }
    const modal = get('r16Detail');
    modal.innerHTML = `<div class="panelTop">
      <h2 id="r16DetailTitle">${tabs[tab]}　${title}</h2>
      <button data-r16-close aria-label="关闭">${icon('close', 18)}</button>
    </div>
    <div class="pad textselect">
      ${order && !r.ok ? `<p class="notice gold">拒绝原因　${esc(r.reason)}</p>` : ''}
      <dl>${values.map(([label, value]) => `<div><dt>${label}</dt><dd>${value}</dd></div>`).join('')}</dl>
      <small>金额单位为元。${daily || (order && !r.ok) ? '' : '成交价已含滑点，税费单独计收。'}
        ${tab === 'positions' ? '期末按最近有效收盘估值，未计卖出税费。' : ''}</small>
    </div>`;
    modal.showModal();
    modal.scrollTop = 0;
  }

  function refresh(focus) {
    const panel = get('r16Records');
    panel.innerHTML = records();
    get('r16Regimes').innerHTML = regimes();
    if (focus) panel.querySelector(focus)?.focus({ preventScroll: true });
    const row = panel.querySelector('tr.r16-selected');
    if (row) row.scrollIntoView({ block: 'nearest' });
  }

  function locate(i) {
    state.date = report.curve[i].date;
    state.tab = 'curve';
    state.regime = '';
    state.page = Math.ceil((report.curve.length - i) / pageSize);
    refresh('.r16-table');
  }

  RadarUI.report16Page = data => {
    ui = RadarUI;
    if (!data) return '<div class="panel empty">暂无回测报告</div>';
    if (data !== report) {
      report = data;
      state = { mode: 'return', tab: 'trades', filter: 'all', regime: '', page: 1, date: '' };
    }
    return `<div id="report16View">
      ${summary()}
      <div class="r16-analysis">
        <section class="panel" id="r16Plot">${chart()}</section>
        <section class="panel" id="r16Regimes">${regimes()}</section>
      </div>
      <section class="panel" id="r16Records">${records()}</section>
      <dialog class="modal md" id="r16Detail" aria-labelledby="r16DetailTitle"></dialog>
    </div>`;
  };

  function pointAt(e) {
    const rect = e.target.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    return Math.round(ratio * (report.curve.length - 1));
  }

  RadarUI.events.onPage('report16', 'pointermove', e => {
    if (e.target.id === 'r16Chart') inspect(pointAt(e));
  });
  for (const event of ['pointerout', 'focusout']) {
    RadarUI.events.onPage('report16', event, e => {
      if (e.target.id === 'r16Chart' && get('r16Cursor')) inspect(null);
    });
  }
  RadarUI.events.onPage('report16', 'keydown', e => {
    if (e.target.matches('#report16View [data-r16-jump]') && e.key === 'Enter') {
      e.preventDefault();
      e.target.blur();
    }
    if (e.target.id !== 'r16Chart') return;
    const last = report.curve.length - 1;
    const i = plot.current ?? (Number(e.target.getAttribute('aria-valuenow')) - 1);
    const next = { ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: last }[e.key];
    if (e.key === 'Enter') return locate(i);
    if (e.key === 'Escape') return inspect(null);
    if (next == null) return;
    e.preventDefault();
    inspect(Math.max(0, Math.min(last, next)));
  });
  RadarUI.events.onPage('report16', 'change', e => {
    if (!e.target.matches('#report16View [data-r16-jump]')) return;
    state.page = Math.round(Number(e.target.value) || state.page);
    state.date = '';
    refresh('.r16-table');
  });
  RadarUI.events.onPage('report16', 'click', e => {
    const el = e.target;
    if (!el.closest('#report16View')) return;
    if (el.id === 'r16Chart') return locate(pointAt(e));
    if (el.id === 'r16Detail') {
      const box = el.getBoundingClientRect();
      if (e.clientX < box.left || e.clientX > box.right || e.clientY < box.top || e.clientY > box.bottom) el.close();
      return;
    }
    const row = el.closest('[data-r16-row]');
    if (row) return details(visibleRows[Number(row.dataset.r16Row)]);
    const regime = el.closest('[data-r16-regime]');
    if (regime) {
      const r = report.regimes[Number(regime.dataset.r16Regime)];
      if (!r.trades) return;
      state.regime = state.regime === r.label ? '' : r.label;
      state.page = 1;
      state.tab = 'trades';
      return refresh('[data-r16-tab="trades"]');
    }
    const button = el.closest('button');
    if (!button) return;
    const { r16Mode, r16Close, r16Tab, r16Filter, r16Clear, r16Page } = button.dataset;
    if (r16Close != null) return get('r16Detail').close();
    if (r16Mode) {
      state.mode = r16Mode;
      const panel = get('r16Plot');
      panel.innerHTML = chart();
      return panel.querySelector('[data-r16-mode][aria-pressed=true]').focus({ preventScroll: true });
    }
    state.date = '';
    if (r16Page) {
      state.page += Number(r16Page);
      return refresh('.r16-table');
    }
    if (r16Tab || r16Filter || r16Clear != null) {
      if (r16Tab) state.tab = r16Tab;
      state.filter = r16Filter || 'all';
      state.regime = '';
      state.page = 1;
      refresh(r16Filter ? '[data-r16-filter][aria-pressed=true]' : '[data-r16-tab][aria-pressed=true]');
    }
  });
})();
