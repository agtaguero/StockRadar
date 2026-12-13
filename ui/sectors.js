(() => {
  'use strict';

  const esc = v => window.RadarUI.esc(v);
  const fmt = v => window.RadarUI.fmt(v);
  const pct = v => window.RadarUI.pct(v);
  const icon = (name, size = 18) => window.RadarUI.icon(name, size);
  const color = n => n > 0 ? 'up' : n < 0 ? 'dn' : 'dim';
  const delta = n => `<span class="num ${color(n)}">${pct(n)}</span>`;
  const size = 12;
  const rankSize = 32;
  let data, scope, kind = 'sectors', selected = '', period = 10, offset = 0, minTwo = false, reverse = false;
  const market = () => data.mode === 'live' && data.flows?.day === data.day ? data.flows : null;
  const groupList = () => data[kind].filter(s => !minTwo || s.count >= 2);
  const stocks = () => Object.values(data.stocks);
  const missing = () => kind === 'sectors' ? data.unclassified : data.total - data.themed;
  const className = () => kind === 'sectors' ? '行业' : '概念';

  function tabs(key, items, current) {
    return `<div class="seg">${items.map(([value, label]) =>
      `<button data-sec="${key}" data-value="${value}" class="${value === current ? 'on' : ''}"
        aria-pressed="${value === current}">${label}</button>`).join('')}</div>`;
  }

  function stock(q, withCode = false) {
    if (!q) return '<span class="dim">—</span>';
    return `<button class="sc-stock" data-a="detail" data-v="${esc(q.code)}"
      title="${esc(q.name)} · ${esc(q.code)} · ${pct(q.change)} · ${esc(q.time)}">
      <span>${esc(q.name)}</span>${withCode ? `<small class="stockcode">${esc(q.code)}</small>` : ''}
    </button>`;
  }

  function step(day, point, row) {
    const text = `${day}　${row.name}　${point.count ?
      `等权 ${pct(point.change)}　上涨 ${point.up} 只　有效 ${point.count} / ${row.count} 只` : '缺少连续日线'}`;
    const value = point.change;
    const tint = value == null ? 'transparent' : value === 0 ? '#35465d' :
      `rgba(${value > 0 ? '253,82,101' : '32,196,148'},${.16 + .78 * Math.min(1, Math.abs(value) / 3)})`;
    const state = !point.count ? 'gap' : point.count < row.count ? 'partial' : '';
    return `<i class="${state}" style="background-color:${tint}" data-sc-point="${esc(text)}" title="${esc(text)}"></i>`;
  }

  function streak(row) {
    if (row.streak == null) return '<span class="dim" title="至少 2 只才计算持续天数">—</span>';
    if (!row.streak) return '<span class="dim">0 天</span>';
    return `<span class="gold" title="${row.streakFloor ? '历史不足，仅能确认下限' : '连续达到热点条件的交易日'}">
      ${row.streakFloor ? '≥' : ''}${row.streak} 天</span>`;
  }

  function ranking(groups) {
    const dates = data.dates.slice(-period);
    const label = className();
    const index = Math.max(0, groups.findIndex(item => item.name === selected));
    const start = Math.floor(index / rankSize) * rankSize;
    const page = groups.slice(start, start + rankSize);
    const all = market()?.all;
    const pager = groups.length > rankSize ?
      `<div class="sc-pages"><select aria-label="定位板块" data-sc-select>
        ${groups.map((s, i) => `<option value="${esc(s.name)}" ${s.name === selected ? 'selected' : ''}>${i + 1}　${esc(s.name)}</option>`).join('')}
        </select>
        <div class="grow"></div>
        <button class="link" data-sec="rankPrev" data-value="${esc(groups[start - rankSize]?.name)}" ${!start ? 'disabled' : ''}>上一页</button>
        <small>${start + 1} – ${start + page.length} / ${groups.length} 个板块</small>
        <button class="link" data-sec="rankNext" data-value="${esc(groups[start + rankSize]?.name)}" ${start + rankSize >= groups.length ? 'disabled' : ''}>下一页</button>
      </div>` : '';
    const title = `<div class="panelTop sc-title">
      <h2>${icon('sector')}板块强度排行</h2>
      ${tabs('kind', [['sectors', '行业 ' + data.sectors.length], ['themes', '概念 ' + data.themes.length]], kind)}
      <button class="sc-filter" data-sec="filter" aria-pressed="${minTwo}">
        <i>${minTwo ? icon('check', 13) : ''}</i>至少 2 只</button>
      <div class="grow"></div><h3>轮动趋势</h3>
      ${tabs('period', [5, 10, 20].map(n => [n, n + ' 日']), period)}
    </div>`;
    const coverage = `<div class="sc-sub">
      <span>样本 ${data.total} 只　行业已归类 ${data.classified} 只　概念覆盖 ${data.themed} 只</span>
      ${missing() ? `<button class="link" data-sec="missing">查看无${label}标签的 ${missing()} 只</button>` : ''}
      <div class="grow"></div>
      <span class="sc-scale">−3%<i></i>+3%</span>
      <span>虚线缺失 · 斜纹为部分样本</span>
    </div>`;
    const heading = `<div class="sc-row sc-head">
      <span>排名</span><span>${label}板块</span><span>等权涨幅</span><span>上涨 / 样本</span>
      <span>热点持续</span><span class="sc-axis">${dates.map((d, i) =>
        `<span>${period > 10 && i % 4 !== 3 && i !== 0 ? '' : d.slice(5).replace('-', '/')}</span>`).join('')}
      </span><span>领涨股</span></div>`;
    const rows = page.map((s, i) => {
      const index = i + start;
      const chosen = s.name === selected;
      return `<div class="sc-row sc-rank ${chosen ? 'sc-chosen' : ''}" data-sec="pick" data-value="${esc(s.name)}">
        <span class="num ${index < 3 ? 'gold' : 'dim'}">${String(index + 1).padStart(2, '0')}</span>
        <button class="sc-label" aria-pressed="${chosen}" title="查看${esc(s.name)}成员">${esc(s.name)}</button>
        ${delta(s.change)}
        <span class="sc-breadth"><b>${s.up}</b> / ${s.count}
          <i><i style="width:${100 * s.up / s.count}%"></i></i></span>
        ${streak(s)}
        <span class="sc-strip">${s.series.slice(-period).map((p, i) => step(dates[i], p, s)).join('')}</span>
        ${stock(data.stocks[s.leader])}
      </div>`;
    }).join('');
    const body = groups.length ?
      `<div class="sc-scroll" style="--sc-days:${dates.length}">${heading}${rows}</div>` :
      `<div class="empty">${minTwo ? '没有包含至少两只股票的分组，可取消筛选。' :
        '暂无可比较的' + label + '标签。可在联网行情中更新分类。'}</div>`;
    return `<section class="panel">${title}${coverage}
      ${market() ? `<div class="sc-note">${all ? '分批查询 · 行业优先使用东方财富分类，缺失时沿用本地。' :
        '单批查询 · 本地行业优先，东方财富补充缺失分类。'}概念合并后可重叠。</div>` : ''}
      ${body}${pager}
      <div class="sc-caption">
        <span class="small" data-sc-readout>悬停查看每日涨幅与覆盖　·　选择板块查看领涨与跟随股</span>
        <details class="sc-method">
          <summary>统计口径</summary>
          <div class="help textselect">
            <p>按板块内有效股票的当日涨跌幅等权平均排序。相同时依次比较上涨占比和样本数。单股板块仅代表该股。</p>
            <p>热点条件为至少 2 只股票、等权涨幅 ≥ 1%、至少一半上涨。由报价日往前连续计数，最长核对 20 个交易日。
              遇到样本缺失时停止，≥ 表示仅能确认下限。盘中结果会变化。</p>
            <p>轮动按当前成员回看，历日需相邻交易日的已确认收盘价。斜纹仅统计可比成员，颜色在 ±3% 封顶。
              不复权价格可能受除权影响。${data.calendarVerified ? '' : '部分日期按历史指数或工作日推算。'}</p>
            <p>本地行业来自导入字段和内置分类，概念允许重叠。${data.skipped ? `另剔除 ${data.skipped} 只无可比报价的股票。` : ''}</p>
          </div>
        </details>
      </div>
    </section>`;
  }

  function amount(value) {
    if (value == null) return '<span class="dim">—</span>';
    const sign = value > 0 ? '+' : '';
    const [unit, name] = Math.abs(value) >= 1e8 ? [1e8, ' 亿'] :
      Math.abs(value) >= 1e4 ? [1e4, ' 万'] : [1, ' 元'];
    return `<span class="${color(value)}">${sign}${fmt(value / unit)}${name}</span>`;
  }

  function labels(q, row) {
    const groups = [[q.sector, 'sectors'], ...q.themes.map(t => [t, 'themes'])].filter(
      ([name, type]) => name && !(row && type === kind && row.name === name));
    if (!groups.length) return '<span class="dim">—</span>';
    const chip = ([name, type]) =>
      `<button class="sc-chip ${type}" data-sec="related" data-group="${type}" data-value="${esc(name)}"
        title="${type === 'sectors' ? '行业' : '概念'} · ${esc(name)}">${esc(name)}</button>`;
    return groups.slice(0, 3).map(chip).join('') + (groups.length > 3 ?
      `<details><summary>另 ${groups.length - 3} 个</summary>${groups.slice(3).map(chip).join('')}</details>` : '');
  }

  function members(row) {
    const list = row ? row.members.map(code => data.stocks[code]) :
      stocks().filter(q => kind === 'sectors' ? !q.sector : !q.themes.length)
        .sort((a, b) => b.change - a.change || a.code.localeCompare(b.code));
    const flows = market()?.stockFlows || {};
    const net = Object.keys(flows).length > 0;
    if (offset >= list.length) offset = 0;
    const title = row?.name || (list.length ? '无' + className() + '标签' : '板块成员');
    const buttons = list.length > size ?
      `<div class="sc-pages">
        <button data-sec="back" class="link" ${!offset ? 'disabled' : ''}>上一页</button>
        <small>${offset + 1} – ${Math.min(list.length, offset + size)} / ${list.length} 只</small>
        <button data-sec="next" class="link" ${offset + size >= list.length ? 'disabled' : ''}>下一页</button>
      </div>` : '';
    const rows = list.slice(offset, offset + size).map(q => {
      const leader = row && q.code === row.leader;
      const role = !row ? '' : leader ? '领涨' : q.change > 0 ? '跟随' : q.change < 0 ? '下跌' : '平盘';
      const flow = flows[q.code];
      return `<tr><td>${stock(q, true)}</td>
        ${row ? `<td class="${leader ? 'gold' : q.change > 0 ? 'up' : 'dim'}">${role}</td>` : ''}
        <td>${delta(q.change)}</td>
        ${net ? `<td title="${flow ? esc(flow.time) + ' · 东方财富' : '无同日主力资金数据'}">${amount(flow?.net)}</td>` : ''}
        <td class="sc-tags">${labels(q, row)}</td></tr>`;
    }).join('');
    return `<section class="panel sc-members">
      <div class="panelTop"><h2 title="${esc(title)}">${icon('activity')}<span>${esc(title)}</span></h2>
        ${row ? delta(row.change) : ''}
        <div class="grow"></div><small>${list.length} 只${row ? '　·　跟随 ' + row.followers.length + ' 只' : ''}</small>
      </div>
      ${rows ? `<div class="tablewrap"><table>
        <thead><tr><th>股票</th>${row ? '<th>表现</th>' : ''}<th>涨跌幅</th>
        ${net ? '<th>主力净额</th>' : ''}<th class="left">关联板块</th></tr></thead>
        <tbody>${rows}</tbody></table></div>` : '<div class="empty">请选择有成员的板块。</div>'}
      ${buttons}
      <div class="sc-note">${row ? '上涨股中涨幅最高的为领涨，其余为跟随。' : ''}点击关联标签切换板块。</div>
    </section>`;
  }

  function funding() {
    const result = market();
    const live = data.mode === 'live';
    const count = data.total + (data.skipped || 0);
    const rows = result?.rows || [];
    const disabled = !live || data.flowBusy || !data.day;
    const refresh = `<button class="btn" data-a="flowRefresh" ${disabled ? 'disabled' : ''}>
      ${icon('refresh', 15)}${data.flowBusy ? '查询中…' : '更新资金与分类'}</button>`;
    const actions = !live ? '' : data.flowBusy ?
      `<div class="sc-job"><span id="flowProgress" role="status">${esc(data.flowProgress || '正在查询资金与分类…')}</span>
        <button class="link" data-a="cancelTool" data-v="flows">停止</button></div>` :
      count > 80 ? `<div class="sc-job">
        <span>每批最多 80 只，可中途停止</span>
        <button class="link" data-a="flowAll" ${disabled ? 'disabled' : ''}>分批查询全部 ${count} 只</button>
      </div>` : '';
    let info = !live ? '模拟行情没有主力资金数据。切换至联网行情后可手动查询。' :
      data.flowBusy ? '正在查询东方财富的同日数据…' :
      data.flowError ? '本次未取得新资金数据。' :
      result ? '未返回同日行业主力净额。' : '尚未查询。更新后可查看行业及样本股的主力净额。';
    if (live && data.flows && !result) info = '资金数据与行情日期不符，已隐藏。请重新查询。';
    const grid = rows.length ? `<div class="tablewrap sc-funds-list"><table>
      <thead><tr><th>行业板块</th>
        <th><button data-sec="reverse" title="切换排序">主力净额 ${reverse ? '↑' : '↓'}</button></th>
        <th>净占比</th><th>时间</th></tr></thead>
      <tbody>${(reverse ? rows.slice().reverse() : rows).map(s => `<tr>
        <td title="${esc(s.code)} · ${esc(s.name)}"><span>${esc(s.name)}</span></td>
        <td>${amount(s.net)}</td><td>${delta(s.ratio)}</td>
        <td class="dim" title="${esc(s.time)}">${esc(s.time.slice(11, 16))}</td>
      </tr>`).join('')}</tbody></table></div>` : `<div class="sc-info">${info}</div>`;
    const stats = result ? `<div class="sc-note">
      ${data.flowError || data.flowBusy ? '上次结果 · ' : ''}${esc(result.source)}　${esc(result.day)}
      <br>行业资金 ${rows.length} / ${result.expected}　个股资金 ${Object.keys(result.stockFlows).length} / ${result.requested}
     　个股分类 ${Object.keys(result.classifications).length} / ${result.requested}
      ${result.all ? `<br>已查询 ${result.requested} / ${result.target} 只　失败 ${result.failedBatches} 批
        ${result.stopReason ? `<div class="gold">${esc(result.stopReason)}</div>` : ''}` : ''}</div>` : '';
    return `<section class="panel sc-funds">
      <div class="panelTop"><h2>${icon('wallet')}主力资金流向</h2>${refresh}</div>
      ${actions}${data.flowError && live ? `<div class="sc-note gold" role="status">${esc(data.flowError)}</div>` : ''}
      ${stats}${grid}
      <div class="sc-note">东方财富延时数据，行业范围与本地样本不同。净额为服务商估算，仅供参考。
        ${live ? `手动更新会向东方财富发送 65 个公开板块和 ${Math.min(count, 80)} 只样本股代码。
          ${count > 80 ? `分批查询则发送全部 ${count} 只样本股代码。` : ''}不发送持仓信息。分类仅本次会话使用。` : ''}</div>
    </section>`;
  }

  function content() {
    const groups = groupList();
    let row = groups.find(g => g.name === selected);
    if (!row && (selected !== null || !missing())) {
      row = groups[0];
      selected = row?.name || '';
      offset = 0;
    }
    return ranking(groups) + `<div class="sc-lower">${members(row)}${funding()}</div>`;
  }

  window.sectorPage = function sectorPage(next) {
    const key = next.mode + '/' + next.day;
    if (scope !== key) {
      scope = key;
      selected = '';
      offset = 0;
      minTwo = reverse = false;
      kind = 'sectors';
    }
    data = next;
    return `<div id="sc-page" class="stack">${content()}</div>`;
  };

  document.addEventListener('mouseover', event => {
    const cell = event.target.closest('#sc-page [data-sc-point]');
    if (cell) document.querySelector('#sc-page [data-sc-readout]').textContent = cell.dataset.scPoint;
  });

  document.addEventListener('change', event => {
    if (!event.target.matches('#sc-page [data-sc-select]')) return;
    const root = document.getElementById('sc-page');
    selected = event.target.value;
    offset = 0;
    root.innerHTML = content();
    root.querySelector('.sc-chosen')?.scrollIntoView({block: 'nearest'});
  });

  document.addEventListener('click', event => {
    const el = event.target.closest('#sc-page [data-sec]');
    if (!el || event.target.closest('[data-a]')) return;
    const root = document.getElementById('sc-page');
    const {sec, value, group} = el.dataset;
    const pos = root.querySelector('.sc-scroll')?.scrollTop || 0;
    const fundPos = root.querySelector('.sc-funds-list')?.scrollTop || 0;
    if (['kind', 'related', 'pick', 'missing', 'filter'].includes(sec)) offset = 0;
    switch (sec) {
      case 'kind': kind = value; selected = ''; break;
      case 'filter': minTwo = !minTwo; selected = ''; break;
      case 'period': period = Number(value); break;
      case 'pick': selected = value; break;
      case 'rankNext':
      case 'rankPrev': selected = value; offset = 0; break;
      case 'missing': selected = null; break;
      case 'related': kind = group; selected = value; minTwo = false; break;
      case 'back': offset = Math.max(0, offset - size); break;
      case 'next': offset += size; break;
      case 'reverse': reverse = !reverse; break;
      default: return;
    }
    root.innerHTML = content();
    const scroll = root.querySelector('.sc-scroll');
    if (scroll && !['kind', 'filter', 'related', 'rankNext', 'rankPrev'].includes(sec)) scroll.scrollTop = pos;
    const funds = root.querySelector('.sc-funds-list');
    if (funds && sec !== 'reverse') funds.scrollTop = fundPos;
    if (sec === 'related') root.querySelector('.sc-chosen')?.scrollIntoView({block: 'nearest'});
    if (['pick', 'missing', 'back', 'next'].includes(sec)) {
      root.querySelector('.sc-members').scrollIntoView({block: 'nearest'});
    }
  });
})();
