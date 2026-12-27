/* Local, text-only help. Page jumps resolve against the application's route list. */
(() => {
  'use strict';
  const {api,e,register}=RadarUI.Studio;
  const byId=id=>document.getElementById(id);
  let chapters;
  async function read(){
    if(!chapters)chapters=(await api().call('manual41')).chapters;
    return chapters;
  }
  const keyOf=name=>Object.keys(api().pages()).find(k=>api().pages()[k]===name);
  const topics={
    quant47:'AI 自动交易',
    home:'第一次打开',market:'行情中心和个股',settings:'日常与偏好设置',
    star:'自选、监测',multiArchive:'推荐复盘与推荐跟踪',history15:'推荐复盘与推荐跟踪',
    report16:'策略回测、方案',compare16:'策略回测、方案',validation20:'策略回测、方案',
    vault41:'密码、锁定',collector41:'自动更新与后台记录',schedule31:'自动更新与后台记录',facts41:'证券沿革与历史',ledger32:'股票池与日线版本',
    calendar38:'公告、新闻',calendar31:'数据状态和覆盖',profile40:'净值与交易',tools:'数据管理、本机',
    data25:'数据中心和行情',quality30:'数据状态和覆盖',review20:'复盘助手和交易日志',
    language29:'条件选股',lab16:'策略回测、方案',manual41:'用户手册与快捷键'
  };
  function modelTopic(){
    // Use the visible selection, including provider changes not yet saved.
    const form=byId('m29-root');
    const selected=form?.querySelector('[data-m29=provider][aria-pressed=true]');
    if(selected?.dataset.id==='chatgpt')return '连接 ChatGPT 订阅';
    return form?.dataset.purpose==='cloud50'?'云端 AI 操盘与五日报告':'本地与云端模型';
  }
  function topic(k){
    const name=api().pages()[k];
    const preferred=k==='model29'?modelTopic():topics[k];
    const action=k==='cloud50'?'section':'tab';
    const tab=k==='cloud50'&&document.querySelector('#cloud50View .c50-practice')?'review':
      document.querySelector('#'+k+'View [data-do="'+action+'"].on')?.dataset.value;
    const archive=k==='cloud50'&&document.querySelector('#c50-body .c50-study,#c50-body .c50-history');
    const scorecard=k==='ideas50'&&document.querySelector('#ideas50View .audit64');
    const detail=scorecard?'怎样读推荐成绩单':archive?'同方案对照与复用参数':({cloud50:{universe:'初选范围、复查频率',journal:'核对模型理由',review:'如何评价五日盈亏'},
      focus34:{quality:'阅读 20 日质量报告',log:'单股断报',delivery:'单股断报'},
      vault41:{backup:'跨电脑迁移',check:'版本更新',layout:'快捷键'}})[k]?.[tab];
    if(detail){const id=chapters.findIndex(c=>c.title.includes(detail)&&c.pages.includes(name));if(id>=0)return id;}
    if(k==='home'&&api().live())return chapters.findIndex(c=>c.title.includes('周末和节假日'));
    for(const test of [c=>preferred&&c.title.includes(preferred),c=>c.title.includes(name),c=>c.pages[0]===name,c=>c.pages.includes(name)]){
      const id=chapters.findIndex(test);if(id>=0)return id;
    }
    return 0;
  }
  const query=s=>s.q.trim().toLowerCase();
  function hits(s){
    const q=query(s);
    return s.data.map((c,id)=>({c,id})).filter(({c})=>[c.title,c.group,...c.pages,...c.lines].some(t=>t.toLowerCase().includes(q)));
  }
  function mark(text,q){
    if(!q)return e(text);
    const lower=text.toLowerCase();
    let start=0,html='',at;
    while((at=lower.indexOf(q,start))!==-1){
      html+=e(text.slice(start,at))+'<mark>'+e(text.slice(at,at+q.length))+'</mark>';
      start=at+q.length;
    }
    return html+e(text.slice(start));
  }
  function contents(s,items){
    let last='';
    return items.map(({c,id})=>{
      const group=last===c.group?'':'<h3>'+e(c.group)+'</h3>';
      last=c.group;
      return group+`<button type="button" data-chapter="${id}" aria-current="${id===s.index?'page':'false'}">${mark(c.title,query(s))}</button>`;
    }).join('')||'<p class="dim">没有匹配的章节</p>';
  }
  function article(index,q='',modal=false){
    const c=chapters[index];
    if(!c)return '<div class="guide-none"><h2>换个关键词试试</h2><p>可以搜「上次收盘」「导入」「没有提醒」或具体功能名。</p><button class="btn" data-clear41>显示全部章节</button></div>';
    let code=[];
    const lines=c.lines.map(t=>{
      if(t.startsWith('    ')){code.push(t.slice(4));return '';}
      const start=code.length?'<pre>'+mark(code.join('\n'),q)+'</pre>':'';code=[];
      if(t.startsWith('> '))return start+'<blockquote>'+mark(t.slice(2),q)+'</blockquote>';
      if(t.startsWith('   - '))t=t.slice(3);
      const prefix=t.match(/^(\d+)\. /);
      if(prefix||t.startsWith('- '))return start+`<p class="guide-step"><span>${prefix?e(prefix[1]):'•'}</span><span>${mark(t.slice(prefix?prefix[0].length:2),q)}</span></p>`;
      return start+'<p>'+mark(t,q)+'</p>';
    }).join('')+(code.length?'<pre>'+mark(code.join('\n'),q)+'</pre>':'');
    const shortcuts=c.pages.map(name=>{
      const key=keyOf(name);
      if(!key||key==='manual41'||(modal&&key===api().here()))return '';
      // Only chapters led by the five-day experiment link to its trading profile.
      const trading=key==='model29'&&c.pages[0]===api().pages().cloud50;
      return `<button class="btn" data-guidego="${e(key)}"${trading?' data-guide-cloud':''}>${mark(trading?'操盘'+name:name,q)}${api().icon('right',13)}</button>`;
    }).join('');
    return `<article class="guide-prose"><small>${e(c.group)}　/　${String(index+1).padStart(2,'0')}</small>
      <h2>${mark(c.title,q)}</h2>${lines}
      ${shortcuts?'<div class="guide-actions"><small>打开相关功能</small>'+shortcuts+'</div>':''}</article>`;
  }
  function reading(s,items){
    const at=items.findIndex(item=>item.id===s.index);
    const step=(item,label)=>item?`<button class="link" data-chapter="${item.id}">${label}　${e(item.c.title)}</button>`:'<span></span>';
    return article(s.index,query(s))+(at<0?'':`<div class="guide-turn">${step(items[at-1],'上一章')}${step(items[at+1],'下一章')}</div>`);
  }
  function show(s){
    const items=hits(s);
    return `<section class="panel guide-shell">
      <div class="guide-index">
        <div class="guide-search"><input type="search" autocomplete="off" id="guideSearch" aria-label="搜索手册" maxlength="90" placeholder="搜索手册…" value="${e(s.q)}">
        <div class="sr-line"><small id="guideCount" aria-live="polite">${items.length} 章</small><button class="link" data-clear41>全部章节</button></div></div>
        <div id="guideToc" aria-label="手册目录">${contents(s,items)}</div>
      </div>
      <div id="guideBody" tabindex="0" aria-label="章节正文">${reading(s,items)}</div></section>`;
  }
  const view=register('manual41',{
    initial:()=>({index:0,q:''}),
    async load(s,params){
      s.data=await read();
      if(params.topic||Number.isInteger(params.chapter)){
        s.q='';
        const id=params.topic?s.data.findIndex(c=>c.title.includes(params.topic)):params.chapter;
        s.index=s.data[id]?id:0;
      }
      requestAnimationFrame(reveal);
    },
    view:show
  });
  function reveal(){
    byId('guideToc')?.querySelector('[aria-current=page]')?.scrollIntoView({block:'nearest'});
  }
  function refresh(id){
    const s=view.state(),items=hits(s);
    s.index=id??items[0]?.id??-1;
    const toc=byId('guideToc'),body=byId('guideBody');
    byId('guideCount').textContent=items.length+' 章';
    byId('guideSearch').value=s.q;
    if(id==null){toc.innerHTML=contents(s,items);toc.scrollTop=0;}
    else for(const child of toc.querySelectorAll('button'))child.setAttribute('aria-current',Number(child.dataset.chapter)===id?'page':'false');
    body.innerHTML=reading(s,items);
    body.scrollTop=0;
    if(id!=null){body.focus({preventScroll:true});reveal();}
  }
  RadarUI.events.onPage('manual41', 'input',ev=>{
    if(ev.target.id==='guideSearch'&&!ev.isComposing){view.state().q=ev.target.value;refresh();}
  });
  RadarUI.events.on('click',ev=>{
    if(ev.target.closest('[data-help41]'))return help();
    const b=ev.target.closest('#manual41View button,.help41 button');
    if(!b)return;
    if(b.dataset.guidego&&Object.hasOwn(api().pages(),b.dataset.guidego)){
      if(b.dataset.guidego===api().here()){api().closeModal();return;}
      if(b.dataset.guidego==='model29'&&b.hasAttribute('data-guide-cloud')){
        if(!api().live())return api().toast('请先切换到联网行情，再设置操盘模型');
        return api().navigate('model29',{from:'cloud50'});
      }
      return api().navigate(b.dataset.guidego);
    }
    if(b.hasAttribute('data-guidefull'))return api().navigate('manual41',{chapter:Number(b.dataset.guidefull)});
    if(b.hasAttribute('data-clear41')){view.state().q='';refresh();byId('guideSearch').focus();}
    if(b.hasAttribute('data-chapter'))refresh(Number(b.dataset.chapter));
  });
  async function help(){
    const key=()=>api().here()==='home'&&byId('cockpit35View')?'cockpit35':api().here();
    const k=key(),blocked=()=>document.querySelector('#overlay>*,dialog[open]');
    if(blocked())return;
    try{
      await read();
      if(key()!==k||blocked())return;
      const id=topic(k);
      const actions=`<div class="guide-tools"><button class="primary" data-guidefull="${id}">打开完整手册</button>
        <button class="btn" data-a="close">返回本页</button></div>`;
      api().modal('使用帮助 · '+e(api().pages()[k]||'策略研究'),article(id,'',true)+actions,'help41');
      document.querySelector('.help41 [data-a=close]')?.focus({preventScroll:true});
    }catch(error){api().toast(error.message);}
  }
  RadarUI.events.on('keydown',ev=>{
    if(ev.defaultPrevented||ev.isComposing||!RadarUI?.state())return;
    if(ev.key==='F1'&&!ev.ctrlKey&&!ev.altKey&&!ev.metaKey){
      ev.preventDefault();
      if(!ev.repeat)help();
    }
    if(ev.key==='Enter'&&ev.target.id==='guideSearch'){
      ev.preventDefault();byId('guideToc')?.querySelector('button')?.click();
    }
  });
})();
