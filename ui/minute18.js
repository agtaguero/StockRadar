/* Intraday monitor. Only the backend decides which observations qualify for alerts. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const root = () => $('minute18View');
  const ui = () => RadarUI;
  const esc = s => ui().esc(s);
  const icon = (name, size = 16) => ui().icon(name, size);
  const fixed = (n, d = 2) => Number.isFinite(n) ? ui().fmt(n, d) : '—';
  const pct = v => Number.isFinite(v) ? ui().pct(v) : '—';
  const tone = v => v > 0 ? 'up' : v < 0 ? 'dn' : '';
  const multiple = n => Number.isFinite(n) ? fixed(n) + '×' : '—';
  const compact = n => !Number.isFinite(n) ? '—' : Math.abs(n) >= 1e8 ? fixed(n / 1e8) + '亿' :
    Math.abs(n) >= 1e4 ? fixed(n / 1e4, 1) + '万' : fixed(n, 0);
  const clamp = (x, a, b) => Math.min(b, Math.max(x, a));
  const poolNames = { watch:'自选与持仓', local:'本地股票', custom:'指定股票' };
  const categories = { speed:'涨跌速', flow:'量额', trend:'突破与回落', limit:'涨停', late:'尾盘', sector:'板块联动' };
  const groupOf = kind => /^speed/.test(kind) ? 'speed' : ['ratio','volume','amount'].includes(kind) ? 'flow' :
    ['limit','open','reseal'].includes(kind) ? 'limit' : ['late','sector'].includes(kind) ? kind : 'trend';
  const golden = '#f5be61', blue = '#6aaeff', violet = '#cb98fa', rose = '#ff6878', green = '#24c79f';
  const series = {
    KDJ: [['k','K',golden],['d','D',blue],['j','J',violet]],
    RSI: [['rsi','RSI',violet]], ATR: [['atr','ATR',golden]], OBV: [['obv','OBV',blue]],
    BOLL: [['upper','上轨',violet],['mid','中轨',blue],['lower','下轨',violet]],
    VWAP: [['vwap','VWAP',golden]]
  };
  const hints = { KDJ:'随机指标 (9, 3, 3)', RSI:'相对强弱指数 (14)', ATR:'平均真实波幅 (14)',
    OBV:'能量潮 · 股', BOLL:'布林带 (20, 2)', VWAP:'日内成交量加权均价' };
  const resetView = () => ({ start:0, size:0, pin:null });
  const initial = () => ({
    period:1, code:'', focus:'', data:null, busy:false, progress:'', error:'',
    indicator:'KDJ', VWAP:true, BOLL:false, zoom:resetView(),
    group:'', filter:'all', limit:50, sort:'', desc:true
  });
  let s = initial(), ticket = 0, dispose, ageTimer;
  const active = () => root() && (!ui().here || ui().here() === 'minute18');
  const chosen = () => s.data?.stocks.find(q => q.code === s.code);
  const valid = item => ui().live() && item?.eligible === true;

  function chartMarkup() {
    const toggle = k => `<button data-m18-series="${k}" title="${hints[k]}" aria-pressed="${s[k] === true || k === s.indicator}">${k}</button>`;
    return `<div class="m18-period">
      <div class="seg" role="group" aria-label="分钟周期">${[1,5,15,30,60].map(n =>
        `<button data-m18-period="${n}" class="${n === s.period ? 'on' : ''}" aria-pressed="${n === s.period}">${n}分</button>`).join('')}</div>
      <div class="m18-options">${toggle('VWAP')}${toggle('BOLL')}</div>
      <div class="grow"></div>
      <button data-m18-zoom="all" title="显示当日全部分钟线">全日</button>
      <button data-m18-zoom="out" title="缩小 (−)" aria-label="缩小">−</button>
      <button data-m18-zoom="in" title="放大 (+)" aria-label="放大">+</button>
      <button data-m18-zoom="reset" title="重置图表 (双击)" aria-label="重置图表">${icon('undo')}</button>
    </div>
    <div id="m18Quote" class="m18-values"></div>
    <div class="m18-plot"><canvas id="minute18Chart" tabindex="0" aria-label="分钟K线。左右键查看，滚轮缩放，拖动平移，双击复位。"></canvas></div>
    <div class="m18-bottom"><div class="m18-options" role="group" aria-label="副图指标">${['KDJ','RSI','ATR','OBV'].map(toggle).join('')}</div>
    <small id="m18Readout"></small></div>`;
  }

  // All prices, session times and indicator values come from the selected minute series.
  function mountChart() {
    dispose?.();
    const canvas = $('minute18Chart');
    if (!canvas || !s.data?.rows.length) return;
    const rows = s.data.rows, n = rows.length, z = s.zoom;
    const {surface, wheelZoom, anchoredStart, slotAt, textSlot} = RadarUI.StockRadarPlot;
    const layer = surface(canvas, draw, resize), wheel = wheelZoom();
    const minBars = Math.min(n, 12), times = new Map(rows.map((r,i) => [r.time,i]));
    z.size = clamp(z.size || Math.min(n, 90), minBars, n);
    const index = () => times.get(z.pin) ?? -1;
    if (!z.locked) z.start = Math.max(0, n - z.size);
    if (z.pin && index() !== -1 && (index() < z.start || index() >= z.start + z.size)) {
      z.start = clamp(index() - Math.floor(z.size / 2), 0, n - z.size);
    }
    let w, h, dx, right, hover, drag, ctx, drawReadout, lastRow;
    const font = '11px Inter, "DejaVu Sans", "Noto Sans CJK SC", sans-serif';
    const grid = '#243347', text = '#92a7bf', bg = '#101a29', left = 13;
    const indicator = series[s.indicator];
    const overlay = [...(s.VWAP ? series.VWAP : []), ...(s.BOLL ? series.BOLL : [])];
    const ink = r => r.close > r.open ? rose : r.close < r.open ? green : '#a2b5cd';
    // Keep the quote nodes (and their layout) between selections.
    const quote = $('m18Quote'), readout = $('m18Readout');
    const prices = [['开','open'],['高','high'],['低','low'],['收','close']];
    quote.innerHTML = '<b></b><span class="gold" hidden>未完</span>' +
      prices.map(([caption]) => '<span>'+caption+' <b></b></span>').join('');
    const [time, ...numbers] = quote.querySelectorAll('b');
    const setTime = textSlot(time), setPrice = numbers.map(textSlot);
    const pending = quote.querySelector('.gold');
    readout.innerHTML = '<span>样本不足</span>' + indicator.map(([,,color]) =>
      '<span style="color:'+color+'"></span>').join('');
    const [short, ...metrics] = readout.children;
    const setMetric = metrics.map(textSlot);
    function updateQuote(row) {
      if (lastRow === row) return;
      const colorChanged = !lastRow || ink(row) !== ink(lastRow);
      lastRow = row;
      setTime(row.time.slice(11,16));
      pending.hidden = row.complete !== false;
      numbers.forEach((node,i) => {
        if (colorChanged) node.style.color = ink(row);
        setPrice[i](fixed(row[prices[i][1]]));
      });
      const available = indicator.some(([key]) => Number.isFinite(row[key]));
      short.hidden = available;
      metrics.forEach((node,i) => {
        node.hidden = !available;
        const [key,name] = indicator[i];
        if (available) setMetric[i](name+' '+(key === 'obv' ? compact(row[key]) : fixed(row[key],key === 'atr' ? 3 : 2)));
      });
    }
    const x = i => left + (i - z.start + .5) * dx;
    const at = px => z.start + slotAt((px-left)/(right-left), z.size);
    function line(x1, y1, x2, y2, color = grid, dashed = false) {
      ctx.strokeStyle = color;
      ctx.lineWidth = 1;
      if (dashed) ctx.setLineDash([3, 4]);
      ctx.beginPath();
      ctx.moveTo(x1, Math.round(y1) + .5);
      ctx.lineTo(x2, Math.round(y2) + .5);
      ctx.stroke();
      if (dashed) ctx.setLineDash([]);
    }
    function label(value, cx, cy, color = text, align = 'left') {
      ctx.fillStyle = color;
      ctx.textAlign = align;
      ctx.fillText(value, cx, cy);
    }
    function resize() {
      if (!canvas.isConnected) return;
      w = canvas.parentElement.clientWidth; h = canvas.parentElement.clientHeight;
      if (!layer.fit(w,h)) return;
      right = w - 65;
      dx = (right-left)/z.size;
      hover = null;
      stopDrag();
      layer.refresh(true);
    }
    function draw(full) {
      if (right <= left || h <= 50) return;
      if (full) {
        ctx = layer.base;
        ctx.fillStyle = bg; ctx.fillRect(0,0,w,h);
        ctx.font = font;
        ctx.textBaseline = 'middle';
        drawReadout = drawSeries();
        root().querySelector('[data-m18-zoom=all]').disabled = z.size >= n;
        root().querySelector('[data-m18-zoom=in]').disabled = z.size <= minBars;
        root().querySelector('[data-m18-zoom=out]').disabled = z.size >= n;
      }
      ctx = layer.cursor;
      ctx.font = font;
      ctx.textBaseline = 'middle';
      drawReadout();
    }
    function drawSeries() {
      const stop = z.start + z.size, visible = rows.slice(z.start, stop);
      const priceTicks = [], timeTicks = [];
      const top = 27, bottom = h - 23;
      const subTop = Math.round(bottom * .79), volTop = Math.round(bottom * .60), priceBottom = volTop - 6;
      const prices = visible.flatMap(r => [r.low, r.high, ...overlay.map(([key]) => r[key])]).filter(Number.isFinite);
      const lo = Math.min(...prices), hi = Math.max(...prices), pad = Math.max(.01, (hi - lo) * .09);
      const y = v => top + (hi + pad - v) / (hi - lo + pad * 2) * (priceBottom - top);
      const maxVolume = Math.max(1, ...visible.map(r => r.volume || 0));
      const values = visible.flatMap(r => indicator.map(([key]) => r[key])).filter(Number.isFinite);
      const bounded = ['RSI','KDJ'].includes(s.indicator);
      const topVal = bounded ? Math.max(100, ...values) : Math.max(...values);
      const botVal = bounded ? Math.min(0, ...values) : Math.min(...values);
      const sy = v => topVal === botVal ? (subTop + bottom) / 2 :
        subTop + 6 + (topVal - v) * (bottom - subTop - 12) / (topVal - botVal);
      const ticks = priceBottom - top > 165 ? 5 : 4;
      for (let i=0; i<=ticks; i++) {
        const v = hi + pad - (hi - lo + 2 * pad) * i / ticks;
        line(left, y(v), right, y(v));
        priceTicks.push([fixed(v, hi - lo < .04 ? 3 : 2),y(v)]);
      }
      const count = Math.min(z.size, Math.max(2, Math.floor((right - left) / 78)));
      for (let t=0; t<count; t++) {
        const i = z.start + Math.round(t * (z.size - 1) / Math.max(1, count - 1));
        const cx = x(i);
        line(cx, top, cx, bottom, '#203044', true);
        const tx = clamp(cx, left + 14, right - 14);
        timeTicks.push([rows[i].time.slice(11,16),tx]);
      }
      line(left,volTop,right,volTop);
      line(left,subTop,right,subTop);
      line(left,bottom,right,bottom);
      if (bounded && values.length) {
        for (const a of s.indicator === 'KDJ' ? [20,80] : [30,70]) {
          line(left, sy(a), right, sy(a), '#36425b', true);
          label(a, w - 8, sy(a), text, 'right');
        }
      } else if (values.length) {
        const num = n => s.indicator === 'OBV' ? compact(n) : fixed(n,3);
        for (const a of new Set([topVal,botVal])) label(num(a), w-8, sy(a), text, 'right');
      }
      if (!values.length) label(`${s.indicator} · 当前周期样本不足`, (right+left)/2, (subTop+bottom)/2, text, 'center');
      const width = Math.min(23, Math.max(1, 2 * Math.floor(dx * .32) + 1));
      for (let i=z.start; i<stop; i++) {
        const r = rows[i], center = Math.round(x(i)) + .5;
        const open = y(r.open), close = y(r.close), high = Math.round(y(r.high)) + .5;
        ctx.fillStyle = ink(r);
        ctx.fillRect(center-.5, high, 1, Math.round(y(r.low))+.5-high);
        ctx.fillRect(center - width/2, Math.min(open,close), width, Math.max(1, Math.abs(open-close)));
        if (r.volume > 0) {
          const height = Math.max(1, (subTop - volTop - 20) * r.volume / maxVolume);
          ctx.globalAlpha = .75;
          ctx.fillRect(center - width/2, subTop - 3 - height, width, height);
          ctx.globalAlpha = 1;
        }
      }
      for (const [key,,color] of [...overlay, ...indicator]) {
        const mapY = indicator.some(([k]) => k === key) ? sy : y;
        ctx.beginPath(); ctx.lineWidth = 1.45; ctx.strokeStyle = color;
        let next = false;
        for (let i=z.start; i<stop; i++) {
          const v = rows[i][key];
          if (!Number.isFinite(v)) { next = false; continue; }
          if (next) ctx.lineTo(x(i), mapY(v));
          else ctx.moveTo(x(i), mapY(v));
          next = true;
        }
        ctx.stroke();
      }
      let previous;
      return () => {
        const cursor = hover ?? index(), cross = cursor >= z.start && cursor < stop;
        const focus = cross ? cursor : -1;
        if (focus === previous) return;
        if (previous !== undefined) layer.clear();
        previous = focus;
        const row = rows[cross ? cursor : stop - 1], selected = cross || stop !== n;
        updateQuote(row);
        for (const [value,py] of priceTicks) {
          if (Math.abs(py - y(row.close)) > 14) label(value, w-8, py, text, 'right');
        }
        for (const [time,tx] of timeTicks) {
          if (!cross || Math.abs(tx - x(cursor)) > 47) label(time, tx, h-11, text, 'center');
        }
        let legendX = left;
        for (const [key,name,c] of overlay) {
          const value = name + ' ' + fixed(row[key]);
          label(value, legendX, 13, c);
          legendX += ctx.measureText(value).width + 16;
        }
        label('成交量 ' + compact(row.volume) + ' 股     成交额 ' + compact(row.amount) + ' 元', left, volTop + 11);
        const color = selected ? '#98c3ff' : ink(row);
        line(left, y(row.close), right, y(row.close), color, true);
        ctx.fillStyle = color;
        ctx.fillRect(right + 2, y(row.close) - 9, w - right - 5, 18);
        label(fixed(row.close), (w + right)/2, y(row.close), '#0b1725', 'center');
        if (cross) {
          const tx = clamp(x(cursor), left + 18, right - 18);
          line(x(cursor), top, x(cursor), bottom, '#8ab8f2', true);
          ctx.fillStyle = '#305486';
          ctx.fillRect(tx - 23, h - 21, 46, 19);
          label(row.time.slice(11,16), tx, h-11, '#fff', 'center');
          ctx.fillStyle = '#cde1ff'; ctx.beginPath(); ctx.arc(x(cursor), y(row.close), 3.4, 0, 2*Math.PI); ctx.fill();
        }
      };
    }
    function setRange(start, size) {
      start = clamp(start, 0, n-size);
      const changed = start !== z.start || size !== z.size;
      z.start = start; z.size = size; z.locked = start + size !== n;
      dx = (right-left)/size;
      layer.refresh(changed);
    }
    function zoom(action, e) {
      stopDrag();
      if (!e) wheel.reset();
      if (action === 'reset') {
        z.pin = null;
        hover = null;
        const size = Math.min(n,90);
        setRange(n-size, size);
        return;
      }
      const size = e ? wheel.size(e,z.size,minBars,n,.72) : action === 'all' ? n :
        clamp(Math.round(z.size * (action === 'in' ? .72 : 1.4)), minBars, n);
      const px = e ? layer.point(e).x : right;
      const fraction = (px-left)/(right-left);
      const start = anchoredStart(z.start, z.size, size, fraction);
      setRange(start, size);
      hover = e ? at(px) : null;
    }
    root().querySelectorAll('[data-m18-zoom]').forEach(b => b.onclick = () => zoom(b.dataset.m18Zoom));
    canvas.onwheel = e => {
      if (n <= minBars || !e.deltaY || dx <= 0) return;
      e.preventDefault();
      zoom('wheel', e);
    };
    canvas.ondblclick = () => zoom('reset');
    canvas.onpointerdown = e => {
      if (drag || e.button !== 0 || dx <= 0) return;
      drag = layer.capture(e, {start:z.start, x:e.clientX, moved:false}, stopDrag);
    };
    canvas.onpointermove = e => {
      if (drag) {
        if (drag.id !== e.pointerId) return;
        const delta = e.clientX - drag.x;
        const next = clamp(drag.start - Math.round(delta/dx), 0, n-z.size);
        drag.moved ||= Math.abs(delta) >= 4 || next !== drag.start;
        if (next !== z.start) setRange(next,z.size);
      }
      const point = at(layer.point(e).x);
      if (point !== hover) { hover = point; layer.refresh(); }
    };
    canvas.onpointerup = e => {
      if (!drag || drag.id !== e.pointerId) return;
      if (!drag.moved && Math.abs(e.clientX-drag.x) < 4) {
        const time = rows[at(layer.point(e).x)].time;
        z.pin = time === z.pin ? null : time;
      }
      stopDrag();
      layer.refresh();
    };
    function stopDrag(e) {
      if (!drag || (e?.pointerId != null && drag.id !== e.pointerId)) return;
      const gesture = drag;
      drag = null;
      gesture.release();
    }
    canvas.onpointercancel = canvas.onlostpointercapture = canvas.onblur = stopDrag;
    canvas.onpointerleave = () => { hover = null; layer.refresh(); };
    canvas.onkeydown = e => {
      if (['-','+','=','Escape'].includes(e.key)) {
        e.preventDefault();
        return zoom(e.key === '-' ? 'out' : e.key === 'Escape' ? 'reset' : 'in');
      }
      if (!['ArrowRight','ArrowLeft'].includes(e.key)) return;
      e.preventDefault();
      stopDrag();
      const i = clamp((hover ?? (index() < 0 ? z.start+z.size-1 : index())) + (e.key === 'ArrowRight' ? 1 : -1), 0, n-1);
      z.pin = rows[i].time;
      hover = null;
      setRange(clamp(z.start, i-z.size+1, i), z.size);
    };
    z.start = clamp(z.start, 0, n-z.size);
    const observer = new ResizeObserver(resize);
    observer.observe(canvas.parentElement);
    resize();
    dispose = () => {
      stopDrag();
      observer.disconnect();
      layer.dispose();
      dispose = null;
    };
    dispose.dragEnd = () => drag?.ended;
  }

  function bar() {
    const settings = s.data?.settings;
    const live = ui().live();
    const stocks = s.data?.stocks || [];
    const ready = stocks.filter(valid).length;
    return `<div class="m18-tools">
      ${ui().tag(!live ? '模拟演示' : ready ? '可提醒 ' + ready + ' 只' : stocks.length ? '仅复盘' : '待更新', ready ? 'good' : 'wait')}
      <span>${esc(poolNames[settings?.pool] || '监测范围')} · ${stocks.length} 只</span>
      <small class="m18-auto">${settings?.auto && live ? '交易时段每分钟更新' : '手动更新'} · 通知${settings?.notify && live ? '开' : '关'}</small>
      <div class="grow" id="m18Progress" role="status">${esc(s.progress || '')}</div>
      <button class="btn" data-m18="settings" ${settings ? '' : 'disabled'}>${icon('settings')}监测设置</button>
      <button class="${s.busy ? 'btn' : 'primary'}" data-m18="${s.busy ? 'stop' : 'refresh'}">
        ${s.busy ? '<span class="spin">'+icon('refresh')+'</span>停止更新' : icon('refresh')+'更新分钟线'}</button>
    </div>`;
  }
  function blank(title, text, action = '') {
    return `<div class="m18-blank">${icon('activity',31)}<h3>${esc(title)}</h3><div>${esc(text)}</div>${action}</div>`;
  }
  function header() {
    const q = chosen();
    const metric = (k, value, cls='') => `<div><small>${k}</small><b class="num ${cls}">${value}</b></div>`;
    return `<div class="m18-head">
      <div class="m18-name">
        <label title="切换监测股票"><span>${esc(q.name || q.code)}</span>${icon('down',14)}
          <select aria-label="切换监测股票" id="m18Switch">${s.data.stocks.map(item =>
            `<option value="${esc(item.code)}" ${item.code===q.code?'selected':''}>${esc(item.code+'  '+item.name)}</option>`).join('')}</select>
        </label>
        <small>${esc(q.code)}</small></div>
      <div class="m18-price ${tone(q.change)}"><strong class="num">${fixed(q.price)}</strong><b class="num">${pct(q.change)}</b></div>
      <div class="m18-speeds">${[1,3,5].map(n => metric(n+'分涨速', pct(q['speed'+n]),tone(q['speed'+n]))).join('')}
      ${metric('量比',fixed(q.ratio),q.ratio>=2?'gold':'')}</div></div>
      <div class="m18-source">
        <span class="${valid(q) ? 'm18-ok' : 'gold'}"><i class="dot"></i>${esc(q.quality || '仅复盘')}</span>
        <span>${esc(q.time || '时间未知')}</span><span title="${esc(RadarUI.sourceLabel(q.source))}">${esc(RadarUI.sourceLabel(q.source))}</span>
        <div class="grow"></div><small>${s.data.rows.length} 根 · ${s.period} 分钟</small>
      </div>`;
  }
  function feed() {
    const events = s.data.events;
    const filtered = events.reduce((list,e,i) => {
      if (s.filter === 'stock' && e.code !== s.code || s.filter === 'ready' && !valid(e)) return list;
      if (!s.group || groupOf(e.kind) === s.group) list.push(i);
      return list;
    },[]);
    const date = chosen()?.time?.slice(0,10);
    const rows = filtered.slice(0,s.limit).map(i => {
      const e = events[i];
      const marker = e.direction > 0 ? 'up' : e.direction < 0 ? 'drop' : e.kind === 'sector' ? 'sector' : 'activity';
      return `<button data-m18-event="${i}" class="m18-event ${s.zoom.pin === e.time && s.code === e.code ? 'm18-sel':''}" title="定位 ${esc(e.time)} 的 1 分钟 K 线">
        <span class="m18-signal ${tone(e.direction)}">${icon(marker,15)}${esc(e.label)}</span>
        <time>${esc(e.time.slice(date === e.time.slice(0,10) ? 11 : 5,16))}</time>
        <span class="m18-subject">${esc(e.name || e.code)} <small>${esc(e.code)}</small></span>
        <small class="${valid(e)?'m18-ok':''}">${valid(e)?'可提醒':ui().live()?'历史':'模拟'}</small>
        <span class="m18-detail">${esc(e.detail)}</span></button>`;
    });
    return `<div class="m18-feedtitle">${icon('bolt',18)}<h2>异动记录</h2><b>${filtered.length}</b><div class="grow"></div>
      <select aria-label="筛选异动类型" id="m18Kind">${Object.entries({'':'全部类型',...categories}).map(([key,label]) =>
        `<option value="${key}" ${s.group===key?'selected':''}>${label}</option>`).join('')}</select></div>
      <div class="seg" role="group" aria-label="筛选异动范围">${[['all','全部'],['stock','当前股'],['ready','可提醒']].map(([key,label]) =>
        `<button class="${s.filter===key?'on':''}" data-m18-filter="${key}" aria-pressed="${key===s.filter}">${label}</button>`).join('')}</div>
      <div id="m18Events">${rows.join('') || blank(s.filter === 'ready' ? '暂无可提醒异动' : '暂无符合条件的异动',
        s.filter === 'ready' ? '模拟、历史及过期数据仅供复盘。' : '试试其他筛选范围或更新分钟线。')}
      ${s.limit<filtered.length ? '<button class="link" data-m18="more">显示更多</button>':''}</div>`;
  }
  const columns = [['name','股票'],['price','分时价'],['change','涨跌幅'],['speed1','1分涨速'],['speed3','3分涨速'],
    ['speed5','5分涨速'],['ratio','量比'],['volumeSpike','量倍数'],['amountSpike','额倍数'],['time','数据时间']];
  function table() {
    const stocks = [...s.data.stocks];
    if (s.sort) stocks.sort((a,b) => {
      const x = a[s.sort], y = b[s.sort];
      if (x == null || y == null) return (x==null)-(y==null);
      return (s.desc?-1:1) * (typeof x === 'string' ? x.localeCompare(y,'zh-CN') : x-y);
    });
    return `<div class="m18-list-title">${icon('activity',18)}<h2>监测列表</h2><small>涨跌速与异动按 1 分钟数据计算</small>
      <div class="grow"></div><button class="link" data-m18="guide">指标说明</button></div>
      <div class="tablewrap"><table><thead><tr>${columns.map(([key,label])=>
        `<th aria-sort="${s.sort === key ? s.desc?'descending':'ascending':'none'}"><button data-m18-sort="${key}">${label}${s.sort === key ? s.desc?' ↓':' ↑':''}</button></th>`).join('')}</tr></thead>
      <tbody>${stocks.map(q => `<tr data-m18-stock="${esc(q.code)}" class="${q.code === s.code?'m18-current':''}">
        <td><button>${esc(q.name || q.code)}</button><small>${esc(q.code)}</small></td>
        <td class="${tone(q.change)}">${fixed(q.price)}</td>
        ${[q.change,q.speed1,q.speed3,q.speed5].map(n=>`<td class="${tone(n)}">${pct(n)}</td>`).join('')}
        <td>${fixed(q.ratio)}</td><td>${multiple(q.volumeSpike)}</td><td>${multiple(q.amountSpike)}</td>
        <td title="${esc(q.time)} · ${esc(RadarUI.sourceLabel(q.source))}">${esc(q.time?.slice(5,16) || '—')}<small class="${valid(q)?'m18-ok':''}">${esc(q.quality || '仅复盘')}</small></td>
      </tr>`).join('')}</tbody></table></div>`;
  }
  function render(keepList = false) {
    if (!active()) return;
    const previousTop = keepList ? $('m18Events')?.scrollTop : 0;
    const errors = [s.error,...(s.data?.errors || [])].filter(Boolean);
    const target = ui().state().quotes.find(q => q.code === s.focus);
    const missing = target && !s.data?.stocks.some(q=>q.code===s.focus);
    const update = s.busy ? '' : '<button class="primary" data-m18="refresh">'+icon('refresh')+'更新分钟线</button>';
    const status = missing ? `<div class="notice">${esc(target.name)}（${esc(target.code)}）暂无分钟线，${s.busy ? '正在更新。' : '更新时将优先获取该股。'}</div>` : '';
    const warning = errors.length ? `<details class="notice m18-error"><summary>${esc(errors[0])}${errors.length>1?' 等 '+errors.length+' 项提示':''}</summary>
      ${errors.slice(1).map(e=>'<div>'+esc(e)+'</div>').join('')}</details>` : '';
    const body = chosen() ? `<div class="m18-layout"><section class="panel m18-chart">
       ${header()}${s.data.rows.length?chartMarkup():blank('暂无该周期数据','请选择更短周期或更新分钟线。',update)}</section>
       <section class="panel m18-feed" id="m18Feed">${feed()}</section></div>
       <section class="panel m18-table" id="m18Table">${table()}</section>` :
      `<section class="panel m18-start">${s.busy ? blank('正在更新分钟线','数据就绪后会自动显示图表和异动。') :
      blank('暂无分钟线', ui().live() ? '更新后可查看 1、5、15、30、60 分钟 K 线和异动。历史与过期数据仅供复盘。' :
       '更新模拟数据以体验分钟 K 线和异动分析，模拟信号不会触发通知。', update)}</section>`;
    root().innerHTML = bar()+warning+status+body;
    if (previousTop && $('m18Events')) $('m18Events').scrollTop = previousTop;
    mountChart();
  }
  function guide() {
    const dialog = document.createElement('dialog');
    dialog.className = 'modal';
    dialog.id = 'm18Guide';
    dialog.innerHTML = `<div class="panelTop"><h2>指标与异动说明</h2><button aria-label="关闭">${icon('close',19)}</button></div>
      <div class="pad help">
        <h3>分钟 K 线</h3>
        <p>按北京时间显示当日数据，时间为该根 K 线的最后一分钟。滚轮缩放、拖动平移、单击定位、双击复位。点选异动可定位到对应的 1 分钟 K 线。</p>
        <p>VWAP 为当日累计成交额除以累计股数。BOLL 取 20 根 K 线的均线和上下 2 倍标准差。副图可切换 KDJ（9、3、3）、RSI（14）、ATR（14）和以股计的 OBV。</p>
        <h3>监测列表</h3>
        <p>涨跌速比较同一半日内相隔 1、3、5 分钟的收盘价。量比用当日截至该时刻的每分钟平均成交量，对比此前 5 个交易日每分钟均量。</p>
        <p>量倍数和额倍数分别比较本分钟成交量、成交额与此前连续 10 分钟均值。数据缺失或未满足指标样本要求时显示 —。</p>
        <h3>异动与提醒</h3>
        <p>异动按 1 分钟数据判断，板块联动只统计监测样本。涨停、开板和回封按分钟价估算，未核实封单。模拟、历史及过期数据只用于复盘。</p>
      </div>`;
    dialog.querySelector('button').onclick = () => dialog.close();
    dialog.addEventListener('close', () => dialog.remove(), {once:true});
    document.body.append(dialog);
    dialog.showModal();
  }
  function settingsDialog() {
    const old = s.data.settings;
    const dialog = document.createElement('dialog');
    dialog.id = 'm18Settings';
    dialog.className = 'modal';
    const field = (key, title, hint) => `<label class="m18-check"><input type="checkbox" name="${key}" ${old[key]?'checked':''}>
      <span>${title}<small>${hint}</small></span></label>`;
    dialog.innerHTML = `<div class="panelTop"><h2>盘中监测设置</h2><button type="button" data-close aria-label="关闭">${icon('close',19)}</button></div>
    <form class="pad"><label class="field">监测范围<select name="pool">${Object.entries(poolNames).map(([key,label]) =>
      `<option value="${key}" ${old.pool===key?'selected':''}>${label}</option>`).join('')}</select></label>
    <label class="field" id="m18Codes">股票代码<textarea name="codes" rows="3" placeholder="输入已加载的 6 位代码，用空格或逗号分隔">${esc(old.codes.join(' '))}</textarea></label>
    <small>每轮最多 20 只。自选与持仓为空时，取本地前 10 只。指定股票需已有本地报价。</small>
    ${field('auto','自动更新','联网模式下，每个交易时段内每 60 秒更新一次。')}
    ${field('notify','异动通知','仅通知符合时效要求的联网异动。模拟、历史与过期数据不通知。')}
    <div class="gold" role="alert"></div>
    <div class="flex"><button type="button" class="btn" data-close>取消</button><div class="grow"></div>
    <button class="btn" value="save">保存</button><button class="primary" value="update" ${s.busy?'disabled':''}>保存并更新</button></div></form>`;
    document.body.append(dialog);
    const form = dialog.querySelector('form'), f = form.elements, error = dialog.querySelector('[role=alert]');
    f.pool.onchange = () => $('m18Codes').hidden = f.pool.value !== 'custom';
    f.pool.onchange();
    dialog.querySelectorAll('[data-close]').forEach(b => b.onclick = () => dialog.close());
    dialog.addEventListener('close', () => dialog.remove(), {once:true});
    const owner = s;
    form.onsubmit = async e => {
      e.preventDefault();
      const codes = [...new Set(f.codes.value.split(/[，、,\s；;]+/).filter(Boolean))];
      if (f.pool.value === 'custom') {
        if (!codes.length || codes.length > 20) { error.textContent = '请指定 1 至 20 只股票。'; return; }
        const bad = codes.find(code => !/^\d{6}$/.test(code) || !ui().state().quotes.some(q=>q.code===code));
        if (bad) { error.textContent = '本地没有该股票报价 · '+bad; return; }
      }
      const settings = {pool:f.pool.value, codes:f.pool.value==='custom'?codes:old.codes,
        auto:f.auto.checked, notify:f.notify.checked};
      const update = e.submitter?.value === 'update';
      try {
        for (const b of form.querySelectorAll('button')) b.disabled = true;
        const reply = await ui().call('settingsMinute18',{settings});
        dialog.close();
        if (owner !== s || !active()) return;
        s.data.settings = reply.settings;
        s.focus = '';
        if (update) await refresh();
        else { render(true); ui().toast('已保存，下次更新按新范围监测'); }
      } catch (err) {
        error.textContent = err.message;
        for (const b of form.querySelectorAll('button')) b.disabled = s.busy && b.value==='update';
      }
    };
    dialog.showModal();
  }

  async function read({enter=false, keepList=false, code=s.code, period=s.period, pin=null} = {}) {
    const current = ++ticket;
    clearTimeout(ageTimer);
    try {
      let result = await ui().call('minute18',{code,period});
      if (current !== ticket || !active()) return;
      if (result.stocks.length && !result.stocks.some(q=>q.code === result.code)) {
        result = await ui().call('minute18',{code:result.stocks[0].code,period});
        if (current !== ticket || !active()) return;
      }
      if (keepList && result.code === s.code && period === s.period && !pin) {
        await dispose?.dragEnd();
        if (current !== ticket || !active()) return;
      }
      if (result.code !== s.code || period !== s.period || pin || result.time?.slice(0,10) !== s.data?.time?.slice(0,10)) s.zoom = resetView();
      if (pin) {
        if (result.code === code && result.rows.some(r => r.time === pin)) s.zoom.pin = pin;
        else ui().toast('该分钟不在当前数据内');
      }
      s.code = result.code; s.period = period; s.data = result;
      s.error = ''; s.busy = !!result.busy; s.progress = result.progress || '';
      render(keepList);
      if (enter && !ui().live() && !s.busy && !s.data.stocks.length) await refresh();
      // Expire labels while a cached view is left open, even with automatic polling off.
      if (result.stocks.some(valid)) ageTimer = setTimeout(() => {
        if (active() && current === ticket) read({keepList:true});
      }, 60100 - Date.now() % 60000);
    } catch (err) {
      if (current !== ticket || !active()) return;
      s.error = err.message;
      s.data = null; s.busy = false; s.progress = '';
      render();
    }
  }
  async function refresh() {
    if (s.busy) return;
    const owner = s;
    s.busy = true; s.progress = '正在更新…'; s.error = '';
    render(true);
    try {
      await ui().call('refreshMinute18',{code:s.focus,settings:s.data?.settings});
    } catch (err) {
      if (owner !== s || !active()) return;
      s.busy = false; s.error = err.message; s.progress = '';
      render(true);
    }
  }
  const leavePage = () => {
    clearTimeout(ageTimer);
    dispose?.();
  };
  const resetPage = () => {
    ticket++;
    leavePage();
    $('m18Settings')?.close();
    $('m18Guide')?.close();
    s = initial();
    if (active()) root().innerHTML = '<div class="empty">正在读取分钟线…</div>';
  };
  const pageHtml = () => {
    const previous = ticket;
    queueMicrotask(() => { if (active() && previous === ticket) { if (s.data) render(); else read({enter:true}); } });
    return '<div id="minute18View"><div class="empty">正在读取分钟线…</div></div>';
  };
  const openPage = ({code=''}={}) => {
    s.focus = code || '';
    if (code) { s.filter = 'all'; s.group = ''; s.zoom = resetView(); s.period = 1; }
    return read({enter:true, code:code || s.code});
  };
  const onMessage = msg => {
    if (!active()) {
      dispose?.();
      clearTimeout(ageTimer);
      return;
    }
    if (msg.minuteReady || msg.state && !s.data) {
      read({keepList:true,code:s.focus && !s.data?.stocks.some(q=>q.code===s.focus) ? s.focus : s.code});
    } else if (typeof msg.minuteProgress === 'string') {
      s.progress = msg.minuteProgress;
      if (!s.busy && s.data) {
        s.busy = true;
        const gesture = dispose?.dragEnd(), owner = s;
        if (gesture) gesture.then(() => { if (owner === s && s.busy && active()) render(true); });
        else render(true);
      }
      else if ($('m18Progress')) $('m18Progress').textContent = s.progress;
    }
  };
  function showStock(code, pin = null) {
    $('main').scrollTop = 0;
    if (!pin && s.filter === 'stock') s.limit = 50;
    read({code, period:pin?1:s.period, pin, keepList:!!pin});
  }
  function updateFeed() {
    s.limit = 50;
    $('m18Feed').innerHTML = feed();
  }
  RadarUI.events.onPage('minute18', 'change', e => {
    if (!active()) return;
    if (e.target.id === 'm18Switch') showStock(e.target.value);
    if (e.target.id === 'm18Kind') { s.group = e.target.value; updateFeed(); }
  });
  RadarUI.events.onPage('minute18', 'click', async e => {
    const el = e.target.closest('[data-m18],[data-m18-series],[data-m18-event],[data-m18-stock],[data-m18-filter],[data-m18-sort],[data-m18-period]');
    if (!el || !active() || !root().contains(el)) return;
    const d = el.dataset;
    if (d.m18 === 'settings') return settingsDialog();
    if (d.m18 === 'guide') return guide();
    if (d.m18 === 'refresh') return refresh();
    if (d.m18 === 'stop') {
      try {
        el.disabled = true;
        await ui().call('stopMinute18');
        if (active()) await read({keepList:true});
      } catch (err) { el.disabled = false; ui().toast(err.message); }
      return;
    }
    if (d.m18 === 'more') {
      const top = $('m18Events').scrollTop;
      s.limit += 50; $('m18Feed').innerHTML = feed(); $('m18Events').scrollTop = top;
      return;
    }
    if (d.m18Filter) { s.filter = d.m18Filter; return updateFeed(); }
    if (d.m18Event) {
      const hit = s.data.events[+d.m18Event];
      return showStock(hit.code, hit.time);
    }
    if (d.m18Stock) return showStock(d.m18Stock);
    if (d.m18Sort) {
      s.desc = s.sort !== d.m18Sort || !s.desc;
      s.sort = d.m18Sort;
      $('m18Table').innerHTML = table();
    }
    if (d.m18Period) return read({period:+d.m18Period, keepList:true});
    if (d.m18Series) {
      const key = d.m18Series;
      if (key === 'VWAP' || key === 'BOLL') s[key] = !s[key];
      else s.indicator = key;
      root().querySelectorAll('[data-m18-series]').forEach(b => {
        const k = b.dataset.m18Series;
        b.setAttribute('aria-pressed', String(s[k] === true || k === s.indicator));
      });
      mountChart();
    }
  });

  RadarUI.Studio.register('minute18', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage, leave: leavePage
  });
})();
