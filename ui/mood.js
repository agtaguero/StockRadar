(() => {
  'use strict';

  const size = 12;
  const bands = ['≤−5', '−5~−3', '−3~−1', '−1~0', '平盘', '0~1', '1~3', '3~5', '≥5'];
  const bounds = ['≤ −5%', '−5% < 涨幅 ≤ −3%', '−3% < 涨幅 ≤ −1%', '−1% < 涨幅 < 0', '平盘',
    '0 < 涨幅 < 1%', '1% ≤ 涨幅 < 3%', '3% ≤ 涨幅 < 5%', '涨幅 ≥ 5%'];
  const filters = [
    ['all', '全部'], ['limitUp', '涨停'], ['limitDown', '跌停'],
    ['broken', '炸板'], ['yesterday', '昨涨停'], ['exclude', '未估算']
  ];
  const esc = value => window.RadarUI.esc(value);
  const icon = key => window.RadarUI.icon(key, 18);
  const digits = new Intl.NumberFormat('zh-CN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const fmt = n => n == null ? '—' : digits.format(n);
  const pct = n => n == null ? '—' : (n > 0 ? '+' : '') + fmt(n) + '%';
  const color = n => n > 0 ? 'up' : n < 0 ? 'dn' : 'dim';
  const board = (n, floor) => n == null ? '—' : (floor ? '≥' : '') + n + ' 板';
  const amount = n => n == null ? '—' : n >= 1e8 ? fmt(n / 1e8) + ' 亿' :
    n >= 1e4 ? fmt(n / 1e4) + ' 万' : fmt(n) + ' 元';

  let current, scope, filter, offset, ascending, methodOpen = false;

  function bucket(change) {
    const v = Math.abs(change);
    return 4 + Math.sign(change) * (v >= 5 ? 4 : v >= 3 ? 3 : v >= 1 ? 2 : 1);
  }

  function gauge(data) {
    const n = data.score;
    const label = ['冷淡', '偏冷', '中性', '偏暖', '热烈'][Math.min(4, Math.floor(n / 20))];
    const angle = Math.PI * n / 100;
    const x = 104 - Math.cos(angle) * 87, y = 103 - Math.sin(angle) * 87;
    const active = data.parts.filter(p => p.value != null).length;
    return `<section class="panel mood-gauge">
      <h2>${icon('activity')}市场情绪评分</h2>
      <div class="mood-dial">
        <svg viewBox="0 0 208 114" aria-hidden="true">
          <defs>
            <linearGradient id="mood-scale">
              <stop stop-color="#23c99b"/><stop offset=".48" stop-color="#62a2ff"/>
              <stop offset=".73" stop-color="#ffbc55"/><stop offset="1" stop-color="#ff626f"/>
            </linearGradient>
          </defs>
          <path d="M17 103a87 87 0 0 1 174 0" fill="none" stroke="url(#mood-scale)" stroke-width="12" stroke-linecap="round"/>
          <path d="M29 103a75 75 0 0 1 150 0" fill="none" stroke="#526885" stroke-width="4" pathLength="100" stroke-dasharray=".5 4.5"/>
          <circle cx="${x}" cy="${y}" r="8" fill="#15233a" stroke="#eff6ff" stroke-width="3"/>
        </svg>
        <div class="mood-reading"><strong class="num">${n}</strong><span>${label}</span></div>
        <div class="mood-ends num"><small>0</small><small>100</small></div>
      </div>
      <small>已计入 ${active} / ${data.parts.length} 项</small>
    </section>`;
  }

  function breadth(data) {
    const counts = bands.map(() => 0);
    for (const row of data.rows) counts[bucket(row.change)]++;
    const max = Math.max(...counts);
    return `<section class="panel mood-breadth">
      <div class="line">
        <h2>涨跌分布 <small>（%）点击柱形筛选</small></h2>
        <div class="mood-legend">
          <span class="up">上涨 <b>${data.up}</b></span>
          <span>平盘 <b>${data.flat}</b></span>
          <span class="dn">下跌 <b>${data.down}</b></span>
        </div>
      </div>
      <div class="mood-ratio" aria-hidden="true">
        <i style="flex:${data.up}"></i><i style="flex:${data.flat}"></i><i style="flex:${data.down}"></i>
      </div>
      <div class="mood-histogram">
        ${counts.map((count, i) => `<button type="button" data-mood="band${i}"
          class="${color(i - 4)}" aria-pressed="${filter === 'band' + i}"
          title="${esc(bounds[i])} · ${count} 只，点击筛选" ${!count ? 'disabled' : ''}>
          <span style="--mood-value:${count / max * 76}%"><b>${count}</b><i></i></span>
          <small>${bands[i]}</small></button>`).join('')}
      </div>
    </section>`;
  }

  function metrics(d) {
    const y = d.yesterday;
    const leaders = d.rows.filter(r => r.streak > 0 && r.streak === d.height).length;
    const paired = d.limitCount ? `<span class="up">${d.limitUp}</span> / <span class="dn">${d.limitDown}</span>` : '—';
    const yesterdayNote = y.count ? `${y.count} 只等权 · ${y.up} 只上涨` :
      y.checked ? `可比 ${y.checked} 只中无昨涨停` : d.limitCount ? '缺少连续收盘数据' : '无可估算样本';
    const numbers = [
      ['沪深成交额', amount(d.amount), `样本 ${d.amountCount} / ${d.count} 只`],
      ['涨停 / 跌停', paired, `估算 ${d.limitCount} / ${d.count} 只`],
      ['连板高度', board(d.height, d.heightFloor), d.heightFloor ? '历史不足 · 仅为下限' :
        leaders ? `最高板 ${leaders} 只` : d.limitCount ? '样本无涨停' : '无可估算样本'],
      ['炸板率', d.breakRate == null ? '—' : fmt(d.breakRate) + '%',
        d.touched ? `炸板 ${d.broken} / 触板 ${d.touched}` : d.limitCount ? '无触板样本' : '无可估算样本'],
      ['昨日涨停股今日表现', `<span class="${color(y.average)}">${pct(y.average)}</span>`, yesterdayNote],
    ];
    return `<section class="panel">
      <div class="mood-metrics">${numbers.map(([name, value, note]) =>
        `<div><span>${name}</span><strong>${value}</strong><small>${note}</small></div>`).join('')}
      </div>
      ${method(d)}
    </section>`;
  }

  function method(d) {
    const sources = Object.entries(d.sources).map(([s, n]) => esc(s) + ' ' + n).join(' · ');
    const title = (d.calendarVerified ? '' : ' · 交易日为推算值') +
      (d.skipped ? ` · 已排除 ${d.skipped} 条无效或重复报价` : '');
    const csv = d.sources['本地 CSV'] ? 'CSV 昨收取上一行，缺少交易日时涨跌幅可能跨日。' : '';
    return `<details class="mood-method" ${methodOpen ? 'open' : ''}>
      <summary>统计口径与评分 <small>昨板可比 ${d.yesterday.checked} / ${d.count} 只 · ${sources}${title}</small></summary>
      <div class="help textselect">
        <div class="mood-parts">${d.parts.map(p => `<div>
          <span>${esc(p.name)} · ${p.weight}%</span>
          <b>${p.value == null ? '未计入' : fmt(p.value)}</b>
          <div class="meter"><i style="width:${p.value ?? 0}%"></i></div></div>`).join('')}
        </div>
        <p>按基础权重加权平均，缺项剔除后重新分配。涨跌广度按上涨 1、平盘 0.5、下跌 0 计分，均值乘 100。
          涨幅强度和昨板强度把每只涨跌幅从 −5% 至 +5% 线性映射至 0 至 100 分，超出截断后取均值。
          涨停占比为涨停数除以涨跌停总数，封板率为涨停数除以触板数。评分每 20 分一档，仅反映样本，不能预测收益。</p>
        <p>现价与报价昨收比较。${csv}沪深成交额只加总有效报价中的正成交额，不外推全市场。
          以昨收估算涨跌停价，主板 10%，创业板和科创板 20%，四舍五入到分。
          ST、退市、N/C 新股、XD/XR/DR、参考价冲突或价格异常等不估板。缺少历史简称、上市日期和复权因子，可能误判。</p>
        <p>最高价触及涨停、现价低于涨停算炸板。炸板率按炸板数除以触板数计算，回封计涨停。
          最多读取最近 40 根已确认的不复权日线，从快照日向前逐个交易日核对，缺口处停止，≥ 表示下限。
          昨日指 ${esc(d.yesterday.date)}，仅统计昨涨停且今日有可比报价者。盘中指标会变化，— 表示数据不足或分母为零。</p>
      </div>
    </details>`;
  }

  function status(row) {
    if (row.exclude) return `<small class="gold">${esc(row.exclude)}</small>`;
    const tags = [];
    if (row.limitUp) tags.push(`<span class="tag bad">涨停 · ${board(row.streak, row.floor)}</span>`);
    if (row.limitDown) tags.push('<span class="tag good">跌停</span>');
    if (row.broken) tags.push('<span class="tag wait">炸板</span>');
    return tags.join(' ') || '<small>未触及涨停</small>';
  }

  function stock(row) {
    const code = esc(row.code);
    return `<tr data-code="${code}">
      <td><button class="mood-stock" data-a="detail" data-v="${code}" title="${esc(row.name)}">
        <span class="stockname">${esc(row.name || '名称未知')}</span><span class="stockcode">${code}</span>
      </button></td>
      <td class="num ${color(row.change)}">${pct(row.change)}</td>
      <td class="num">${fmt(row.price)}</td>
      <td class="num">${fmt(row.high)}</td>
      <td class="num">${row.exclude ? '—' : fmt(row.upper) + ' / ' + fmt(row.lower)}</td>
      <td>${status(row)}</td>
      <td>${row.exclude ? '—' : row.yesterday == null ? '<small>待核</small>' : row.yesterday ? '<span class="up">是</span>' : '否'}</td>
      <td class="mood-amount">${amount(row.amount)}</td>
      <td><small title="${esc(row.source)}">${esc(row.source)}<br>${esc(row.time)}</small></td>
    </tr>`;
  }

  function table(data) {
    const index = filter.startsWith('band') ? Number(filter.slice(4)) : -1;
    const list = data.rows.filter(r => index >= 0 ? bucket(r.change) === index : filter === 'all' || r[filter]);
    if (ascending) list.reverse();
    const pages = Math.max(1, Math.ceil(list.length / size));
    offset = Math.min(offset, pages - 1);
    const title = index >= 0 ? bounds[index] : '样本明细';
    const tabs = filters.map(([key, label]) =>
      `<button class="${filter === key ? 'on' : ''}" data-mood="${key}" aria-pressed="${filter === key}">${label}</button>`).join('');
    const navigation = pages > 1 ? `<div class="mood-pager">
      <button data-mood-page="-1" aria-label="上一页" ${offset ? '' : 'disabled'}>‹</button>
      <small>${offset + 1} / ${pages}</small>
      <button data-mood-page="1" aria-label="下一页" ${offset + 1 < pages ? '' : 'disabled'}>›</button></div>` : '';
    const noData = (filter === 'yesterday' && !data.yesterday.checked) ||
      (['limitUp', 'limitDown', 'broken'].includes(filter) && !data.limitCount);
    return `<div class="panelTop">
        <h2>${esc(title)} <small>${list.length} 只</small></h2>
        <div class="seg">${tabs}</div>${navigation}
      </div>
      ${list.length ? `<div class="tablewrap"><table><thead><tr>
        <th>股票</th><th><button data-mood-sort>涨跌幅 ${ascending ? '↑' : '↓'}</button></th>
        <th>现价</th><th>最高价</th><th>涨停 / 跌停价</th><th>今日估算</th><th>昨涨停</th>
        <th class="mood-amount">成交额</th><th>来源 / 时间</th>
      </tr></thead><tbody>${list.slice(offset * size, (offset + 1) * size).map(stock).join('')}</tbody></table></div>` :
      `<div class="empty">${noData ? '缺少可估算数据' : '当前样本没有符合条件的股票'}</div>`}`;
  }

  window.moodPage = function(data) {
    current = data;
    if (!data || !data.count) {
      scope = '';
      return '<section class="panel empty">暂无有效沪深个股样本，请先刷新带日期的报价。</section>';
    }
    const key = data.date + '/' + window.RadarUI.live();
    if (scope !== key) {
      scope = key;
      filter = 'all';
      offset = 0;
      ascending = false;
      methodOpen = false;
    }
    return `<div class="stack mood-view">
      <div class="mood-overview">${gauge(data)}${breadth(data)}</div>
      ${metrics(data)}
      <section class="panel mood-results">${table(data)}</section>
    </div>`;
  };

  document.addEventListener('toggle', e => {
    if (e.target.matches?.('.mood-method') && e.target.isConnected) methodOpen = e.target.open;
  }, true);

  document.addEventListener('click', e => {
    const target = e.target.closest('[data-mood],[data-mood-page],[data-mood-sort]');
    const root = target?.closest('.mood-view');
    if (!root || !current) return;
    const chart = target.closest('.mood-histogram');
    if (target.dataset.moodPage) {
      offset += Number(target.dataset.moodPage);
    } else {
      offset = 0;
      if (target.hasAttribute('data-mood-sort')) ascending = !ascending;
      else {
        filter = chart && filter === target.dataset.mood ? 'all' : target.dataset.mood;
        ascending = filter === 'limitDown';
        root.querySelectorAll('.mood-histogram button').forEach(b =>
          b.setAttribute('aria-pressed', b.dataset.mood === filter));
      }
    }
    const panel = root.querySelector('.mood-results');
    panel.innerHTML = table(current);
    if (chart) panel.querySelector('.panelTop').scrollIntoView({block: 'nearest'});
    else if (!e.detail) {
      const selector = target.dataset.moodPage ? `[data-mood-page="${target.dataset.moodPage}"]` :
        target.hasAttribute('data-mood-sort') ? '[data-mood-sort]' : '.seg .on';
      panel.querySelector(selector)?.focus({preventScroll: true});
    }
  });
})();
