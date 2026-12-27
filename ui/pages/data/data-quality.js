/* Opening the page and changing filters only read the active database. */
(() => {
  'use strict';
  const ui=()=>RadarUI, $=id=>document.getElementById(id), root=()=>$('quality30View');
  const esc=x=>ui().esc(x), tag=(t,c)=>ui().tag(t,c);
  const scopes={all:'自选与持仓',watch:'仅自选',positions:'仅持仓'};
  const kinds={quote:'实时报价',bars:'收盘日线',stock:'个股资金',value:'估值',report:'财报'};
  const quality={missing:'缺失',stale:'过期',partial:'不全',suspended:'停牌等',ok:'正常'};
  const results={failed:'失败',missing:'缺项',skipped:'跳过',pending:'待更新',ok:'成功'};
  const states={running:'进行中',stopped:'已停止',failed:'已中断',done:'已完成'};
  const isIssue=k=>['missing','stale','partial'].includes(k);
  const canRetry=k=>['failed','missing','skipped'].includes(k);
  const action=(key,text,css='btn',value='',off=false)=>
    `<button type="button" class="${css}" data-q30="${key}" data-val="${esc(value)}" ${off?'disabled':''}>${text}</button>`;
  const options=(labels,current)=>Object.entries(labels).map(([k,v])=>
    `<option value="${esc(k)}" ${k===current?'selected':''}>${esc(v)}</option>`).join('');
  const tabs=(key,labels,current)=>`<div class="seg">${Object.entries(labels).map(([k,v])=>
    action(key,v,k===current?'on':'',k)).join('')}</div>`;
  const marker=(k,labels=quality)=>`<span class="q30-mark q30-${esc(k)}">${esc(labels[k]||'未知')}</span>`;
  const filters=()=>({query:'',kind:'',status:'',focus:'',page:1});
  let state;
  const resetPage=()=>{
    state={data:null,scope:'all',jobScope:'',view:'check',id:null,code:'',check:filters(),log:filters(),
      loading:false,serial:0,busy:false,pending:false,stopping:false,progress:'',note:'',error:'',expanded:false};
  };
  resetPage();

  function controls(s){
    const d=s.data, demo=!ui().live()||d?.demo;
    const update=s.busy?action('stop',s.stopping?'正在停止…':'停止更新','danger','',s.pending||s.stopping):'';
    const info=demo?'示例库仅供查看合成数据，切换到联网行情后可手动更新。':
      '检查只读本机资料。修复时向公开来源查询相关股票代码，失败保留缓存。';
    const scope=s.jobScope?`<b>${scopes[s.jobScope]}</b>`:'';
    return `<div class="q30-row">
      ${tabs('view',{check:'检查结果',log:'更新记录'},s.view)}
      ${demo?tag('示例数据','wait'):tag('联网库','good')}<div class="grow"></div>
      ${s.view==='check'?tabs('scope',scopes,s.scope):'<small>所有范围 · 最近 30 批</small>'}
      ${action('reload',s.loading?'检查中…':'重新检查','btn','',s.loading)}${update}
    </div>
    <div class="q30-row q30-caption"><small>${info}</small></div>
    ${s.error?`<div role="alert" class="q30-alert gold">${esc(s.error)}</div>`:''}
    ${s.busy?`<div class="q30-row q30-alert">${scope}<b id="q30Progress" role="status">${esc(s.progress||'正在准备更新…')}</b>
      <div class="grow"></div><small>${s.stopping?'等待当前请求结束，保留已写入的数据。':'任务在后台运行，可切换页面。'}</small></div>`:
      s.note&&s.view==='check'?`<div class="q30-row q30-alert" role="status">${scope}${esc(s.note)}
      <div class="grow"></div>${action('latest','查看本次结果','link')}</div>`:''}`;
  }

  function summary(s){
    const d=s.data,c=d.counts,n=d.repairCount,available=d.total*5-c.suspended;
    const title=n?'有 '+n+' 项需要处理':!available?'暂无可核对项目':d.verified?'正常':'交易日历待核验';
    const off=d.demo||s.loading||s.busy||s.pending;
    const detail=n?'其中 '+d.issues+' 只需要补资料。点击时核对这批股票，只补当时有问题的项目。':'已核对报价、日线、资金、估值和财报。';
    return `<section class="panel summary63">
      <div class="q30-row"><div class="grow">
        <h2 role="status" class="${n||!available||!d.verified?'gold':'good'}">${title}</h2>
        <p>${scopes[s.scope]} · ${d.total} 只　${detail}</p></div>
        ${n?action('repair',ui().icon('refresh',15)+'一键修复','primary','',off):''}
      </div>
      ${n?`<div class="q30-row counts63">${['missing','stale','partial'].filter(k=>c[k]).map(k=>marker(k,{[k]:quality[k]+' '+c[k]+' 项'})).join('')}</div>`:''}
      <div class="q30-row"><small>收盘核对至 ${esc(d.target)}${d.verified?'':' · 日历估算'}
        ${c.suspended?' · 停牌等 '+c.suspended+' 项已排除':''} · 检查于 ${esc(d.checked)} 北京时间</small>
        <div class="grow"></div><button type="button" class="link" data-q30="details" aria-controls="checks63" aria-expanded="${s.expanded}" ${s.loading?'disabled':''}>${s.expanded?'收起明细':'查看明细'}${ui().icon('down',14)}</button>
      </div>
    </section>`;
  }

  function coverage(label,ok,total,main=false){
    const percent=total?100*ok/total:0;
    return `<div class="q30-metric"><span>${label}</span>
      <strong>${total?ui().fmt(percent,1)+'%':'—'}</strong>
      <div class="q30-meter"><i style="width:${percent}%"></i></div>
      <small>${ok} / ${total} ${main?'项正常':'只正常'}</small></div>`;
  }
  function overview(d){
    const c=d.counts;
    const rates=Object.entries(kinds).map(([k,title])=>{
      let ok=0,total=0;
      for(const r of d.rows){
        const x=r.items.find(x=>x.kind===k);
        if(x.status!=='suspended')total++;
        if(x.status==='ok')ok++;
      }
      return coverage(title,ok,total);
    }).join('');
    return `<section class="panel q30-overview">
      <div class="q30-rates">${coverage('总体完整率',c.ok,d.total*5-c.suspended,true)}${rates}</div>
      <div class="q30-row q30-totals"><b>${d.issues} / ${d.total} 只待核查</b>
        ${['missing','stale','partial'].map(k=>`<span class="${c[k]?'q30-'+k:'dim'}">${quality[k]} ${c[k]} 项</span>`).join('')}
        <small>停牌等 ${c.suspended} 项不计入分母</small><div class="grow"></div>
        <small>沪深去重 · 已排除黑名单 ${d.blocked} 只</small>
      </div>
    </section>
    <div class="q30-row q30-dates"><small>收盘核对至 <b>${esc(d.target)}</b>${d.verified?'':' · 日历估算'}</small>
      <small>财报应披露至 <b>${esc(d.reportTarget||'—')}</b></small>
      <div class="grow"></div><small>本地检查 · ${esc(d.checked)} 北京时间</small></div>`;
  }
  function filterBar(f,log,count){
    const labels=log?{'':'全部结果',issues:'可重试',...results}:{'':'全部状态',issues:'待核查',...quality};
    return `<div class="q30-row q30-filter">
      <label>${ui().icon('search',15)}<input id="q30Search" aria-label="搜索股票" maxlength="32"
        autocomplete="off" placeholder="${log?'证券代码':'代码或名称'}" value="${esc(f.query)}"></label>
      <select id="q30Kind" aria-label="数据类型">${options({'':'全部类型',...kinds},f.kind)}</select>
      <select id="q30Status" aria-label="筛选状态">${options(labels,f.status)}</select>
      ${action('clear','重置','link')}<div class="grow"></div><small id="q30Count">${count}</small>
    </div>`;
  }
  function match(x,f,log){
    if(f.kind&&f.kind!==x.kind)return false;
    if(f.status==='issues')return (log?canRetry:isIssue)(x.status);
    return !f.status||x.status===f.status;
  }
  function paginate(rows,f,n){
    const pages=Math.max(1,Math.ceil(rows.length/n));
    f.page=Math.max(1,Math.min(f.page,pages));
    const pager=pages===1?'':`<div class="q30-row q30-pager">
      ${action('page','上一页','link',f.page-1,f.page===1)}
      <small>${f.page} / ${pages}</small>${action('page','下一页','link',f.page+1,f.page===pages)}</div>`;
    return {rows:rows.slice(n*(f.page-1),n*f.page),pager};
  }
  function detail(r,f){
    // Keep the requested item, or the issues when unfiltered, above the fold.
    const focus=f.focus||f.kind;
    const priority=x=>focus?x.kind===focus:f.status?match(x,f,false):isIssue(x.status);
    const entries=[...r.items].sort((a,b)=>priority(b)-priority(a)).map(x=>{
      const link=['stock','value','report'].includes(x.kind)?action('history','历史档案','link',x.kind):'';
      const gaps=x.gaps?.length?`<small>待补日期　${x.gaps.map(d=>`<time>${esc(d)}</time>`).join('　')}</small>`:'';
      const notice=x.kind==='report'&&x.date?'披露 '+esc(x.notice||'未知'):'';
      const observed=x.observed?'采集 '+esc(x.observed):'';
      return `<div class="q30-item ${focus===x.kind?'q30-focus':''}" data-kind="${esc(x.kind)}">
        <div class="q30-row"><b>${esc(x.label)}</b>${marker(x.status)}<div class="grow"></div>${link}</div>
        <div class="q30-source">${x.kind==='report'?'报告期 ':''}${esc(x.date||'日期未知')} · ${esc(RadarUI.sourceLabel(x.source)||'来源未知')}</div>
        ${x.reason?`<p>${esc(x.reason)}</p>`:''}${gaps}
        ${notice||observed?`<small>${[notice,observed].filter(Boolean).join(' · ')}</small>`:''}
      </div>`;
    }).join('');
    return `<div class="q30-row q30-name"><h2>${esc(r.name||'未载入名称')}</h2>
      <span class="blue">${esc(r.code)}</span><div class="grow"></div>${action('joint','联合回测','link')}</div>
      ${entries}<div class="q30-row q30-more">
        ${action('go','行情增强','link','data25')}${action('go','资金流向','link','funds28')}${action('go','基本面分析','link','finance28')}
      </div>`;
  }
  function checks(s){
    const f=s.check,q=f.query.trim().toLowerCase();
    const filtered=s.data.rows.filter(r=>(r.code.includes(q)||r.name?.toLowerCase().includes(q))
      &&r.items.some(x=>match(x,f,false)));
    const {rows,pager}=paginate(filtered,f,10);
    const count=filtered.length+' 只';
    const selected=rows.find(r=>r.code===s.code)||rows[0];
    s.code=selected?.code||'';
    if(!selected)return {count,html:'<div class="empty">此范围内没有匹配的股票。请调整筛选或切换范围。</div>'};
    const focus=k=>k===f.kind?'q30-focus':'';
    const html=`<table class="q30-matrix"><thead><tr><th>股票 / 范围</th>
      ${Object.entries(kinds).map(([k,v])=>`<th class="${focus(k)}">${v}</th>`).join('')}</tr></thead>
      <tbody>${rows.map(r=>`<tr data-q30="select" data-val="${esc(r.code)}" class="${r===selected?'q30-active':''}">
        <td>${action('select',esc(r.name||r.code),'q30-stock',r.code)}
          <small>${r.name?esc(r.code)+' · ':''}${[r.watch?'自选':'',r.position?'持仓':''].filter(Boolean).join('/')}</small></td>
        ${Object.keys(kinds).map(k=>`<td class="${focus(k)}" data-kind="${k}" title="查看${kinds[k]}明细">
          ${marker(r.items.find(x=>x.kind===k).status)}</td>`).join('')}
      </tr>`).join('')}</tbody></table>${pager}`;
    return {count,html,details:detail(selected,f)};
  }
  function log(s){
    const d=s.data,r=d.run;
    if(!r)return '<section class="panel empty">当前库尚无更新记录。手动更新后可在这里核对每一项的结果。</section>';
    const retry=r.missing+r.failed+r.skipped;
    const off=!ui().live()||d.demo||s.busy||s.loading||s.pending||r.state==='running'||!retry;
    const {count,html}=logRows(s);
    return `<section class="panel q30-log">
      <div class="q30-row"><label for="q30Run">更新批次</label>
        <select id="q30Run">${d.runs.map(x=>`<option value="${esc(x.id)}" ${x.id===r.id?'selected':''}>
          #${esc(x.id)} · ${esc(x.started)} · ${scopes[x.scope]} · ${states[x.state]}</option>`).join('')}
        </select><div class="grow"></div>
        ${action('retry','重试未成功项 · '+retry+' 项','primary','',off)}
      </div>
      <div class="q30-row q30-summary"><b>${states[r.state]} · ${r.completed} / ${r.total} 项</b>
        ${['ok','failed','missing','skipped'].map(k=>`<span class="q30-${k}">${results[k]} ${r[k]}</span>`).join('')}
        <div class="grow"></div><small>${r.retry?'重试自 #'+esc(r.retry)+' · ':''}
          ${r.target?'核对至 '+esc(r.target)+' · ':''}${r.ended?'结束于 '+esc(r.ended):'尚未结束'}</small>
      </div>
      ${r.state==='done'?'':`<small>${esc(r.note||'点击「重新检查」可查看已写入的结果。')}</small>`}
      ${retry?'<small>重试会新建批次，只更新原批次中仍在范围内的失败、缺项和跳过记录。</small>':''}
    </section>
    <section class="panel">${filterBar(s.log,true,count)}<div id="q30Rows">${html}</div></section>`;
  }
  function logRows(s){
    const f=s.log;
    const items=s.data.run.items.filter(x=>x.code.includes(f.query.trim())&&match(x,f,true));
    const {rows,pager}=paginate(items,f,16);
    const count=items.length+' 项';
    if(!rows.length)return {count,html:'<div class="empty">此批次没有匹配的记录。</div>'};
    const html=`<table class="q30-results"><thead><tr><th>代码</th><th>数据类型</th><th>结果</th>
      <th>数据日期</th><th>来源</th><th>更新说明</th></tr></thead><tbody>
      ${rows.map(x=>`<tr><td>${action('locate',esc(x.code),'link',x.code)}</td>
        <td>${esc(x.label)}</td><td>${marker(x.status,results)}</td>
        <td>${esc(x.date||'—')}</td><td>${esc(RadarUI.sourceLabel(x.source)||'—')}</td><td>${esc(x.reason||'—')}
          ${x.checked?`<small>处理于 ${esc(x.checked)}</small>`:''}</td>
      </tr>`).join('')}</tbody></table>${pager}`;
    return {count,html};
  }
  function markup(s){
    const top=controls(s),d=s.data;
    if(!d)return top+(s.error?'':'<div class="empty">正在检查本地数据…</div>');
    if(s.view==='log')return top+log(s);
    const full=action('start','联网更新全部 · '+d.total+' 只','btn','',d.demo||!d.total||s.busy||s.loading||s.pending);
    if(!d.total)return top+`<section class="panel empty">
      <h2>${scopes[s.scope]}范围内暂无可检查的股票</h2>
      <p>仅检查沪深 A 股，已排除黑名单 ${d.blocked} 只。请先添加自选或录入持仓。</p>
      <div class="q30-row">${action('go','我的自选','btn','star')}${action('go','持仓管理','btn','wallet')}${full}</div>
    </section>`;
    if(!d.rows)return top+summary(s)+`<section id="checks63" ${s.expanded?'':'hidden'} role="status">正在读取明细…</section>`;
    const {count,html,details}=checks(s);
    return top+summary(s)+`<section id="checks63" ${s.expanded?'':'hidden'}>
      <div class="q30-row"><small>完整更新会联网核对整个范围，包含正常项。明细筛选不改变更新和修复范围。</small>
        <div class="grow"></div>
        ${action('calendar',ui().icon('calendar31',15)+'按当前范围看日历','link')}
        ${action('schedule',ui().icon('schedule31',15)+'自动更新设置','link')}
        ${full}</div>
      ${overview(d)}<div class="q30-grid">
      <section class="panel">${filterBar(s.check,false,count)}<div id="q30Rows">${html}</div></section>
      <section class="panel" id="q30Detail" ${details?'':'hidden'}>${details||''}</section></div></section>`;
  }
  function drawRows(){
    const list=$('q30Rows');
    if(!list)return;
    const {count,html,details}=state.view==='check'?checks(state):logRows(state);
    $('q30Count').textContent=count;
    list.innerHTML=html;
    const panel=$('q30Detail');
    if(panel){panel.hidden=!details;panel.innerHTML=details||'';}
  }
  function draw(){
    if(!root())return;
    root().innerHTML=markup(state);
    root().toggleAttribute('aria-busy',state.loading);
  }
  async function load(s,focusDetails=false){
    const serial=++s.serial;
    const log=s.view==='log';
    if(s.data&&log!==Object.hasOwn(s.data,'runs'))s.data=null;
    s.loading=true;s.error='';draw();
    try{
      const args={scope:s.scope,part:log?'log':s.expanded?'items':'status'};
      if(log&&s.id!=null)args.id=s.id;
      const d=await ui().call('quality30',args);
      if(s!==state||serial!==s.serial)return;
      if(d.demo===ui().live()||d.scope!==s.scope)throw Error('数据范围已变更，请重新检查。');
      d.rows?.sort((a,b)=>b.issues-a.issues||a.code.localeCompare(b.code));
      Object.assign(s,{data:d,busy:d.busy,progress:d.progress||''});
      if(!s.busy)s.stopping=false;
    }catch(err){
      if(s!==state||serial!==s.serial)return;
      s.error=err.message;s.id=null;s.data=null;
    }
    s.loading=false;draw();
    if(focusDetails&&document.activeElement===document.body)
      root()?.querySelector('[data-q30=details]')?.focus({preventScroll:true});
  }
  async function task(s,key){
    if(!ui().live()||s.data?.demo||s.pending)return;
    const stop=key==='stop',retry=key==='retry';
    if(stop?(!s.busy||s.stopping):(!s.data||s.busy||s.loading))return;
    const r=s.data?.run;
    if(!stop&&(retry?!r||r.state==='running'||!(r.missing+r.failed+r.skipped):!s.data.total))return;
    const repair=key==='repair';
    if(repair&&!s.data.repairCount)return;
    const op=stop?'stopRefresh30':retry?'retryRefresh30':repair?'repair63':'refresh30';
    const args=stop?{}:retry?{id:r.id}:repair?{scope:s.scope,plan:s.data.repairPlan,confirm:true}:{scope:s.scope};
    s.pending=true;s.error='';s.note='';
    if(stop)s.stopping=true;
    else Object.assign(s,{id:null,busy:true,jobScope:retry?r.scope:s.scope,log:filters(),progress:'正在准备更新…'});
    draw();
    try{
      await ui().call(op,args);
      if(s!==state)return;
      s.pending=false;
      // A short task may have sent its completion before the acknowledgement.
      if(s.busy&&!stop)await load(s);
      else draw();
    }catch(err){
      if(s!==state)return;
      Object.assign(s,{busy:stop&&s.busy,stopping:false,pending:false,error:err.message});
      draw();
    }
  }
  const pageHtml=()=>`<div id="quality30View">${markup(state)}</div>`;
  const openPage=(p={})=>{
    const s=state;
    if(Number.isSafeInteger(p.id)&&p.id>0){
      Object.assign(s,{view:'log',log:filters(),id:p.id,data:null});
    }else if(p.code||Object.hasOwn(scopes,p.scope)){
      const scope=Object.hasOwn(scopes,p.scope)?p.scope:'all';
      Object.assign(s,{scope,view:'check',check:{...filters(),query:p.code||''},code:p.code||'',id:null,data:null});
    }else s.view='check';
    if(p.code)s.expanded=true;
    load(s);
  };
  const onMessage=msg=>{
    if(!ui().live())return;
    const s=state;
    if(msg.scheduleChanged31&&!msg.refreshDone30&&root()&&!s.pending)load(s);
    if(msg.refreshProgress30){
      s.progress=msg.refreshProgress30;
      if($('q30Progress'))$('q30Progress').textContent=s.progress;
    }
    if(msg.refreshDone30){
      Object.assign(s,{busy:false,stopping:false,progress:'',note:msg.refreshNote30||''});
      if(root())load(s);
    }
  };
  RadarUI.events.onPage('quality30', 'click',event=>{
    const el=event.target.closest('#quality30View [data-q30]');
    if(!el||el.disabled)return;
    const {q30:key,val:v}=el.dataset,s=state;
    switch(key){
      case 'start':case 'retry':case 'stop':case 'repair':return task(s,key);
      case 'details':
        s.expanded=!s.expanded;
        if(s.expanded&&!s.data?.rows)return load(s,true);
        $('checks63').hidden=!s.expanded;
        el.setAttribute('aria-expanded',String(s.expanded));
        el.firstChild.nodeValue=s.expanded?'收起明细':'查看明细';
        return;
      case 'reload':return load(s);
      case 'scope':return openPage({scope:v});
      case 'calendar':return ui().navigate('calendar31',{scope:s.scope});
      case 'schedule':return ui().navigate('schedule31');
      case 'locate':return openPage({code:v});
      case 'view':
        if(s.view===v)return;
        s.view=v;return load(s);
      case 'latest':s.view='log';s.log=filters();s.id=null;return load(s);
      case 'clear':s[s.view]=filters();return draw();
      case 'page':
        Object.assign(s[s.view],{page:Number(v),focus:''});
        drawRows();$('q30Rows').scrollIntoView({block:'start'});return;
      case 'select':
        s.code=v;s.check.focus=event.target.closest('td')?.dataset.kind||'';
        drawRows();
        if(event.detail===0)root().querySelector('.q30-active button')?.focus({preventScroll:true});
        return;
      case 'history':return ui().navigate('history30',{code:s.code,kind:v});
      case 'joint':return ui().navigate('joint30',{code:s.code});
      case 'go':return ui().navigate(v,{code:s.code});
    }
  });
  RadarUI.events.onPage('quality30', 'input',event=>{
    if(event.target.id!=='q30Search')return;
    Object.assign(state[state.view],{query:event.target.value,page:1,focus:''});
    drawRows();
  });
  RadarUI.events.onPage('quality30', 'change',event=>{
    const {id,value}=event.target,s=state;
    if(id==='q30Run'){
      s.id=Number(value);s.log=filters();
      return load(s);
    }
    if(id==='q30Kind'||id==='q30Status'){
      Object.assign(s[s.view],{[id==='q30Kind'?'kind':'status']:value,page:1,focus:''});
      drawRows();
    }
  });

  RadarUI.Studio.register('quality30', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
