/* StockRadar · A-share price and volume chart. All calculations use the supplied series. */
(() => {
  'use strict';

  const BG = '#121b29', GRID = '#263348', MUTED = '#91a2b9', TEXT = '#dbe6f6';
  const UP = '#ff646e', DOWN = '#22c69b', BLUE = '#438bff', GOLD = '#f3ba63';
  const averages = [[5, GOLD], [10, '#7bacff'], [20, '#c998fa']];
  const clamp = (x, min, max) => Math.max(min, Math.min(max, x));
  const shade = delta => delta > 0 ? UP : delta < 0 ? DOWN : MUTED;
  function percent(price, base) {
    if (!(base > 0)) return '—';
    const pct = +((price - base) * 100 / base).toFixed(2);
    return (pct > 0 ? '+' : '') + pct.toFixed(2) + '%';
  }
  const compact = n => n >= 1e8 ? (n / 1e8).toFixed(2) + '亿'
    : n >= 1e4 ? (n / 1e4).toFixed(2) + '万' : String(Math.round(n));
  const volume = shares => compact(shares / 100) + '手';
  const fixed = (v, digits = 2) => Number.isFinite(v) ? v.toFixed(digits) : '—';

  function weeks(bars) {
    const result = [];
    let monday;
    for (const bar of bars) {
      const date = new Date(bar.date);
      const start = date.getTime() - ((date.getUTCDay() + 6) % 7) * 86400000;
      if (start !== monday) {
        monday = start;
        result.push({ ...bar, first: bar.date });
      } else {
        const w = result[result.length - 1];
        w.high = Math.max(w.high, bar.high);
        w.low = Math.min(w.low, bar.low);
        w.close = bar.close;
        w.date = bar.date;
        w.volume += bar.volume;
        w.amount = w.amount != null && bar.amount != null ? w.amount + bar.amount : null;
        w.marked ||= bar.marked;
      }
    }
    return result;
  }

  // Keep both sessions on a fixed time axis even if some quotes are missing.
  function minutes(ticks) {
    const rows = [];
    let shares = 0, total = 0;
    for (const tick of ticks) {
      const [h, m] = String(tick.time).split(':').map(Number);
      const t = 60 * h + m;
      if (!(tick.price > 0) || !Number.isInteger(t) || t < 570 || t > 900 || (t > 690 && t < 780)) continue;
      const v = Math.max(0, +tick.volume || 0);
      shares += v;
      total += v * tick.price;
      rows.push({
        date: tick.time.slice(0, 5), slot: t <= 690 ? t - 570 : t - 659,
        close: +tick.price, volume: v, avg: tick.avg > 0 ? +tick.avg : shares ? total / shares : null
      });
    }
    return rows;
  }

  // Calculate over all available history, so panning never changes an indicator.
  function indicators(rows, previous) {
    let fast, slow, signal = 0;
    const sums = {5: 0, 10: 0, 20: 0};
    rows.forEach((r, i) => {
      r.slot ??= i;
      r.prev = i ? rows[i - 1].close : previous;
      fast = i ? fast + 2 * (r.close - fast) / 13 : r.close;
      slow = i ? slow + 2 * (r.close - slow) / 27 : r.close;
      r.dif = fast - slow;
      signal += (r.dif - signal) / 5;
      r.dea = signal;
      r.macd = 2 * (r.dif - signal);
      for (const [n] of averages) {
        sums[n] += r.close - (i >= n ? rows[i - n].close : 0);
        if (i >= n - 1) r[n] = sums[n] / n;
      }
    });
    return rows;
  }

  const template = `
    <style>
      .sr-chart { width:100%;height:100%;min-height:0;display:flex;flex-direction:column;
        background:#121b29;color:#91a2b9;overflow:hidden;user-select:none;font:12px Arial,"Noto Sans CJK SC",sans-serif }
      .sr-chart .sct-nav { flex:none;display:flex;align-items:center;gap:12px;padding:7px 12px;
        border-bottom:1px solid #263348;white-space:nowrap }
      .sr-chart .sct-group { display:flex;gap:2px;align-items:center }
      .sr-chart .sct-toggle { border-left:1px solid #2b3b51;padding-left:12px }
      .sr-chart .sct-scale { margin-left:auto }
      .sr-chart button { background:transparent;border:0;padding:0 8px;box-shadow:none;margin:0;
        display:flex;align-items:center;justify-content:center;cursor:pointer;color:#91a2b9;
        height:26px;min-width:24px;width:auto;gap:5px;border-radius:5px;font:inherit }
      .sr-chart button:enabled:hover { background:#21314a;color:#e2edff }
      .sr-chart button:focus-visible,.sr-chart canvas:focus-visible { outline:1px solid #438bff;outline-offset:-1px }
      .sr-chart button[aria-pressed=true] { color:#8fbaff;background:#20395d }
      .sr-chart .sct-toggle button[aria-pressed=true] { color:#dbe6f6;background:#1c2a3e }
      .sr-chart .sct-toggle button[aria-pressed=true]::before { content:"";width:6px;height:6px;border-radius:50%;background:var(--dot,#438bff) }
      .sr-chart button:disabled { cursor:default;opacity:.4 }
      .sr-chart button[hidden] { display:none }
      .sr-chart .sct-scale button { padding:0 4px }
      .sr-chart .sct-scale svg { width:15px;height:15px;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round }
      .sr-chart canvas { display:block;width:100%;flex:1 1 0;height:0;min-height:0;touch-action:none;cursor:crosshair }
      .sr-chart.sct-sm .sct-nav { padding:5px 7px;gap:6px }
      .sr-chart.sct-sm .sct-toggle { padding-left:6px }
      .sr-chart.sct-sm button { padding:0 5px;gap:3px;font-size:11px }
      .sr-chart.sct-xs .sct-scale { display:none }
    </style>
    <div class="sct-nav">
      <div class="sct-group" role="group" aria-label="周期">
        <button type="button" data-sr-chart="minute">分时</button>
        <button type="button" data-sr-chart="day">日K</button>
        <button type="button" data-sr-chart="week">周K</button>
      </div>
      <div class="sct-group sct-toggle" role="group" aria-label="技术指标">
        ${averages.map(([n, c]) => `<button type="button" data-sr-chart="${n}" style="--dot:${c}" title="${n} 周期移动平均线">MA${n}</button>`).join('')}
        <button type="button" data-sr-chart="avg" style="--dot:${GOLD}" title="以每分钟价格和成交量估算的加权均价">均价</button>
        <button type="button" data-sr-chart="macd" title="MACD (12, 26, 9)">MACD</button>
      </div>
      <div class="sct-group sct-scale">
        <button type="button" data-sr-chart="minus" title="缩小 (−)" aria-label="缩小"><svg viewBox="0 0 16 16"><path d="M3 8h10"/></svg></button>
        <button type="button" data-sr-chart="plus" title="放大 (+)" aria-label="放大"><svg viewBox="0 0 16 16"><path d="M3 8h10M8 3v10"/></svg></button>
        <button type="button" data-sr-chart="reset" title="恢复默认范围 (双击图表)" aria-label="恢复默认范围"><svg viewBox="0 0 16 16"><path d="M2 2v5h5M2.6 6A5.6 5.6 0 1 1 3 11"/></svg></button>
      </div>
    </div>
    <canvas tabindex="0" aria-label="行情图，滚轮缩放，左右拖动平移，双击复位"></canvas>`;

  window.renderChart = function renderChart(container, { bars = [], intraday = [], prev, cost, markers = [] } = {}) {
    const marks = new Set(markers);
    const day = (bars || []).filter(r => r && r.date && [r.open, r.close, r.high, r.low].every(n => +n > 0))
      .map(r => ({date: r.date, open: +r.open, high: +r.high, low: +r.low, close: +r.close,
        volume: Math.max(0, +r.volume || 0), amount: r.amount > 0 ? +r.amount : null, marked: marks.has(r.date)}));
    const data = {week: indicators(weeks(day)), day: indicators(day), minute: indicators(minutes(intraday || []), +prev)};
    const root = document.createElement('div');
    root.className = 'sr-chart';
    root.innerHTML = template;
    container.replaceChildren(root);
    const canvas = root.querySelector('canvas'), ctx = canvas.getContext('2d');
    const controls = Object.fromEntries(Array.from(root.querySelectorAll('button'), b => [b.dataset.srChart, b]));
    const toggles = {5: true, 10: true, 20: true, avg: true, macd: false};
    const ranges = {};
    let mode = !day.length && data.minute.length ? 'minute' : 'day';
    let width = 0, height = 0, frame, drag, pointer, plot, closed = false;

    function reset() {
      const total = mode === 'minute' ? 242 : data[mode].length;
      const count = mode === 'minute' ? total : Math.min(total, Math.max(32, Math.round((width - 70) / 8)));
      ranges[mode] = {total, count, first: total - count};
    }
    function refresh() {
      if (!frame && !closed) frame = requestAnimationFrame(draw);
    }
    function resize() {
      root.classList.toggle('sct-sm', root.clientWidth < 540);
      root.classList.toggle('sct-xs', root.clientWidth < 415);
      width = canvas.clientWidth;
      height = canvas.clientHeight;
      const dpr = window.devicePixelRatio || 1;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      if (width && !ranges[mode]) reset();
      pointer = null;
      refresh();
    }
    function zoom(factor, anchor = 1) {
      const range = ranges[mode];
      if (!range || !range.total) return;
      const count = clamp(Math.round(range.count * factor), Math.min(10, range.total), range.total);
      const first = Math.round(range.first + anchor * (range.count - count));
      range.count = count;
      pan(first);
    }
    function pan(first) {
      const range = ranges[mode];
      let end = range.total - range.count;
      if (mode === 'minute' && data.minute.length) {
        // Keep a live session in view when zooming before the afternoon close.
        const latest = data.minute[data.minute.length - 1].slot;
        end = Math.max(0, Math.min(end, latest - Math.floor(range.count / 3)));
      }
      range.first = clamp(first, 0, end);
      refresh();
    }

    function line(x1, y1, x2, y2, color, dash = []) {
      ctx.strokeStyle = color;
      ctx.setLineDash(dash);
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
      ctx.setLineDash([]);
    }
    function label(str, x, y, color = MUTED, align = 'left', size = 11) {
      ctx.font = size + 'px Arial,"Noto Sans CJK SC",sans-serif';
      ctx.textAlign = align;
      ctx.textBaseline = 'middle';
      ctx.fillStyle = color;
      ctx.fillText(str, x, y);
      return ctx.measureText(str).width;
    }
    function badge(str, x, y, w, bg, color) {
      ctx.fillStyle = bg;
      ctx.fillRect(x, y - 9, w, 18);
      label(str, x + w / 2, y + 0.5, color, 'center');
    }
    function curve(rows, x, y, key, color, fillBottom) {
      ctx.beginPath();
      let first, last;
      for (const row of rows) {
        if (!Number.isFinite(row[key])) continue;
        last = x(row);
        if (first === undefined) {
          first = last;
          ctx.moveTo(last, y(row[key]));
        } else ctx.lineTo(last, y(row[key]));
      }
      if (first === undefined) return;
      ctx.lineWidth = 1.35;
      ctx.strokeStyle = color;
      ctx.stroke();
      ctx.lineWidth = 1;
      if (fillBottom) {
        ctx.lineTo(last, fillBottom);
        ctx.lineTo(first, fillBottom);
        const gradient = ctx.createLinearGradient(0, 0, 0, fillBottom);
        gradient.addColorStop(0, 'rgba(67,139,255,.32)');
        gradient.addColorStop(1, 'rgba(67,139,255,.015)');
        ctx.fillStyle = gradient;
        ctx.fill();
      }
    }

    // A following adjustment may remount the chart before the next frame.
    // Expose the selection immediately, even if the canvas is hidden or busy.
    function syncControls() {
      const minute = mode === 'minute';
      for (const [key, button] of Object.entries(controls)) {
        if (key in data) button.setAttribute('aria-pressed', mode === key);
        if (key in toggles) button.setAttribute('aria-pressed', toggles[key]);
        if (key === 'avg') button.hidden = !minute;
        if (+key) button.hidden = minute;
      }
    }

    function draw() {
      frame = 0;
      if (closed || !width || !height) return;
      const {first, count, total} = ranges[mode];
      const minute = mode === 'minute';
      controls.minus.disabled = count === total || !data[mode].length;
      controls.plus.disabled = count <= 10 || !data[mode].length;
      controls.reset.disabled = !data[mode].length;
      ctx.fillStyle = BG;
      ctx.fillRect(0, 0, width, height);
      const left = minute ? 58 : 14, right = width - 62;
      const top = 30, bottom = height - 26;
      const macH = toggles.macd ? Math.round((bottom - top) * 0.23) : 0;
      const volH = Math.round((bottom - top) * (macH ? 0.215 : 0.255));
      const volBottom = bottom - macH, priceBottom = volBottom - volH;
      if (right <= left || priceBottom <= top) return;
      const step = (right - left) / Math.max(count, 1);
      plot = {left, right, step};
      const center = slot => left + (slot - first + .5) * step;
      const x = r => center(r.slot);
      const rows = minute ? data.minute.filter(r => r.slot >= first && r.slot < first + count)
        : data[mode].slice(first, first + count);
      if (!rows.length) {
        const missing = minute ? '暂无分时数据' : '暂无历史行情';
        label(data[mode].length ? '该时段暂无成交，双击复位' : missing, width/2, height/2, MUTED, 'center', 13);
        return;
      }

      const last = rows[rows.length - 1];
      const hover = pointer && pointer.x >= left && pointer.x <= Math.min(right, x(last) + step / 2)
        && pointer.y >= top && pointer.y <= bottom;
      const current = hover ? rows.reduce((a,b) => Math.abs(x(a)-pointer.x) < Math.abs(x(b)-pointer.x) ? a : b) : last;
      const dateWidth = minute ? 54 : 80;
      const dateX = clamp(x(current) - dateWidth / 2, 2, width - dateWidth - 2);
      const digits = rows.some(r => Math.abs(r.close * 100 - Math.round(r.close * 100)) > 1e-5) ? 3 : 2;
      const price = v => fixed(v, digits);
      const enabled = minute ? (toggles.avg ? [['avg', GOLD]] : []) : averages.filter(([n]) => toggles[n]);
      let min = Infinity, max = -Infinity, maxVol = 1, maxMac = 1e-8;
      for (const r of rows) {
        min = Math.min(min, r.low ?? r.close);
        max = Math.max(max, r.high ?? r.close);
        maxVol = Math.max(maxVol, r.volume);
        maxMac = Math.max(maxMac, Math.abs(r.dif), Math.abs(r.dea), Math.abs(r.macd));
        for (const [key] of enabled) {
          if (!Number.isFinite(r[key])) continue;
          min = Math.min(min, r[key]);
          max = Math.max(max, r[key]);
        }
      }
      const base = minute && prev > 0 ? +prev : 0;
      if (base) {
        const range = Math.max(max - base, base - min, base * .003, 2 * 10 ** -digits) * 1.08;
        max = base + range;
        min = base - range;
      } else {
        const padding = Math.max((max - min) * .115, max * .003, 2 * 10 ** -digits);
        max += padding;
        min -= padding;
      }
      const py = v => top + (max - v) * (priceBottom - top) / (max - min);
      const vy = v => volBottom - v / maxVol * Math.max(1, volH - 23);
      const my = v => bottom - (macH - 20) / 2 * (1 + v / maxMac);
      const up = (r) => shade(r.close - (r.open ?? r.prev ?? r.close));
      const body = Math.max(1, Math.min(21, step * .67));
      const tagY = clamp(py(last.close), top + 2, priceBottom - 2);
      const divisions = priceBottom - top > 255 ? 6 : 4;
      for (let i = 0; i <= divisions; i++) {
        const v = base && i === divisions/2 ? base : max - (max - min) * i / divisions;
        const y = Math.round(py(v)) + .5;
        line(left, y, right, y, GRID);
        if (Math.abs(y - tagY) > 15 && (!hover || Math.abs(y - pointer.y) > 15))
          label(price(v), width - 10, y, base ? shade(v-base) : MUTED, 'right');
        if (base) label(percent(v, base), 8, y, shade(v-base));
      }
      line(left, volBottom + .5, right, volBottom + .5, GRID);
      if (macH) line(left, bottom + .5, right, bottom + .5, GRID);
      const ticks = minute && count === 242 ? [0,60,120,181,241] : null;
      const tickCount = ticks ? ticks.length : Math.min(count, Math.max(2, Math.floor((right-left)/98)));
      for (let i = 0; i < tickCount; i++) {
        const slot = ticks ? ticks[i] : first + Math.round((count - 1) * i / Math.max(1, tickCount - 1));
        const px = Math.round(center(slot)) + .5;
        const t = slot <= 120 ? slot + 570 : slot + 659;
        const time = String(Math.floor(t / 60)).padStart(2,'0') + ':' + String(t % 60).padStart(2, '0');
        const str = minute ? (ticks && i === 2 && width > 510 ? '11:30 / 13:00' : time) : data[mode][slot].date;
        line(px, top, px, bottom, GRID);
        const tx = clamp(px, 38, width - 38);
        if (!hover || Math.abs(tx - dateX - dateWidth/2) > dateWidth/2 + ctx.measureText(str).width/2 + 4)
          label(str, tx, bottom + 14, MUTED, 'center');
      }
      if (base) line(left, py(base), right, py(base), '#63758d', [5, 4]);

      if (minute) {
        curve(rows, x, py, 'close', BLUE, priceBottom);
        ctx.fillStyle = BLUE;
        ctx.beginPath();
        ctx.arc(x(last), py(last.close), 2.7, 0, Math.PI * 2);
        ctx.fill();
      }
      for (const row of rows) {
        const px = x(row), color = up(row);
        if (!minute) {
          const y = py(Math.max(row.open, row.close));
          const h = Math.max(1, Math.abs(py(row.open) - py(row.close)));
          const stem = Math.floor(px) + .5;
          line(stem, py(row.high), stem, py(row.low), color);
          ctx.fillStyle = color;
          ctx.fillRect(px - body / 2, y, body, h);
          if (row.close > row.open && body > 3 && h > 3) {
            ctx.fillStyle = BG;
            ctx.fillRect(px - body / 2 + 1, y + 1, body - 2, h - 2);
          }
        }
        ctx.fillStyle = color;
        ctx.globalAlpha = .8;
        ctx.fillRect(px - body / 2, vy(row.volume), body, volBottom - vy(row.volume));
        ctx.globalAlpha = 1;
        if (macH) {
          ctx.fillStyle = shade(row.macd);
          const w = Math.min(3, body);
          ctx.fillRect(px - w/2, my(0), w, my(row.macd) - my(0));
        }
      }
      for (const [key, color] of enabled) curve(rows, x, py, key, color);
      if (macH) {
        line(left, my(0), right, my(0), '#3c4d66');
        curve(rows, x, my, 'dif', GOLD);
        curve(rows, x, my, 'dea', '#86b3ff');
        if (!hover || Math.abs(pointer.y - my(0)) > 15) label('0', width - 10, my(0), MUTED, 'right');
        let mx = 13;
        for (const [key, color] of [['macd', shade(current.macd)], ['dif', GOLD], ['dea', '#86b3ff']]) {
          mx += label(key.toUpperCase() + '  ' + fixed(current[key], 3), mx, volBottom + 12, color) + 16;
        }
      }
      let lx = 13;
      if (minute) {
        lx += label('分时  ' + price(current.close), lx, 14, '#70a8ff', 'left', 12) + 17;
        if (base) lx += label('昨收  ' + price(base), lx, 14, MUTED, 'left', 12) + 17;
      }
      for (const [key, color] of enabled) {
        const title = key === 'avg' ? '均价' : 'MA' + key;
        lx += label(title + '  ' + price(current[key]), lx, 14, color, 'left', 12) + 17;
      }
      if (rows.some(r => r.marked) && width - lx > 85)
        label('◆  推荐记录', width - 13, 14, '#7bacff', 'right');
      label('成交量  ' + volume(current.volume), 13, priceBottom + 14, TEXT);
      if (!hover || Math.abs(pointer.y - priceBottom - 16) > 15)
        label(volume(maxVol), width - 10, priceBottom + 16, MUTED, 'right');
      const lastColor = base ? shade(last.close - base) : last.prev > 0 ? shade(last.close - last.prev) : up(last);
      line(left, py(last.close), right, py(last.close), lastColor + '88', [3, 4]);
      if (!hover || Math.abs(pointer.y - tagY) > 18)
        badge(price(last.close), right + 2, tagY, width - right - 5, lastColor, '#0d1420');
      if (cost > 0 && Number.isFinite(+cost)) {
        const y = py(+cost);
        const outside = y < top ? '↑ ' : y > priceBottom ? '↓ ' : '';
        if (!outside) line(left, y, right, y, GOLD + 'ba', [6, 4]);
        const tagWidth = outside ? 92 : 79;
        const costY = clamp(y, top + 10, priceBottom - 10);
        const overlaps = (start) => rows.some(row => x(row) >= start && x(row) <= start + tagWidth
          && py(row.high ?? row.close) < costY + 10 && py(row.low ?? row.close) > costY - 10);
        const tagX = overlaps(left) && !overlaps(right - tagWidth) ? right - tagWidth : left;
        badge(outside + '成本 ' + price(+cost), tagX, costY, tagWidth, '#392f25', GOLD);
      }
      for (const row of rows) {
        if (!row.marked) continue;
        const px = x(row), y = Math.min(py(row.low) + 10, priceBottom - 6);
        ctx.fillStyle = BLUE;
        ctx.strokeStyle = '#aacbff';
        ctx.beginPath();
        ctx.moveTo(px, y - 4);
        ctx.lineTo(px + 4, y);
        ctx.lineTo(px, y + 4);
        ctx.lineTo(px - 4, y);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      }

      if (!hover) return;
      const px = x(current), y = pointer.y;
      line(px, top, px, bottom, '#8192ab', [4,3]);
      line(left, y, right, y, '#8192ab', [4,3]);
      badge(current.date, dateX, bottom + 14, dateWidth, '#385478', '#ffffff');
      const axis = y <= priceBottom ? price(max - (y-top) * (max-min) / (priceBottom-top))
        : y < volBottom ? volume(maxVol * (volBottom-y) / Math.max(1, volH-23))
        : fixed((2*(bottom-y) / Math.max(1, macH-20)-1)*maxMac, 3);
      badge(axis, right, y, width-right, '#385478', '#ffffff');
      const comparison = minute ? base : current.prev;
      const delta = comparison ? current.close - comparison : 0;
      const details = minute
        ? [['价格', price(current.close), shade(delta)], ['均价', price(current.avg), GOLD]]
        : [['开盘', price(current.open), shade(current.open-current.prev)],
           ['最高', price(current.high), shade(current.high-current.prev)],
           ['最低', price(current.low), shade(current.low-current.prev)],
           ['收盘', price(current.close), shade(delta)]];
      details.push(['涨跌幅', percent(current.close, comparison), shade(delta)], ['成交量', volume(current.volume)]);
      if (current.amount != null) details.push(['成交额', compact(current.amount) + '元']);
      const boxW = 158, bx = px > (left+right)/2 ? left+10 : right-boxW-10, by = top+6;
      const boxH = 33 + details.length * 19;
      ctx.fillStyle = 'rgba(15,25,40,.97)';
      ctx.fillRect(bx, by, boxW, boxH);
      ctx.strokeStyle = '#425672';
      ctx.strokeRect(bx+.5, by+.5, boxW, boxH);
      const header = current.first ? current.first.slice(5) + ' 至 ' + current.date : current.date;
      label((current.marked ? '◆ ' : '') + header, bx + 10, by + 14, current.marked ? '#88b8ff' : TEXT, 'left', 12);
      details.forEach(([name,value,color], i) => {
        label(name, bx + 10, by + 34 + i * 19);
        label(value, bx + boxW - 10, by + 34 + i * 19, color || TEXT, 'right', 12);
      });
    }

    root.addEventListener('click', e => {
      const key = e.target.closest('button')?.dataset.srChart;
      if (!key) return;
      pointer = null;
      if (key in data) {
        mode = key;
        if (!ranges[mode]) reset();
      } else if (key in toggles) toggles[key] = !toggles[key];
      else if (key === 'reset') reset();
      else zoom(key === 'plus' ? .8 : 1.25);
      if (key in data || key in toggles) syncControls();
      refresh();
    });
    canvas.addEventListener('wheel', e => {
      if (!plot || !e.deltaY || !data[mode].length) return;
      e.preventDefault();
      zoom(e.deltaY < 0 ? .8 : 1.25, clamp((e.offsetX - plot.left) / (plot.right - plot.left), 0, 1));
    }, {passive:false});
    canvas.addEventListener('pointerdown', e => {
      if (e.button !== 0 || !plot || !ranges[mode]) return;
      canvas.setPointerCapture(e.pointerId);
      drag = {x:e.clientX, first:ranges[mode].first, id:e.pointerId};
      canvas.style.cursor = 'grabbing';
    });
    canvas.addEventListener('pointermove', e => {
      if (drag && drag.id === e.pointerId && plot) {
        pan(drag.first + Math.round((drag.x - e.clientX) / plot.step));
        pointer = null;
      } else pointer = {x:e.offsetX, y:e.offsetY};
      refresh();
    });
    canvas.addEventListener('lostpointercapture', () => {
      drag = null;
      canvas.style.cursor = 'crosshair';
      refresh();
    });
    canvas.addEventListener('pointerleave', () => {
      pointer = null;
      refresh();
    });
    canvas.addEventListener('dblclick', () => {
      pointer = null;
      reset();
      refresh();
    });
    canvas.addEventListener('keydown', e => {
      const range = ranges[mode];
      if (!range) return;
      if (e.key === 'ArrowLeft') pan(range.first - 1);
      else if (e.key === 'ArrowRight') pan(range.first + 1);
      else if (e.key === 'Home') pan(0);
      else if (e.key === 'End') pan(range.total - range.count);
      else if (e.key === '+' || e.key === '=') zoom(.8);
      else if (e.key === '-') zoom(1.25);
      else if (e.key === '0') reset();
      else return;
      pointer = null;
      e.preventDefault();
      refresh();
    });

    syncControls();
    const observer = new ResizeObserver(resize);
    observer.observe(root);
    window.addEventListener('resize', resize);
    resize();
    return () => {
      closed = true;
      observer.disconnect();
      window.removeEventListener('resize', resize);
      cancelAnimationFrame(frame);
      root.remove();
    };
  };
})();
