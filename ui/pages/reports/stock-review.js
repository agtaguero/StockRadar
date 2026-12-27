/* In-memory view of immutable reports. Only the bridge computes and saves evidence. */
(() => {
  'use strict';
  const ui=()=>RadarUI, $=id=>document.getElementById(id);
  const esc=t=>ui().esc(t), f=(v,d=2)=>ui().fmt(v,d), icon=(name,n=17)=>ui().icon(name,n);
  const nav=(key,name)=>ui().btn('nav',name+icon('right',14),'link','',key);
  const act=(key,text,style='link',value='',extra='')=>
    `<button type="button" data-r20="${key}" data-val="${esc(value)}" class="${style}" ${extra}>${text}</button>`;
  const sub=(key,text,on)=>act('tab',text,on?'on':'',key,`aria-pressed="${on}"`);
  const tone=n=>n>0?'up':n<0?'dn':'dim';
  const pct=n=>`<span class="num ${tone(n)}">${ui().pct(n)}</span>`;
  const rank=n=>`<b class="rv-score">${n==null?'—':f(n,0)}</b>`;
  const head=(key,title,right='')=>`<div class="panelTop"><h2>${icon(key,18)}${title}</h2><div class="grow"></div>${right}</div>`;
  const list=(rows,cls='')=>`<ul class="rv-list ${cls}">${rows.map(t=>`<li>${esc(t)}</li>`).join('')}</ul>`;
  const empty=t=>`<p class="rv-empty">${esc(t)}</p>`;
  const facts=rows=>`<div class="rv-facts">${rows.map(([name,value])=>`<div><small>${name}</small><b class="num">${value}</b></div>`).join('')}</div>`;
  const plan=s=>ui().btn('planFrom19','制定计划','btn','plan19',s.code+'|'+s.strategy);
  const diag=(code,label='个股诊断')=>act('diagnose',esc(label),'link',code);
  const root=()=>$('review20View');
  let state;
  function fresh(){
    return {tab:'daily',query:'',response:null,note:'',waiting:false,serial:0,style:'short',
      history:[],more:false,error:'',pending:false,models:[],model:'',modelBusy:false,
      modelError:'',question:'请根据这份快照概括主要依据、风险和仍需核实的数据。',reply:'',saved:null,
      drafts:new Map(),changes:false,topic:'market',archive:false};
  }
  const resetPage=()=>{state=fresh();$('r20Dialog')?.remove();};
  resetPage();
  function renderMarket(d) {
    const m=d.market, nums=[m.up,m.flat,m.down];
    const bars=nums.map((n,i)=>n?`<i style="flex:${n};background:var(--${['red','muted','green'][i]})"></i>`:'').join('');
    return `<section class="panel rv-pulse" id="rv-market">
      ${head('activity','市场广度',`<small>有效样本 ${d.count} / ${d.total} 只</small>`)}
      <div class="rv-pad">
        <div class="rv-rise"><span class="up">上涨 <b>${f(m.up,0)}</b></span>
          <span class="dim">平盘 ${f(m.flat,0)}</span><span class="dn">下跌 <b>${f(m.down,0)}</b></span></div>
        <div class="rv-band" aria-label="样本涨跌分布">${bars}</div>
        ${facts([['成交额（亿）',m.amountCount?f(m.amount/1e8):'—'],['估算涨停',f(m.limitUp,0)],['估算跌停',f(m.limitDown,0)],['情绪分',f(m.score,0)]])}
      </div>
      ${d.indices.length?`<div class="rv-index">${d.indices.map(i=>`<div title="${esc(i.time)}"><small>${esc(i.name)}</small><b>${f(i.price)}</b>${pct(i.change)}</div>`).join('')}</div>`:''}
    </section>`;
  }
  function boards(m) {
    const rows=[...m.strong.slice(0,3),...m.weak.slice(0,3)];
    const max=Math.max(.01,...rows.map(r=>Math.abs(r.change)));
    return `<section id="rv-sectors" class="panel">${head('sector','板块强弱',nav('sector','查看板块'))}
      <div class="rv-pad">${rows.length?rows.map(r=>`<div class="rv-board"><span title="${esc(r.name)}">${esc(r.name)} <small>${r.count}</small></span>
        <div class="rv-scale"><i class="${tone(r.change)}" style="width:${Math.abs(r.change)*49/max}%"></i></div>
        ${pct(r.change)}<span title="${r.change>0?'领涨':'领跌'} · ${esc(r.leader)}">${esc(r.leader)}</span></div>`).join(''):empty('同板块需至少两只有效股票')}
      <small>等权均值 · 样本数及领涨或领跌股</small></div></section>`;
  }
  function evidence(s){
    if(!s.available)return empty(s.missing||'缺少计算依据');
    return `<div class="rv-evidence"><p>${esc(s.trigger)}</p>
      ${facts([['关注区间',f(s.zoneLow)+' – '+f(s.zoneHigh)],['失效参考',f(s.stop)],['上方参考',f(s.resistance)]])}
      ${list(s.reasons||[])}${list(s.risks||[],'rv-caution')}
      <div class="rv-actions">${state.archive?'<small>历史信号按当时参数展示</small>':diag(s.code)+ui().btn('subscribe18','订阅提醒','btn','bell',s.code+'|'+s.strategy)+plan(s)}</div></div>`;
  }
  function picks(d) {
    const picks=d[state.style];
    return `<section id="rv-picks" class="panel">
      ${head('spark','策略候选',`<div class="seg">${act('style','短线 '+d.short.length,state.style==='short'?'on':'','short')}${act('style','波段 '+d.swing.length,state.style==='swing'?'on':'','swing')}</div>`)}
      ${picks.map(s=>`<details class="rv-signal"><summary>
        <span><b>${esc(s.name)}</b> <small>${s.code}</small></span>
        <span>${esc(s.strategy)}</span><span>${f(s.price)}</span>${pct(s.change)}${rank(s.score)}${icon('down',14)}
        </summary>${evidence(s)}</details>`).join('')||empty(state.waiting?'正在计算多策略信号…':d.ready&&d.scored?'暂无符合这类策略及评分门槛的股票':d.pickNote)}
      <div class="rv-foot"><small id="r20Progress">${esc(state.waiting?state.response.progress||'等候更新':`已评分 ${d.scored} 只 · 条件满足且 ≥ ${d.threshold} 分`)}</small>${nav('multi','多策略选股')}</div></section>`;
  }
  function account(r) {
    const a=r.risk,g=r.ledger,v=r.validation;
    return `<section class="panel" id="rv-risk">${head('plan19','手动账户',nav('plan19','计划与风控'))}
    <div class="rv-pad">${facts([['持仓',r.positions+' 只'],['总仓位',a.totalPct==null?'—':f(a.totalPct)+'%'],['未结束计划',r.active]])}
    ${a.warnings.length?list(a.warnings,'rv-caution'):'<small>当前可核验的项目未触及阈值。</small>'}
    ${r.active?`<details class="rv-info"><summary>计划价位参考</summary>${r.plans.map(p=>`<p>${esc(p.name)}　${esc(p.strategy)} · ${esc(p.status)}<br>关注 ${f(p.zoneLow)} – ${f(p.zoneHigh)}　失效 ${f(p.stop)}　目标 ${f(p.target)}</p>`).join('')}${r.active>40?'<small>仅列出前 40 份未结束计划</small>':''}</details>`:''}
    <details class="rv-info"><summary>核算范围与数据缺口</summary>${list(a.notes)}</details></div></section>
    <section class="panel" id="rv-trades">${head('diary20','交易与验证',nav('diary20','交易日志'))}
    <div class="rv-pad">${g.count?facts([['手工平仓',g.count+' 笔'],['累计净盈亏',f(g.pnl)],['胜率',f(g.winRate)+'%']]):'<p class="rv-muted">还没有手工平仓记录。录入交易后可按策略和执行偏差查看盈亏。</p>'}
    ${g.topMistakes.length?list(g.topMistakes.slice(0,3).map(m=>`${m.label} · ${m.count} 笔，合计 ${f(m.pnl)} 元`)):''}
    ${v?`<p>最近一次验证 · ${v.folds} 段<br>${esc(v.start)} 至 ${esc(v.end)}<br>样本外平均收益 ${pct(v.meanReturn)} ${v.insufficient?ui().tag('样本有限','wait'):''}</p>`:''}
    <div class="rv-actions">${v&&!state.archive?act('validation','查看上次报告','link',v.id):''}${ui().btn('nav','样本外验证','btn','validation20','validation20')}</div></div></section>`;
  }
  function daily(r){
    const d=r.market;
    if(!d.count)return `<section class="panel empty"><div>${esc(d.summary)}</div><div class="btns">${ui().btn('refresh','获取行情','primary','refresh')}${nav('center17','检查数据')}</div></section>`;
    return `<div class="rv-columns">
      <div>${renderMarket(d)}${picks(d)}</div>
      <div>${boards(d)}${account(r)}</div>
    </div><details class="panel rv-notes"><summary>采样与口径 · ${esc(Object.keys(d.market.sources||{}).join('、'))}　${esc(d.last)}</summary>
      <p>${esc(d.summary)}</p>${list(d.notes)}
      <small>评分来自本地策略。候选只覆盖当前有效样本，分数不代表上涨概率。</small>
    </details>`;
  }
  function stockCard(s) {
    const best=s.best,m=s.metrics;
    return `<section class="panel rv-stock"><div class="rv-pad">
      <div class="line"><div><h2>${esc(s.name)} <small>${s.code}</small></h2><small>${esc(s.industry||'行业未知')}　${esc(s.quality)}</small></div>
        <div class="rv-price">${f(s.price)} ${pct(s.change)}</div></div>
      <div class="rv-sourceline">${esc(s.source)}　${esc(s.time)}</div>
      <p class="rv-abstract">${esc(s.summary)}<span>${esc(s.trend)}</span></p>
      ${s.available?facts([['MA5',f(m.ma5)],['MA20',f(m.ma20)],['MA60',f(m.ma60)],['20 日涨跌',pct(m.change20)],['量 / 5 日均量',f(m.volumeRatio)],['ATR14',f(m.atr14)],['支撑参考',f(m.support)],['上方参考',f(m.resistance)],['失效参考',f(m.stop)]])+`<small>${esc(m.ratioSource||'')}</small>`:''}
      ${s.strengths.length?'<h3>支持依据</h3>'+list(s.strengths):''}
      ${s.risks.length?'<h3>风险因素</h3>'+list(s.risks,'rv-caution'):''}
      ${s.gaps.length?`<details class="rv-info" ${!s.available?'open':''}><summary>数据缺口 · ${s.gaps.length} 项</summary>${list(s.gaps)}</details>`:''}
      ${state.archive?'':`<div class="rv-actions">${ui().btn('detail','个股行情','link','market',s.code)}${best?plan(best):''}</div>`}
      </div></section>`;
  }
  function signalMatrix(s){
    if(!s.signals.length)return '';
    return `<section class="panel rv-matrix">${head('spark','策略核对',`<small>${esc(s.name)} · ${s.confirmed} 项条件满足</small>`)}
      ${s.signals.map(v=>`<details class="rv-signal"><summary><span>${esc(v.style)}</span><b>${esc(v.strategy)}</b>
      <span class="${v.status==='条件满足'?'rv-ok':''}">${esc(v.status)}</span>${rank(v.available?v.score:null)}${icon('down',14)}</summary>
      ${evidence(v)}</details>`).join('')}</section>`;
  }
  function stocks(r) {
    return (r.stocks.length===2&&!r.comparable?'<div class="notice">两只股票的日期或可用数据不一致，请分别核对，避免直接比较。</div>':'')+
      `<div class="rv-columns rv-compare">${r.stocks.length===1?`<div>${stockCard(r.stocks[0])}</div><div>${signalMatrix(r.stocks[0])||empty('当前没有可计算的策略')}</div>`:r.stocks.map(s=>`<div>${stockCard(s)}${signalMatrix(s)}</div>`).join('')}</div>`;
  }


  function stockChoices(){
    const sample=ui().state().quotes.filter(q=>/^\d{6}$/.test(q.code));
    const focus=ui().state().watch.filter(w=>w.group!=='黑名单').map(w=>sample.find(q=>q.code===w.code)).filter(Boolean);
    const rows=(focus.length>=2?focus:sample).slice(0,6);
    return `<section class="panel rv-start"><div>${icon('review20',32)}<h2>个股诊断与对比</h2>
      <p>输入一个代码查看量价依据和 12 项策略，输入两个代码可并排核对。</p>
      <div class="rv-actions">${rows.map(q=>act('diagnose',esc(q.name),'btn',q.code)).join('')}
      ${rows.length>1?act('diagnose','对比前两只','btn',rows[0].code+' '+rows[1].code):nav('market','加载股票')}</div></div></section>`;
  }
  function reportBar(r){
    const {saved,archive,waiting}=state;
    const valid=r.day&&!waiting;
    return `<div class="rv-row">
      <div class="rv-asof">${archive?act('history','返回历史','link'):''}
      <strong>${esc(r.day||'本地行情')}</strong>
      ${ui().tag(archive?'已存快照':r.mode==='demo'?'示例数据':r.phase||'联网行情',archive||r.mode==='demo'?'wait':'')}
      <small>${esc(archive?'生成于 '+r.generated:r.kind==='daily'&&r.next?'下一交易日 '+r.next+(r.verified?'':'（推算）'):'生成于 '+r.generated.slice(11,16))}</small>
      </div><div class="btns">
        ${valid?act('local',icon('spark')+' 本机解读','btn')+act('export',icon('save')+' 导出','btn'):''}
        ${valid&&!archive?act('note',icon('diary20')+(saved?' 已保存':' 记笔记'),'btn')+act('save','保存复盘','primary'):''}
      </div></div>`;
  }
  function report(){
    const r=state.response?.report;
    if(!r)return '';
    return reportBar(r)+
      (state.archive?`<div class="notice">历史快照只反映保存时的数据。${r.note?'　我的笔记　'+esc(r.note):''}</div>`:'')+
      (state.changes&&!state.archive?`<div class="notice">本地数据已更新，当前展示的快照保持不变。 ${act('reload','重新生成')}</div>`:'')+
      (r.kind==='daily'?daily(r):stocks(r));
  }
  function history(){
    return `<section class="panel">${head('archive','复盘历史',ui().tag(ui().live()?'联网库':'示例库'))}
      ${state.history.length?state.history.map(r=>`<div class="rv-saved"><span>${esc(r.day)}</span>
        ${act('open',esc(r.title),'link',r.id)}<small>保存于 ${esc(r.created)}</small>${act('remove','删除','link',r.id)}</div>`).join(''):
        empty('还没有保存的复盘。生成日报或诊断个股后，点击“保存复盘”即可留存当时的数据。')}
      ${state.more?`<div class="rv-pad">${act('more','加载更多','btn')}</div>`:''}</section>`;
  }
  function markup(){
    const s=state,t=s.tab;
    return `<div class="rv-row"><div class="seg">${sub('daily','每日复盘',t==='daily')}${sub('stocks','个股诊断',t==='stocks')}${sub('history','历史快照',t==='history')}</div>
      <div class="btns">${ui().btn('nav', '样本外验证','btn','validation20','validation20')}${act('reload',icon('refresh')+(t==='history'?' 刷新列表':' 重新生成'),'btn')}</div></div>
      ${t==='history'?'':`<form id="r20Search">
        ${icon('review20',21)}<input type="text" name="q" maxlength="160" value="${esc(s.input||'')}" autocomplete="off"
          placeholder="输入名称或代码，或问「哪些板块较强」「持仓风险」" aria-label="复盘问题或股票代码">
        <button class="primary" type="submit">${icon('search',16)} 分析</button></form>`}
      <div id="r20Error" role="alert" ${s.error?'':'hidden'}>${esc(s.error)}</div>
      ${s.pending&&!s.response?empty('正在读取本地行情…'):t==='history'&&!s.response?history():s.response?report():t==='stocks'?stockChoices():''}`;
  }
  const draw=()=>{if(root())root().innerHTML=markup();};
  const markError=text=>{
    state.error=text;
    if($('r20Error')){$('r20Error').hidden=!text;$('r20Error').textContent=text;}
  };
  const draftKey=()=>state.tab==='daily'?'daily':state.response?.report.stocks?.map(s=>s.code).join(' ');
  function remember(){
    if(state.response&&!state.archive&&draftKey())state.drafts.set(draftKey(),state.note);
  }
  function focusTopic(topic) {
    let key={risk:'risk',trades:'trades',short:'picks',swing:'picks',sectors:'sectors'}[topic];
    if(!key)return;
    const panel=$('rv-'+key);
    if(panel){
      panel.scrollIntoView({block:'center'});
      panel.classList.add('rv-highlight');
      setTimeout(()=>panel.classList.remove('rv-highlight'),1900);
    }
  }
  async function fetchData(query='',id=null,noRank=false){
    const s=state, serial=++s.serial;
    s.pending=true;s.error='';
    const args=id?{id}:{query:query||'每日复盘',noRank};
    try{
      const reply=await ui().call(id?'readReview20':'review20',args);
      if(state!==s||s.serial!==serial)return;
      remember();
      s.response=reply;s.archive=!!id;s.query=query;s.saved=reply.saved;
      s.tab=id?'history':reply.report.kind==='daily'?'daily':'stocks';
      s.waiting=!!reply.busy;
      s.input=reply.report.kind==='stocks'?reply.report.stocks.map(x=>x.code).join(' '):'';
      s.note=id?reply.report.note||'':s.drafts.get(draftKey())||'';
      s.reply='';s.changes=false;s.topic=reply.topic;
      if(['short','swing'].includes(s.topic))s.style=s.topic;
      if(root()){$('main').scrollTop=0;draw();focusTopic(s.topic);}
    }catch(e){
      if(state===s&&s.serial===serial)markError(e.message);
    }finally{if(s.serial===serial)s.pending=false;}
  }
  async function showHistory(more=false){
    remember();
    const s=state, ticket=++s.serial;
    const res=await ui().call('history20',more?{before:s.history.at(-1).id}:{});
    if(s!==state||s.serial!==ticket)return;
    s.history=more?s.history.concat(res.items):res.items;
    s.more=res.more;s.pending=s.waiting=false;s.tab='history';s.response=null;
    s.archive=true;s.error='';draw();
  }
  function popup(title,body){
    $('r20Dialog')?.remove();
    const d=document.createElement('dialog');
    d.id='r20Dialog';d.className='modal';
    d.setAttribute('aria-label',title);
    d.innerHTML=`<div class="panelTop"><h2>${esc(title)}</h2><div class="grow"></div>${act('close',icon('close'),'dim','','aria-label="关闭"')}</div><div class="rv-pad" id="r20DialogBody">${body}</div>`;
    d.addEventListener('close',()=>d.remove(),{once:true});
    document.body.append(d);d.showModal();
    return d;
  }
  function localPanel(){
    const s=state;
    return `<p>可选功能，默认关闭。仅连接这台电脑的 Ollama，使用你已安装的模型。</p>
      <p class="rv-muted">只发送这份行情摘要和本次问题。不会附带账户、持仓、计划、交易日志或个人笔记。请勿在问题中填写隐私信息。模型可能出错，结论需核对。</p>
      <div class="rv-actions">${s.modelBusy?act('stopModel','停止请求','btn'):act('models',s.models.length?'重新检测':'连接本机 Ollama','btn')}
      ${s.models.length?`<select id="r20Models" aria-label="选择本机模型">${s.models.map(m=>`<option ${m===s.model?'selected':''}>${esc(m)}</option>`).join('')}</select>`:''}</div>
      ${s.models.length?`<textarea id="r20Question" aria-label="本次问题" rows="3" maxlength="600">${esc(s.question)}</textarea>${s.modelBusy?'':act('ask','发送本次问题','primary')}`:''}
      <div class="rv-model" role="status">${esc(s.modelBusy?'正在等待本机服务…':s.modelError||s.reply||'需要已启动的 Ollama。若未安装，仍可使用全部规则复盘功能。')}</div>`;
  }
  function renderLocal(){if($('r20Local'))$('r20Local').innerHTML=localPanel();}
  async function modelAction(op){
    const s=state;
    s.question=$('r20Question')?.value||s.question;s.model=$('r20Models')?.value||'';
    s.modelError='';s.reply='';s.modelBusy=true;
    renderLocal();
    try{
      await ui().call(op,op==='explain20'?{ticket:s.response.ticket,model:s.model,question:s.question}:{});
    }catch(e){s.modelError=e.message;s.modelBusy=false;renderLocal();}
  }
  const pageHtml=()=>`<div id="review20View">${markup()}</div>`;
  const openPage=({code}={})=>{
    if(code)fetchData(code);
    else if(state.tab==='history'){if(!state.response)showHistory().catch(e=>markError(e.message));}
    else if(state.tab==='daily'||state.response)fetchData(state.query);
  };
  const onMessage=msg=>{
    const s=state;
    if(msg.localReady20){
      s.modelBusy=false;s.modelError=msg.message||'';
      if(msg.models20)s.models=msg.models20;
      if(msg.explanation20&&msg.ticket20===s.response?.ticket)s.reply=msg.model20+'　·　生成内容，需核实\n\n'+msg.explanation20;
      renderLocal();
    }
    if(!root()||s.pending||s.archive)return;
    if(s.waiting){
      if(msg.rankProgress&&$('r20Progress'))$('r20Progress').textContent=msg.rankProgress;
      const finished=msg.rankReady||msg.multiError?.job==='rank15';
      const available=(msg.state||msg.jobs)&&!ui().state().jobs.some(k=>['sweep','quality','refresh','market','scan','rank15','panoramaWide'].includes(k));
      if(finished||available)fetchData(s.query,null,!!finished);
    }else if(msg.state&&s.response){
      if(!s.response.report.day&&msg.state.quotes.length)fetchData(s.query);
      else if(!s.changes&&msg.state.quotes.some(q=>q.time&&q.time>(s.response.report.market?.last||s.response.report.stocks?.[0]?.time||'')&&/^\d{6}$/.test(q.code))){
        s.changes=true;
        if(!root().querySelector('.rv-changed'))root().querySelector('#r20Error')?.insertAdjacentHTML('afterend',`<div class="notice rv-changed">有更新的报价。当前快照已保留。 ${act('reload','重新生成')}</div>`);
      }
    }
  };
  RadarUI.events.onPage('review20', 'input',e=>{
    if(e.target.closest('#r20Search'))state.input=e.target.value;
    if(e.target.id==='r20Note'){state.note=e.target.value;remember();}
    if(e.target.id==='r20Question')state.question=e.target.value;
  });
  RadarUI.events.onPage('review20', 'submit',e=>{
    if(e.target.id!=='r20Search')return;
    e.preventDefault();
    const q=e.target.elements.q.value.trim();
    if(!q&&state.tab==='stocks')return markError('请输入一只或两只股票');
    fetchData(q);
  });
  RadarUI.events.onPage('review20', 'click',async e=>{
    const button=e.target.closest('[data-r20]');
    if(!button||!root())return;
    const s=state,{r20:k,val:v}=button.dataset;
    button.disabled=true;
    try{
      switch(k){
        case 'close':return $('r20Dialog')?.close();
        case 'tab':
          if(v==='daily')return fetchData('');
          if(v==='stocks'){
            remember();s.serial++;s.pending=s.archive=s.waiting=false;s.response=null;
            s.input=s.error=s.query='';s.tab='stocks';draw();$('r20Search')?.elements.q.focus();return;
          }
          return await showHistory();
        case 'reload':if(s.tab==='history')return await showHistory();
          if(s.tab==='stocks'&&!s.query)return $('r20Search').elements.q.focus();
          return fetchData(s.query);
        case 'diagnose':return fetchData(v);
        case 'validation':return ui().navigate('validation20',{id:Number(v)});
        case 'history':return await showHistory();
        case 'more':return await showHistory(true);
        case 'open':return fetchData('',Number(v));
        case 'remove':return popup('删除历史快照',`<p>删除后不能找回这次复盘及其笔记。其他行情、计划和日志会保留。</p>
          <div class="line">${act('close','取消','btn')}${act('confirmRemove','确认删除','danger',v)}</div>`);
        case 'confirmRemove':await ui().call('deleteReview20',{id:Number(v)});$('r20Dialog')?.close();return await showHistory();
        case 'style':s.style=v;$('rv-picks').outerHTML=picks(s.response.report.market);return;
        case 'note':popup('我的复盘笔记',`<textarea maxlength="2000" aria-label="复盘笔记" placeholder="记录今天的判断、待验证的假设和下次检查条件" rows="7" id="r20Note">${esc(s.note)}</textarea>
          <div class="line"><small>随本次快照保存，最多 2000 字。</small>${act('save','保存复盘','primary')}</div>`);return;
        case 'save':case 'export':{
          const answer=await ui().call(k==='save'?'saveReview20':'exportReview20',{ticket:s.response.ticket,note:s.note});
          if(answer.saved&&s===state){s.saved=answer.saved;$('r20Dialog')?.close();draw();}
          return;
        }
        case 'local':popup('本机模型解读',`<div id="r20Local">${localPanel()}</div>`);return;
        case 'models':return await modelAction('models20');
        case 'stopModel':return await ui().call('stopLocal20');
        case 'ask':return await modelAction('explain20');
      }
    }catch(err){ui().toast(err.message);}
    finally{button.disabled=false;}
  });

  RadarUI.Studio.register('review20', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
