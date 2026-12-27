/* Local coverage only. Dates, trading sessions and archive eligibility come from the same query. */
(() => {
  'use strict';
  const ui=()=>RadarUI, $=id=>document.getElementById(id), root=()=>$('calendar31View');
  const esc=x=>ui().esc(x), icon=(key,size=15)=>ui().icon(key,size);
  const scopes={all:'自选与持仓',watch:'仅自选',positions:'仅持仓',single:'单只'};
  const items={bars:'日线',stock:'资金',value:'估值',report:'财报'};
  const metrics={complete:'四项齐全',...items};
  const count=x=>ui().fmt(x,0);
  const pct=(r,k='complete')=>{
    if(!r.total)return '—';
    const n=100*r[k]/r.total;
    if(n>0&&n<0.1)return '＜0.1%';
    if(n<100&&n>99.9)return '＞99.9%';
    return ui().fmt(n,1)+'%';
  };
  const act=(key,label,val='',cls='link',off=false)=>
    `<button type="button" class="${cls}" data-c31="${key}" data-val="${esc(val)}" ${off?'disabled':''}>${label}</button>`;
  const tabs=(key,labels,value)=>`<div class="seg">${Object.entries(labels).map(([k,t])=>
    act(key,t,k,k===String(value)?'on':'')).join('')}</div>`;
  const closed=r=>r.session&&r.closed;
  let s;
  const resetPage=()=>{
    s={meta:null,query:null,data:null,busy:false,loading:false,stopping:false,progress:'',error:'',
      date:'',cursor:0,filter:'all',page:null,pageError:'',serial:0,reveal:false};
  };
  resetPage();

  function tools(){
    const x=s.query;
    const symbol=x.scope==='single'?`<input id="c31Code" aria-label="股票代码" autocomplete="off"
      required pattern="[0-9]{6}" maxlength="6" placeholder="股票代码" value="${esc(x.code)}">`:'';
    return `<form class="c31-line" id="c31Form">${tabs('scope',scopes,x.scope)}${symbol}
      <button class="btn" type="submit">${icon('refresh')}${symbol?'查询':'重新统计'}</button>
      <div class="grow"></div>${ui().tag(s.meta.demo?'示例数据':'本地统计',s.meta.demo?'wait':'good')}
      ${act('go',icon('schedule31')+'自动更新','schedule31','btn')}
      ${act('go',icon('joint30')+'联合回测','joint30','btn')}</form>`;
  }
  function picker(){
    const m=s.query.month,latest=s.meta.latest.slice(0,7);
    const year=m.slice(0,4),last=Number(s.meta.lastMonth.slice(0,4)),first=Number(s.meta.firstMonth.slice(0,4));
    const years=Array.from({length:last-first+1},(_,i)=>String(last-i));
    const months=Array.from({length:12},(_,i)=>year+'-'+String(i+1).padStart(2,'0'))
      .filter(v=>v>=s.meta.firstMonth&&v<=s.meta.lastMonth);
    return `<div class="c31-line c31-picker">
      ${act('month','上月',-1,'btn',m<=s.meta.firstMonth)}
      <select id="c31Year" aria-label="年份">${years.map(y=>
        `<option value="${y}" ${y===year?'selected':''}>${y} 年</option>`).join('')}</select>
      <select id="c31Month" aria-label="月份">${months.map(v=>
        `<option value="${esc(v)}" ${v===m?'selected':''}>${esc(v.slice(5))} 月</option>`).join('')}</select>
      ${act('month','下月',1,'btn',m>=s.meta.lastMonth)}
      ${act('latest','最近收盘',latest,'link',latest===m)}
    </div>`;
  }
  function overview(d){
    const a=d.summary;
    return `<section class="panel c31-overview">
      <div class="c31-summary"><div><small>${esc(d.month)} · 月内四项齐全率</small>
        <strong>${pct(a)}</strong><small>${count(a.complete)} / ${count(a.total)} 个样本齐全</small></div>
      ${Object.entries(items).map(([k,t])=>`<div class="c31-${k}"><small>${t}完整率</small>
        <strong>${pct(a,k)}</strong><div class="c31-meter"><i style="width:${a.total?a[k]*100/a.total:0}%"></i></div>
        <small>${count(a[k])} / ${count(a.total)}</small></div>`).join('')}</div>
      <div class="c31-line c31-scope"><small>${d.scope==='single'?esc(d.code):'当前'+scopes[d.scope]} · 沪深去重，排除黑名单</small>
        <b>${count(d.stockCount)} 只 × ${d.sessionCount} 个已收盘交易日</b>
        <div class="grow"></div><small>北京时间 ${esc(d.checked)} · 资料更新后请重新统计</small></div></section>`;
  }
  function calendar(d){
    const start=(new Date(d.month+'-01T00:00:00Z').getUTCDay()+6)%7;
    const cells=d.days.map((r,i)=>{
      const valid=closed(r), chosen=s.date===r.date, n=i+1;
      const kind=!valid||!r.total?'off':!r.complete?'none':r.missing?'part':'full';
      const ratio=valid&&r.total?count(r.complete)+'/'+count(r.total):'—';
      const text=valid?(r.total>999?pct(r):ratio):r.session?(r.date===s.meta.today?'未收盘':'未到期'):'休市';
      const title=r.date+' · '+(valid?(r.total?'齐全 '+ratio+' 只，'+pct(r):'无样本'):r.label)+(r.verified?'':' · 日历估算');
      return `<button class="c31-cell c31-${kind}" type="button" data-c31="day" data-val="${esc(r.date)}"
        ${!i?'style="grid-column:'+(start+1)+'"':''} ${valid?'':'disabled'} title="${esc(title)}"
        aria-label="${esc(title)}" aria-pressed="${chosen}"><b>${n}</b><span>${text}</span></button>`;
    }).join('');
    return `<section class="panel c31-calendar">
      <div class="c31-line">${picker()}<div class="grow"></div><small>${d.stockCount>999?'四项齐全率':'齐全 / 总只数'}</small></div>
      <div class="c31-week">${Array.from('一二三四五六日',v=>'<small>周'+v+'</small>').join('')}</div>
      <div class="c31-days">${cells}</div>
      <div class="c31-line c31-key"><small class="c31-full">全部齐全</small><small class="c31-part">部分齐全</small>
        <small class="c31-none">无一齐全</small><div class="grow"></div>
        <small>${d.estimated?'含估算交易日':'点选交易日查看明细'}</small></div>
    </section>`;
  }

  // Five aligned panels keep coincident series visible, including flat zero and full histories.
  function trend(d){
    const rows=d.trend, last=rows.length-1;
    const head=`<div class="c31-line"><h2>完整度趋势</h2><div class="grow"></div>
      ${tabs('window',{20:'20 日',60:'60 日',120:'120 日'},d.window)}</div>`;
    const series=!d.stockCount?[]:Object.entries(metrics).map(([k,t])=>{
      const pts=rows.map((r,i)=>`${i*100/(last||1)},${100-100*r[k]/r.total}`).join(' ');
      return `<div class="c31-track c31-${k}"><span>${t}</span>
        <div class="c31-spark"><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <polygon points="0,100 ${pts} 100,100" fill="currentColor" opacity=".1"/>
          <polyline points="${pts}" vector-effect="non-scaling-stroke" fill="none" stroke="currentColor"
            stroke-linejoin="round" stroke-width="1.8"/></svg><i></i></div>
        <b id="c31Value-${k}"></b></div>`;
    });
    const body=rows.length&&d.stockCount?`
      <div class="c31-line c31-note"><small>${esc(rows[0].date)} 至 ${esc(rows[last].date)}</small>
        <div class="grow"></div><small>各项 0–100%</small></div>
      <div id="c31Chart" role="slider" aria-label="逐日完整率" tabindex="0" aria-valuemin="0"
        aria-valuemax="${last}">${series.join('')}</div>
      <div class="c31-line c31-key"><small>悬停或按 ← → 查看</small><div class="grow"></div>
        ${act('locate','<span id="c31Point"></span> 查明细'+icon('right',13))}</div>`:
      `<div class="empty">${d.stockCount?'暂无已收盘交易日。':'当前范围没有股票，完整率显示为「—」。'}
        ${!d.stockCount?'<div class="c31-line">'+act('go','我的自选','star')+act('go','持仓管理','wallet')+'</div>':''}</div>`;
    return `<section class="panel c31-trend">${head}${body}</section>`;
  }
  function cursor(i){
    const el=$('c31Chart');
    if(!el)return;
    const list=s.data.trend;
    s.cursor=Math.max(0,Math.min(i,list.length-1));
    const r=list[s.cursor], labels=[r.date];
    el.style.setProperty('--c31-x',100*s.cursor/(list.length-1||1)+'%');
    for(const [k,t] of Object.entries(metrics)){
      const b=$('c31Value-'+k);
      b.textContent=pct(r,k);
      b.title=count(r[k])+' / '+count(r.total)+' 只';
      b.parentElement.style.setProperty('--c31-y',(100-100*r[k]/r.total)+'%');
      labels.push(t+b.textContent);
    }
    el.setAttribute('aria-valuenow',s.cursor);
    el.setAttribute('aria-valuetext',labels.join('，'));
    $('c31Point').textContent=r.date;
  }
  function details(){
    const d=s.data,r=d.days.find(row=>row.date===s.date);
    if(!r||!d.stockCount)return `<div class="empty">${!d.stockCount?'暂无股票样本。请添加自选、录入持仓或查询单只股票。':'所选月份尚无已收盘交易日。'}</div>`;
    const top=`<div class="c31-line c31-heading"><h2>${esc(r.date)} · 每日明细</h2>
      <small>齐全 ${count(r.complete)} 只 · 有缺项 ${count(r.missing)} 只</small><div class="grow"></div>
      ${tabs('filter',{missing:'仅缺项',all:'全部股票'},s.filter)}</div>`;
    if(s.pageError)return top+`<div role="alert" class="empty gold">${esc(s.pageError)}${act('retry','重试')}</div>`;
    const p=s.page;
    if(!p)return top+'<div role="status" class="empty">读取中…</div>';
    if(!p.total)return top+'<div class="empty">这一天没有缺项。'+act('filter','查看全部股票','all')+'</div>';
    const pager=p.pages>1?`<div class="c31-line c31-pager">${act('page','上一页',p.page-1,'btn',p.page<=1)}
      <small>第 ${p.page} / ${p.pages} 页 · 共 ${count(p.total)} 只</small>${act('page','下一页',p.page+1,'btn',p.page>=p.pages)}</div>`:'';
    return top+`<table class="c31-table"><thead><tr><th>股票代码</th>
      <th>日线</th><th>资金</th><th>估值</th><th>财报</th><th>缺项说明</th><th>历史档案</th><th>单只回测</th></tr></thead>
      <tbody>${p.rows.map(row=>`<tr><td>${esc(row.code)}</td>
        ${Object.keys(items).map(k=>row[k]?'<td class="c31-yes">齐</td>':'<td class="c31-no">缺</td>').join('')}
        <td>${esc(row.missing.join('、')||'—')}</td><td>${['stock','value','report'].map(k=>
          act('history',items[k],row.code+'|'+k)).join('')}</td>
        <td>${act('joint','带入代码',row.code)}</td></tr>`).join('')}</tbody></table>${pager}`;
  }
  const help=`<details class="panel c31-help"><summary>怎样判断数据齐全？</summary>
    <p>每只股票每个已收盘交易日算一个样本，含停牌和缺日。四项齐全率为四项都完整的样本数除以全部样本数。无样本时显示「—」。</p>
    <p>日线须有效且已确认收盘。资金看当日主力、大单和超大单净流入，估值看当日 PE、PB 和行业。财报看当时可读的最新报告期，核对加权 ROE、营收同比、归母净利润同比、资产负债率、毛利率和经营现金流净额。</p>
    <p>资金、估值和财报按北京时间当天结束前已知的版本核对，今天截至查询时。补采和修订不会提前生效。日线使用当前本地记录。趋势截至所选月末或最近收盘日，取较早者。</p>
    <p>联合回测按实际策略判断可用区间，技术指标预热或多日窗口也会影响结果。此处的四项齐全率仅说明基础资料覆盖情况。</p></details>`;
  function markup(){
    if(s.loading)return '<div role="status" class="panel empty">正在读取本地范围…</div>';
    if(s.busy)return `<section class="panel empty"><span id="c31Progress" role="status">${esc(s.progress||'正在统计本地档案…')}</span>
      <div>${act('stop',s.stopping?'正在停止…':'停止统计','','btn',s.stopping)}</div></section>`;
    const top=s.meta?tools():'';
    if(s.error)return top+`<div role="alert" class="panel empty"><div>${s.meta?picker():''}</div>
      <span class="gold">${esc(s.error)}</span>${act('reset','恢复默认查询')}</div>`;
    if(!s.data)return top+'<div class="panel empty">准备统计…</div>';
    return top+overview(s.data)+`<div class="c31-grid">${calendar(s.data)}${trend(s.data)}</div>
      <section class="panel" id="c31Details">${details()}</section>${help}`;
  }
  function draw(){
    if(!root())return;
    root().innerHTML=markup();
    root().toggleAttribute('aria-busy',s.loading||s.busy);
    cursor(s.cursor);
  }
  async function page(n=1){
    const mem=s,serial=++s.serial,reveal=s.reveal;
    s.reveal=false;
    s.page=null;s.pageError='';
    const paint=()=>{if($('c31Details'))$('c31Details').innerHTML=details();};
    paint();
    if(!s.date||!s.data.stockCount)return;
    try{
      const value=await ui().call('pageCalendar31',{id:s.data.id,day:s.date,page:n,filter:s.filter});
      if(s!==mem||s.serial!==serial)return;
      s.page=value;
    }catch(e){
      if(s!==mem||s.serial!==serial)return;
      s.pageError=e.message;
    }
    paint();
    if(reveal)$('c31Details')?.querySelector('tbody tr')?.scrollIntoView({block:'nearest'});
  }
  function select(day,focus=false){
    const d=s.data,days=d.days.filter(closed);
    const r=day&&day.startsWith(d.month)?days.findLast(v=>v.date<=day)||days[0]:days.at(-1);
    s.date=r?.date||'';
    s.filter=r?.missing?'missing':'all';
    const i=d.trend.findIndex(x=>x.date===s.date);
    s.cursor=i<0?d.trend.length-1:i;
    s.page=null;s.pageError='';
    draw();page();
    if(focus)root()?.querySelector('.c31-cell[aria-pressed=true]')?.focus({preventScroll:true});
  }
  const matches=(r,x)=>r&&r.scope===x.scope&&r.month===x.month&&r.window===x.window&&
    (x.scope!=='single'||r.code===x.code);
  function complete(result,error){
    s.busy=false;s.stopping=false;s.progress='';
    if(error||!result||result.demo===ui().live()){
      s.error=error||'行情库已变更，请重新统计。';s.data=null;
      return draw();
    }
    // A deep link can change the requested scope while an earlier task is in flight.
    if(!matches(result,s.query))return query();
    s.error='';s.data=result;
    select(s.date);
  }
  async function query(changes={}){
    if(s.busy||s.loading)return;
    const mem=s,x=s.query,serial=++s.serial;
    Object.assign(x,changes);
    if(x.scope==='single'&&$('c31Code'))x.code=$('c31Code').value.trim();
    s.busy=true;s.progress='';s.error='';s.data=null;
    draw();
    try{
      const args={scope:x.scope,month:x.month,window:x.window};
      if(x.scope==='single')args.code=x.code;
      await ui().call('runCalendar31',args);
    }catch(e){
      if(mem===s&&s.serial===serial)complete(null,e.message);
    }
  }
  async function stop(){
    const mem=s,serial=s.serial;
    s.stopping=true;draw();
    try{await ui().call('stopCalendar31');}
    catch(e){
      if(mem!==s||s.serial!==serial||!s.busy)return;
      s.stopping=false;draw();ui().toast(e.message);
    }
  }
  function applyParams(x,params){
    if(params.code){x.code=params.code;x.scope='single';}
    if(Object.hasOwn(scopes,params.scope))x.scope=params.scope;
    if(params.month||params.day)x.month=params.day?.slice(0,7)||params.month;
    if(params.window)x.window=Number(params.window);
    if(params.day)s.date=params.day;
  }
  const pageHtml=()=>`<div id="calendar31View">${markup()}</div>`;
  const openPage=async(params={})=>{
    if(s.busy){applyParams(s.query,params);return draw();}
    const mem=s,serial=++s.serial;
    s.loading=true;s.error='';draw();
    try{
      const m=await ui().call('calendar31');
      if(s!==mem||serial!==s.serial)return;
      s.meta=m;s.loading=false;
      const x=s.query={...(s.query||m.defaults)};
      applyParams(x,params);
      s.busy=m.busy;s.progress=m.progress;
      if(m.busy)return draw();
      const r=m.result;
      if(matches(r,x))return complete(r);
      return query();
    }catch(e){
      if(s!==mem||serial!==s.serial)return;
      s.loading=false;s.busy=false;s.error=e.message;draw();
    }
  };
  const onMessage=msg=>{
    if(msg.state&&root()&&!s.meta&&!s.loading&&!s.error)return openPage();
    if(!s.busy)return;
    if(msg.calendarProgress31){
      s.progress=msg.calendarProgress31;
      if($('c31Progress'))$('c31Progress').textContent=s.progress;
    }
    if(msg.calendarReady31)complete(msg.calendarResult31,msg.calendarError31);
  };

  function locate(){
    s.reveal=true;
    const day=s.data.trend[s.cursor].date;
    if(day.startsWith(s.query.month))return select(day,true);
    s.date=day;query({month:day.slice(0,7)});
  }
  RadarUI.events.onPage('calendar31', 'pointermove',e=>{
    const spark=e.target.closest('#c31Chart .c31-spark');
    if(!spark)return;
    const box=spark.getBoundingClientRect();
    cursor(Math.round((e.clientX-box.left)*(s.data.trend.length-1)/box.width));
  });
  RadarUI.events.onPage('calendar31', 'keydown',e=>{
    if(e.target.id!=='c31Chart')return;
    const moves={ArrowLeft:s.cursor-1,ArrowRight:s.cursor+1,Home:0,End:s.data.trend.length-1};
    if(Object.hasOwn(moves,e.key)){e.preventDefault();cursor(moves[e.key]);}
    if(e.key==='Enter'){e.preventDefault();locate();}
  });
  RadarUI.events.onPage('calendar31', 'submit',e=>{
    if(e.target.id!=='c31Form')return;
    e.preventDefault();
    return query($('c31Code')?{code:$('c31Code').value.trim()}:{});
  });
  RadarUI.events.onPage('calendar31', 'change',e=>{
    if(e.target.id==='c31Month')return query({month:e.target.value});
    if(e.target.id==='c31Year'){
      const month=e.target.value+s.query.month.slice(4);
      return query({month:month>s.meta.lastMonth?s.meta.lastMonth:month});
    }
  });
  RadarUI.events.onPage('calendar31', 'click',e=>{
    if(e.target.closest('#c31Chart .c31-spark'))return locate();
    const button=e.target.closest('#calendar31View [data-c31]');
    if(!button||button.disabled)return;
    const {c31:key,val:v}=button.dataset;
    switch(key){
      case 'reset':resetPage();return openPage();
      case 'stop':return stop();
      case 'scope':return query({scope:v});
      case 'latest':return query({month:v});
      case 'month':{
        const m=new Date(s.query.month+'-01T00:00:00Z');
        m.setUTCMonth(m.getUTCMonth()+Number(v));
        return query({month:m.toISOString().slice(0,7)});
      }
      case 'window':return query({window:Number(v)});
      case 'day':s.reveal=true;return select(v,e.detail===0);
      case 'locate':return locate();
      case 'filter':s.filter=v;return page();
      case 'retry':return page();
      case 'page':page(Number(v));$('c31Details').scrollIntoView({block:'start'});return;
      case 'go':return ui().navigate(v);
      case 'history':{
        const [code,kind]=v.split('|');
        return ui().navigate('history30',{day:s.date,code,kind});
      }
      case 'joint':return ui().navigate('joint30',{code:v});
    }
  });

  RadarUI.Studio.register('calendar31', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
