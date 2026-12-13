(() => {
  'use strict';

  const tones = { '条件满足': 'good', '等待确认': 'wait', '风险升高': 'bad', '持续观察': 'watch', '数据不足': 'missing' };
  const scopeLabels = { scored: '参与评分', excluded: '范围排除', suspended: '停牌或无成交', short: '日线不足', filtered: '策略过滤' };
  let current;

  function select(key, label, values, all = '') {
    const { esc } = window.RadarUI;
    const selected = current.filters[key];
    const options = all ? [['', all], ...values] : values;
    if (selected && !options.some(([value]) => value === selected)) options.push([selected, selected]);
    return `<select aria-label="${label}" data-j15-filter="${key}">${options.map(([value, title]) =>
      `<option value="${esc(value)}"${value === selected ? ' selected' : ''}>${esc(title)}</option>`
    ).join('')}</select>`;
  }

  function rules(day) {
    const { esc, fmt, icon } = window.RadarUI;
    const boards = ['沪深主板', day.growth && '创业板', day.tech && '科创板'].filter(Boolean);
    const scope = Object.entries(scopeLabels).map(([key, title]) =>
      `${title} ${fmt(day.scope[key] || 0, 0)} 只`
    ).join('　');
    const weights = Object.entries(day.weights).map(([name, weight]) =>
      `${esc(name)} ${fmt(weight, 0)}%`
    ).join('　');
    const blocked = !Array.isArray(day.blocked) ? '未记录黑名单明细' :
      day.blocked.length ? `黑名单 ${fmt(day.blocked.length, 0)} 只　${esc(day.blocked.join('、'))}` : '黑名单为空';
    const open = document.querySelector('#journal15View details[open]') ? ' open' : '';
    return `<details class="j15-rules"${open}>
      <summary>
        <span>${esc(day.version)} · ${day.strategies.length} 项策略</span>
        <span>参与评分 ${fmt(day.scored, 0)} / ${fmt(day.total, 0)} 只</span>
        <span>入选门槛 ${fmt(day.minScore, 0)} 分</span>
        <span>规则与股票范围 ${icon('down', 14)}</span>
      </summary>
      <div class="textselect">
        <p>扫描范围　${boards.join('、')}　·　${blocked}</p>
        <p>清单处理　${scope}</p>
        <p>评分权重　${weights}</p>
        ${day.selection ? `<p>入选规则　${esc(day.selection)}</p>` : ''}
        <p>策略清单　${esc(day.strategies.join('、'))}</p>
        <p>每只参与评分的股票按策略分别留档。有效权重是有数据的因子权重之和，缺少必要数据时不评分。</p>
      </div>
    </details>`;
  }

  function overview(day) {
    const { btn, icon, fmt, live } = window.RadarUI;
    const date = select('date', '收盘日期', current.dates.map(d => [d, d]));
    const metrics = [
      ['归档信号', day.signals], ['已评分', day.available],
      ['数据不足', day.signals - day.available], ['当日入选', day.picked]
    ].map(([label, n]) =>
      `<div><small>${label}</small><div><b class="num">${fmt(n, 0)}</b> 条</div></div>`
    ).join('');
    return `<section class="panel j15-overview" aria-label="收盘日汇总">
      <div class="j15-head">
        <div class="j15-date"><small>${icon('clock', 14)} ${live() ? '联网' : '模拟'} · 收盘日期</small>${date}</div>
        <div class="j15-metrics">${metrics}</div>
        ${btn('nav', '经典档案', 'btn', 'archive', 'archive')}
      </div>
      ${rules(day)}
    </section>`;
  }

  function filters(day) {
    const { esc, fmt, icon } = window.RadarUI;
    const states = day.statuses.map(s => [s, `${s} · ${fmt(day.states[s] || 0, 0)}`]);
    return `<div class="j15-filters" role="search" aria-label="筛选当日归档">
      ${select('strategy', '归档策略', day.strategies.map(s => [s, s]), '全部策略')}
      ${select('status', '状态与当日条数', states, '全部状态')}
      ${select('picked', '是否入选', [['1', '仅入选'], ['0', '未入选']], '全部信号')}
      <input data-j15-filter="code" inputmode="numeric" autocomplete="off" aria-label="股票代码或前缀"
        maxlength="6" placeholder="股票代码或前缀" value="${esc(current.filters.code)}">
      <button class="primary" data-j15-action="search">${icon('search', 15)} 查询</button>
      <button class="link" data-j15-action="reset">重置</button>
    </div>`;
  }

  function row(item, index) {
    const { esc, fmt, icon, tag } = window.RadarUI;
    const name = esc(item.name), code = esc(item.code), strategy = esc(item.strategy);
    const risk = item.risk === '高' ? 'up' : item.risk === '中' ? 'gold' : 'dim';
    const coverage = item.coverage == null ? '—' : `${fmt(item.coverage, 0)}%`;
    const score = item.available ? `<span class="score${item.score >= 90 ? ' top' : ''}">${fmt(item.score, 0)}</span>` : '—';
    const picked = item.picked ? `<span class="j15-picked">${icon('check', 14)}入选</span>` : '<small>未入选</small>';
    const reason = esc(item.missing || item.reasons?.[0] || item.trigger || '—');
    return `<tr>
      <td><button data-j15-code="${code}" title="查看 ${name} 当日全部策略">
        <span class="stockname">${name}</span><span class="stockcode">${code}</span></button></td>
      <td class="num">${fmt(item.price)}</td>
      <td class="left"><span class="j15-strategy">${strategy}</span><small>${esc(item.style)}</small></td>
      <td>${score}</td><td class="num dim">${coverage}</td>
      <td class="center">${tag(item.status, tones[item.status])}</td>
      <td class="center ${risk}">${esc(item.risk || '—')}</td>
      <td class="center">${picked}</td>
      <td class="left j15-why" title="${reason}"><span>${reason}</span></td>
      <td><button class="link" data-j15-evidence="${index}" aria-label="查看${name}${strategy}的归档依据">查看依据 ${icon('right', 13)}</button></td>
    </tr>`;
  }

  function emptyReason() {
    const { esc } = window.RadarUI;
    const { filters, member, day } = current;
    const code = esc(filters.code);
    if (member === null) return `${code} 不在当日扫描清单内。`;
    if (member && member !== 'scored') return `${code} · ${scopeLabels[member]}，当日未参与评分。`;
    if (!day.scored) return '当日没有股票通过评分前的数据检查，请展开「规则与股票范围」核对。';
    return '没有符合筛选条件的归档信号。可更换条件或重置筛选。';
  }

  function table(data) {
    if (!data.rows.length) return `<div class="empty">${emptyReason()}</div>`;
    return `<div class="tablewrap j15-table" tabindex="0" aria-label="当日多策略信号列表">
      <table><thead><tr>
        <th>股票 / 代码</th><th>收盘价（元）</th><th class="left">策略</th><th>评分</th>
        <th title="有数据的因子权重之和">有效权重</th>
        <th class="center">状态</th><th class="center">风险</th><th class="center">名单</th>
        <th class="left j15-why">当日依据 / 缺失原因</th><th>历史快照</th>
      </tr></thead><tbody>${data.rows.map(row).join('')}</tbody></table>
    </div>`;
  }

  function pager(data) {
    const { fmt } = window.RadarUI;
    const { page } = data.filters, { pages } = data;
    return `<div class="j15-pager">
      <small role="status">共 ${fmt(data.total, 0)} 条</small>
      <small>点击股票名可查看该股当日全部策略</small>
      <div class="grow"></div>
      <button class="btn" data-j15-action="prev" ${page <= 1 ? 'disabled' : ''}>上一页</button>
      <label class="small"><input data-j15-page aria-label="跳转页码" type="number" min="1"
        max="${pages}" value="${page}" ${pages <= 1 ? 'disabled' : ''}> / ${pages} 页</label>
      <button class="btn" data-j15-action="next" ${page >= pages ? 'disabled' : ''}>下一页</button>
    </div>`;
  }

  window.journal15Page = data => {
    const { btn, esc, icon } = window.RadarUI;
    current = data;
    if (!data) return '<div class="panel empty" role="status">正在读取多策略档案…</div>';
    if (data.error) return `<div class="panel empty" role="alert">${esc(data.error)}<button class="link" data-j15-action="latest">重试</button></div>`;
    if (!data.day) {
      const missing = data.dates.length > 0;
      return `<section id="journal15View" class="panel j15-empty">
        ${icon('archive', 34)}
        <h2>${missing ? '所选收盘日没有归档' : '尚无多策略档案'}</h2>
        <p class="help">完成盘后扫描后，这里会保存当日各策略的入选、未入选和数据不足记录。<br>
          同日重扫保留首份结果。以往的短线、波段报告可在经典档案中查看。</p>
        <div class="btns">${btn('nav', '前往盘后扫描', 'primary', 'activity', 'sweep')}
          ${btn('nav', '经典档案', 'btn', 'archive', 'archive')}
          <button class="link" data-j15-action="latest">${missing ? '查看最近归档' : '刷新'}</button>
        </div></section>`;
    }
    return `<div id="journal15View" class="stack">
      ${overview(data.day)}
      <section class="panel j15-results">${filters(data.day)}${table(data)}${pager(data)}</section>
    </div>`;
  };

  function apply(changes = {}) {
    const params = { page: 1, pageSize: current.filters.pageSize };
    document.querySelectorAll('#journal15View [data-j15-filter]').forEach(el => {
      params[el.dataset.j15Filter] = el.value;
    });
    window.RadarUI.loadJournal({ ...params, ...changes });
  }

  document.addEventListener('click', e => {
    const el = e.target.closest('[data-j15-action],[data-j15-evidence],[data-j15-code]');
    if (!el) return;
    const { j15Action, j15Evidence, j15Code } = el.dataset;
    const { loadJournal } = window.RadarUI;
    if (j15Evidence != null) return window.showPickEvidence(current.rows[Number(j15Evidence)], current.day.date);
    if (j15Code) return loadJournal({ date: current.day.date, code: j15Code });
    switch (j15Action) {
      case 'latest': return loadJournal({});
      case 'reset': return loadJournal({ date: current.day.date });
      case 'search': return apply();
      case 'prev': return apply({ page: current.filters.page - 1 });
      case 'next': return apply({ page: current.filters.page + 1 });
    }
  });

  document.addEventListener('change', e => {
    const el = e.target;
    if (el.matches('select[data-j15-filter]')) apply();
    if (el.matches('[data-j15-page]')) {
      const page = Math.max(1, Math.min(current.pages, Math.trunc(el.valueAsNumber || 1)));
      apply({ page });
    }
  });
  document.addEventListener('input', e => {
    const el = e.target;
    if (el.matches('[data-j15-filter=code]')) el.value = el.value.replace(/\D/g, '');
  });
  document.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.isComposing) return;
    if (e.target.matches('[data-j15-filter=code]')) apply();
    if (e.target.matches('[data-j15-page]')) e.target.blur();
  });
})();
