(() => {
  'use strict';

  const ui = () => RadarUI;
  const byId = id => document.getElementById(id);
  const active = () => ui().here() === 'validation20';
  const esc = s => ui().esc(s);
  const icon = name => ui().icon(name, 16);
  const fmt = (v, digits = 2) => ui().fmt(v, digits);
  const pct = n => ui().pct(n);
  const ret = (n, points = false) => `<span class="num ${n > 0 ? 'up' : n < 0 ? 'dn' : 'dim'}">${points && n != null ? (n > 0 ? '+' : '') + fmt(n) : pct(n)}</span>`;
  const ratio = n => n == null ? '—' : fmt(n) + '%';
  const sourceName = s => s === 'journal' ? '档案回放' : '历史重算';
  const button = (action, title, cls = 'link', name = '', value = '') =>
    `<button type="button" data-v20="${action}" data-value="${esc(value)}" class="${cls}">${name ? icon(name) : ''}${title}</button>`;
  const choice = (action, value, items, label) =>
    `<div role="group" aria-label="${label}" class="seg">${items.map(([id, title]) =>
      `<button type="button" data-v20="${action}" data-value="${id}" aria-pressed="${id === value}" class="${id === value ? 'on' : ''}">${title}</button>`).join('')}</div>`;
  const heading = (name, label, extra = '') =>
    `<div class="line"><h2>${icon(name)}${label}</h2>${extra}</div>`;
  const range = period => `${esc(period.start)} 至 ${esc(period.end)}`;
  const costLabels = {commissionBps:'佣金', minCommission:'最低佣金', stampBps:'卖出印花税', transferBps:'过户费', slippageBps:'单边滑点'};
  const costUnit = key => key === 'minCommission' ? '元' : '基点';
  let data, draft, report, view, foldIndex, strategy, progress, busy, stopping, error;
  let revision = 0, run = 0;
  const resetPage = () => {
    revision++;
    run++;
    data = draft = report = null;
    foldIndex = 0;
    strategy = progress = error = '';
    view = 'settings';
    busy = stopping = false;
  };
  resetPage();

  function toolbar() {
    const tabs = [['settings', busy ? '验证中' : '验证设置'], ['history', '历史报告']];
    if (report) tabs.push(['report', '报告 #' + report.id]);
    const actions = view === 'settings' && !busy ?
      button('reset', '恢复默认', 'link', 'undo') +
        `<button form="validation20Form" id="runValidation20" class="primary" type="submit" ${!data.last ? 'disabled' : ''}>${icon('activity')}开始验证</button>` :
      view === 'report' && !busy ? button('reuse', '沿用参数', 'btn', 'settings') + button('export', '导出 CSV', 'btn', 'save') : '';
    return `<div class="v20-bar">
      ${ui().btn('nav', '策略回测', 'btn', 'undo', 'lab16')}
      ${choice('view', view, tabs, '验证页面')}
      ${ui().tag(ui().live() ? '联网库' : '示例数据', ui().live() ? 'good' : 'wait')}
      <div class="grow"></div>${actions}</div>`;
  }

  function number(key, label, min, max, unit, step = 1) {
    const value = key in costLabels ? draft.costs[key] : draft[key];
    return `<label class="v20-field">${label}<span><input type="number" required name="${key}" min="${min}" max="${max}" step="${step}" value="${esc(value)}">
      <i>${unit}</i></span></label>`;
  }

  function scope() {
    const journal = draft.source === 'journal', a = data.archive;
    const pools = journal ? [['archive', '全部归档股票']] :
      [['local', '本地股票 · ' + data.poolCounts.local + ' 只'], ['watch', '自选股票 · ' + data.poolCounts.watch + ' 只']];
    pools.push(['custom', '指定股票']);
    const hint = !data.last ? ui().btn('nav', '暂无已收盘日线，前往数据中心', 'link', 'database', 'center17') :
      journal ? `<div class="line">${choice('pickedOnly', draft.pickedOnly, [[true, '仅原入选'], [false, '全部条件满足']], '档案筛选')}
        ${a.count ? `<small>已有 ${a.count} 日档案，仅用归档信号</small>` : ui().btn('nav','暂无档案，前往盘后扫描','link','activity','sweep')}</div>` :
      `<small>已收盘日线 ${esc(data.first)} 至 ${esc(data.last)}，计算信号前需预留 59 个交易日。</small>`;
    return `<section class="panel v20-pad">
      ${heading('database', '数据范围', choice('source', draft.source, [['history', '历史重算'], ['journal', '档案回放']], '信号来源'))}
      <div class="v20-fields v20-scope">
        <label class="v20-field">股票池<select name="pool">${pools.map(([id, s]) =>
          `<option value="${id}" ${id === draft.pool ? 'selected' : ''}>${esc(s)}</option>`).join('')}</select></label>
        ${['start', 'end'].map((field, i) => `<label class="v20-field">${i ? '结束日期' : '开始日期'}<input type="date" required name="${field}" min="${esc(data.first)}" max="${esc(data.last)}" value="${esc(draft[field])}"></label>`).join('')}
      </div>
      ${draft.pool === 'custom' ? `<input name="codes" required aria-label="股票代码" placeholder="六位股票代码，用空格或逗号分隔" value="${esc(draft.codes)}">` : ''}
      ${hint}</section>`;
  }

  function timeline() {
    const count = draft.folds, start = Math.min(80, Math.max(50, draft.trainPct || 50));
    const test = (100 - start) / count;
    return Array.from({length:count}, (_, i) =>
      `<div><small>第 ${i + 1} 段</small><div class="v20-track">
        <i style="width:${start + i * test}%"></i><i style="width:${test}%"></i></div></div>`).join('');
  }

  function split() {
    return `<section class="panel v20-pad v20-split">
      ${heading('study', '按时间分段', choice('folds', draft.folds, [[1, '1 段'], [2, '2 段'], [3, '3 段']], '验证段数'))}
      <div class="v20-partition">${number('trainPct', '初始训练 50–80%', 50, 80, '%')}
        <div><div class="v20-key"><small class="v20-train">训练选优</small><small class="v20-test">样本外验证</small><small>按交易日示意</small></div>
        <div id="v20Timeline">${timeline()}</div></div></div>
      <small>用训练期收益选出策略，再看它在下一段的表现。${draft.folds > 1 ? '逐段扩大训练期，验证期互不重叠。' : '最后一段只做验证。'}</small>
    </section>`;
  }

  function strategies() {
    const names = data.allStrategies;
    const group = (index, label) =>
      `<div class="v20-strategies">
        ${button('group', label, 'v20-group', index ? 'activity' : 'bolt', index)}
        ${names.slice(index, index + 6).map(name => {
          const selected = draft.strategies.includes(name);
          return `<button type="button" data-v20="strategy" data-value="${esc(name)}" aria-pressed="${selected}">${esc(name)}${selected ? icon('check') : ''}</button>`;
        }).join('')}</div>`;
    return `<section class="panel v20-pad">
      ${heading('grid', '候选策略', `<div class="flex"><small>已选 ${draft.strategies.length} / ${names.length}</small>
        ${button('group', draft.strategies.length === names.length ? '清空' : '全选', 'link', '', 'all')}</div>`)}
      ${group(0, '短线')}${group(6, '波段')}
      <small>${draft.source === 'history' ? '按当前股票池及权重重算，行业和股票名单变化可能影响结果。' : '沿用各日档案的原始范围与权重，未归档的日期不补算。'}</small>
    </section>`;
  }

  function config() {
    return `<form id="validation20Form" autocomplete="off">
      <div class="v20-col">${scope()}${split()}${strategies()}</div>
      <div class="v20-col">
        <section class="panel v20-pad">${heading('wallet', '资金与风控')}
          <div class="v20-fields">
            ${number('capital', '初始资金', 100, 100000000, '元', 0.01)}
            ${number('maxPositions', '最多持仓', 1, 50, '只')}
            ${number('holdingDays', '持有期限', 1, 650, '交易日')}
            ${number('minScore', '信号最低分', 75, 100, '分')}
            ${number('stopLoss', '止损幅度', 0, 100, '%', 0.01)}
            ${number('takeProfit', '止盈幅度', 0, 1000, '%', 0.01)}
          </div>
          <small>各策略每期独立起算，收盘判断，次日开盘撮合。等额分仓，遵守 T+1。止盈、止损填 0 可关闭。</small>
        </section>
        <section class="panel v20-pad">${heading('settings', '交易成本', '<small>1 基点 = 0.01%</small>')}
          <div class="v20-fields">${Object.entries(costLabels).map(([key, label]) =>
            number(key, label, 0, key === 'minCommission' ? 1000000 : 10000, costUnit(key), 0.01)).join('')}</div>
        </section>
      </div>
    </form>`;
  }

  function pending() {
    return `<section class="panel empty v20-loading"><h2>${icon('activity')} 正在验证策略</h2>
      <span role="status" id="v20Progress">${esc(progress || '正在读取本地日线')}</span>
      <progress aria-label="验证进度"></progress><small>可切换到其他页面，完成后自动保存报告。</small>
      ${stopping ? '<span>正在取消…</span>' : button('stop', '取消验证', 'btn', 'close')}</section>`;
  }

  function history() {
    if (!data.runs.length) return `<section class="panel empty">当前行情库暂无验证报告。${button('view', busy ? '查看进度' : '新建验证', 'link', 'right', 'settings')}</section>`;
    return `<section class="panel" id="v20History">
      <div class="panelTop"><h2>${icon('archive')}最近的验证</h2><small>保留当时的参数和分段结果</small></div>
      <div class="tablewrap"><table><thead><tr><th>报告</th><th>数据范围</th><th>训练占比</th><th>验证段数</th><th>平均收益</th><th>生成时间</th><th></th></tr></thead>
      <tbody>${data.runs.map(r => `<tr><td>${button('open', '#' + r.id + '　' + esc(r.title), 'link', '', r.id)}
        <small>${sourceName(r.source)} · ${esc(r.poolName)}</small></td>
        <td class="num">${range(r)}</td><td>${r.trainPct}%</td><td>${r.folds}</td>
        <td>${ret(r.meanReturn)}${r.insufficient ? '<small class="gold">样本不足</small>' : ''}</td>
        <td>${esc(r.created)}</td><td>${button('open', '查看', 'link', 'right', r.id)}</td></tr>`).join('')}</tbody>
      </table></div></section>`;
  }

  function overview() {
    const {params:p, info, summary:s, folds} = report;
    const metric = (name, value, note) => `<div><small>${name}</small><strong>${value}</strong><small>${note}</small></div>`;
    const count = (n, total) => total ? n + ' / ' + total : '—';
    const caution = [];
    if (s.insufficient) caution.push('样本不足，暂难判断稳定性');
    else if (folds.length === 1) caution.push('只有一段验证，无法比较跨期稳定性');
    if (s.minReturn < 0 && s.maxReturn > 0) caution.push('各段有盈有亏');
    if (s.selectedFolds < folds.length) caution.push('未选出策略的轮次不计入汇总');
    if (s.activeFolds < s.selectedFolds) caution.push('验证未成交的轮次按空仓 0% 计入');
    return `<section class="panel v20-pad v20-summary">
      ${heading('lab16', '入选策略的样本外表现',
        `<small>${esc(report.title)}　·　${sourceName(p.source)}　·　${range(p)}</small>`)}
      <div class="v20-metrics">
        ${metric('验证平均收益', ret(s.meanReturn), '入选 ' + s.selectedFolds + ' / ' + folds.length + ' 轮，等权平均')}
        ${metric('盈利段数', count(s.positiveFolds, s.selectedFolds), '验证有成交 ' + s.activeFolds + ' 段')}
        ${metric('平均超额（百分点）', ret(s.meanExcess, true), '基准为沪深 300')}
        ${metric('跑赢基准段数', count(s.beatFolds, s.benchmarkFolds), '仅计基准有效的段')}
        ${metric('最差单段回撤', ratio(s.worstDrawdown), '共平仓 ' + s.trades + ' 笔')}
      </div>
      <div class="v20-foot">
        <span class="${caution.length ? 'gold' : ''}">${icon('tools')}${caution.join('。') || '各段独立起算，平均收益不代表连续持有收益。'}</span>
        <small>${esc(p.poolName)} · ${info.symbolCount} 只 · ${info.dayCount} 个交易日</small>
      </div></section>`;
  }

  function periods() {
    return `<div class="v20-rounds" role="group" aria-label="切换验证段">${report.folds.map((fold, i) => {
      const row = fold.rows.find(r => r.strategy === fold.winner);
      const result = row ? (row.test.filled ? ret(row.test.totalReturn) : '验证未成交') : '训练未成交';
      return `<button data-v20="fold" data-value="${i}" aria-pressed="${foldIndex === i}">
        <span>第 ${i + 1} 段</span><b>${esc(fold.winner || '无入选策略')}</b>
        <small>${esc(fold.test.start)} 至 ${esc(fold.test.end)}</small><strong>${result}</strong></button>`;
    }).join('')}</div>`;
  }

  function chart(row, side) {
    const train = side === 'train', title = train ? '训练期' : '验证期';
    const period = report.folds[foldIndex][side], m = row[side];
    const line = m.line, benchmark = m.benchmarkLine;
    const points = line.concat(benchmark.filter(Number.isFinite));
    let high = Math.max(0, ...points), low = Math.min(0, ...points);
    if (high === low) {high = 1; low = -1;}
    const x = i => (i * 500 / (line.length - 1)).toFixed(2);
    const y = value => (5 + 90 * (high - value) / (high - low)).toFixed(2);
    // Break the benchmark path at missing closes. Bridging gaps would imply known returns.
    const path = values => values.map((v, i) => !Number.isFinite(v) ? '' :
      (Number.isFinite(values[i - 1]) ? 'L' : 'M') + x(i) + ' ' + y(v)).join('');
    const color = train ? '#6baeff' : '#b29aff';
    const gradient = 'v20Fill' + side;
    const warning = report.info.available[row.strategy] === 0 ? '无评分数据' :
      !m.signalCount ? '无达标信号' : !m.filled ? '未成交' : m.insufficient ? '样本不足' : '';
    return `<article class="v20-chart">
      <div class="v20-caption">
        <b class="v20-${side}">${title}</b><small>${period.days} 日</small>
        ${warning ? ui().tag(warning, 'wait') : ''}<div class="grow"></div>
        <small>沪深 300　${pct(m.benchmarkReturn)}</small><strong>${ret(m.totalReturn)}</strong>
      </div>
      <div class="v20-plot">
        <div class="v20-axis"><small>${ratio(high)}</small><small>${ratio(low)}</small></div>
        <div class="v20-line" data-chart20="${side}" tabindex="0" aria-label="${title}收益，左右方向键查看逐日数值">
          <svg viewBox="0 0 500 100" preserveAspectRatio="none" aria-hidden="true">
            <defs><linearGradient id="${gradient}" x2="0" y2="1">
              <stop stop-color="${color}" stop-opacity=".24"/><stop offset="1" stop-color="${color}" stop-opacity=".015"/>
            </linearGradient></defs>
            <path d="M0 5H500 M0 50H500 M0 95H500" stroke="#29394f"/>
            <path d="M0 ${y(0)}H500" stroke="#4c6587" stroke-dasharray="3 3"/>
            <path d="${path(line)} L500 100H0Z" fill="url(#${gradient})"/>
            <path d="${path(benchmark)}" stroke="#ddb05c" stroke-width="1.6"/>
            <path d="${path(line)}" stroke="${color}" stroke-width="2"/>
          </svg>
          <i hidden></i><output hidden></output>
        </div>
      </div>
      <div class="line"><small>${esc(period.start)}</small>
        <small>${m.trades} 笔平仓 · 回撤 ${ratio(m.maxDrawdown)}</small><small>${esc(period.end)}</small></div>
    </article>`;
  }

  function diagnostics(row) {
    const {train:a, test:b} = row;
    const stats = [
      ['信号', m => m.signalCount + ' 条'], ['成交 / 拒单', m => m.filled + ' / ' + m.rejected],
      ['平仓 / 期末持仓', m => m.trades + ' / ' + m.openCount], ['平仓胜率', m => ratio(m.winRate)],
      ['税费（元）', m => fmt(m.fees)], ['滑点（元）', m => fmt(m.slippage)], ['期末净资产（元）', m => fmt(m.final)]
    ];
    const message = m => (m.warnings || []).map(esc).join(' ') || '无额外提示';
    return `<details class="v20-notes"><summary>${esc(row.strategy)} · 成交与费用明细</summary>
      <div class="tablewrap"><table><thead><tr><th>分段</th>${stats.map(([name]) => `<th>${name}</th>`).join('')}</tr></thead>
      <tbody>${[a, b].map((m, i) => `<tr><td>${i ? '验证期' : '训练期'}</td>
        ${stats.map(([, get]) => `<td>${get(m)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
      <p>训练期　${message(a)}</p><p>验证期　${message(b)}</p>
    </details>`;
  }

  const selected = () => {
    const fold = report.folds[foldIndex];
    return fold.rows.find(r => r.strategy === (strategy || fold.winner)) || fold.rows[0];
  };

  function detail() {
    const fold = report.folds[foldIndex], row = selected();
    const label = row.strategy === fold.winner ? ui().tag('训练入选') :
      button('series', '查看入选策略', 'link', '', fold.winner);
    return `<section class="panel v20-pad" id="v20Detail">
      <div class="v20-bar">
        <h2>${icon('activity')}分段收益</h2>
        <select id="v20Strategy" aria-label="查看策略曲线">${fold.rows.map(r =>
          `<option ${r.strategy === row.strategy ? 'selected' : ''}>${esc(r.strategy)}</option>`).join('')}</select>
        ${fold.winner ? label : ui().tag('本轮无入选策略', 'wait')}
        <div class="grow"></div>
        <div class="v20-key"><small class="v20-index">沪深 300</small><small>两期独立起算，纵轴分别缩放</small></div>
      </div>
      <div class="v20-pair">${chart(row, 'train')}${chart(row, 'test')}</div>
      ${diagnostics(row)}
    </section>`;
  }

  function comparison() {
    const fold = report.folds[foldIndex];
    return `<section class="panel" id="v20Compare">
      <div class="panelTop"><h2>${icon('grid')}第 ${foldIndex + 1} 段 · 全部候选策略</h2>
        <small>按训练收益排名，点击策略查看曲线。验证结果仅用于复核。</small></div>
      <div class="tablewrap"><table><thead><tr>
        <th>训练排名 / 策略</th><th>训练收益</th><th>训练平仓</th><th>验证收益</th><th>超额（百分点）</th>
        <th>验证回撤</th><th>验证平仓</th><th>验证胜率</th><th>稳定性提示</th>
      </tr></thead><tbody>${fold.rows.map(r => {
        const a = r.train, b = r.test;
        const caution = report.info.available[r.strategy] === 0 ? '无评分数据' :
          !a.filled ? '训练未成交' : !b.filled ? '验证未成交' :
          a.insufficient || b.insufficient ? '样本不足' :
          a.totalReturn > 0 && b.totalReturn < 0 ? '由盈转亏' : '';
        return `<tr class="${r.strategy === selected().strategy ? 'v20-current' : ''}"><td>
          <span class="v20-rank ${r.rank === 1 ? 'blue' : ''}">${r.rank || '—'}</span>
          ${button('series', esc(r.strategy), 'link', '', r.strategy)} ${r.rank === 1 ? ui().tag('入选') : ''}</td>
          <td>${a.filled ? ret(a.totalReturn) : '—'}</td><td>${a.trades}</td>
          <td>${b.filled ? ret(b.totalReturn) : '—'}</td><td>${b.filled ? ret(b.excessReturn, true) : '—'}</td>
          <td>${b.filled ? ratio(b.maxDrawdown) : '—'}</td><td>${b.trades}</td><td>${ratio(b.winRate)}</td>
          <td class="${caution ? 'gold' : 'dim'}">${caution || '—'}</td></tr>`;
      }).join('')}</tbody></table></div>
      <small>只给训练期有成交的策略排名。收益相同时，依次优先回撤低、平仓多的策略。每期少于 20 个交易日或平仓不足 5 笔，视为样本不足。</small>
    </section>`;
  }

  function parameters() {
    const {params:p, info} = report;
    return `<details class="panel v20-notes v20-params"><summary>验证参数与数据说明　·　${info.warnings.length} 条提示</summary>
      <p>生成于 ${esc(report.created)}　·　初始训练 ${p.trainPct}%　·　${p.folds} 段验证　·　初始资金 ${fmt(p.capital)} 元</p>
      <p>前一段验证结束后，这段历史才加入下一轮训练。每期从空仓独立起算，期末信号和持仓不转入下期。样本外收益是各入选轮次的等权均值，不代表未来表现。</p>
      <p>最多持仓 ${p.maxPositions} 只　·　持有 ${p.holdingDays} 个交易日　·　最低 ${p.minScore} 分　·　止损 ${p.stopLoss}%　·　止盈 ${p.takeProfit}%</p>
      <p>${Object.entries(costLabels).map(([k, name]) => `${name} ${p.costs[k]} ${costUnit(k)}`).join('　·　')}</p>
      <p>${p.source === 'journal' ? (p.pickedOnly ? '仅原入选' : '全部条件满足') : '五维权重　' +
        Object.entries(p.weights).map(([k, v]) => esc(k) + ' ' + v).join('　')}</p>
      ${p.codes.length ? `<p class="textselect">股票代码　${esc(p.codes.join('、'))}</p>` : ''}
      ${info.warnings.map(w => `<p class="gold">${esc(w)}</p>`).join('')}
    </details>`;
  }

  function results() {
    return overview() + periods() + detail() + comparison() + parameters();
  }

  function contents() {
    const alert = error ? `<div class="notice v20-error" role="alert">${esc(error)}</div>` : '';
    if (!data) return alert ? alert + button('retry', '重新读取', 'btn', 'refresh') :
      '<section class="panel empty">正在读取已收盘日线…</section>';
    return toolbar() + alert + (view === 'history' ? history() : view === 'report' ? results() :
      busy ? pending() : config());
  }

  const pageHtml = () => `<div id="validation20View" class="stack">${contents()}</div>`;

  function draw(top = false) {
    const node = byId('validation20View');
    if (!active() || !node) return;
    node.innerHTML = contents();
    if (top) node.closest('main').scrollTop = 0;
  }

  function defaults() {
    return {folds:2, trainPct:60, ...structuredClone(data.defaults), codes:''};
  }

  async function load(id) {
    const token = ++revision;
    try {
      const next = await ui().call('validation20');
      if (token !== revision) return;
      const untouched = draft?.source === 'history' && draft.start === data.defaults.start && draft.end === data.defaults.end;
      data = next;
      busy = next.busy ?? busy;
      progress = next.progress ?? progress;
      if (!draft) draft = defaults();
      else if (untouched) {
        draft.start = next.defaults.start;
        draft.end = next.defaults.end;
      }
      if (id) {
        const snapshot = await ui().call('report20', {id:Number(id)});
        if (token !== revision) return;
        report = snapshot;
        foldIndex = 0;
        strategy = '';
        view = 'report';
      }
    } catch (e) {
      if (token !== revision) return;
      error = e.message;
    }
    draw(!!id || !!error);
  }

  const openPage = ({id} = {}) => {
    if (ui().state()?.jobs?.includes('validation20')) busy = true;
    error = '';
    return load(id);
  };

  const onMessage = msg => {
    if (msg.validationReady) {
      run++;
      busy = stopping = false;
      progress = '';
      error = msg.validationId ? '' : (msg.message || '验证未完成');
      if (msg.validationId) {
        // Refresh saved runs even if the user left this page while the worker was running.
        load(view === 'settings' ? msg.validationId : null);
      } else draw(true);
    } else if ('validationProgress' in msg) {
      busy = true;
      progress = msg.validationProgress;
      const node = byId('v20Progress');
      if (node) node.textContent = progress;
      else if (view === 'settings' && !stopping) draw();
    }
  };

  function updateField(input) {
    const key = input.name;
    const value = input.type === 'number' && input.value !== '' ? Number(input.value) : input.value;
    if (key in costLabels) draft.costs[key] = value;
    else draft[key] = value;
    if (key === 'trainPct') byId('v20Timeline').innerHTML = timeline();
  }

  function toggleStrategies(action, value) {
    const names = data.allStrategies;
    const group = action === 'strategy' ? [value] :
      value === 'all' ? names : names.slice(+value, +value + 6);
    const on = !group.every(s => draft.strategies.includes(s));
    draft.strategies = names.filter(s => group.includes(s) ? on : draft.strategies.includes(s));
  }

  function chooseStrategy(name, scroll = false) {
    strategy = name;
    const expanded = byId('v20Detail').querySelector('details').open;
    byId('v20Detail').outerHTML = detail();
    byId('v20Detail').querySelector('details').open = expanded;
    byId('v20Compare').outerHTML = comparison();
    if (scroll) byId('v20Detail').scrollIntoView({block:'nearest'});
    else byId('v20Strategy').focus({preventScroll:true});
  }

  async function action(key, value) {
    switch (key) {
      case 'view':
        revision++;
        view = value;
        error = '';
        draw(true);
        if (view === 'history') return load();
        return;
      case 'retry': error = ''; return load();
      case 'open': error = ''; return load(value);
      case 'export': return ui().call('exportValidation20', {id:report.id});
      case 'reuse': {
        const p = structuredClone(report.params);
        draft = {...p, pool:p.codes.length ? 'custom' : p.pool, codes:p.codes.join(' ')};
        view = 'settings';
        error = '';
        draw(true);
        ui().toast(p.source === 'journal' ? '已带入原参数，将重读档案和日线' : '已带入原参数和股票范围，使用当前日线与权重重算');
        return;
      }
      case 'reset': draft = defaults(); break;
      case 'stop':
        stopping = true;
        draw();
        try { await ui().call('stopValidation20'); }
        catch (e) { stopping = false; throw e; }
        return;
      case 'source': {
        if (value === draft.source) return;
        const journal = value === 'journal';
        draft.source = value;
        draft.pool = journal ? 'archive' : data.defaults.pool;
        draft.pickedOnly = true;
        draft.start = journal && data.archive.first && data.archive.first < data.last ?
          data.archive.first : data.defaults.start;
        draft.end = data.defaults.end;
        break;
      }
      case 'pickedOnly': draft.pickedOnly = value === 'true'; break;
      case 'group':
      case 'strategy': toggleStrategies(key, value); break;
      case 'folds': draft.folds = Number(value); break;
      case 'fold':
        foldIndex = Number(value);
        strategy = '';
        break;
      case 'series': return chooseStrategy(value, true);
    }
    error = '';
    draw();
  }

  RadarUI.events.onPage('validation20', 'click', e => {
    const el = e.target.closest('#validation20View [data-v20]');
    if (!el) return;
    const token = revision;
    action(el.dataset.v20, el.dataset.value).catch(err => {
      if (token === revision) {error = err.message; draw(true);}
    });
  });

  RadarUI.events.onPage('validation20', 'input', e => {
    if (e.target.matches('#validation20Form [name]')) updateField(e.target);
  });

  RadarUI.events.onPage('validation20', 'change', e => {
    if (e.target.matches('#validation20Form [name]')) {
      updateField(e.target);
      if (e.target.name === 'pool') draw();
    }
    if (e.target.id === 'v20Strategy') chooseStrategy(e.target.value);
  });

  RadarUI.events.onPage('validation20', 'submit', async e => {
    if (e.target.id !== 'validation20Form') return;
    e.preventDefault();
    if (busy) return;
    e.target.querySelectorAll('[name]').forEach(updateField);
    if (!draft.strategies.length) {
      error = '请至少选择一项候选策略';
      return draw(true);
    }
    if (draft.start >= draft.end) {
      error = '结束日期须晚于开始日期，请为训练和验证分别留出至少 2 个交易日。';
      return draw(true);
    }
    const token = ++run;
    revision++;
    busy = true;
    stopping = false;
    progress = error = '';
    const params = {...draft, split:true, codes:draft.pool === 'custom' ? draft.codes : []};
    draw(true);
    try {
      await ui().call('validate20', params);
    } catch (err) {
      if (token !== run) return;
      busy = stopping = false;
      error = err.message;
      draw(true);
    }
  });

  function cursor(plot, i) {
    const key = plot.dataset.chart20, m = selected()[key];
    const index = Math.min(m.line.length - 1, Math.max(0, i));
    const position = 100 * index / (m.line.length - 1);
    const marker = plot.querySelector('i'), tooltip = plot.querySelector('output');
    marker.hidden = tooltip.hidden = false;
    plot.dataset.index = index;
    marker.style.left = position + '%';
    tooltip.style.left = position < 50 ? 'auto' : '5px';
    tooltip.style.right = position < 50 ? '5px' : 'auto';
    tooltip.textContent = `${report.folds[foldIndex][key].dates[index]}\n策略　${pct(m.line[index])}\n沪深 300　${pct(m.benchmarkLine[index])}`;
  }

  RadarUI.events.onPage('validation20', 'pointermove', e => {
    if (!active() || view !== 'report') return;
    const plot = e.target.closest('[data-chart20]');
    if (!plot) return;
    const rect = plot.getBoundingClientRect();
    const steps = selected()[plot.dataset.chart20].line.length - 1;
    cursor(plot, Math.round((e.clientX - rect.left) / rect.width * steps));
  });

  RadarUI.events.onPage('validation20', 'keydown', e => {
    if (!e.target.matches('[data-chart20]') || !['ArrowLeft', 'ArrowRight'].includes(e.key)) return;
    e.preventDefault();
    const i = Number(e.target.dataset.index ?? -1);
    cursor(e.target, i + (e.key === 'ArrowRight' ? 1 : -1));
  });

  for (const event of ['pointerout', 'focusout']) RadarUI.events.onPage('validation20', event, e => {
    if (!e.target.matches('[data-chart20]')) return;
    e.target.querySelector('i').hidden = e.target.querySelector('output').hidden = true;
  });

  RadarUI.Studio.register('validation20', {
    title: '样本外验证', inner: true,
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
