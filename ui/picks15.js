(() => {
  'use strict';

  const styles = ['短线', '波段'];
  const tones = { '条件满足': 'good', '等待确认': 'wait', '风险升高': 'bad', '持续观察': 'p15-watch', '数据不足': 'p15-unknown' };
  const dimensions = ['技术形态', '量价关系', '趋势强度', '板块强度', '市场情绪'];
  const tone = s => s.style === '短线' ? 'p15-short' : 'p15-swing';
  const ratioHint = '潜在收益风险比 =（上方参考价 − 现价）÷（现价 − 失效参考价）。价位不满足顺序时不计算。';
  const isNumber = x => typeof x === 'number' && Number.isFinite(x);
  let current;

  function zone(s) {
    const { fmt } = window.RadarUI;
    return isNumber(s.zoneLow) && isNumber(s.zoneHigh) ? `${fmt(s.zoneLow)} – ${fmt(s.zoneHigh)}` : '—';
  }

  function catalogue(data) {
    const { esc, fmt, icon, live } = window.RadarUI;
    const { style, strategy } = data.filters;
    const groups = styles.map(name => {
      const members = data.catalog.filter(s => s.style === name);
      const choices = members.map(s => {
        const title = `${s.strategy} · 入选 ${s.picked} 条 · 条件满足 ${s.confirmed} 条 · 可评分 ${s.available} 条`;
        return `<button data-p15="strategy" data-value="${esc(s.strategy)}" aria-pressed="${strategy === s.strategy}"
            title="${esc(title)}" aria-label="${esc(title)}">
          ${esc(s.strategy)}<b class="num${s.picked ? '' : ' dim'}">${s.available ? fmt(s.picked, 0) : '—'}</b>
        </button>`;
      }).join('');
      return `<div class="p15-group ${tone({style:name})}">
        <button data-p15="style" data-value="${name}" aria-pressed="${!strategy && style === name}" title="筛选全部${name}策略">
          ${icon(name === '短线' ? 'bolt' : 'activity', 16)}${name}
        </button>${choices}
      </div>`;
    }).join('');
    return `<section class="panel p15-catalog" aria-label="策略目录">
      <div class="p15-heading">
        <h2>${icon('grid', 17)} 策略目录</h2>
        <small>数字为全样本入选条数，横线表示数据不足</small>
        <div class="grow"></div>
        <small title="${esc(data.stamp)}">${live() ? '本地样本' : '模拟样本'}　${esc(data.day || '暂无日期')}　日线就绪 ${fmt(data.scored, 0)} / ${fmt(data.universe, 0)} 只</small>
        <button class="link" data-p15="all" aria-pressed="${!strategy && !style}">全部策略</button>
      </div>${groups}
    </section>`;
  }

  function filters(data) {
    const { esc, icon } = window.RadarUI;
    const f = data.filters;
    const options = ['', ...Object.keys(tones)].map(status =>
      `<option value="${status}" ${f.status === status ? 'selected' : ''}>${status || '全部状态'}</option>`
    ).join('');
    return `<form id="p15-filters" role="search" aria-label="筛选策略信号">
      <div class="seg">
        <button type="button" data-p15="scope" data-value="1" class="${f.picked ? 'on' : ''}" aria-pressed="${!!f.picked}">入选名单</button>
        <button type="button" data-p15="scope" data-value="" class="${!f.picked ? 'on' : ''}" aria-pressed="${!f.picked}">全部信号</button>
      </div>
      <select name="status" data-p15-filter="status" aria-label="信号状态">${options}</select>
      <label>最低分 <input type="number" name="minScore" data-p15-filter="minScore" min="0" max="100" step="1" value="${Number(f.minScore)}"></label>
      <input type="search" name="code" data-p15-filter="code" autocomplete="off" maxlength="40" aria-label="股票代码或名称" placeholder="股票代码或名称" value="${esc(f.code)}">
      <button type="submit" class="primary">${icon('search', 15)} 筛选</button>
      <button type="button" class="link" data-p15="reset">重置</button>
    </form>`;
  }

  function signalRow(s, i) {
    const { esc, fmt, pct, tag, icon, star } = window.RadarUI;
    const change = s.change > 0 ? 'up' : s.change < 0 ? 'dn' : 'dim';
    const risk = s.risk === '高' ? 'up' : s.risk === '中' ? 'gold' : 'dim';
    const why = esc(s.missing || s.reasons?.[0] || s.trigger || '—');
    const reason = `<td class="left p15-why" title="${why}"><span>${why}</span></td>`;
    const levels = s.available ? `<td class="num">${zone(s)}</td><td class="num">${fmt(s.rr)}</td>${reason}` :
      `<td colspan="2" class="p15-issue" title="${why}"><span>${why}</span></td>${reason}`;
    const name = esc(s.name), code = esc(s.code);
    return `<tr data-p15-row="${i}">
      <td><button class="p15-stock" data-a="detail" data-v="${code}" data-style="${esc(s.style)}" title="查看${name}当前行情">
        <span class="stockname">${name}</span><span class="stockcode">${code}</span></button></td>
      <td class="num">${fmt(s.price)}<small class="${change}">${pct(s.change)}</small></td>
      <td class="left"><span class="p15-type ${tone(s)}">${esc(s.strategy)}</span>
        <small>${esc(s.style)}${s.picked ? '<span class="p15-selected"> · 入选</span>' : ''}</small></td>
      <td><span class="score${s.score >= 90 ? ' top' : ''}">${fmt(s.score, 0)}</span></td>
      <td class="center">${tag(s.status, tones[s.status])}</td>
      <td class="center ${risk}">${esc(s.risk || '—')}</td>
      ${levels}
      <td><button class="link" data-p15="evidence" aria-label="${name} · ${esc(s.strategy)}依据与同股策略对照">依据与对照${icon('right', 13)}</button></td>
      <td class="center">${star(s.code)}</td>
    </tr>`;
  }

  function table(data) {
    const { btn, esc, icon, live } = window.RadarUI;
    if (!data.rows.length) {
      if (data.busy) return `<div class="empty" role="status">${icon('refresh', 18)} 正在计算本地信号…</div>`;
      const f = data.filters;
      if (!data.universe) return `<div class="empty">当前筛选范围内没有有效本地报价。
        ${live() ? btn('refresh', '获取行情', 'link', 'refresh') : btn('recalc15', '重新计算', 'link', 'refresh')}</div>`;
      if (!data.scored) return `<div class="empty">当前样本没有可评分的股票，请核对行情和日线。
        <button class="link" data-p15="expand">查看数据不足原因</button>
        ${btn('nav', '前往盘后扫描', 'link', 'activity', 'sweep')}</div>`;
      const label = esc(f.strategy || f.style);
      const expand = f.code && (f.picked || f.status || f.minScore || label) ?
        '<button class="link" data-p15="stock">按名称或代码查看全部策略</button>' :
        `<button class="link" data-p15="expand">查看${label}全部信号</button>`;
      return `<div class="empty">没有符合筛选条件的${label}${f.picked ? '入选信号' : '信号'}。${expand}</div>`;
    }
    return `<div class="p15-table tablewrap" tabindex="0" aria-label="策略信号列表">
      <table><thead><tr><th>股票 / 代码</th><th>现价 / 涨跌</th><th class="left">策略</th><th>评分</th>
        <th class="center">状态</th><th class="center">风险</th>
        <th>关注区间（元）</th><th title="${ratioHint}">收益风险比</th><th class="left p15-why">主要依据 / 缺失原因</th><th>信号详情</th><th class="center">自选</th>
      </tr></thead><tbody>${data.rows.map(signalRow).join('')}</tbody></table>
    </div>`;
  }

  function pager(data) {
    const { fmt, esc } = window.RadarUI;
    const f = data.filters, count = Math.max(1, data.pages);
    const selected = data.catalog.find(s => s.strategy === f.strategy);
    const note = selected ?
      `全样本中可评分 ${fmt(selected.available, 0)} 条，条件满足 ${fmt(selected.confirmed, 0)} 条，入选 ${fmt(selected.picked, 0)} 条。` :
      '同一股票可有多条信号。点「依据与对照」比较全部策略。';
    return `<div class="p15-pager">
      <small role="status">${esc(f.strategy || f.style || '全部策略')} · 共 ${fmt(data.total, 0)} 条</small>
      <small class="p15-caption">${note}</small>
      <div class="grow"></div>
      <button class="btn" data-p15="prev" ${f.page <= 1 ? 'disabled' : ''}>上一页</button>
      <label><input type="number" data-p15-page aria-label="页码" min="1" max="${count}" value="${f.page}" ${count < 2 ? 'disabled' : ''}> / ${count} 页</label>
      <button class="btn" data-p15="next" ${f.page >= count ? 'disabled' : ''}>下一页</button>
    </div>`;
  }

  window.picksPage = data => {
    const { esc, btn } = window.RadarUI;
    current = data;
    if (!data) return '<div class="panel empty" role="status">正在读取本地策略信号…</div>';
    if (data.error) return `<div class="panel empty" role="alert">${esc(data.error)}${btn('recalc15', '重试', 'link', 'refresh')}</div>`;
    return `<div id="p15-page" aria-busy="${!!data.busy}">
      ${catalogue(data)}
      <section class="panel p15-results">${filters(data)}${table(data)}${pager(data)}</section>
    </div>`;
  };

  function priceMap(s) {
    const { fmt, esc } = window.RadarUI;
    const ticks = [
      ['stop', '失效参考', s.stop], ['support', '支撑', s.support],
      ['price', '信号价', s.price], ['resistance', '压力', s.resistance]
    ];
    const marks = ticks.filter(([, , price]) => isNumber(price));
    const levels = [...marks.map(([, , p]) => p), s.zoneLow, s.zoneHigh].filter(isNumber);
    const low = Math.min(...levels), high = Math.max(...levels);
    const x = price => 2 + (price - low) * 96 / (high - low);
    const scale = high > low ? `<div class="p15-rail" aria-hidden="true">
      ${isNumber(s.zoneLow) && isNumber(s.zoneHigh) ?
        `<i class="p15-band" style="left:${x(s.zoneLow)}%;width:${x(s.zoneHigh) - x(s.zoneLow)}%" title="参考关注区间 ${zone(s)} 元"></i>` : ''}
      ${marks.map(([key, label, price]) =>
        `<i class="p15-${key}" style="left:${x(price)}%" title="${label} ${fmt(price)} 元"></i>`
      ).join('')}
    </div>` : '';
    return `<div class="p15-map">
      <div class="p15-prices">
        <div><small><i class="p15-zone"></i>参考关注区间（元）</small><strong class="num">${zone(s)}</strong></div>
        ${ticks.map(([key, label, price]) =>
          `<div><small><i class="p15-${key}"></i>${label}</small><strong class="num">${fmt(price)}</strong></div>`
        ).join('')}
        <div title="${ratioHint}"><small>潜在收益风险比</small><strong class="num">${fmt(s.rr)}</strong></div>
      </div>
      ${scale}
      <small class="p15-formula">${s.rr == null ? '仅当压力 > 信号价 > 失效参考时计算收益风险比' :
        '收益风险比 =（压力 − 信号价）÷（信号价 − 失效参考）'}${s.ratioSource ? ' · ' + esc(s.ratioSource) : ''}</small>
    </div>`;
  }

  function breakdown(s) {
    const { esc, fmt, pct } = window.RadarUI;
    const scores = dimensions.map(key => {
      const value = s.parts?.[key], weight = s.weights?.[key];
      const title = isNumber(value) && isNumber(weight) && s.coverage > 0 ?
        `${key} ${fmt(value, 0)} 分 × 权重 ${fmt(weight, 0)}% ÷ 有效权重 ${fmt(s.coverage, 0)}%，计入总分约 ${fmt(value * weight / s.coverage)} 分` :
        `${key}缺少数据，未计入总分`;
      return `<div title="${title}"><small>${key} ${isNumber(weight) ? fmt(weight, 0) + '%' : ''}</small>
        <div class="flex"><div class="meter"><i style="width:${isNumber(value) ? value : 0}%"></i></div>
          <b class="num">${fmt(value, 0)}</b></div></div>`;
    }).join('');
    const context = [
      s.sector && `${esc(s.sector)} ${pct(s.sectorChange)}`,
      s.sectorRank > 0 && `行业内涨幅排名 ${fmt(s.sectorRank, 0)} / ${fmt(s.sectorCount, 0)}`,
      s.moodCount > 0 && `情绪样本 ${fmt(s.moodCount, 0)} 只`,
      isNumber(s.benchmark20) && `沪深300 近 20 日 ${pct(s.benchmark20)}`
    ].filter(Boolean).join('　·　');
    return `<div class="p15-factors">
      <div class="line"><h3>五维评分</h3><small>${isNumber(s.coverage) ? '有效权重 ' + fmt(s.coverage, 0) + '%' : ''}　缺失项不计分，按有效权重折算</small></div>
      <div class="p15-scores">${scores}</div>${context ? `<small>${context}</small>` : ''}
    </div>`;
  }

  function evidenceBody(s, archived) {
    const { esc, fmt, tag, btn, icon } = window.RadarUI;
    const riskTone = s.risk === '高' ? 'bad' : s.risk === '中' ? 'wait' : 'p15-watch';
    const list = (items, fallback) => (items?.length ? items : [fallback]).map(text => `<li>${esc(text)}</li>`).join('');
    const admission = s.picked ? '已入选' : s.status === '条件满足' ?
      s.score < s.threshold ? '低于入选门槛' : '同风格去重后未进入前 5 名' : '';
    const head = `<div class="p15-signal">
      <h2 class="${tone(s)}">${esc(s.style)} · ${esc(s.strategy)}</h2>
      ${tag(s.status, tones[s.status])}${admission ? `<span class="p15-selected">${admission}</span>` : ''}
      <div class="grow"></div><span class="dim">综合评分</span><strong class="num">${fmt(s.score, 0)}</strong>
    </div>`;
    const trigger = s.trigger ? `<div class="p15-trigger"><b>${s.strategy.includes('突破') ? '突破确认条件' : '确认条件'}</b>
      <span>${esc(s.trigger)}</span>
      ${s.available ? tag(s.matched ? '规则通过' : '未通过', s.matched ? 'good' : 'wait') : ''}
    </div>` : '';
    const target=s.code+'|'+s.strategy;
    const history = '<div class="btns">'+btn('research15', '历史同类表现', 'btn', 'study', target)+
      (!archived?btn('planFrom19','制定计划','btn','plan19',target)+btn('subscribe18','策略提醒','btn','bell',target):'')+btn('fromSignal16','策略回测','btn','lab16',target)+btn('orderFrom16','模拟交易','btn','paper16',target+'|'+String(s.time||'').slice(0,10))+'</div>';
    return `${head}
      ${s.available ? priceMap(s) : `<div class="notice">${esc(s.missing || '缺少计算所需的资料，未评分。')}
        ${!archived && s.strategy === '竞价异动' ? btn('tune15', '查看竞价设置', 'link', 'settings') : ''}</div>`}
      ${trigger}
      ${s.available ? `<div class="p15-evidence">
          <div><h3>${icon('check', 16)}${s.picked ? '入选理由' : '评分依据'}</h3>
            <ul>${list(s.reasons, '暂无量价依据。')}</ul></div>
          <div><h3>${icon('eye', 16)}不利因素 ${s.risk && s.risk !== '—' ? tag(s.risk + '风险', riskTone) : ''}</h3>
            <ul>${list(s.risks, '未命中额外风险项，仍需留意市场波动。')}</ul></div>
        </div>${breakdown(s)}` : ''}
      <div class="p15-disclaimer"><small>${isNumber(s.threshold) ? '入选门槛 ' + fmt(s.threshold, 0) + ' 分。' : ''}价位仅供参考，评分不代表上涨概率。</small>${history}</div>`;
  }

  function comparison(rows, active) {
    const { esc, fmt } = window.RadarUI;
    return `<h3>同股策略对照</h3><small>显示该股全部策略，不受列表筛选影响</small>` +
      styles.map(style => {
        const group = rows.filter(s => s.style === style);
        return `<div class="p15-compare-group ${tone({style})}"><b>${style}</b><small>评分</small><small>状态</small></div>` +
          group.map(s => `<button data-p15-compare="${esc(s.strategy)}" aria-pressed="${active === s.strategy}">
            <span>${esc(s.strategy)}</span><strong class="num">${fmt(s.score, 0)}</strong>
            <span class="${tones[s.status]}">${esc(s.status)}</span>
          </button>`).join('');
      }).join('');
  }

  // 归档详情仅读取传入的历史快照。实时对照也必须来自同一批本地评分。
  async function showEvidence(signal, day, archived) {
    const { esc, fmt, icon, call } = window.RadarUI;
    const dialog = document.createElement('dialog');
    dialog.className = 'modal p15-dialog' + (archived ? ' p15-archived' : '');
    dialog.setAttribute('aria-labelledby', 'p15-title');
    dialog.innerHTML = `<div class="p15-title">
      <div><h2 id="p15-title" tabindex="-1" autofocus>${esc(signal.name)} <small class="num">${esc(signal.code)}</small></h2>
        <small>${archived ? '归档快照' : '评分时行情'} · ${esc(signal.time || day)} · ${fmt(signal.price)} 元</small></div>
      <div class="grow"></div>
      <button data-a="detail" data-v="${esc(signal.code)}" data-style="${esc(signal.style)}" class="link">${icon('market', 16)} 查看当前行情</button>
      <button class="dim" data-p15-close aria-label="关闭详情">${icon('close', 20)}</button>
    </div>
    <div class="p15-body">
      ${archived ? '' : '<div class="p15-compare" role="group" aria-label="同股策略对照"><small>正在读取同股策略…</small></div>'}
      <div class="p15-details textselect" tabindex="0">${evidenceBody(signal, archived)}</div>
    </div>`;
    dialog.addEventListener('close', () => dialog.remove(), {once: true});
    dialog.addEventListener('click', e => {
      if (e.target.closest('[data-p15-close], [data-a]')) dialog.close();
      if (e.target !== dialog) return;
      const rect = dialog.getBoundingClientRect();
      if (e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom) dialog.close();
    });
    document.body.append(dialog);
    dialog.showModal();
    if (archived) return;
    const side = dialog.querySelector('.p15-compare');
    try {
      const data = await call('picks15', {code: signal.code, page: 1, picked: '', minScore: 0});
      if (!dialog.open) return;
      const rows = data.rows?.filter(s => s.code === signal.code) || [];
      const original = rows.find(s => s.strategy === signal.strategy);
      if (data.day !== day || original?.time !== signal.time || !original) {
        side.textContent = '样本已经变化，请刷新列表后重新查看。';
        return;
      }
      const order = data.catalog.map(s => s.strategy);
      rows.sort((a, b) => order.indexOf(a.strategy) - order.indexOf(b.strategy));
      side.innerHTML = comparison(rows, signal.strategy);
      side.addEventListener('click', e => {
        const button = e.target.closest('[data-p15-compare]');
        if (!button) return;
        const item = rows.find(s => s.strategy === button.dataset.p15Compare);
        const details = dialog.querySelector('.p15-details');
        side.querySelector('[aria-pressed=true]').setAttribute('aria-pressed', 'false');
        button.setAttribute('aria-pressed', 'true');
        dialog.querySelector('[data-a=detail]').dataset.style = item.style;
        details.innerHTML = evidenceBody(item, false);
        details.scrollTop = 0;
      });
    } catch (error) {
      side.textContent = '无法读取同股策略。' + error.message;
    }
  }
  window.showPickEvidence = (signal, day) => showEvidence(signal, day, true);

  function apply(changes = {}) {
    const form = document.getElementById('p15-filters');
    if (!form.reportValidity()) return;
    const { status, code, minScore } = form.elements;
    const params = {...current.filters, page: 1, status: status.value, code: code.value.trim(), minScore: Number(minScore.value), ...changes};
    window.RadarUI.loadPicks(params);
  }

  document.addEventListener('submit', e => {
    if (e.target.id !== 'p15-filters') return;
    e.preventDefault();
    apply();
  });
  document.addEventListener('change', e => {
    const el = e.target;
    if (el.matches('#p15-filters select')) {
      const missing = el.value === '数据不足';
      apply(missing ? {picked: '', minScore: 0} : el.value && el.value !== '条件满足' ? {picked: ''} : {});
    }
    if (el.matches('[data-p15-page]')) {
      const page = Math.max(1, Math.min(current.pages, Math.trunc(el.valueAsNumber || 1)));
      apply({page});
    }
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.isComposing && e.target.matches('[data-p15-page]')) e.target.blur();
  });

  document.addEventListener('click', e => {
    const el = e.target.closest('[data-p15], [data-p15-row]');
    if (!el || e.target.closest('[data-a]')) return;
    const {p15, value} = el.dataset;
    const f = current.filters;
    switch (p15) {
      case 'all': return apply({style: '', strategy: ''});
      case 'style': return apply({style: f.style === value && !f.strategy ? '' : value, strategy: ''});
      case 'strategy': {
        const item = current.catalog.find(s => s.strategy === value);
        if (f.strategy === value) return apply({style: '', strategy: ''});
        return apply({style: item.style, strategy: value, ...(!item.picked && f.picked ? {picked: ''} : {})});
      }
      case 'scope': return apply({picked: value, ...(value && f.status !== '条件满足' ? {status: ''} : {})});
      case 'reset': return window.RadarUI.loadPicks({picked: '1', page: 1});
      case 'stock': return window.RadarUI.loadPicks({code: f.code, picked: '', page: 1});
      case 'expand': return window.RadarUI.loadPicks({style: f.style, strategy: f.strategy, picked: '', page: 1});
      case 'prev': return apply({page: f.page - 1});
      case 'next': return apply({page: f.page + 1});
      default: {
        const row = el.closest('[data-p15-row]');
        if (row) showEvidence(current.rows[Number(row.dataset.p15Row)], current.day, false);
      }
    }
  });
})();
