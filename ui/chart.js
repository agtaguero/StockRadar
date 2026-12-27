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

  // One retained price canvas and one transparent, non-interactive cursor canvas.
  // Never read pixels back from the GPU. An interaction can invalidate either the
  // viewport or just its readout. Multiple input events share one frame.
  function surface(canvas, paint, resize) {
    const front = document.createElement('canvas');
    front.setAttribute('aria-hidden', 'true');
    front.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;pointer-events:none';
    canvas.after(front);
    const base = canvas.getContext('2d'), cursor = front.getContext('2d');
    let frame = null, closed = false, dirty = true, width, height, scale;
    let bounds, density, mouse;
    // Reading offsetX after a quote change can synchronously lay out the entire
    // page. Measure once per gesture, and invalidate on scroll/resize/DPI change.
    function forget() { bounds = mouse = null; }
    function point(e) {
      bounds ??= canvas.getBoundingClientRect();
      let {clientX, clientY} = e;
      // Chromium keeps fractional pointer coordinates but truncates wheel
      // coordinates. At e.g. 125% scale this could change the selected bar.
      if (e.type === 'wheel' && mouse) {
        if (Math.trunc(mouse.clientX) === clientX) clientX = mouse.clientX;
        if (Math.trunc(mouse.clientY) === clientY) clientY = mouse.clientY;
      } else if (e.type === 'pointermove') mouse = {clientX, clientY};
      return {
        x:(clientX-bounds.left)*width/(bounds.width || 1),
        y:(clientY-bounds.top)*height/(bounds.height || 1)
      };
    }
    // A live quote can arrive while a pointer is captured. Allow the owning
    // view to finish this gesture before replacing the chart.
    function capture(e, start, cancel) {
      const id = e.pointerId;
      canvas.setPointerCapture(id);
      canvas.style.cursor = 'grabbing';
      // A task switch can steal capture before a canvas receives keyboard focus.
      window.addEventListener('blur', cancel);
      let finish;
      const ended = new Promise(resolve => { finish = resolve; });
      return {...start, id, ended, release() {
        window.removeEventListener('blur', cancel);
        if (canvas.hasPointerCapture(id)) canvas.releasePointerCapture(id);
        canvas.style.cursor = '';
        finish();
      }};
    }
    canvas.addEventListener('pointerenter', forget);
    canvas.addEventListener('pointerdown', forget);
    window.addEventListener('scroll', forget, true);
    window.addEventListener('resize', resize);
    function render() {
      frame = null;
      if (closed || !canvas.isConnected || !width || !height) return;
      const full = dirty;
      dirty = false;
      if (full) clear();
      paint(full);
    }
    function refresh(full = false) {
      if (closed) return;
      dirty ||= full;
      frame ??= requestAnimationFrame(render);
    }
    function fit(w, h) {
      forget();
      const dpr = window.devicePixelRatio || 1;
      // The plot may occupy a fractional CSS pixel at 125% or 150%. Align both
      // edges on physical pixels, then display that exact backing store at 1:1.
      // Sizing the canvases from their wrapper keeps them responsive without
      // feeding rounded bitmap dimensions back into the layout.
      const rect = canvas.parentElement.getBoundingClientRect();
      const pw = Math.round(rect.right*dpr) - Math.round(rect.left*dpr);
      const ph = Math.round(rect.bottom*dpr) - Math.round(rect.top*dpr);
      if (width === w && height === h && dpr === scale && canvas.width === pw && canvas.height === ph)
        return false;
      if (scale !== dpr) {
        density?.removeEventListener('change', resize);
        density = matchMedia('(resolution: ' + dpr + 'dppx)');
        density.addEventListener('change', resize);
      }
      width = w; height = h; scale = dpr;
      canvas.style.willChange = dpr === 1 ? 'auto' : 'transform';
      for (const ctx of [base, cursor]) {
        ctx.canvas.width = pw;
        ctx.canvas.height = ph;
        ctx.canvas.style.width = pw/dpr + 'px';
        ctx.canvas.style.height = ph/dpr + 'px';
        if (w && h) ctx.setTransform(pw/w, 0, 0, ph/h, 0, 0);
      }
      dirty = true;
      return true;
    }
    function clear() {
      cursor.clearRect(0, 0, width + 1, height + 1);
    }
    function dispose() {
      closed = true;
      cancelAnimationFrame(frame);
      density?.removeEventListener('change', resize);
      window.removeEventListener('resize', resize);
      window.removeEventListener('scroll', forget, true);
      canvas.removeEventListener('pointerenter', forget);
      canvas.removeEventListener('pointerdown', forget);
      front.remove();
    }
    return {base, cursor, point, capture, refresh, fit, clear, dispose};
  }

  // Keep sub-candle wheel input until it changes the visible range. Trackpads
  // send many small pixel deltas, while mice also report lines or pages.
  function wheelZoom() {
    let exact;
    return {
      reset() { exact = undefined; },
      size(e, count, min, max, factor) {
        const unit = e.deltaMode === 1 ? 1/3 : e.deltaMode === 2 ? 1 : 1/100;
        const turns = clamp(e.deltaY * unit, -3, 3);
        exact = clamp((exact ?? count) * factor ** -turns, min, max);
        return Math.round(exact);
      }
    };
  }
  function slotAt(anchor, count) {
    return clamp(Math.floor(anchor * count), 0, count - 1);
  }
  function anchoredStart(start, count, next, anchor) {
    return start + slotAt(anchor, count) - slotAt(anchor, next);
  }
  // Replacing a child on each tick invalidates styles across the table behind
  // the chart. Update the same text node, leaving its surrounding layout intact.
  function textSlot(element) {
    const text = element.appendChild(document.createTextNode(''));
    return value => {
      if (text.data !== value) text.data = value;
    };
  }
  RadarUI.StockRadarPlot = {surface, wheelZoom, anchoredStart, slotAt, textSlot};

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
      .sct-plot { position:relative;flex:1 1 0;min-height:0;contain:layout paint }
      .sr-chart canvas { display:block;width:100%;height:100%;touch-action:none;cursor:crosshair }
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
    <div class="sct-plot"><canvas tabindex="0" aria-label="行情图，滚轮缩放，左右拖动平移，双击复位"></canvas></div>`;

  RadarUI.renderChart = function renderChart(container, { bars = [], intraday = [], prev, cost, markers = [] } = {}, saved) {
    const marks = new Set(markers);
    const day = (bars || []).filter(r => r && r.date && [r.open, r.close, r.high, r.low].every(n => +n > 0))
      .map(r => ({date: r.date, open: +r.open, high: +r.high, low: +r.low, close: +r.close,
        volume: Math.max(0, +r.volume || 0), amount: r.amount > 0 ? +r.amount : null, marked: marks.has(r.date)}));
    const data = {week: indicators(weeks(day)), day: indicators(day), minute: indicators(minutes(intraday || []), +prev)};
    const root = document.createElement('div');
    root.className = 'sr-chart';
    root.innerHTML = template;
    container.replaceChildren(root);
    const canvas = root.querySelector('canvas'), layer = surface(canvas, draw, resize);
    const {refresh} = layer, wheel = wheelZoom();
    let ctx = layer.base;
    const controls = Object.fromEntries(Array.from(root.querySelectorAll('button'), b => [b.dataset.srChart, b]));
    const toggles = {5: true, 10: true, 20: true, avg: true, macd: false};
    const ranges = {};
    let mode = !day.length && data.minute.length ? 'minute' : 'day';
    let width = 0, height = 0, drag, pointer, plot, readout;
    if (saved) {
      Object.assign(toggles, saved.toggles);
      mode = saved.mode;
      for (const [key, view] of Object.entries(saved.ranges)) {
        const total = key === 'minute' ? 242 : data[key].length;
        if (!view.count || !total) continue;
        const count = Math.min(total, view.count);
        const start = key === 'minute' ? view.first :
          view.latest ? total-count : data[key].findIndex(row => row.date >= view.date);
        ranges[key] = {total, count, first:clamp(start < 0 ? total-count : start, 0, total-count)};
      }
    }

    function reset() {
      wheel.reset();
      const total = mode === 'minute' ? 242 : data[mode].length;
      const count = mode === 'minute' ? total : Math.min(total, Math.max(32, Math.round((width - 70) / 8)));
      ranges[mode] = {total, count, first: total - count};
    }
    function resize() {
      const outer = root.clientWidth;
      root.classList.toggle('sct-sm', outer < 540);
      root.classList.toggle('sct-xs', outer < 415);
      width = canvas.parentElement.clientWidth;
      height = canvas.parentElement.clientHeight;
      if (!layer.fit(width, height)) return;
      if (width && !ranges[mode]) reset();
      pointer = null;
      stopDrag();
      refresh(true);
    }
    function zoom(factor, anchor = 1, event) {
      const range = ranges[mode];
      if (!range || !range.total) return;
      const min = Math.min(10, range.total);
      if (!event) wheel.reset();
      const count = event ? wheel.size(event, range.count, min, range.total, factor)
        : clamp(Math.round(range.count * factor), min, range.total);
      if (count === range.count) return;
      const first = anchoredStart(range.first, range.count, count, anchor);
      range.count = count;
      pan(first);
      refresh(true);
    }
    function pan(first) {
      const range = ranges[mode];
      let end = range.total - range.count;
      if (mode === 'minute' && data.minute.length) {
        // Keep a live session in view when zooming before the afternoon close.
        const latest = data.minute[data.minute.length - 1].slot;
        end = Math.max(0, Math.min(end, latest - Math.floor(range.count / 3)));
      }
      const next = clamp(first, 0, end);
      if (range.first === next) return;
      range.first = next;
      refresh(true);
    }

    function line(x1, y1, x2, y2, color, dash) {
      ctx.strokeStyle = color;
      if (dash) ctx.setLineDash(dash);
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
      if (dash) ctx.setLineDash([]);
    }
    function label(str, x, y, color = MUTED, align = 'left', size = 11) {
      ctx.font = size + 'px Arial,"Noto Sans CJK SC",sans-serif';
      ctx.textAlign = align;
      ctx.textBaseline = 'middle';
      ctx.fillStyle = color;
      ctx.fillText(str, x, y);
    }
    function legend(...args) {
      label(...args);
      return ctx.measureText(args[0]).width;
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

    function draw(full) {
      if (full) {
        ctx = layer.base;
        plot = null;
        readout = drawSeries();
      }
      ctx = layer.cursor;
      readout?.();
    }

    function drawSeries() {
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
      plot = {left, right};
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
      const priceTicks = [], dateTicks = [];
      const divisions = priceBottom - top > 255 ? 6 : 4;
      for (let i = 0; i <= divisions; i++) {
        const v = base && i === divisions/2 ? base : max - (max - min) * i / divisions;
        const y = Math.round(py(v)) + .5;
        line(left, y, right, y, GRID);
        if (Math.abs(y - tagY) > 15)
          priceTicks.push([price(v), y, base ? shade(v-base) : MUTED]);
        if (base) label(percent(v, base), 8, y, shade(v-base));
      }
      line(left, volBottom + .5, right, volBottom + .5, GRID);
      if (macH) line(left, bottom + .5, right, bottom + .5, GRID);
      const ticks = minute && count === 242 ? [0,60,120,181,241] : null;
      const tickCount = ticks ? ticks.length : Math.min(count, Math.max(2, Math.floor((right-left)/98)));
      ctx.font = '11px Arial,"Noto Sans CJK SC",sans-serif';
      for (let i = 0; i < tickCount; i++) {
        const slot = ticks ? ticks[i] : first + Math.round((count - 1) * i / Math.max(1, tickCount - 1));
        const px = Math.round(center(slot)) + .5;
        const t = slot <= 120 ? slot + 570 : slot + 659;
        const time = String(Math.floor(t / 60)).padStart(2,'0') + ':' + String(t % 60).padStart(2, '0');
        const str = minute ? (ticks && i === 2 && width > 510 ? '11:30 / 13:00' : time) : data[mode][slot].date;
        line(px, top, px, bottom, GRID);
        const tx = clamp(px, 38, width - 38);
        dateTicks.push([str, tx, ctx.measureText(str).width/2]);
      }
      if (base) line(left, py(base), right, py(base), '#63758d', [5, 4]);

      if (minute) {
        curve(rows, x, py, 'close', BLUE, priceBottom);
        ctx.fillStyle = BLUE;
        ctx.beginPath();
        ctx.arc(x(last), py(last.close), 2.7, 0, Math.PI * 2);
        ctx.fill();
      }
      // A candle narrower than two physical pixels has no separate wick
      // and body. Draw every high-low range (including flat days) in order
      // on the device grid. Keep the original slots and full precision for
      // curves, hit testing, markers and the readout.
      const density = canvas.width / width;
      const narrow = !minute && step * density < 2;
      const dx = narrow ? 1 / density : body, dy = height / canvas.height;
      const leftOf = narrow ? r => Math.floor(x(r) * density) * dx : r => x(r) - dx / 2;

      // Draw the three disjoint bands in separate passes. Changing composite
      // state per bar is expensive on software-rendered high-DPI displays.
      ctx.globalAlpha = .8;
      for (const row of rows) {
        const by = vy(row.volume);
        ctx.fillStyle = up(row);
        ctx.fillRect(leftOf(row), by, dx, volBottom - by);
      }
      ctx.globalAlpha = 1;
      if (!minute) {
        for (const row of rows) {
          const high = py(row.high), low = py(row.low);
          ctx.fillStyle = up(row);
          if (narrow) {
            ctx.fillRect(leftOf(row), high, dx, Math.max(dy, low - high));
            continue;
          }
          const px = x(row), open = py(row.open), close = py(row.close);
          const y = Math.min(open, close), h = Math.max(1, Math.abs(open - close));
          ctx.fillRect(Math.floor(px), high, 1, low - high);
          ctx.fillRect(px - body / 2, y, body, h);
          if (row.close > row.open && body > 3 && h > 3) {
            ctx.fillStyle = BG;
            ctx.fillRect(px - body / 2 + 1, y + 1, body - 2, h - 2);
          }
        }
      }
      if (macH) {
        const zero = my(0), w = Math.min(3, dx);
        for (const row of rows) {
          ctx.fillStyle = shade(row.macd);
          ctx.fillRect(narrow ? leftOf(row) : x(row) - w/2, zero, w, my(row.macd) - zero);
        }
      }
      for (const [key, color] of enabled) curve(rows, x, py, key, color);
      if (macH) {
        line(left, my(0), right, my(0), '#3c4d66');
        curve(rows, x, my, 'dif', GOLD);
        curve(rows, x, my, 'dea', '#86b3ff');
      }
      const lastColor = base ? shade(last.close - base) : last.prev > 0 ? shade(last.close - last.prev) : up(last);
      line(left, py(last.close), right, py(last.close), lastColor + '88', [3, 4]);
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

      const hasMarkers = rows.some(r => r.marked);
      const dateWidth = minute ? 54 : 80;
      const limit = Math.min(right, x(last) + step / 2);
      let previous, previousY;
      // Day and week slots are contiguous. The intraday time axis can have
      // gaps and a lunch break, so choose the nearest observed quote there.
      function nearest(px) {
        if (!minute) return rows[slotAt((px-left)/(right-left), count)];
        let low = 0, high = rows.length - 1;
        while (low < high) {
          const mid = (low+high) >> 1;
          if ((x(rows[mid])+x(rows[mid+1]))/2 <= px) low = mid+1;
          else high = mid;
        }
        return rows[low];
      }

      return function drawReadout() {
        const hover = pointer && pointer.x >= left && pointer.x <= limit
          && pointer.y >= top && pointer.y <= bottom;
        const current = hover ? nearest(pointer.x) : last;
        const currentY = hover ? pointer.y : null;
        if (previous === current && previousY === currentY) return;
        if (previous) layer.clear();
        previous = current;
        previousY = currentY;
        const dateX = clamp(x(current) - dateWidth / 2, 2, width - dateWidth - 2);
        for (const [str,y,color] of priceTicks) {
          if (!hover || Math.abs(y - pointer.y) > 15) label(str, width - 10, y, color, 'right');
        }
        for (const [str,tx,radius] of dateTicks) {
          if (!hover || Math.abs(tx - dateX - dateWidth/2) > dateWidth/2 + radius + 4)
            label(str, tx, bottom + 14, MUTED, 'center');
        }
        if (macH) {
          if (!hover || Math.abs(pointer.y - my(0)) > 15) label('0', width - 10, my(0), MUTED, 'right');
          let mx = 13;
          for (const [key, color] of [['macd', shade(current.macd)], ['dif', GOLD], ['dea', '#86b3ff']]) {
            mx += legend(key.toUpperCase() + '  ' + fixed(current[key], 3), mx, volBottom + 12, color) + 16;
          }
        }
        let lx = 13;
        if (minute) {
          lx += legend('分时  ' + price(current.close), lx, 14, '#70a8ff', 'left', 12) + 17;
          if (base) lx += legend('昨收  ' + price(base), lx, 14, MUTED, 'left', 12) + 17;
        }
        for (const [key, color] of enabled) {
          const title = key === 'avg' ? '均价' : 'MA' + key;
          lx += legend(title + '  ' + price(current[key]), lx, 14, color, 'left', 12) + 17;
        }
        if (hasMarkers && width - lx > 85)
          label('◆  推荐记录', width - 13, 14, '#7bacff', 'right');
        label('成交量  ' + volume(current.volume), 13, priceBottom + 14, TEXT);
        if (!hover || Math.abs(pointer.y - priceBottom - 16) > 15)
          label(volume(maxVol), width - 10, priceBottom + 16, MUTED, 'right');
        if (!hover || Math.abs(pointer.y - tagY) > 18)
          badge(price(last.close), right + 2, tagY, width - right - 5, lastColor, '#0d1420');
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
      };
    }

    function stopDrag(e) {
      if (!drag || (e?.pointerId != null && drag.id !== e.pointerId)) return;
      const gesture = drag;
      drag = null;
      gesture.release();
    }
    root.addEventListener('click', e => {
      const key = e.target.closest('button')?.dataset.srChart;
      if (!key) return;
      stopDrag();
      wheel.reset();
      pointer = null;
      if (key in data) {
        mode = key;
        if (!ranges[mode]) reset();
      } else if (key in toggles) toggles[key] = !toggles[key];
      else if (key === 'reset') reset();
      else zoom(key === 'plus' ? .8 : 1.25);
      if (key in data || key in toggles) syncControls();
      refresh(true);
    });
    canvas.addEventListener('wheel', e => {
      if (!plot || !e.deltaY || !data[mode].length) return;
      e.preventDefault();
      stopDrag();
      pointer = layer.point(e);
      zoom(.8, (pointer.x - plot.left) / (plot.right - plot.left), e);
      refresh();
    }, {passive:false});
    canvas.addEventListener('pointerdown', e => {
      if (drag || e.button !== 0 || !plot || !ranges[mode]?.count) return;
      const step = (plot.right - plot.left) / ranges[mode].count;
      drag = layer.capture(e, {x:e.clientX, first:ranges[mode].first, step}, stopDrag);
    });
    canvas.addEventListener('pointermove', e => {
      if (drag) {
        if (drag.id !== e.pointerId) return;
        pan(drag.first + Math.round((drag.x - e.clientX) / drag.step));
        if (!pointer) return;
        pointer = null;
      } else pointer = layer.point(e);
      refresh();
    });
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture', 'blur'])
      canvas.addEventListener(type, stopDrag);
    canvas.addEventListener('pointerleave', () => {
      pointer = null;
      refresh();
    });
    canvas.addEventListener('dblclick', () => {
      stopDrag();
      pointer = null;
      reset();
      refresh(true);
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
      stopDrag();
      pointer = null;
      e.preventDefault();
      refresh(e.key === '0');
    });

    syncControls();
    const observer = new ResizeObserver(resize);
    observer.observe(root);
    resize();
    function dispose() {
      stopDrag();
      observer.disconnect();
      layer.dispose();
      root.remove();
    }
    dispose.dragEnd = () => drag?.ended;
    // Only carry viewport choices into a replacement for this same security.
    // Anchor historical windows on a trading date, and live windows on the end.
    dispose.view = () => {
      const views = {};
      for (const [key, {first,count,total}] of Object.entries(ranges)) {
        views[key] = {first, count, latest:first+count === total, date:data[key][first]?.date};
      }
      return {mode, toggles:{...toggles}, ranges:views};
    };
    return dispose;
  };
})();
