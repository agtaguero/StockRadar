/* Source materials and rule results stay local. Model responses are transient. */
(() => {
  'use strict';
  const ui=()=>RadarUI, root=()=>document.getElementById('events29View');
  const esc=v=>ui().esc(v), icon=k=>ui().icon(k,16), tag=(t,k)=>ui().tag(t,k);
  const button=(key,label,cls='btn',v='',disabled=false)=>
    `<button type="button" data-ev29="${key}" data-val="${esc(v)}" class="${cls}" ${disabled?'disabled':''}>${label}</button>`;
  const blank=code=>({kind:'公告',code:code||'',date:'',source:'',title:'',body:'',sample:false});
  const sample=()=>({
    kind:'公告',code:'',date:'2025-12-16',source:'本地虚构样本 · 仅作演示',sample:true,
    title:'【虚构】云桥设备中标仓储项目及股东减持计划',
    body:'公司收到仓储自动化项目的中标通知书，拟签订设备供货合同。双方尚需确认交付与验收安排。\n同日，持股股东披露减持计划，实际实施情况存在不确定性。'
  });
  let state;
  const resetPage=()=>{
    state={tab:'edit',material:blank(),result:null,saved:null,analysis:'',pending:null,revision:0,initialized:false,
      history:null,historyRequest:0,remove:null,deleting:null,error:'',query:'',search:null,
      busy:false,stopping:false,searchError:'',loading:false,confirm:null};
  };
  resetPage();
  const tabs={edit:'录入材料',search:'查公告',saved:'已保存'};
  function editor(s){
    const m=s.material;
    const input=(field,label,limit,hint,type='text')=>
      `<label>${label}<input type="${type}" data-field="${field}" maxlength="${limit}" placeholder="${hint}" autocomplete="off" value="${esc(m[field])}"></label>`;
    return `<div class="ev29-body ev29-editor">
      <div class="ev29-line">
        <div class="seg">${['公告','新闻'].map(k=>button('kind',k,m.kind===k?'on':'',k)).join('')}</div>
        <div class="ev29-flex">${button('example','虚构示例','link')}${button('new','新建','link')}</div></div>
      ${m.sample?'<small class="gold">虚构示例 · 编辑后仍带演示标记，录入真实材料请新建。</small>':''}
      <div class="ev29-pair">${input('code','证券代码',6,'选填，六位数字')}${input('date','披露或发布日期',10,'','date')}</div>
      ${input('source','来源',150,'如交易所公告编号、媒体与作者')}
      ${input('title',m.kind+'标题 · 必填',300,'粘贴原始标题')}
      <label>正文<textarea data-field="body" placeholder="粘贴正文或关键段落，尽量保留条件、否定和风险提示。" rows="7" maxlength="30000">${esc(m.body)}</textarea></label>
      <div class="ev29-line"><small id="ev29-count">${m.body.length} / 30000</small>
        ${button('analyze',icon('search')+'本地分析','primary','',s.loading)}</div>
      <small>仅填写标题也可分类。分析在本机运行，保存时会写入原材料与本地结果。</small>
    </div>`;
  }
  function search(s){
    if(!ui().live())return `<div class="ev29-placeholder">${icon('database')}<b>示例数据仅使用本地材料</b>
      <p>切换到联网行情后，可按沪深 A 股代码检索巨潮资讯公告标题。</p>${button('example','查看虚构示例','btn')}</div>`;
    const data=s.search;
    return `<div class="ev29-body">
      <form id="ev29-search"><input aria-label="检索证券代码" id="ev29-query" autocomplete="off" placeholder="沪深 A 股六位代码" maxlength="6" value="${esc(s.query)}" ${s.busy?'disabled':''}>
      ${s.busy?button('stop',s.stopping?'停止中…':'停止','btn','',s.stopping):'<button class="primary" type="submit">'+icon('search')+'检索</button>'}</form>
      <small>手动向巨潮资讯查询该代码，最多返回十条公告标题。未下载正文，可能延迟或遗漏。</small>
      ${s.busy?'<small class="blue" role="status">正在核对证券名录和公告…</small>':''}
      ${s.searchError?`<p class="gold" role="alert">${esc(s.searchError)}</p>`:''}
      ${data?`<small>${esc(data.code)} · ${esc(data.time)} 查询 · 北京时间</small>
        <div class="ev29-rows">${data.rows.map((r,i)=>button('pick',`<b>${esc(r.title)}</b><small>${esc(r.date)} · ${esc(r.source)}</small>`,'ev29-row',i,s.busy)).join('')||'<p>没有匹配公告，可直接粘贴材料。</p>'}</div>`:''}
    </div>`;
  }
  function removal(s,id){
    if(s.deleting===id)return '<small role="status">正在删除…</small>';
    if(s.remove!==id)return button('remove','删除','link',id,!!s.deleting);
    return `<div class="ev29-flex">${button('delete','确认删除','link gold',id)}${button('forget','取消','link')}</div>`;
  }
  function history(s){
    const h=s.history;
    if(!h)return s.error?button('page','重新读取已保存的材料','btn',0):'<div class="ev29-body">正在读取本地记录…</div>';
    if(!h.total)return `<div class="ev29-placeholder">${icon('archive')}<b>暂无保存的材料</b><p>完成本地分析后，用「保存」留存原文和分析结果。</p></div>`;
    return `<div class="ev29-body">
      <div class="ev29-line"><small>共 ${h.total} 条 · 按保存时间排序</small>
      ${h.pages>1?`<div class="ev29-flex">${button('page','上一页','link',h.page-1,!h.page||!!s.deleting)}
        <small>${h.page+1} / ${h.pages}</small>${button('page','下一页','link',h.page+1,h.page+1>=h.pages||!!s.deleting)}</div>`:''}</div>
      <div class="ev29-rows">${h.rows.map(r=>`<div class="ev29-record">
        ${button('open',`<b>${esc(r.title)}</b><small>${esc(r.code||'未填代码')} · ${esc(r.saved)}</small>`,'ev29-row',r.id,s.deleting===r.id)}
        ${removal(s,r.id)}
      </div>`).join('')}</div>
      <small>本地记录随行情库分开保存。删除不会影响已生成的备份。</small></div>`;
  }
  function modelText(m){
    const header=[m.sample?'虚构示例':m.kind,'证券代码 '+(m.code||'未提供'),'日期 '+(m.date||'未提供'),
      '来源 '+(m.source||'未提供'),'标题 '+m.title,'正文 '].join('\n');
    const raw=header+(m.body||'未提供，仅有标题');
    const chars=Array.from(raw);
    const note='\n【正文过长，后文未提交】';
    return chars.length<=6000?raw:chars.slice(0,6000-note.length).join('')+note;
  }
  function report(s){
    const r=s.result;
    if(!r)return `<div class="ev29-placeholder">${ui().icon('events29',32)}
        <b>${s.material.title?'材料已就绪，请点击本地分析':'先选择一份公告或新闻'}</b>
        <p>本地规则会摘录正文原句，标出事件分类、潜在利好与利空依据，以及有待核实的风险。</p>
        ${button('example','查看虚构示例','btn')}</div>`;
    const m=r.material;
    const tone=r.direction==='潜在利好'?'up':r.direction==='潜在利空'?'dn':'gold';
    const list=rows=>'<ul>'+rows.map(line=>`<li>${esc(line)}</li>`).join('')+'</ul>';
    return `<div class="ev29-summary">
        <div class="ev29-line"><div class="ev29-flex">${tag(m.kind)}${m.sample?tag('虚构示例','wait'):''}${m.body?'':tag('仅标题','wait')}
          <strong class="${tone}">${esc(r.direction)}</strong></div>
          <div class="ev29-flex">${button('ai',icon('spark')+(s.pending===r?'等待模型…':s.analysis?'重新解读':'AI 解读'),'btn','',!!s.pending)}
          ${s.saved?`<small>已保存 · ${esc(s.saved.saved.slice(0,10))}</small>`:button('save',icon('save')+'保存','btn','',s.loading)}</div></div>
        <h2>${esc(m.title)}</h2>
        <small>${esc([m.code,m.date||'日期未填',m.source||'来源未填'].filter(Boolean).join(' · '))}</small>
        <div class="ev29-flex">${r.topics.map(t=>tag(t.label+' · '+t.word)).join('')||tag('其他事件')}</div>
      </div>
      <div class="ev29-body">
        ${s.analysis?`<div class="ev29-model"><h3>AI 补充解读 <small>模型推断 · 仅本次显示</small></h3>
          <p class="ev29-answer">${esc(s.analysis)}</p></div>`:''}
        <div><h3>${esc(m.kind)}摘要 <small>原文摘录</small></h3>
        ${r.summary.length?list(r.summary):'<p>未提供正文，无法提取摘要。请补充正文后重新分析。</p>'}</div>
        <div><h3>潜在影响 <small>本地规则推断</small></h3>
        ${r.impacts.map(a=>`<div class="ev29-impact"><p><b class="${a.side==='利好'?'up':'dn'}">${esc(a.side)} · ${esc(a.label)}</b>　${esc(a.impact)}</p>
          <small>${esc(a.where)}命中「${esc(a.word)}」</small><blockquote>${esc(a.evidence)}</blockquote></div>`).join('')||
          '<p>依据不足或存在歧义，暂不判断利好或利空。</p>'}</div>
        <div><h3>风险与核实事项</h3>${r.risks.length?'<div class="gold">'+list(r.risks)+'</div>':''}${list(r.checks)}</div>
          <small>${modelText(m).endsWith('【正文过长，后文未提交】')?'材料超过 6000 字，仅提交开头部分。':''}模型无法验证真实性，可能误读。解读只在本次查看时显示，不随材料保存。</small>
      </div>`;
  }
  function markup(){
    const s=state;
    return `<div class="ev29-line ev29-bar"><div class="seg">${Object.entries(tabs).map(([key,t])=>
      button('tab',t+(key==='saved'&&s.history?' · '+s.history.total:''),key===s.tab?'on':'',key)).join('')}</div>
      <small>仅供研究 · 以正式披露为准，不预测股价</small></div>
      ${s.error?`<div class="gold" role="alert">${esc(s.error)} ${/模型|本机|云端|密钥|API/.test(s.error)?button('settings','模型设置','link'):''}</div>`:''}
      ${s.confirm?`<div class="ev29-flex gold ev29-confirm">当前材料尚未保存，是否替换？${button('replace','替换','btn')}${button('keep','保留','btn')}</div>`:''}
      <div class="ev29-columns"><section class="panel">${({edit:editor,saved:history,search})[s.tab](s)}</section>
      <section class="panel ev29-result" aria-live="polite">${report(s)}</section></div>`;
  }
  function draw(){if(root())root().innerHTML=markup();}
  function setMaterial(s,m){
    Object.assign(s,{material:m,result:null,analysis:'',saved:null,error:'',loading:false,confirm:null,revision:s.revision+1});
  }
  async function loadHistory(s,page=0){
    const request=++s.historyRequest;
    const current=()=>s===state&&s.historyRequest===request;
    try{
      const h=await ui().call('events29',{page});
      if(current())s.history=h;
    }catch(error){
      if(current())throw error;
    }
  }
  async function deleteRecord(s,id){
    if(s.deleting||s.remove!==id)return;
    // Consume the confirmation before the round trip and retire older list requests.
    const page=s.history.page;
    s.remove=null;s.deleting=id;s.historyRequest++;
    draw();
    try{
      await ui().call('eventDelete29',{id});
      if(s!==state)return;
      if(s.saved?.id===id)setMaterial(s,blank());
      s.history=null;
      try{await loadHistory(s,page);}
      catch(error){s.error='材料已删除，未能刷新列表 · '+error.message;}
    }finally{s.deleting=null;}
  }
  async function analyze(s){
    const version=++s.revision;
    s.loading=true;draw();
    try{
      const r=await ui().call('eventAnalyze29',s.material);
      if(s===state&&version===s.revision){
        s.result=r;s.analysis='';s.material={...r.material};
      }
    }finally{if(s===state&&version===s.revision){s.loading=false;draw();}}
  }
  async function replace(s,key,v){
    if(key==='open'){
      const request=s.historyRequest;
      const record=await ui().call('eventOpen29',{id:+v});
      if(s!==state||s.tab!=='saved'||request!==s.historyRequest)return;
      setMaterial(s,{...record.result.material});
      s.result=record.result;s.saved=record;
    }else{
      const m=key==='example'?sample():key==='new'?blank():key==='press'?{...v}:{...s.search.rows[v]};
      setMaterial(s,m);
    }
    s.tab='edit';draw();
    if(key==='example'||key==='pick')await analyze(s);
  }
  function attempt(s,key,v){
    if(!s.saved&&!s.material.sample&&(s.material.title||s.material.body||s.material.source)){
      s.confirm={key,v};draw();return;
    }
    return replace(s,key,v);
  }
  const pageHtml=()=>`<div id="events29View">${markup()}</div>`;
  const openPage=({code,material}={})=>{
    const s=state;
    if(code){
      s.query=code;
      if(s.search?.code!==code)s.search=null;
      if(!s.material.title&&!s.material.body&&!s.material.source)setMaterial(s,blank(code));
      s.tab=ui().live()?'search':'edit';
      if(ui().live()&&material?.code===code&&material.kind==='新闻'&&material.title){
        s.tab='edit';
        attempt(s,'press',material);
      }
    }
    if(!s.initialized&&!code&&!ui().live()){
      setMaterial(s,sample());
      analyze(s).catch(e=>{if(s===state){s.error=e.message;draw();}});
    }
    s.initialized=true;draw();
  };
  const onMessage=msg=>{
    const d=msg.eventResult29;
    if(!d)return;
    const s=state;
    s.busy=s.stopping=false;s.searchError=d.error||'';
    if(!d.error)s.search=d;
    if(s.tab==='search')draw();
  };
  RadarUI.events.onPage('events29', 'input',e=>{
    const t=e.target,s=state;
    if(t.id==='ev29-query'){s.query=t.value;return;}
    if(!t.closest('#events29View')||!t.dataset.field)return;
    const m={...s.material,[t.dataset.field]:t.value};
    const redraw=!!(s.result||s.error||s.confirm||s.loading);
    setMaterial(s,m);
    if(redraw){
      // Leave the active input in place for composition, selection and undo.
      root().querySelector('.ev29-result').innerHTML=report(s);
      root().querySelector('[role=alert]')?.remove();
      root().querySelector('.ev29-confirm')?.remove();
      root().querySelector('[data-ev29=analyze]').disabled=false;
    }
    document.getElementById('ev29-count').textContent=m.body.length+' / 30000';
  });
  RadarUI.events.onPage('events29', 'submit',async e=>{
    if(e.target.id!=='ev29-search')return;
    e.preventDefault();
    const s=state;
    if(s.busy)return;
    s.busy=true;s.error=s.searchError='';s.confirm=null;s.search=null;draw();
    try{await ui().call('eventSearch29',{code:s.query.trim()});}
    catch(e){if(s===state){s.busy=false;s.searchError=e.message;draw();}}
  });
  RadarUI.events.onPage('events29', 'click',async e=>{
    const btn=e.target.closest('#events29View [data-ev29]');if(!btn)return;
    const s=state,{ev29:key,val:v}=btn.dataset,confirm=s.confirm,r=s.result;
    s.error='';s.confirm=null;
    if(key!=='delete')s.remove=null;
    try{
      switch(key){
        case 'settings':return ui().navigate('model29');
        case 'tab':
          s.tab=v;
          if(v==='saved'&&!s.deleting)await loadHistory(s);
          if(v==='search'&&s.material.code&&!s.query)s.query=s.material.code;
          break;
        case 'kind':if(s.material.kind!==v)setMaterial(s,{...s.material,kind:v});break;
        case 'new':case 'example':case 'pick':case 'open':return await attempt(s,key,v);
        case 'replace':if(confirm)return await replace(s,confirm.key,confirm.v);break;
        case 'analyze':return await analyze(s);
        case 'save':{
          if(!r||s.saved||s.loading)return;
          s.loading=true;draw();
          const saved=await ui().call('eventSave29',r.material);
          if(s!==state)return;
          if(r===s.result)s.saved=saved;
          s.loading=false;
          if(s.history)await loadHistory(s);
          ui().toast('已保存原材料和本地分析');break;
        }
        case 'page':await loadHistory(s,+v);break;
        case 'remove':s.remove=+v;break;
        case 'delete':await deleteRecord(s,+v);break;
        case 'stop':s.stopping=true;draw();await ui().call('eventStop29');break;
        case 'ai':
          if(!r||s.pending)return;
          s.pending=r;draw();
          try{
            const answer=await RadarUI.requestModel29({purpose:'event',text:modelText(r.material)});
            if(s===state&&s.result===r)s.analysis=answer;
          }catch(e){
            if(s===state&&s.result===r)s.error=e.message||'解读未完成，原材料已保留';
          }finally{s.pending=null;}
          break;
      }
    }catch(e){s.loading=false;s.stopping=false;s.error=e.message;}
    if(s===state)draw();
  });

  RadarUI.Studio.register('events29', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
