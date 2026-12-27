/* Display-only pre-open data. Only the normal quote table feeds chart and trading actions. */
(() => {
  'use strict';
  const names = {sh000001:'上证指数',sz399001:'深证成指',sz399006:'创业板指',sh000300:'沪深300'};
  const size=6;
  let first=0, filter='all';
  function reset() { first=0; filter='all'; }
  const title = r => r.name || names[r.code] || r.code;
  const price = r => r.matched ?? r.indicative;
  function status(r, board) {
    if (r.halt) return r.halt.split(' · ')[0];
    if (r.matched) return '开盘成交';
    if (r.indicative) return '竞价参考';
    if (r.prev && board.label==='开盘集合竞价') return '等待撮合';
    if (r.prev && board.label==='等待开盘') return '待确认';
    if (r.close) return '上次收盘';
    return r.prev ? '昨收参考' : '待补数据';
  }
  function reason(board, firstVisit) {
    const step = board.label;
    if (step==='盘前') return firstVisit?'点击「获取行情」查看上次收盘。09:15 起进入开盘集合竞价。':'展示上一交易日收盘数据。09:15 起进入开盘集合竞价。';
    if (step==='开盘集合竞价') return '买一和卖一同价时显示竞价参考，尚未成交。09:25 撮合。';
    return '仅标注已确认的开盘成交。09:30 起进入连续竞价。';
  }
  function item(r,board) {
    const {esc,fmt}=RadarUI;
    const label=status(r, board);
    const previous=r.close ?? r.prev;
    const source=r.source || r.closeSource;
    const stamp=r.time?.slice(11) || r.closeTime?.slice(5,16) || (r.close ? board.previous.slice(5) : '—');
    const change=price(r) && r.prev ? price(r)-r.prev : 0;
    const cls=change>0?'up':change<0?'dn':'';
    const differs=r.close && r.prev && Math.abs(r.close-r.prev)>0.005;
    const tooltip=differs?'行情源前收参考 '+fmt(r.prev)+'，可能受除权等因素影响':r.closeSource||'行情源昨收字段';
    return `<tr>
      <td><button class="op461-code" data-a="op461Detail" data-v="${esc(r.code)}">
        ${esc(title(r))}${title(r)!==r.code?'<small>'+esc(r.code)+'</small>':''}</button></td>
      <td title="${esc(tooltip)}">${fmt(previous)}${!r.close&&r.prev?'<small>参考</small>':differs?'<small>前收参考 '+fmt(r.prev)+'</small>':''}</td>
      <td class="num ${cls}">${fmt(price(r))}</td>
      <td title="${esc(r.halt||label)}"><span class="op461-kind ${r.matched?'match':r.indicative?'call':''}">${esc(label)}</span></td>
      <td class="op461-source">${esc(source||'—')}<small>${esc(stamp)}</small></td>
    </tr>`;
  }
  function panel(firstVisit=false) {
    const {state,esc,btn,icon}=RadarUI;
    const d=state(), board=d.opening;
    if (!board) return '';
    const parts=[['盘前','昨收'],['开盘集合竞价','09:15'],['等待开盘','09:25'],['连续竞价','09:30']];
    const chosen=parts.findIndex(p=>p[0]===board.label);
    const count=board.rows.filter(r=>r.close||r.prev).length;
    const busy=d.jobs.some(k=>['refresh','tick'].includes(k));
    const message=d.status && /失败|异常|缺失|未能|无有效|暂[无停]|校验|限流|超时|已响应/.test(d.status);
    const kept=board.rows.filter(r=>filter==='all'||(filter==='stocks'? !names[r.code] : !!names[r.code]));
    first=Math.max(0,Math.min(first,Math.floor((kept.length-1)/size)*size));
    const tabs=[['all','全部'],['stocks','个股'],['indices','指数']].map(([id,text])=>
      `<button data-a="op461Filter" data-v="${id}" aria-pressed="${id===filter}">${text}</button>`).join('');
    const controls=firstVisit
      ? (busy?btn('stop','停止更新','btn'):`<small>上次收盘　${esc(board.previous)}${d.calendar.previousVerified?'':'（推算）'}</small>`)
      : btn('nav','检查行情源','link','activity','center17')+(busy?btn('stop','停止更新','btn'):btn('refresh','获取行情','primary','refresh'));
    const overview=`<section class="panel op461" aria-label="盘前行情">
      <div class="op461-head">
        <div><h2><i></i>${esc(board.label)}</h2><span>${board.auto?'自动刷新':'手动刷新'}</span></div>
        <div class="btns">${controls}</div>
      </div>
      <p class="op461-reason">${esc(reason(board,firstVisit))} 参考数据不触发交易信号。</p>
      <ol>${parts.map(([k,h],i)=>`<li class="${i<chosen?'passed':i===chosen?'here':''}" ${i===chosen?'aria-current="step"':''}><b>${h}</b>${k}</li>`).join('')}</ol>
    `;
    if(firstVisit)return overview+'</section>';
    return overview+`${message?`<div role="status" class="op461-warning">${esc(d.status)}</div>`:''}
      <div class="op461-tools"><div><b>上次收盘</b> ${esc(board.previous)}${d.calendar.previousVerified?'':'（推算）'}
         <span>${count} / ${board.rows.length} 项有数据</span></div><div class="op461-tabs">${tabs}</div></div>
      <div class="tablewrap"><table><thead><tr><th>证券</th><th>昨收</th>
        <th>${chosen===2?'开盘价':'竞价参考'}</th><th>状态</th><th>来源 · 北京时间</th>
        </tr></thead><tbody>${kept.slice(first,first+size).map(r=>item(r,board)).join('')}</tbody></table></div>
      <div class="op461-foot">
        <small>${busy?'正在获取行情…':count?'点击证券名称查看依据':'暂无已核验的昨收，可手动获取行情。'}</small>
        ${kept.length>size?`<div><button data-a="op461Prev" ${first?'':'disabled'}>上一页</button>
        <span>${1+first/size} / ${Math.ceil(kept.length/size)}</span>
        <button data-a="op461Next" ${first+size>=kept.length?'disabled':''}>下一页 ${icon('right',14)}</button></div>`:''}
      </div></section>`;
  }
  function detail(code) {
    const {state,esc,fmt,btn,modal}=RadarUI, d=state(), b=d.opening;
    const r=b?.rows.find(i=>i.code===code);
    if (!r) return false;
    const field=(key,value)=>`<div class="line"><span class="dim">${key}</span><b>${esc(value)}</b></div>`;
    modal(esc(title(r))+' · '+esc(b.label),
      `<div class="stack" data-op461="${esc(code)}">
        ${field('证券代码',code)}
        ${field(esc(b.previous)+' 收盘',fmt(r.close)+(r.close?' · '+(r.closeSource||'本地日线'):''))}
        ${field('行情源昨收参考',fmt(r.prev))}
        ${field(r.matched?'开盘成交价':'买卖同价参考',fmt(price(r)))}
        ${field('状态',r.halt||status(r,b))}
        ${field('行情来源',r.source?r.source+' · '+r.time:'暂无当日报价')}
        <small>${esc(reason(b))} 除权等情况可能使行情源昨收参考与实际收盘价不同。</small>
        <div class="btns">${btn('op461Update','更新数据','primary','refresh',code)}
        ${d.quotes.some(q=>q.code===code)?btn('op461Chart','查看已存行情','btn','',code):''}</div></div>`,'md');
    return true;
  }
  function move(action,value) {
    if(action==='op461Filter'){ filter=value; first=0; }
    else first+=action==='op461Next'?size:-size;
    RadarUI.render();
  }
  function comparison(row,key) {
    const r=row.references?.[key];
    if (!r) return '';
    const {fmt,esc}=RadarUI;
    const label=r.matched?'开盘成交':r.indicative?'竞价参考':'昨收参考';
    return `${label} ${fmt(price(r)??r.prev)}<small>${esc(r.time)}</small>`;
  }
  RadarUI.opening461={panel,detail,move,reset,comparison};
})();
