/* Local reports and the shared, explicit send preview for every AI task. */
(() => {
  'use strict';
  const ui=()=>RadarUI,root=()=>document.getElementById('ai29View');
  const esc=x=>ui().esc(x??''), icon=(k,n=16)=>ui().icon(k,n);
  const act=(key,text,style='btn',v='',disabled=false)=>`<button type="button" class="${style}" data-ai29="${key}" data-value="${esc(v)}" ${disabled?'disabled':''}>${text}</button>`;
  const nav=(key,text,i='')=>ui().btn('nav',text,'link',i,key);
  const kinds={stock:'个股研究',before:'每日盘前',after:'盘后复盘',risk:'持仓风险',diary:'交易纠错',compare:'多股对比'};
  const prompts={
    stock:'这只股票的量价表现与财务风险有哪些矛盾？', before:'开盘后优先核实哪些风险？',
    after:'哪些板块和市场广度变化值得复核？', risk:'组合集中度和下行风险主要来自哪里？',
    diary:'哪些交易行为需要优先复查？',compare:'比较收益、回撤及估值时需要留意哪些缺项？'
  };
  let pending=null,s,serial=0;
  function settle(error,text=''){
    const p=pending;
    if(!p)return;
    pending=null;
    if(p.dialog.open)p.dialog.close();
    p.dialog.remove();
    if(error)p.reject(new Error(error));else p.resolve(text);
  }
  function cancel(){
    if(!pending)return;
    const ticket=pending.ticket;
    if(ticket)ui().call('cancelAI29',{ticket}).catch(()=>{});
    settle('已取消本次请求');
  }
  RadarUI.requestModel29=async function(input){
    if(pending)throw new Error('请先完成或停止当前模型请求');
    const dialog=document.createElement('dialog');
    dialog.id='ai29Preview';dialog.setAttribute('aria-label','模型请求预览');
    const session={dialog};
    const answer=new Promise((resolve,reject)=>Object.assign(session,{resolve,reject}));
    pending=session;
    ui().call('previewAI29',input).then(data=>{
      if(pending!==session){ui().call('cancelAI29',{ticket:data.ticket}).catch(()=>{});return;}
      const m=data.settings;
      session.ticket=data.ticket;
      const title=m.cloud?'核对云端请求':'核对本机请求';
      dialog.innerHTML=`<div class="a29-row"><h2>${title}</h2><div class="grow"></div><span class="tag ${m.cloud?'wait':'good'}">${esc(m.providerName)} · ${esc(m.model)}</span></div>
      <p class="a29-dest">${esc(m.endpoint)}</p>${m.provider==='chatgpt'?RadarUI.Plan662.badge():''}
      <p class="a29-warning">${m.cloud?'确认后，下列内容会发往所选服务商，可能含个人财务信息并产生费用。请勿发送敏感或无权提供的资料。':'确认后仅向本机 Ollama 发送以下内容。请确认运行的是可信的本地服务。'}</p>
      <div id="a29Payload"><b>系统要求</b><pre>${esc(data.system)}</pre><b>提交内容</b><pre>${esc(data.user)}</pre></div>
      <div class="a29-row"><span class="dim" id="a29ConfirmNote">仅授权本次请求 · 五分钟内有效</span><div class="grow"></div>
      <button type="button" class="btn" id="a29Cancel">取消</button>
      <button type="button" class="primary" id="a29Approve">${m.cloud?'确认发送到云端':'确认发送到本机'}</button></div>`;
      dialog.addEventListener('cancel',e=>{e.preventDefault();cancel();});
      dialog.addEventListener('keydown',e=>e.stopPropagation());
      dialog.querySelector('#a29Cancel').onclick=cancel;
      const send=dialog.querySelector('#a29Approve');
      send.onclick=async()=>{
        if(pending!==session||session.started)return;
        session.started=true;
        send.disabled=true;send.textContent='生成中…';
        dialog.querySelector('#a29Cancel').textContent='停止';
        dialog.querySelector('#a29ConfirmNote').textContent='正在等待模型回答';
        try{await ui().call('confirmAI29',{ticket:data.ticket,approved:true});}
        catch(err){if(pending===session)settle(err.message);}
      };
      document.body.append(dialog);dialog.showModal();dialog.querySelector('#a29Cancel').focus();
    }).catch(err=>{if(pending===session)settle(err.message);});
    return answer;
  };
  const resetPage=()=>{
    if(pending)settle('行情模式已切换');
    serial++;
    s={data:null,tab:'stock',code:'',codes:'',error:'',question:'',building:false};
  };
  resetPage();
  const warning=t=>`<div class="a29-warning">${esc(t)}</div>`;
  const none=t=>`<div class="panel empty">${esc(t)}</div>`;
  function head(){
    return `<div class="a29-row"><div class="seg a29-tabs">${Object.entries(kinds).map(([k,t])=>act('tab',t,s.tab===k?'on':'',k,s.building)).join('')}</div>
      <div class="grow"></div>${act('research',icon('spark')+' 自主研究','link')}${act('tab',icon('clock')+' 历史报告',s.tab==='history'?'primary':'btn','history',s.building)}</div>`;
  }
  function tools(){
    const quotes=ui().state().quotes.filter(q=>/^\d{6}$/.test(q.code));
    const which=s.tab;
    let field='';
    if(which==='stock')field=`<label>股票</label><input aria-label="股票代码" id="a29Code" ${RadarUI.StockInput.attrs('stock')} placeholder="代码或名称" value="${esc(s.code)}">
    <span class="a29-dim" id="a29StockName">${esc(quotes.find(q=>q.code===s.code)?.name)}</span>`;
    else if(which==='compare')field=`<input aria-label="对比代码" id="a29Codes" placeholder="输入 2 至 5 只股票代码，以空格分开" value="${esc(s.codes)}" maxlength="100">`;
    else field=`<span class="a29-dim">${esc({before:'从上次有效收盘提取开盘观察项',after:'从本地已确认日线复盘当日样本',risk:'按手动持仓与当前可核验收盘估算',diary:'核对已平仓交易与记录的执行偏差'}[which])}</span>`;
    return `<form id="a29Run" class="a29-row">${field}${s.building?act('stop','停止'):`<button class="primary" type="submit">${icon('refresh')} 生成本地报告</button>`}<div class="grow"></div>
    ${nav('language29','自然语言选股','language29')}${nav('events29','公告与新闻','events29')}</form>`;
  }
  function history(p){
    if(!p.recent.length)return none('暂无已保存的报告。生成后点击「保存报告」即可保留当时的原始依据。');
    return `<section class="panel">${p.recent.map(r=>`<div class="a29-row a29-entry"><div><b>${esc(r.title)}</b><small>资料日　${esc(r.day||'—')}</small></div><span>${esc(r.stamp)}</span><div class="grow"></div>${act('open','打开','btn',r.id)}${act('delete','移除','link',r.id)}</div>`).join('')}</section>`;
  }
  function comparison(t){
    if(!t)return '';
    return `<div class="a29-compare"><table><thead><tr>${t.columns.map(c=>`<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>${t.rows.map(row=>`<tr>${row.map(c=>`<td>${esc(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  }
  const cite=ref=>ref?act('ref',esc(ref),'a29-ref',ref):'';
  function narrative(a){
    if(!a)return '';
    const lines=a.text.split('\n').map(l=>{const m=l.match(/^\[(E\d+)\] (.+)$/);return m?`<p>${cite(m[1])} ${esc(m[2])}</p>`:'';});
    return `<section class="a29-box panel a29-analysis"><h2>${icon('ai29',18)} 模型补充解读</h2>
      <small>${esc(a.model)}　·　${esc(a.stamp)}</small>${lines.join('')}<small>模型可能误读资料。点击证据编号核对原文。</small></section>`;
  }
  function sections(r){
    return r.sections.map(t=>`<section class="panel a29-section"><h2>${esc(t.title)}</h2>
      ${t.items.map(i=>`<div class="a29-fact"><div>${esc(i.label)}</div><b>${esc(i.value)}</b>${cite(i.ref)}${i.note?`<small>${esc(i.note)}</small>`:''}</div>`).join('')}</section>`).join('');
  }
  function evidence(r){
    if(!r.facts.length)return '';
    return `<details class="panel a29-proof" id="a29Proof"><summary>原始依据 · ${r.facts.length} 条</summary>
      ${r.facts.map(f=>`<div id="a29-${esc(f.id)}"><span class="tag">${esc(f.id)}</span><div><b>${esc(f.label)}</b>　${esc(f.value)}<small>${esc(f.day||'日期未提供')}　·　${esc(f.source)}</small></div></div>`).join('')}</details>`;
  }
  function sidebar(r,settings){
    let entry='';
    const code=r.code||r.codes?.[0]||s.lastCode;
    if(r.kind==='stock'&&code)entry=`<div class="a29-links">${act('funds','资金流向','link',code)}${act('finance','财务与股东','link',code)}${act('events','核对公告','link',code)}</div>`;
    if(r.kind==='risk')entry=nav('stress24','持仓压力测试','stress24');
    if(r.kind==='diary')entry=nav('diary20','查看交易日志','diary20');
    if(['before','after'].includes(r.kind))entry=nav('cycle27','查看情绪周期','cycle27');
    if(r.kind==='compare')entry=nav('funds28','查看资金流向','funds28');
    const m=settings;
    return `<div class="a29-side"><section class="panel a29-box a29-model"><div class="a29-row"><h2>${icon('ai29',18)} 模型解读</h2><div class="grow"></div>${nav('model29','设置','model29')}</div>
    <div class="a29-row"><span class="tag ${m.ready?m.cloud?'wait':'good':''}">${m.ready?(m.cloud?'云端已启用':'本机已启用'):'未启用'}</span><span>${esc(m.providerName)}</span></div>
    <small>${esc(m.ready?m.model:m.reason)}。本地报告无需模型。</small>${m.provider==='chatgpt'?RadarUI.Plan662.badge():''}
    <textarea id="a29Question" aria-label="补充问题" rows="3" maxlength="320" placeholder="${esc(prompts[r.kind])}">${esc(s.question)}</textarea>
    ${m.ready?act('ask','预览并请求解读','primary','',!r.facts.length):ui().btn('nav','选择模型','btn','model29','model29')}
    <small>每次发送前均可核对内容。${m.cloud?'请注意个人财务数据和服务商费用。':'模型不会自动获取行情。'}</small></section>
    <section class="panel a29-box"><h2>复核资料</h2>${entry}<div class="a29-row">${nav('data25','行情增强','data25')}${act('refs','全部依据','link')}</div></section>
    ${r.warnings.map(warning).join('')}</div>`;
  }
  function selectedCodes(){
    return s.codes.trim().split(/[\s,，、;；]+/).filter(Boolean);
  }
  function matches(r){
    if(!r||r.kind!==s.tab)return false;
    if(s.tab==='stock')return s.code.trim()===r.code;
    if(s.tab==='compare')return JSON.stringify(selectedCodes())===JSON.stringify(r.codes);
    return true;
  }
  function body(){
    const p=s.data,r=p?.report;
    let out=head();
    if(s.tab!=='history')out+=tools();
    if(s.error)out+=warning(s.error);
    if(!p)return out+(s.error?'':none('正在读取本地报告…'));
    if(s.tab==='history')return out+history(p);
    if(s.building||p.busy)return out+none('正在核对数据日期和原始依据…');
    if(!matches(r))return out+none('请核对数据范围，然后生成本地报告。');
    const hero=`<section class="panel a29-hero"><div class="a29-row"><h2>${esc(r.title)}</h2><span class="tag">${esc(r.day||'暂无日期')}</span>${r.mode==='demo'?'<span class="tag wait">模拟数据</span>':''}<div class="grow"></div>
    ${act('save',p.saved?'已保存':'保存报告','btn','',!!p.saved)}${act('export','导出 MD')}</div>
    <p>${esc(r.subtitle)}</p><small>生成时间 ${esc(r.created)}　·　${r.facts.length} 条依据　·　${p.saved?'历史快照':'本地计算'}</small></section>`;
    return out+hero+`<div class="a29-grid ${r.comparison?'a29-wide':''}"><div class="a29-col">${narrative(r.analysis)}${comparison(r.comparison)}${sections(r)}${evidence(r)}</div>${sidebar(r,p.settings)}</div>`;
  }
  function paint(){
    const el=root();if(!el)return;
    el.innerHTML=body();
    el.toggleAttribute('aria-busy',s.building);
  }
  async function load(op='ai29',args={},newTab=false){
    const n=++serial;
    try{
      const p=await ui().call(op,args);
      if(serial!==n)return;
      s.data=p;s.building=p.busy;
      if(newTab&&p.report){
        s.tab=p.report.kind;s.question='';
        if(p.report.code)s.code=p.report.code;
        if(p.report.codes)s.codes=p.report.codes.join(' ');
      }
    }catch(err){if(serial!==n)return;s.error=err.message;}
    paint();
  }
  async function build(){
    if(s.building)return;
    const mem=s;
    s.error='';s.building=true;s.question='';paint();
    const args={kind:s.tab};
    if(s.tab==='stock')args.code=s.code.trim();
    if(s.tab==='compare')args.codes=selectedCodes();
    try{await ui().call('buildResearch29',args);if(mem===s)s.lastCode=args.code;}
    catch(err){if(mem===s){s.building=false;s.error=err.message;paint();}}
  }
  const pageHtml=()=>`<div id="ai29View">${body()}</div>`;
  const openPage=async(params={})=>{
    const mem=s;
    const items=ui().state().quotes.filter(q=>/^\d{6}$/.test(q.code)).map(q=>q.code);
    s.code=params?.code||s.code||(items.includes('600519')?'600519':items[0]||'');
    if(!s.codes)s.codes=[s.code,...items.filter(i=>i!==s.code)].slice(0,3).join(' ');
    s.error='';
    if(params?.simulation){s.tab='diary';s.question='哪些交易成本、风险约束或缺失行情会影响本轮策略评估？';}
    if(Object.hasOwn(kinds,params?.kind))s.tab=params.kind;
    await load();
    if(s!==mem||!root()||s.building||s.tab==='history'||!s.data)return;
    if(params?.kind||params?.code||!s.data.report)await build();
    else if(s.data.report.kind!==s.tab){s.tab=s.data.report.kind;paint();}
  };
  const onMessage=msg=>{
    if(msg.modelReset50){
      settle('模型授权已过期，请重新确认');
      if(root())load();
    }
    const a=msg.modelReply29;
    if(a&&pending&&a.ticket===pending.ticket)settle(a.error,a.text);
    if(msg.researchReady29){
      s.error=msg.researchError29||'';s.building=false;
      if(root())load();
    }
  };
  RadarUI.events.onPage('ai29', 'submit',ev=>{
    if(ev.target.id==='a29Run'){ev.preventDefault();build();}
  });
  RadarUI.events.onPage('ai29', 'input',ev=>{
    const t=ev.target;
    if(t.id==='a29Code'){
      s.code=t.value;
      const label=document.getElementById('a29StockName');
      if(label)label.textContent=ui().state().quotes.find(q=>q.code===s.code)?.name||'';
    }
    if(t.id==='a29Codes')s.codes=t.value;
    if(t.id==='a29Question')s.question=t.value;
    if(t.id==='a29Code'||t.id==='a29Codes'){
      // Remove the previous stock's actions and report while editing, retaining focus.
      const form=document.getElementById('a29Run');
      if(form?.nextElementSibling){
        while(form.nextElementSibling)form.nextElementSibling.remove();
        s.question='';s.error='';
        form.insertAdjacentHTML('afterend',none('代码已修改，请生成本地报告。'));
      }
    }
  });
  RadarUI.events.onPage('ai29', 'click',async ev=>{
    const target=ev.target.closest('#ai29View [data-ai29]');if(!target)return;
    const {ai29:k,value:v}=target.dataset,mem=s;
    try{
      if(k==='research')return RadarUI.Guide51.research();
      if(k==='tab'){
        if(s.building)return;
        s.tab=v;s.error='';s.question='';paint();
        if(v==='history')return load();
        if(v==='stock'&&!s.code||v==='compare'&&s.codes.trim().split(/\s+/).length<2)return;
        return build();
      }
      if(k==='stop')return await ui().call('stopResearch29');
      if(k==='save')return load('saveResearch29');
      if(k==='open')return load('openResearch29',{id:Number(v)},true);
      if(k==='delete'&&window.confirm('移除该报告及保存的模型解读？行情与原始数据不受影响。'))return load('deleteResearch29',{id:Number(v)});
      if(k==='export')return await ui().call('exportResearch29');
      if(k==='ask'){
        s.error='';
        await RadarUI.requestModel29({purpose:'report',question:s.question.trim()||prompts[s.tab]});
        if(mem===s){await load();root()?.querySelector('.a29-analysis')?.scrollIntoView({block:'nearest'});}
      }
      if(k==='funds'||k==='finance'||k==='events')return ui().navigate(k==='events'?'events29':k+'28',{code:v});
      if(k==='ref'||k==='refs'){
        const box=document.getElementById('a29Proof');if(!box)return;
        box.open=true;
        const line=document.getElementById('a29-'+v)||box;
        box.querySelectorAll('.a29-on').forEach(t=>t.classList.remove('a29-on'));
        if(v)line.classList.add('a29-on');
        line.scrollIntoView({block:'center'});
      }
    }catch(err){if(s===mem){s.error=err.message;paint();ui().toast(err.message);}}
  });

  RadarUI.Studio.register('ai29', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
