/* Inspect local account marks without asking the model or refetching its evidence on hover. */
(() => {
  'use strict';
  const {e,n,btn,table,note,empty,delta}=RadarUI.Studio;
  const cash=v=>v==null?'—':n(v/100);
  const fmt=v=>v==null?'—':n(v,4).replace(/(\.\d\d)00$/,'$1').replace(/(\.\d\d\d)0$/,'$1')+'%';
  const day=r=>r.time.slice(0,10);
  const stamp=r=>r.time.slice(5);
  const frame=()=>document.querySelector('#cloud50View [data-curve50]');
  const slider=()=>frame()?.querySelector('[data-path50]');
  const local=(key,label,attrs='',cls='link')=>`<button type="button" class="${cls}" data-curve-act="${key}" ${attrs}>${label}</button>`;
  let getState;
  const current=()=>getState?.()?.trace;
  function prepare(s,a){
    const trace=a.trace;
    if(!trace?.points.length){s.trace=null;return;}
    const rows=trace.points.map(([seq,time,equity,rate,base,carried])=>({
      seq,time,equity,rate,base,carried,fills:trace.links[seq]||[]
    }));
    const id=a.example?'offline':a.id,prior=s.trace?.id===id?s.trace:null;
    const scope=prior?.scope||'',selected=prior?.selected??null;
    const t=s.trace={id,rows,dates:a.dates,worst:trace.worst,legacy:trace.legacy,
      baseName:a.example?'示例指数':'沪深 300',selected,selectedTime:prior?.selectedTime||''};
    const days=t.days=new Set(rows.map(day));
    range(t,days.has(scope)?scope:'');
    return t;
  }
  function range(t,scope){
    // This change replaces the slider element. Do not let a pending callback for
    // the detached element absorb the next move on its replacement.
    if(t.request!=null)cancelAnimationFrame(t.request);
    t.request=t.preview=null;
    t.scope=scope;
    const series=t.series=scope?t.rows.filter(r=>day(r)===scope):t.rows;
    const values=series.flatMap(r=>[r.rate,r.base]).filter(Number.isFinite);
    t.high=Math.max(0,...values);t.low=Math.min(0,...values);
    t.fills=[];t.indices=new Map();
    let last=-1;
    series.forEach((r,i)=>{
      if(r.fills.length){last=i;t.fills.push(i);}
      r.last=last;t.indices.set(r.seq,i);
    });
    // A more recent observation may replace the minute's last ordinary mark.
    if(t.selected!=null&&!t.indices.has(t.selected)){
      t.selected=series.find(r=>r.time.slice(0,16)===t.selectedTime?.slice(0,16))?.seq??null;
    }
    t.index=t.indices.get(t.selected)??series.length-1;
    t.visible=t.index;
    t.selectedTime=t.selected==null?'':series[t.index].time;
  }
  const reading=(t,r)=>r.time+'，权益 '+cash(r.equity)+' 元，累计 '+fmt(r.rate)+'，'+t.baseName+' '+fmt(r.base);
  const hasPrev=(t,i)=>t.fills.length>0&&t.fills[0]<i;
  const hasNext=(t,i)=>t.fills.length>0&&t.fills.at(-1)>i;
  const x=(t,i)=>t.series.length===1?500:+(i*1000/(t.series.length-1)).toFixed(2);
  const y=(t,v)=>t.high===t.low?100:+(18+164*(t.high-v)/(t.high-t.low)).toFixed(2);
  function separate(a,b){
    // Break lines overnight, across lunch and when the book has a longer sampling gap.
    return day(a)!==day(b)||a.time.slice(11,13)<'12'&&b.time.slice(11,13)>='12'||
      Date.parse(b.time.replace(' ','T')+'Z')-Date.parse(a.time.replace(' ','T')+'Z')>240000;
  }
  function plot(t){
    const {series,low,high,indices,worst}=t;
    const route={rate:'',base:''};
    let trades='',dates='',annotation='',gap=false,label=-170;
    const peak=indices.get(worst?.peak),trough=indices.get(worst?.trough);
    if(peak!=null&&trough!=null){
      annotation=`<rect fill="var(--loss50)" x="${x(t,peak)}" y="0" width="${x(t,trough)-x(t,peak)}" height="200"/>`;
    }
    for(let i=0;i<series.length;i++){
      const r=series[i],prev=series[i-1],xx=x(t,i),yy=y(t,r.rate);
      const start=!prev||separate(prev,r);
      if(prev&&start)gap=true;
      const newDay=!prev||day(prev)!==day(r),at=r.time.slice(11,16);
      const timeTick=t.scope&&(!prev||at!==prev.time.slice(11,16)&&(start||['00','30'].includes(at.slice(3))));
      if(i&&(newDay||timeTick&&start))annotation+=`<path d="M${xx} 0V200" class="t50-split"/>`;
      if((newDay||timeTick)&&xx-label>=116&&xx<940){
        dates+=`<small style="left:${xx/10}%">${e(t.scope?at:day(r).slice(5))}</small>`;label=xx;
      }
      for(const k of ['rate','base']){
        if(!Number.isFinite(r[k]))continue;
        const move=start||!Number.isFinite(prev[k]);
        // A short stroke also shows isolated samples beside gaps.
        route[k]+=(move?'M':'L')+xx+' '+y(t,r[k])+(move?'h.01 ':' ');
      }
      if(i===peak||i===trough)trades+=`<circle class="t50-risk" cx="${xx}" cy="${yy}" r="5"/>`;
      if(r.fills.some(f=>f.side==='买入'))trades+=`<path fill="var(--red)" d="M${xx} ${yy+3}l-6 10h12z"/>`;
      if(r.fills.some(f=>f.side==='卖出'))trades+=`<path fill="var(--green)" d="M${xx} ${yy-3}l-6 -10h12z"/>`;
    }
    const r=series[t.index];
    const cursor=`<line y1="0" y2="200"/><circle r="4" cy="${y(t,r.rate)}"/>`;
    const coincident=series.every(r=>r.base===r.rate||r.base==null);
    return `<div class="t50-plot"><div role="slider" tabindex="0" data-path50 aria-label="按左右方向键查看估值采样，按 Home 或 End 到首尾" aria-valuemin="1" aria-valuemax="${series.length}" aria-valuenow="${t.index+1}" aria-valuetext="${e(reading(t,r))}">
      <svg viewBox="0 0 1000 200" preserveAspectRatio="none" aria-hidden="true">
        ${annotation}<path class="t50-zero" d="M0 ${y(t,0)}H1000"/>
        <path class="t50-route" d="${route.rate}"/>
        ${route.base?`<path class="t50-route base" d="${route.base}" ${coincident?'stroke-dasharray="4 6"':''}/>`:''}
        ${trades}<g class="t50-pointer" transform="translate(${x(t,t.index)} 0)">${cursor}</g>
      </svg><div class="t50-dates">${dates}</div></div>
      <div class="t50-limits"><small>${fmt(high)}</small><small>${fmt(low)}</small></div></div>
      ${note('横轴为保留的估值顺序，单日仍显示本轮累计收益。'+(gap?'跨时段或间隔超过 4 分钟时断线。':'')+'移动预览，点击固定并更新下方成交，方向键逐点查看。')}`;
  }

  function movement(t,r){
    if(r.last<0)return note(t.legacy?'旧记录未保存对应成交时点。':t.scope?'当天截至这里还没有成交。':'截至这里还没有成交。');
    const group=t.series[r.last];
    const subtitle=r===group?'本次估值的成交':'此前最近一组成交 · '+stamp(group);
    return `<div class="t50-linked"><b>${subtitle}</b>${table(['股票','成交行情时刻','方向 / 股数','成交价','费用 / 元','现金变动 / 元','依据'],
      group.fills.map(f=>[e(f.name)+note(f.code),e(f.time.slice(11)),
        `<span class="${f.side==='买入'?'up':'dn'}">${e(f.side)}</span> ${n(f.qty,0)}`,cash(f.price),cash(f.fees),delta(f.cashFlow/100,''),
        btn('number','判断 #'+f.decision,'link',f.decision)]))}</div>`;
  }
  function values(t,r){
    return `<strong>${stamp(r)}</strong><span>权益 ${cash(r.equity)} 元</span><span>累计 ${fmt(r.rate)}</span>
      <span>${t.baseName} ${fmt(r.base)}</span>${r.carried?`<span class="gold">${r.carried} 只沿用旧估值</span>`:''}`;
  }
  function options(t){
    const dayButton=(d,label)=>local('scope',label,`data-day="${e(d)}" aria-pressed="${d===t.scope}" ${d&&!t.days.has(d)?'disabled':''}`,d===t.scope?'on':'');
    return `<div class="t50-flex"><div class="seg">${dayButton('','全程')}${t.dates.map(d=>dayButton(d,e(d.slice(5)))).join('')}</div>
      <div class="t50-links">${local('prev','上一组成交',hasPrev(t,t.index)?'':'disabled')+
        local('next','下一组成交',hasNext(t,t.index)?'':'disabled')+local('latest','到最新')}</div></div>`;
  }
  function risk(t){
    const w=t.worst;
    if(!w)return '';
    const first=w.peak==null?(w.initial?'初始资金':'高点时刻未记录'):local('peak',e(w.start.slice(5)));
    return `<div class="t50-fall"><span>全程最大回撤 <b>${fmt(w.rate)}</b></span>
      <span>${first} → ${local('trough',e(w.end.slice(5)))}</span>
      <span>权益减少 ${cash(w.drop)} 元${w.carried?' · 含沿用估值':''}</span></div>`;
  }
  function body(t){
    const r=t.series[t.index];
    return options(t)+risk(t)+`<div class="t50-key"><span>虚拟账户</span><span>${t.baseName}</span>
        <span><b class="up">▲</b> 买入</span><span><b class="dn">▼</b> 卖出</span>
        <small>${n(t.series.length,0)} 个估值点</small></div>
      <div class="t50-value">${values(t,r)}</div>`+plot(t)+
      `<div class="t50-events">${movement(t,r)}</div>`+
      (t.legacy?note('旧记录缺少完整成交标记或采样来源，请以账本和原始记录为准。'):'');
  }
  function paint(t,i,pin=false){
    const el=frame(),field=slider();
    if(!field||t!==current()||i<0||i>=t.series.length)return;
    if(!pin&&t.visible===i)return;
    t.visible=i;
    const r=t.series[i];
    const cursor=field.querySelector('g.t50-pointer');
    cursor.setAttribute('transform','translate('+x(t,i)+' 0)');
    cursor.querySelector('circle').setAttribute('cy',y(t,r.rate));
    field.setAttribute('aria-valuenow',i+1);
    field.setAttribute('aria-valuetext',reading(t,r));
    el.querySelector('.t50-value').innerHTML=values(t,r);
    if(!pin)return;
    t.index=i;t.selected=r.seq;t.selectedTime=r.time;
    el.querySelector('.t50-events').innerHTML=movement(t,r);
    el.querySelector('[data-curve-act=prev]').disabled=!hasPrev(t,i);
    el.querySelector('[data-curve-act=next]').disabled=!hasNext(t,i);
  }
  function render(s,a){
    const t=prepare(s,a);
    if(!t)return empty('取得第一笔有效估值后显示收益曲线。');
    if(slider()===document.activeElement)requestAnimationFrame(()=>{
      if(current()===t&&document.activeElement===document.body)slider()?.focus({preventScroll:true});
    });
    return `<section class="t50" data-curve50>${body(t)}</section>`+
      note(a.index.since?'基准起点 '+a.index.since+' · '+n(a.index.start)+' 点，最近 '+a.index.asof+' · '+n(a.index.mark)+' 点。':'尚未取得基准。');
  }

  function point(t,el,clientX,magnet){
    const rect=el.getBoundingClientRect();
    const value=(clientX-rect.left)/Math.max(1,rect.width);
    let i=Math.min(t.series.length-1,Math.max(0,Math.round(value*(t.series.length-1))));
    if(magnet){
      let best=8;
      for(const j of t.fills){
        const dx=Math.abs(x(t,j)/1000-value)*rect.width;
        if(dx<best){i=j;best=dx;}
      }
    }
    return i;
  }
  RadarUI.events.onPage('cloud50', 'pointermove',ev=>{
    const el=ev.target.closest?.('[data-path50]'),t=current();
    if(!el||!t||ev.pointerType==='touch')return;
    t.preview=ev.clientX;
    if(t.request!=null)return;
    t.request=requestAnimationFrame(()=>{
      t.request=null;
      if(t.preview!=null&&el.isConnected)paint(t,point(t,el,t.preview,false));
    });
  },{passive:true});
  RadarUI.events.onPage('cloud50', 'pointerout',ev=>{
    const el=ev.target.closest?.('[data-path50]'),t=current();
    if(!el||!t||ev.relatedTarget instanceof Node&&el.contains(ev.relatedTarget))return;
    t.preview=null;paint(t,t.index);
  });
  RadarUI.events.onPage('cloud50', 'keydown',ev=>{
    const el=ev.target.closest?.('[data-path50]'),t=current();
    if(!el||!t)return;
    const i=t.index,last=t.series.length-1;
    const next={ArrowLeft:i-1,ArrowDown:i-1,ArrowRight:i+1,ArrowUp:i+1,Home:0,End:last,PageUp:i+10,PageDown:i-10}[ev.key];
    if(next==null)return;
    ev.preventDefault();t.preview=null;
    paint(t,Math.max(0,Math.min(last,next)),true);
  });
  RadarUI.events.onPage('cloud50', 'click',ev=>{
    const root=ev.target.closest?.('[data-curve50]'),t=current();
    if(!root||!t)return;
    const el=ev.target.closest?.('[data-path50]'),button=ev.target.closest?.('[data-curve-act]');
    t.preview=null;
    if(el)return paint(t,point(t,el,ev.clientX,true),true);
    if(!button)return;
    const k=button.dataset.curveAct;
    if(k==='scope'||k==='peak'||k==='trough'){
      if(k==='scope'){t.selected=null;t.selectedTime='';range(t,button.dataset.day);}
      else{t.selected=t.worst[k];range(t,'');}
      root.innerHTML=body(t);
      const target=k==='scope'?root.querySelector('[aria-pressed=true]'):slider();
      target?.focus({preventScroll:true});
      return;
    }
    const target=k==='prev'?t.fills.filter(x=>x<t.index).at(-1):k==='next'?t.fills.find(x=>x>t.index):t.series.length-1;
    if(target!=null)paint(t,target,true);
    if(k==='latest')t.selected=null;
  });
  RadarUI.Trace50={render,connect:get=>{getState=get;}};
})();
