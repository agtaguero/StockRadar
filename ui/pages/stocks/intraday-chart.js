/* Price and volume use the exchange's minute slots. Missing observations split the line. */
(() => {
  'use strict';
  const {api,e,n,note,warn,delta,line,btn,empty,status}=RadarUI.Studio;
  const W=720,Y=160,H=222;
  const f=v=>Math.round(v*100)/100;
  const amount=v=>v>=1e8?n(v/1e8)+' 亿股':v>=1e4?n(v/1e4)+' 万股':n(v,0)+' 股';
  let last=null,serial=0;

  function reading(data,i){
    const r=data.points[i];
    const rate=data.prev?delta((r.close/data.prev-1)*100):'';
    const average=data.minute?`<span class="w50-avg">均价 <b>${n(r.avg)}</b></span>`:'';
    return `<strong>${e(r.label)}</strong><span>收盘 <b>${n(r.close)}</b></span>${rate}${average}<span>成交 <b>${amount(r.volume)}</b></span>`;
  }
  function accessible(data,i){
    const r=data.points[i];
    return e(`${r.label}，收盘 ${n(r.close)} 元，成交 ${amount(r.volume)}`);
  }
  function path(points,field){
    let trace='',prior;
    for(const row of points){
      if(row[field]==null){prior=null;continue;}
      trace+=(prior&&prior.slot+1===row.slot?'L':'M')+row.x+' '+row[field];
      prior=row;
    }
    return trace;
  }
  function plot(key,points,minute,prev){
    const closes=points.flatMap(r=>[r.close,...(r.avg!=null?[r.avg]:[])]);
    const hi=Math.max(...closes),lo=Math.min(...closes);
    const mid=prev||(hi+lo)/2;
    const radius=Math.max(0.01,hi-mid,mid-lo);
    const scale=minute?239:Math.max(1,points.length-1);
    const max=Math.max(1,...points.map(r=>r.volume));
    const ypos=v=>f(6+(mid+radius-v)/(2*radius)*(Y-12));
    let bars='',dots='';
    const bw=f(Math.min(19,W/(scale+1)*0.72));
    for(const [i,r] of points.entries()){
      r.x=f((r.slot-1)*W/scale);r.y=ypos(r.close);
      if(r.avg!=null)r.avgY=ypos(r.avg);
      const height=f(46*r.volume/max);
      const start=r.open??points[i-1]?.close??prev??r.close;
      const color=r.close>start?'#ef6566':r.close<start?'#20bf93':'#6385b6';
      bars+=`<rect x="${f(r.x-bw/2)}" y="${f(H-height)}" width="${bw}" height="${height}" fill="${color}"/>`;
      if(i===points.length-1||points[i-1]?.slot+1!==r.slot&&points[i+1]?.slot!==r.slot+1){
        dots+=`<circle cx="${r.x}" cy="${r.y}" r="3.5" fill="#83baff"/>`;
      }
    }
    const prior=last?.key===key?last.selected:null;
    const chosen=prior?points.findIndex(r=>r.label===prior):-1;
    const i=chosen<0?points.length-1:chosen;
    const item=points[i],trace=path(points,'y'),avg=path(points,'avgY');
    const focus=`<g class="w50-cross" transform="translate(${item.x},0)">
        <path d="M0 0V${H}" stroke="#afcff4" stroke-dasharray="4 4" vector-effect="non-scaling-stroke"/>
        <circle cy="${item.y}" r="5" fill="#66afff" stroke="white" stroke-width="1.2"/></g>`;
    const data=last={key,id:++serial,points,minute,prev,scale,selected:chosen<0?null:prior};
    const axis=minute?'<small>09:30</small><small>11:30 / 13:00</small><small>15:00</small>':
      `<small>${e(points[0].label)}</small><small>${e(points.at(-1).label)}</small>`;
    const lastSlot=points.at(-1).slot;
    const shade=minute?'':`<path d="${trace}L${W} ${Y}H0Z" fill="url(#w50-shade)"/>`;
    const boundary=minute?`<path d="M360 0V${H}" stroke="#385271" stroke-dasharray="4 5"/>`:'';
    return `<figure class="w50-curve w50-plot${data.selected?' inspect':''}" data-plot50="${data.id}">
      <figcaption>${reading(data,i)}</figcaption>
      <div class="w50-y">
        <b>${n(mid+radius)}</b><b>${n(mid)}</b><b>${n(mid-radius)}</b>
      </div>
      <div class="w50-field" tabindex="0" role="slider" aria-label="${minute?'分时':'收盘'}价，方向键查看前后数据"
          aria-valuemin="1" aria-valuemax="${points.length}" aria-valuenow="${i+1}" aria-valuetext="${accessible(data,i)}">
        <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">
          <defs><linearGradient id="w50-shade" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#529dff" stop-opacity=".25"/>
            <stop offset="1" stop-color="#529dff" stop-opacity="0"/></linearGradient></defs>
          <path d="M0 6H720M0 154H720M0 170H720" stroke="var(--line)" stroke-dasharray="5 4"/>
          <path d="M0 80H720" stroke="${prev?'#8198b2':'#30405b'}" stroke-dasharray="5 4"/>
          ${boundary}${shade}<g class="w50-bars">${bars}</g>
          <path d="${trace}" class="w50-route" stroke="var(--blue)"/>
          ${avg?`<path d="${avg}" class="w50-route avg" stroke="#eaae55"/>`:''}
          ${dots}${focus}
        </svg>
      </div>
      <div class="w50-x">${axis}</div>
      <small class="w50-count">${minute?points.length+' / '+lastSlot:points.length+' 日'}</small>
    </figure>`;
  }
  function graph(d,span){
    const rows=d.chart.slice(-span);
    if(rows.length<2){
      const msg=rows.length?'仅有 '+rows[0].day+' 的收盘记录，至少需要两天。':'暂无已确认的日线。';
      const update=d.demo?'':btn('section',d.sections.bars==='请求中'?'正在补日线…':'补日线与盘口','btn','trend',!!d.active,'refresh');
      return line(note(msg),update);
    }
    const points=rows.map((r,i)=>({label:r.day,slot:i+1,close:r.close,volume:r.volume}));
    return plot(d.code+':'+span,points,false,null)+
      note(`${d.barSource} · 未复权收盘价 · 日线按已有日期排列，停牌或缺日可能不连续`);
  }
  function intraday(d,s){
    const state=s.line||{},v=state.series;
    const auto=api().state().config.auto&&!state.paused;
    const tools=d.demo?'':state.busy?btn('stopLine','停止','link'):
      (auto?btn('stopLine','暂停分时','link'):'')+btn('refreshLine',state.paused?'恢复分时':'刷新分时','link');
    const title=state.busy?'正在取得完整分钟…':v?`${RadarUI.sourceLabel(v.source)} · ${v.time} · ${v.quality}`:'分时按需加载';
    const header=line(note(title),tools)+(state.issue?note(state.issue):'');
    if(!v)return header+(state.busy?'':empty('暂无可核对的完整分钟，请稍后刷新。'));
    const points=v.points.map(([slot,label,open,high,low,close,volume,avg])=>({slot,label,open,high,low,close,volume,avg}));
    const refs=[v.prev?'昨收 '+n(v.prev):'缺昨收参考',points.at(-1).avg!=null?'橙线为累计成交均价':'均价仅显示资料完整的区段'];
    if(v.auction)refs.push('收盘竞价 15:00 撮合');
    if(v.gaps)refs.push('中间缺 '+v.gaps+' 分钟');
    if(!d.demo&&auto)refs.push('盘中每分钟更新');
    return header+(v.notice?warn(v.notice):'')+
      plot(d.code+':'+v.time.slice(0,10),points,true,v.prev)+note(refs.join(' · '))+
      (v.quality==='已过期'?status('分时已过期，请核对时间后使用','wait'):'');
  }
  function move(el,i,select){
    const figure=el.closest('[data-plot50]'),data=last;
    if(!figure||Number(figure.dataset.plot50)!==data?.id)return;
    const idx=Math.min(data.points.length-1,Math.max(0,i));
    const row=data.points[idx];
    data.selected=select?row.label:null;
    figure.classList.toggle('inspect',!!select);
    if(String(idx+1)===el.getAttribute('aria-valuenow'))return;
    figure.querySelector('figcaption').innerHTML=reading(data,idx);
    const cross=figure.querySelector('.w50-cross');
    cross.setAttribute('transform',`translate(${row.x},0)`);
    cross.querySelector('circle').setAttribute('cy',row.y);
    el.setAttribute('aria-valuenow',idx+1);
    el.setAttribute('aria-valuetext',row.label+'，收盘 '+n(row.close)+' 元，成交 '+amount(row.volume));
  }
  RadarUI.events.onPage('profile50', 'keydown',ev=>{
    const el=ev.target.closest('.w50-field[role=slider]');
    if(!el||!last||ev.ctrlKey||ev.altKey||ev.metaKey||ev.isComposing)return;
    const i=Number(el.getAttribute('aria-valuenow'))-1;
    const to={ArrowLeft:i-1,ArrowRight:i+1,Home:0,End:last.points.length-1};
    if(!Object.hasOwn(to,ev.key))return;
    ev.preventDefault();ev.stopPropagation();move(el,to[ev.key],true);
  });
  RadarUI.events.onPage('profile50', 'pointermove',ev=>{
    const el=ev.target.closest('.w50-field[role=slider]');
    if(!el||!last)return;
    const box=el.getBoundingClientRect();
    const slot=1+(ev.clientX-box.left)/Math.max(1,box.width)*last.scale;
    const list=last.points;
    let lo=0,hi=list.length-1;
    while(lo<hi){
      const mid=(lo+hi)>>1;
      if((list[mid].slot+list[mid+1].slot)/2<slot)lo=mid+1;else hi=mid;
    }
    move(el,lo,true);
  },{passive:true});
  function reset(ev){
    const el=ev.target;
    if(last&&el.matches?.('.w50-field[role=slider]')&&document.activeElement!==el)move(el,last.points.length-1,false);
  }
  RadarUI.events.onPage('profile50', 'pointerleave',reset,true);
  RadarUI.events.onPage('profile50', 'focusout',reset,true);
  RadarUI.Timeline50={graph,intraday};
})();
