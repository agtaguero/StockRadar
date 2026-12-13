(() => {
  'use strict';
  const periods = ['1', '3', '5', '10', '20'];
  const tones = { '条件满足': 'good', '等待确认': 'wait', '风险升高': 'bad' };
  const pageSize = 20;
  let data, state, period, page;

  function change(value) {
    const tone = value > 0 ? 'up' : value < 0 ? 'dn' : 'dim';
    return `<span class="num ${tone}">${window.RadarUI.pct(value)}</span>`;
  }

  function intro() {
    const { btn, esc, fmt, icon, live, tag } = window.RadarUI;
    const span = data.start ? `${esc(data.start)} 至 ${esc(data.end)}` : '暂无日线';
    const coverage = Object.entries(data.skipped).map(([reason, count]) =>
      `${esc(reason)}（${fmt(count, 0)} 日）`).join('、');
    const weights = Object.entries(data.weights).map(([part, weight]) =>
      `${esc(part)} ${fmt(weight, 0)}%`).join('、');
    const special = {
      '竞价异动': '仅使用有当日集合竞价记录的日期。',
      '相对强度': '仅使用能与沪深300同期收盘价对齐的日期。'
    }[data.strategy] || '';
    return `<section class="panel h15-intro">
      <div class="line">
        <div class="flex wrap">
          <h2>${esc(data.name)} <small class="num">${esc(data.code)}</small></h2>
          ${tag(data.strategy)} ${tag(live() ? '联网日线' : '模拟演示', live() ? 'good' : 'wait')}
        </div>
        <div class="flex">
          ${btn('nav', '返回选股', 'btn', 'select', 'multi')}
          ${btn('fromSignal16', '策略回测', 'btn', 'lab16', data.code+'|'+data.strategy)}
          ${btn('nav', '多策略档案', 'btn', 'archive', 'multiArchive')}
        </div>
      </div>
      <p>历史市场情绪和板块因子缺失，仅支持个股口径。${special}以信号日收盘价为基准，不代表实际成交或回测收益。</p>
      <details>
        <summary>
          ${icon('clock', 14)} ${span}　·　有效收盘 ${fmt(data.closed, 0)} / ${fmt(data.bars, 0)} 根
          ${data.pending ? `<span class="gold">待收盘 ${fmt(data.pending, 0)} 根</span>` : ''}
          <span class="h15-toggle">统计口径与覆盖 ${icon('down', 14)}</span>
        </summary>
        <div class="textselect">
          <p>每次只看截至信号日连续 ${fmt(data.window, 0)} 个交易日的已确认日线。沿用当前股票名称，无法还原历史更名。按策略状态分组，不要求当时入选。重算结果可能与档案不同。</p>
          <p>当前权重为${weights}。只按有数据的分项加权评分。</p>
          ${coverage ? `<p>跳过的日期包括${coverage}。</p>` : ''}
          <p>各周期按交易日历计算，其余年份参考历史指数或按工作日推算。平盘计入分母。超出末根日线的日期显示「未到期」。未到期、待收盘和数据缺失均不计入。未复权价格受除权除息影响。</p>
          <p>连续信号的观察期可重叠。少于 10 条已完成样本时提示样本不足。不计交易费用、滑点和成交限制。${live() ? '' : '模拟行情仅演示计算过程。'}</p>
        </div>
      </details>
    </section>`;
  }

  function filters() {
    const { esc, fmt } = window.RadarUI;
    const buttons = Object.entries(data.summary).map(([label, item]) =>
      `<button data-h15-state="${esc(label)}" aria-pressed="${state === label}">${esc(label)}
        <span class="num">${fmt(item.count, 0)}</span></button>`).join('');
    return `<div class="studyFilters" role="group" aria-label="按信号日状态筛选">${buttons}</div>`;
  }

  function performance() {
    const { fmt } = window.RadarUI;
    const results = data.summary[state].periods;
    const buttons = periods.map(n => {
      const r = results[n];
      const rate = r.upRate == null ? '—' : fmt(r.upRate, 1) + '%';
      const distribution = ['up', 'flat', 'down'].map(k =>
        r[k] ? `<i class="h15-${k}" style="flex:${Number(r[k])}"></i>` : '').join('');
      return `<button data-h15-period="${n}" aria-pressed="${n === period}">
        <span><strong>${n} 日后</strong><small>样本 ${fmt(r.count, 0)}</small></span>
        <span>平均涨跌 ${change(r.average)}</span>
        <span>上涨占比 <b class="num">${rate}</b></span>
        <span class="h15-bar" aria-hidden="true">${distribution}</span>
      </button>`;
    }).join('');
    const r = results[period];
    return `<div class="panel">
      <div class="h15-periods" role="group" aria-label="选择周期查看分布">${buttons}</div>
      <div class="h15-legend" role="status">
        <b>${period} 日后</b>
        <span class="up">上涨 ${r.up}</span><span>平盘 ${r.flat}</span><span class="dn">下跌 ${r.down}</span>
        <span>未到期 ${r.immature}</span><span>待收盘 ${r.pending}</span><span>缺失 ${r.missing}</span>
        ${r.count < 10 ? '<span class="gold">样本不足 10 条</span>' : ''}
      </div>
    </div>`;
  }

  function outcome(row, n) {
    const { esc, fmt } = window.RadarUI;
    const target = row.targets[n];
    const available = row.returns[n] != null;
    const label = available ? `收盘 ${fmt(target.price)} 元` : esc(target.state);
    const tone = target.state === '待收盘' ? 'gold' : 'dim';
    const value = available ? change(row.returns[n]) : `<small class="${tone}">${label}</small>`;
    return `<td class="${period === n ? 'h15-selected' : ''}" title="${esc(target.date)} · ${label}">${value}</td>`;
  }

  function row(item) {
    const { esc, fmt, icon, tag } = window.RadarUI;
    const day = esc(item.date);
    const risk = item.risk === '高' ? 'up' : item.risk === '中' ? 'gold' : 'dim';
    return `<tr>
      <td class="num">${day}</td>
      <td class="center">${tag(item.status, tones[item.status] || '')}</td>
      <td class="center ${risk}">${esc(item.risk)}</td>
      <td><span class="score">${fmt(item.score, 0)}</span></td>
      <td class="num">${fmt(item.price)}</td>
      ${periods.map(n => outcome(item, n)).join('')}
      <td><button class="link" aria-label="查看 ${day} 依据" data-h15-show="${day}">依据 ${icon('right', 13)}</button></td>
    </tr>`;
  }

  function samples() {
    const { esc, fmt } = window.RadarUI;
    const items = data.rows.filter(r => state === '全部' || state === r.status).reverse();
    if (!items.length) {
      return `<div class="panel empty" role="status">没有「${esc(state)}」样本。
        <button class="link" data-h15-state="全部">查看全部状态</button></div>`;
    }
    const pages = Math.ceil(items.length / pageSize);
    const head = periods.map(n => `<th class="${period === n ? 'h15-selected' : ''}">${n} 日后</th>`).join('');
    const rows = items.slice((page - 1) * pageSize, page * pageSize).map(row).join('');
    return `<section class="panel">
      <div class="tablewrap h15-table" tabindex="0" aria-label="信号及后续涨跌明细">
        <table><thead><tr>
          <th>信号日期</th><th class="center">状态</th><th class="center">风险</th>
          <th>评分</th><th>收盘价</th>${head}<th>明细</th>
        </tr></thead><tbody>${rows}</tbody></table>
      </div>
      <div class="line h15-pager">
        <small>共 ${fmt(items.length, 0)} 条　·　点「依据」查看当日条件和后续各期收盘价</small>
        ${pages > 1 ? `<div class="flex">
          <button class="btn" data-h15-page="-1" ${page === 1 ? 'disabled' : ''}>上一页</button>
          <small>${page} / ${pages}</small>
          <button class="btn" data-h15-page="1" ${page === pages ? 'disabled' : ''}>下一页</button>
        </div>` : ''}
      </div>
    </section>`;
  }

  function evidence(day) {
    const { esc, fmt, tag, icon } = window.RadarUI;
    const item = data.rows.find(r => r.date === day);
    const dialog = document.getElementById('history15Evidence');
    const parts = Object.entries(item.parts).map(([name, score]) =>
      `${esc(name)} ${score == null ? '缺失' : fmt(score, 0)}`).join('　');
    const prices = periods.map(n => {
      const t = item.targets[n];
      return `<tr><td>${n} 日后</td><td class="num">${esc(t.date)}</td><td class="num">${fmt(t.price)}</td>${outcome(item, n)}</tr>`;
    }).join('');
    dialog.innerHTML = `<div class="panelTop">
      <h2 id="history15Heading">${esc(data.name)} · ${esc(data.strategy)} · ${esc(day)}</h2>
      <button data-h15-close aria-label="关闭">${icon('close', 18)}</button>
    </div><div class="pad stack textselect">
      <div class="flex wrap">${tag(item.status, tones[item.status] || '')}
        <span>评分 ${fmt(item.score, 0)}</span><span>风险 ${esc(item.risk)}</span>
        <span>信号日收盘 ${fmt(item.price)} 元</span>
      </div>
      <div><h3>当日依据</h3>
        <p>${item.matched ? '已触发' : '未触发'}　${esc(item.trigger)}</p>
        <ul>${item.reasons.map(reason => `<li>${esc(reason)}</li>`).join('')}</ul>
        ${item.risks.length ? `<p class="gold">${item.risks.map(esc).join('。')}</p>` : ''}
      </div>
      <div><h3>评分分项　<small>有效权重 ${fmt(item.coverage, 0)}%</small></h3><p>${parts}</p></div>
      <table><thead><tr><th>观察期</th><th>目标交易日</th><th>收盘价（元）</th><th>较信号日</th></tr></thead>
        <tbody>${prices}</tbody></table>
      <small>仅用截至信号日收盘的个股数据重算，未使用今天的板块或市场因子。后续价只用于统计。</small>
    </div>`;
    dialog.showModal();
    dialog.scrollTop = 0;
  }

  function results() {
    return filters() + performance() + samples();
  }

  window.history15Page = value => {
    const { esc, icon, btn } = window.RadarUI;
    if (!value) return `<div class="panel empty" role="status">请选择入选股票查看同类信号。
      ${btn('nav', '前往选股', 'btn', 'select', 'multi')}</div>`;
    if (value !== data) {
      data = value;
      state = '条件满足';
      period = '5';
      page = 1;
    }
    return `<div class="stack" id="history15View">
      ${intro()}
      ${data.rows.length ? `<div class="stack" id="history15Results">${results()}</div>` :
        `<section class="panel empty" role="status"><span>${icon('database', 26)}</span>${esc(data.message)}</section>`}
      <dialog class="modal md" id="history15Evidence" aria-labelledby="history15Heading"></dialog>
    </div>`;
  };

  document.addEventListener('click', event => {
    if (event.target.id === 'history15Evidence') {
      const box = event.target.getBoundingClientRect();
      if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) {
        event.target.close();
      }
      return;
    }
    const el = event.target.closest('#history15View button');
    if (!el) return;
    if (el.hasAttribute('data-h15-close')) return el.closest('dialog').close();
    const { h15State, h15Period, h15Page, h15Show } = el.dataset;
    if (h15Show) return evidence(h15Show);
    const root = document.getElementById('history15Results');
    if (!root) return;
    let selector;
    if (h15State) {
      state = h15State;
      page = 1;
      selector = '[data-h15-state][aria-pressed=true]';
    } else if (h15Period) {
      period = h15Period;
      selector = '[data-h15-period][aria-pressed=true]';
    } else if (h15Page) {
      page += Number(h15Page);
      selector = '.h15-table';
    } else return;
    const top = root.querySelector('.h15-table')?.scrollTop;
    root.innerHTML = results();
    if (h15Period && top) root.querySelector('.h15-table').scrollTop = top;
    root.querySelector(selector)?.focus();
  });
})();
