(() => {
  'use strict';
  const states = ['条件满足', '等待确认', '风险升高', '持续观察'];
  const tones = { '条件满足': 'good', '等待确认': 'wait', '风险升高': 'bad', '持续观察': 'ar-watch' };
  const memberReason = {
    short: '日线数量不足，未评分',
    filtered: '未通过策略的数据检查，未评分',
    suspended: '当天停牌或成交量为零，未评分',
    excluded: '按板块、名称或黑名单规则排除'
  };
  let current;

  function select(key, label, items) {
    const { esc } = window.RadarUI;
    const options = items.map(([value, title]) =>
      `<option value="${esc(value)}" ${value === current.filters[key] ? 'selected' : ''}>${esc(title)}</option>`
    ).join('');
    return `<select aria-label="${label}" data-archive-filter="${key}">${options}</select>`;
  }

  function rules(day) {
    const { esc, icon, fmt } = window.RadarUI;
    const cfg = day.config;
    if (day.legacy) {
      return `<div class="ar-legacy">${icon('clock', 15)} 旧版仅保存入选名单，未保存其他信号和完整清单。状态分布只统计入选项。当日门槛 ${fmt(cfg.minScore, 0)} 分。</div>`;
    }
    const boards = ['沪深主板', cfg.growth && '创业板', cfg.tech && '科创板'].filter(Boolean).join('、');
    const labels = { scored: '已评分', excluded: '范围排除', suspended: '停牌', short: '日线不足', filtered: '策略过滤' };
    const counts = Object.entries(labels).map(([k, label]) => `${label} ${fmt(day.scope[k] || 0, 0)} 只`);
    const weights = Object.entries(cfg.weights).map(([k, v]) => `${esc(k)} ${fmt(v, 0)}%`).join('　');
    const blacklist = cfg.blocked == null ? '未记录黑名单明细' :
      cfg.blocked.length ? `黑名单 ${cfg.blocked.length} 只　${esc(cfg.blocked.join('、'))}` : '黑名单为空';
    const open = document.querySelector('#archiveView .ar-rules[open]') ? 'open' : '';
    return `<details class="ar-rules" ${open}>
      <summary>
        <span>策略 ${esc(day.version)}</span><span>${boards}</span>
        <span>入选 ≥ ${fmt(cfg.minScore, 0)} 分</span><span>每类至多 ${fmt(cfg.perStyle, 0)} 条</span>
        <span class="ar-toggle">规则与覆盖 ${icon('down', 14)}</span>
      </summary>
      <div class="ar-note textselect">
        <p>${day.scopeComplete ? counts.join('　') : '本日仅留存已评分股票代码，无法核实其余清单。'}</p>
        <p>每股按 ${fmt(cfg.minBars, 0)} 根日线评分，排除${esc(cfg.exclude.join('、'))}。</p>
        <p>只从${esc(cfg.eligible.map(s => `「${s}」`).join('和'))}中按门槛筛选。${esc(cfg.order)}。</p>
        <p>${weights}</p><p>${blacklist}</p>
      </div>
    </details>`;
  }

  function overview(day) {
    const { btn, fmt, live, icon } = window.RadarUI;
    const date = select('date', '收盘日期', current.dates.map(date => [date, date]));
    const metrics = [
      ['清单股票', day.total, '只'], ['已评分', day.scored, '只'],
      ['归档信号', day.signals, '条'], ['入选名单', day.picked, '条']
    ].map(([name, value, unit]) =>
      `<div><small>${name}</small><div class="ar-value"><b class="num">${fmt(value, 0)}</b> ${unit}</div></div>`
    ).join('');
    const distribution = states.map((name, i) => {
      const count = day.states[name] || 0;
      return `<button data-archive-state="${name}" aria-pressed="${current.filters.status === name}" class="ar-state ar-state-${i}">
        <i class="dot"></i>${name}<b class="num">${fmt(count, 0)}</b></button>`;
    }).join('');
    const bar = states.map((name, i) =>
      day.states[name] ? `<i class="ar-state-${i}" style="flex:${Number(day.states[name])}"></i>` : ''
    ).join('');
    return `<section class="panel ar-overview">
      <div class="ar-head">
        <div class="ar-date"><small>${icon('clock', 14)} ${live() ? '联网' : '模拟'} · 收盘日期</small>${date}</div>
        <div class="ar-metrics">${metrics}</div>
        ${btn('nav', '盘后扫描', 'btn', 'activity', 'sweep')}
      </div>
      <div class="ar-dist" role="group" aria-label="按归档状态筛选">
        <div class="ar-bar" aria-hidden="true">${bar}</div>${distribution}
      </div>${rules(day)}
    </section>`;
  }

  function filters() {
    const { icon, esc } = window.RadarUI;
    const strategies = ['短线', '波段'].map(style => {
      const name = current.day.strategies[style];
      return [style, name ? `${style} · ${name}` : style];
    });
    return `<div class="ar-filters" role="search" aria-label="筛选历史信号">
      ${select('style', '策略', [['', '全部策略'], ...strategies])}
      ${select('status', '信号状态', [['', '全部状态'], ...states.map(name => [name, name])])}
      ${select('picked', '是否入选', [['', '全部信号'], ['1', '仅入选'], ['0', '未入选']])}
      <input aria-label="股票代码或前缀" data-archive-filter="code" inputmode="numeric" autocomplete="off"
        maxlength="6" value="${esc(current.filters.code)}" placeholder="股票代码或前缀">
      <button class="primary" data-archive-action="search">${icon('search', 15)} 查询</button>
      <button class="link" data-archive-action="reset">重置</button>
    </div>`;
  }

  function row(item, i) {
    const { esc, fmt, tag, icon } = window.RadarUI;
    const code = esc(item.code), name = esc(item.name);
    const selection = item.picked ? `<span class="ar-picked">${icon('check', 14)}入选</span>` : '<small>未入选</small>';
    const risk = item.risk === '高' ? 'up' : item.risk === '中' ? 'gold' : 'dim';
    return `<tr>
      <td><button class="ar-stock" data-a="detail" data-v="${code}" data-style="${esc(item.style)}" title="查看当前个股详情 · ${name}">
        <span class="stockname">${name}</span><span class="stockcode">${code}</span></button></td>
      <td class="num">${fmt(item.price)}</td>
      <td class="left">${tag(`${item.style} · ${item.strategy}`, item.style === '短线' ? '' : 'violet')}</td>
      <td><span class="score ${item.score >= 90 ? 'top' : ''}">${fmt(item.score, 0)}</span></td>
      <td class="center">${tag(item.status, tones[item.status] || '')}</td>
      <td class="center ${risk}">${esc(item.risk)}</td>
      <td class="center">${selection}</td>
      <td><button class="link" data-archive-evidence="${i}" aria-label="查看${name}${esc(item.style)}的历史依据">查看依据 ${icon('right', 13)}</button></td>
    </tr>`;
  }

  function emptyReason() {
    const { day, filters, member } = current;
    if (day.legacy && !day.picked) return '旧版报告的入选名单为空，其他信号未留存。';
    if (day.legacy) return '入选名单中没有匹配项。旧版报告未留存未入选信号。';
    if (memberReason[member]) return `${filters.code} · ${memberReason[member]}。`;
    if (member === null && day.scopeComplete) return `${filters.code} 不在当天扫描清单中。`;
    if (!day.scored) return '当天没有股票通过评分所需的数据检查。可展开「规则与覆盖」核对范围。';
    return '没有符合这些条件的历史信号。请更换筛选条件或重置。';
  }

  function results() {
    if (!current.rows.length) return `<div class="empty">${emptyReason()}</div>`;
    return `<div class="tablewrap ar-table" tabindex="0" aria-label="历史信号列表">
      <table><thead><tr>
        <th>股票 / 代码</th><th>收盘价（元）</th><th class="left">策略</th><th>评分</th>
        <th class="center">信号状态</th><th class="center">风险</th><th class="center">名单</th><th>历史快照</th>
      </tr></thead><tbody>${current.rows.map(row).join('')}</tbody></table></div>`;
  }

  function pager() {
    const { fmt } = window.RadarUI;
    const { page } = current.filters, { pages, total } = current;
    return `<div class="ar-pager line">
      <small role="status">共 ${fmt(total, 0)} 条　·　首次归档后保留原值。点股票名查看当前行情。</small>
      <div class="flex">
        <button class="btn" data-archive-action="prev" ${page <= 1 ? 'disabled' : ''}>上一页</button>
        <label class="small"><input type="number" min="1" max="${pages}" value="${page}" aria-label="跳转页码"
          data-archive-page ${pages <= 1 ? 'disabled' : ''}> / ${pages} 页</label>
        <button class="btn" data-archive-action="next" ${page >= pages ? 'disabled' : ''}>下一页</button>
      </div>
    </div>`;
  }

  function evidence(index) {
    const { esc, fmt, signalInfo, tag, icon } = window.RadarUI;
    const item = current.rows[index], day = current.day;
    const dialog = document.getElementById('archiveEvidence');
    const source = day.legacy ? `${esc(day.date)} · 旧版入选名单` :
      `${esc(item.time)} · ${esc(item.source || '来源未记录')} · ${esc(day.version)}`;
    dialog.innerHTML = `<div class="panelTop">
      <h2 id="archiveHeading">${esc(item.name)} <small class="num">${esc(item.code)}</small> · ${esc(item.style)}快照</h2>
      <button class="dim" aria-label="关闭" data-archive-action="close">${icon('close', 19)}</button>
      </div><div class="pad stack">
        <div class="line"><small>${source}</small><span>收盘 ${fmt(item.price)} 元　${tag(item.picked ? '入选' : '未入选', item.picked ? 'good' : 'ar-watch')}</span></div>
        ${signalInfo(item)}
      </div>`;
    dialog.showModal();
  }

  window.archivePage = data => {
    const { btn, icon } = window.RadarUI;
    current = data;
    if (!data) return '<div class="empty" role="status">正在读取历史信号…</div>';
    if (!data.day) {
      const missing = data.dates.length > 0;
      return `<section id="archiveView" class="panel ar-empty">
        ${icon('database', 32)}
        <h2>${missing ? '所选日期没有归档' : '尚无盘后信号归档'}</h2>
        <p class="help">完整扫描成功后，保存当日全部已评分股票的短线和波段信号。<br>同日重扫保留首份结果，历史日线不会补生成过去的名单。</p>
        <div class="btns">${btn('nav', '前往盘后扫描', 'primary', 'activity', 'sweep')}
          <button class="btn" data-archive-action="latest">${missing ? '查看最近归档' : '刷新'}</button>
        </div></section>`;
    }
    return `<div class="stack" id="archiveView">${overview(data.day)}
      <section class="panel ar-results">${filters()}${results()}${pager()}</section>
      <dialog id="archiveEvidence" class="modal md" aria-labelledby="archiveHeading"></dialog>
    </div>`;
  };

  function apply(changes = {}) {
    const root = document.getElementById('archiveView');
    const params = { page: 1 };
    root.querySelectorAll('[data-archive-filter]').forEach(el => {
      params[el.dataset.archiveFilter] = el.value;
    });
    window.RadarUI.loadArchive({ ...params, ...changes });
  }

  document.addEventListener('click', event => {
    const target = event.target;
    if (target.id === 'archiveEvidence') {
      const box = target.getBoundingClientRect();
      if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) target.close();
      return;
    }
    const el = target.closest('[data-archive-action],[data-archive-state],[data-archive-evidence]');
    if (!el) return;
    const { archiveEvidence, archiveState, archiveAction } = el.dataset;
    if (archiveEvidence != null) return evidence(Number(archiveEvidence));
    if (archiveState) return apply({ status: archiveState === current.filters.status ? '' : archiveState });
    switch (archiveAction) {
      case 'latest': return window.RadarUI.loadArchive({});
      case 'close': return el.closest('dialog').close();
      case 'search': return apply();
      case 'reset': return window.RadarUI.loadArchive({ date: current.day.date });
      case 'prev': return apply({ page: current.filters.page - 1 });
      case 'next': return apply({ page: current.filters.page + 1 });
    }
  });

  document.addEventListener('change', event => {
    const el = event.target;
    if (el.matches('select[data-archive-filter]')) return apply();
    if (el.matches('[data-archive-page]')) apply({ page: Math.trunc(el.valueAsNumber || 1) });
  });
  document.addEventListener('input', event => {
    const el = event.target;
    if (el.matches('[data-archive-filter=code]')) el.value = el.value.replace(/\D/g, '');
  });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Enter' || event.isComposing) return;
    const el = event.target;
    if (el.matches('[data-archive-filter=code]')) apply();
    if (el.matches('[data-archive-page]')) el.blur();
  });
})();
