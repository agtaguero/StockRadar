(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const pages = {
    home: '市场总览',
    market50: '沪深行情',
    profile50: '个股资料',
    star: '我的自选',
    wallet: '持仓管理',
    review50: '收盘复盘',
    ideas50: '每日推荐',
    cloud50: '云端 AI 操盘',
    replay23: '盲盘训练',
    cockpit35: '交易驾驶舱',
    quality30: '数据质量',
    ai29: 'AI 投研助手',
    review20: '复盘助手',
    market: '行情中心',
    assets25: 'ETF 与北交所',
    mood: '市场情绪',
    cycle27: '情绪周期',
    sector: '板块与资金',
    funds28: '资金流向',
    finance28: '基本面分析',
    history30: '历史档案',
    facts41: '证券沿革',
    events29: '公告与新闻',
    calendar38: '风险日历',
    multi: '多策略选股',
    rules21: '条件选股',
    language29: '自然语言选股',
    formula26: '策略工坊',
    select: '经典选股',
    sweep: '盘后扫描',
    minute18: '盘中异动',
    radar: '监测雷达',
    focus34: '重点监测',
    plan19: '计划与风控',
    account37: '交割单账本',
    profile40: '交易画像',
    stress24: '压力测试',
    paper16: '模拟交易',
    quant47: 'AI 自动交易',
    diary20: '交易日志',
    lab16: '策略回测',
    lab39: '分钟回测',
    joint30: '联合回测',
    replay32: '历史池回测',
    rights33: '分红与送转',
    study22: '信号检验',
    forward36: '推荐跟踪',
    record: '推荐复盘',
    study: '策略研究',
    archive: '信号档案',
    center17: '数据中心',
    schedule31: '自动维护',
    collector41: '后台积累',
    calendar31: '覆盖日历',
    ledger32: '股票池与日线',
    data25: '行情增强',
    tools: '数据管理',
    vault41: '安全与偏好',
    manual41: '用户手册',
    settings: '系统设置'
  };
  const secondaryTitles={model29:'模型设置',tester26:'策略优化与回测',alerts26:'自定义策略提醒',tools51:'找工具',
    coverage52:'历史数据体检',factor53:'多因子策略库',strategy54:'我的策略',lab55:'AI 历史操盘',arena56:'同场对照',
    learn57:'机器学习与组合',challenge59:'实验对照练习',habits59:'交易行为复盘',runtime60:'运行与换机'};
  const extensions={
    ...window.Studio.pages,
    ledger32:{page:'ledger32Page',enter:'enterLedger32',receive:'receiveLedger32',reset:'resetLedger32'},
    replay32:{page:'replay32Page',enter:'enterReplay32',receive:'receiveReplay32',reset:'resetReplay32'},
    schedule31:{page:'schedule31Page',enter:'enterSchedule31',receive:'receiveSchedule31',reset:'resetSchedule31'},
    calendar31:{page:'calendar31Page',enter:'enterCalendar31',receive:'receiveCalendar31',reset:'resetCalendar31'},
    quality30:{page:'quality30Page',enter:'enterQuality30',receive:'receiveQuality30',reset:'resetQuality30'},
    joint30:{page:'joint30Page',enter:'enterJoint30',receive:'receiveJoint30',reset:'resetJoint30'},
    history30:{page:'history30Page',enter:'enterHistory30',receive:'receiveHistory30',reset:'resetHistory30'},
    ai29:{page:'ai29Page',enter:'enterAI29',receive:'receiveAI29',reset:'resetAI29'},
    model29:{page:'model29Page',enter:'enterModel29',receive:'receiveModel29',reset:'resetModel29'},
    funds28:{page:'funds28Page',enter:'enterFunds28',receive:'receiveFunds28',reset:'resetFunds28'},
    finance28:{page:'finance28Page',enter:'enterFinance28',receive:'receiveFinance28',reset:'resetFinance28'},
    language29:{page:'language29Page',enter:'enterLanguage29',receive:'receiveLanguage29',reset:'resetLanguage29'},
    events29:{page:'events29Page',enter:'enterEvents29',receive:'receiveEvents29',reset:'resetEvents29'},
    data25: {page:'data25Page',enter:'enterData25',receive:'receiveData25',reset:'resetData25'},
    assets25: {page:'assets25Page',enter:'enterAssets25',receive:'receiveAssets25',reset:'resetAssets25'},
    formula26: {page:'formula26Page',enter:'enterFormula26',receive:'receiveFormula26',reset:'resetFormula26'},
    tester26: {page:'tester26Page',enter:'enterTester26',receive:'receiveTester26',reset:'resetTester26'},
    alerts26: {page:'alerts26Page',enter:'enterAlerts26',receive:'receiveAlerts26',reset:'resetAlerts26'},
    cycle27: {page:'cycle27Page',enter:'enterCycle27',receive:'receiveCycle27',reset:'resetCycle27'},
    rules21: {page:'rules21Page',enter:'enterRules21',receive:'receiveRules21',reset:'resetRules21'},
    study22: {page:'study22Page',enter:'enterStudy22',receive:'receiveStudy22',reset:'resetStudy22'},
    replay23: {page:'replay23Page',enter:'enterReplay23',receive:'receiveReplay23',reset:'resetReplay23'},
    stress24: {page:'stress24Page',enter:'enterStress24',receive:'receiveStress24',reset:'resetStress24'},
    review20: {page:'review20Page',enter:'enterReview20',receive:'receiveReview20',reset:'resetReview20'},
    validation20:{page:'validation20Page',enter:'enterValidation20',receive:'receiveValidation20',reset:'resetValidation20'},
    diary20:{page:'diary20Page',enter:'enterDiary20',receive:'receiveDiary20',reset:'resetDiary20'}
  };
  const types = {
    above: '股价达到或高于',
    below: '股价达到或低于',
    gain: '涨幅达到',
    loss: '跌幅达到',
    drawdown: '从峰值回撤'
  };
  const groups = ['自选', '重点关注', '等待回调', '等待突破', '黑名单'];
  const styles = ['全部', '短线', '波段'];
  let D, Q, api, stocks, chartCleanup, detailCode, currentDetail, progress = '',
    noticeTimer;
  let page = 'home',
    tabs = {},
    offset = 0,
    sectorFilter = '',
    sort = 'amount',
    ascending = false,
    hideBalance = false;
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
  } [c]));
  // Reuse the same precision rules in tables and in the changing chart readouts.
  const numberFormats = new Map();
  function fixed(n, d = 2) {
    if (n == null) return '—';
    if (!numberFormats.has(d)) numberFormats.set(d, new Intl.NumberFormat('en-US', {
      minimumFractionDigits: d, maximumFractionDigits: d
    }));
    return numberFormats.get(d).format(Number(n));
  }
  const sign = n => (n > 0 ? '+' : '') + fixed(n);
  const pct = n => n == null ? '—' : sign(n) + '%';
  const ratio = q => 100 * (q.price / q.prev - 1);
  const color = n => n > 0 ? 'up' : n < 0 ? 'dn' : 'dim';
  const num = (n, percent = true) => `<span class="num ${color(n)}">${percent?pct(n):sign(n)}</span>`;
  const warn = (s) => `<div class="notice">${s}</div>`;
  const empty = (s, action = '') => `<div class="empty"><div>${s}</div>${action}</div>`;
  const btn = (a, t, cls = 'btn', i = '', v = '') =>
    `<button data-a="${a}" data-v="${esc(v)}" class="${cls}">${i?icon(i,16):''}${t}</button>`;
  const more = (p, label = '查看全部') => btn('nav', label + icon('right', 14), 'more', '', p);
  const top = (title, after = '', ico = '', middle = '') =>
    `<div class="panelTop"><h2>${ico?icon(ico,19):''}${title}</h2>${middle}<div class="grow"></div>${after}</div>`;
  const panel = (body, cls = '') => `<section class="panel ${cls}">${body}</section>`;
  const stats = values =>
    `<div class="stats">${values.map(([title,value])=>`<div class="card"><div class="dim">${title}</div><div class="stat num">${value}</div></div>`).join('')}</div>`;
  const table = (head, rows) =>
    `<div class="tablewrap"><table><thead><tr>${head.map(v=>`<th class="${v.startsWith('~')?'left':''}">${v.replace(/^~/,'')}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`;
  const row = (code, cells, style="") =>
    `<tr data-style="${esc(style)}" ${code?'data-code="'+code+'"':''}>${cells.map(x=>`<td class="${String(x).startsWith('~')?'left':''}">${String(x).replace(/^~/,'')}</td>`).join('')}</tr>`;
  const tab = (key, items = styles) =>
    `<div class="seg">${items.map(t=>btn('tab',esc(t),t===(tabs[key]||items[0])?'on':'','',key+'|'+t)).join('')}</div>`;
  const filter = (key, arr) => arr.filter(s => !tabs[key] || tabs[key] === '全部' || s.style === tabs[key]);
  const named = q =>
    `<div><div class="stockname">${esc(q.name)}</div><span class="stockcode">${q.code}</span></div>`;
  const tag = (s, cls = '') => `<span class="tag ${cls}">${esc(s)}</span>`;
  const strategyTag = s => tag(s.strategy, s.style === '短线' ? '' : 'violet');
  const stateTag = s => tag(s, s === '条件满足' ? 'good' : s === '等待确认' ? 'wait' : s === '风险升高' ? 'bad' : '');
  const score = n => `<span class="score ${n>=90?'top':''}">${n}</span>`;
  let watches=new Map();
  const starred = c => watches.get(c);
  const star = c =>
    `<button class="flag ${starred(c)?'on':''}" data-a="star" data-v="${c}" title="${starred(c)?'从自选移除':'加入自选'}">${icon('star',17,starred(c)?'currentColor':'none')}</button>`;
  const quoteTime = q => q.time || ('日期未知 ' + (q.ticktime || ''));
  const live = () => D.mode === 'live';
  const homeCards=window.makeHomeCards471({
    state:()=>D, stocks:()=>stocks, quote:code=>Q[code], icon, esc,
    alertList, balance, editor, toast, call, update
  });
  const desk=window.makeDesk({state:()=>D,here:()=>page,render,shell,call,update,modal,closeModal,
    navigate,toast,btn,panel,top,stats,warn,empty,row,table,tag,esc,fixed,live});
  const multi = window.makeWorkbench({state:()=>D,here:()=>page,render,navigate,call,toast,modal,
    closeModal,btn,live,esc,empty});
  const lab = window.makeLab16({state:()=>D,here:()=>page,render,navigate,call,toast,btn,live,esc,empty,fixed,pct,icon});
  window.RadarUI={refreshLayout:()=>{allPages41=false;shell();},state:()=>D,here:()=>page,pages:()=>({...pages,...secondaryTitles}),shell,render,navigate,modal,closeModal,esc,fmt:fixed,pct,btn,tag,icon,live,signalInfo,loadArchive:desk.loadArchive,
    star,starred,call,toast,hideBalance:()=>hideBalance,security50,adopt50,loadPicks:multi.loadPicks,loadJournal:multi.loadJournal,loadPaper:lab.loadPaper,resetLab:lab.clear,resetTools:()=>{window.IdeaTape50.detach();window.resetCenter17();window.resetMinute18();window.resetPlan19();for(const ext of Object.values(extensions))window[ext.reset]?.();}};
  const deskPages=['tools','mood','sector','archive'];
  window.RadarUI.quote51=personalQuote;

  function toast(msg) {
    $('toast').textContent = msg;
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => $('toast').textContent = '', 3800);
  }
  let pendingScreen=null,screenProgress='',changingMode=null;
  async function call(op, data = {}) {
    if(changingMode&&op!=='mode')throw Error('正在切换行情库，请稍候');
    // Register before calling Qt because a short task can finish before its acknowledgement.
    const screen=op==='screen21'||op==='screen26';
    if(screen&&pendingScreen)throw Error('正在筛选，请稍候');
    let finish;
    const wait=screen?new Promise(resolve=>{pendingScreen=finish=resolve;}):null;
    let res;
    try{
      const raw=await new Promise(resolve=>api.request(JSON.stringify([op,data]),resolve));
      res=JSON.parse(raw);
      if(screen&&(res.screenPending21||res.screenPending26))res=await wait;
    }finally{
      if(screen&&finish===pendingScreen){pendingScreen=null;screenProgress='';}
    }
    if (res.error) throw Error(res.error);
    if(res.initialFrame50&&(!lastFrame50||lastFrame50.id<res.initialFrame50))
      lastFrame50={id:res.initialFrame50,mode:res.mode,quotes:res.quotes,signals:res.signals,watch:res.watch,positions:res.positions,personal:res.personal50?.quotes};
    if (res.message) toast(res.message);
    return res;
  }

  // Keep only the user's destination. A backup can finish before Qt replies,
  // so listen before sending the first request. No worker ever queues a switch.
  async function switchMode50(mode,transition,hint) {
    const request={mode,frames50:true};
    if(mode!=='live'||live())return call('mode',request);
    const done=new Promise(resolve=>{transition.onBackup=resolve;});
    const first=await call('mode',{...request,waitDemo50:true});
    if(!first.waitingForDemoBackup50)return first;
    clearTimeout(hint);
    const dialog=document.createElement('dialog');
    dialog.id='waitDemo50';
    dialog.className='modal';
    dialog.setAttribute('aria-labelledby','waitDemoHeading50');
    dialog.setAttribute('aria-describedby','waitDemoBody50');
    dialog.innerHTML='<h2 id="waitDemoHeading50">正在备份模拟行情</h2>'+
      '<p id="waitDemoBody50">备份完成后将切换到联网行情。<br>最多等待 10 秒。取消切换不会中断备份。</p>'+
      '<button type="button" class="btn" autofocus>取消切换</button>';
    const cancel=()=>transition.onBackup({cancelled:true});
    dialog.oncancel=e=>{e.preventDefault();cancel();};
    dialog.querySelector('button').onclick=cancel;
    document.body.append(dialog);
    const deadline=Date.now()+10000;
    const expire=setTimeout(()=>transition.onBackup({timeout:true}),10000);
    // Brief writes normally finish before a dialog would become visible.
    const reveal=setTimeout(()=>dialog.showModal(),180);
    const hide=()=>{if(document.hidden)cancel();};
    document.addEventListener('visibilitychange',hide);
    try{
      const result=await done;
      if(result.cancelled||transition!==changingMode||D.mode!=='demo')
        throw Error('已取消切换，仍在模拟行情');
      if(result.timeout||Date.now()>=deadline)
        throw Error('等待备份超时，仍在模拟行情。请在备份完成后重新切换');
      if(!result.daily||result.error)
        throw Error('备份未成功，仍在模拟行情。请在「备份与迁移」检查后重试');
    }finally{
      clearTimeout(reveal);
      clearTimeout(expire);
      document.removeEventListener('visibilitychange',hide);
      dialog.close();
      dialog.remove();
    }
    // Only one new request. Locks, maintenance and all writers are checked again.
    return call('mode',request);
  }

  async function adopt50(code,idea){
    const before=D.mode;
    const result=await call('adopt50',idea?{code,idea}:{code});
    if(D.mode!==before||result.state.mode!==before)return false;
    setData(result.state);
    shell();
    return !!Q[code]&&(idea?result.idea:true);
  }
  async function security50(op,code,idea) {
    if(!/^\d{6}$/.test(code))throw Error('请输入沪深 A 股代码');
    if(op==='rule'&&idea){
      const hint=await adopt50(code,idea);
      if(hint&&page==='ideas50'&&!$('overlay').firstChild)ideaAlert50(Q[code],hint);
      return;
    }
    if((!Q[code]||['detail','position','rule'].includes(op))&&!await adopt50(code))return;
    if(op==='star'&&!starred(code)){
      const res=await call('watch',{code,group:'自选'});
      if(res.mode!==D.mode)return;
      setData(res);
      shell();
      for(const item of document.querySelectorAll('main [data-a=direct50][data-op=star]')){
        if(item.dataset.v===code)item.outerHTML=window.Work50.watch(code);
      }
      if(page==='home')home();
      toast('已加入自选');
      return;
    }
    if(op==='detail')return detail(code);
    if(['star','watch','position','rule'].includes(op))return editor(op==='star'?'watch':op,code);
    navigate(op,op==='ai29'?{code,kind:'stock'}:{code});
  }

  function setData(state) {
    const switched=D?.mode!==state.mode, newRows=D?.quotes!==state.quotes;
    if(switched||D?.opening?.previous!==state.opening?.previous)window.opening461.reset();
    if(switched||D?.watch!==state.watch)watches=new Map(state.watch.map(x=>[x.code,x]));
    D = state;
    if(D.platform && document.body.dataset.platform!==D.platform)document.body.dataset.platform=D.platform;
    if(switched){hideBalance=D.preferences35?.hideBalance===true;delete tabs.homeIdeas;delete tabs.homeHeat;}
    if(switched&&pendingScreen){
      pendingScreen({error:'已切换行情库'});pendingScreen=null;screenProgress='';
    }
    if(switched){Workspace51.reset();portfolio.leave();DeskReturn50.clear();StockInput.close();allPages41=false;desk.clear();multi.clear();lab.clear();window.RadarUI.resetTools();}
    if(switched||newRows){
      Q = Object.fromEntries(D.quotes.map(q => [q.code, q]));
      stocks = D.quotes.filter(q => /^\d{6}$/.test(q.code));
    }
    latestQuoteTime = '';
    for (const q of D.opening?.rows || D.quotes) {
      const stamp = q.time || q.closeTime;
      if (stamp && stamp > latestQuoteTime) latestQuoteTime = stamp;
    }
  }

  const navGroups={home:'我的工作台',cockpit35:'研究与计划',market:'更多行情',multi:'选股与监测',plan19:'账户与模拟',lab16:'策略分析',center17:'数据与维护'};
  const collapsed=new Set();
  let allPages41=false;
  let navMarkup, localMarkup, toolsMarkup, latestQuoteTime, deferredPage,modelOrigin;
  function navParent(k) {
    if(['tools51','coverage52','factor53','strategy54','lab55','arena56','learn57','challenge59','habits59','runtime60'].includes(k))return k;
    if(k==='model29')return modelOrigin||'ai29';
    if(secondaryTitles[k])return 'formula26';
    return k==='validation20'?'lab16':multi.pages[k]?'multi':lab.parent(k);
  }
  function shell() {
    const unread = D.alerts.filter(a => !a.read).length + (D.scheduleAlerts31||0);
    let group;
    const active=navParent(page);
    const side=$('nav'), scroll=side.scrollTop;
    const pref=D.preferences35||{}, hotkey=(pref.finder||'k').toUpperCase();
    const pinned=pref.nav==='pinned',quick=(pinned||pref.nav==='daily')!==allPages41;
    const quickLinks=[...new Set(['home','cockpit35',...(pref.pins||[]),'vault41'])].filter(k=>Object.hasOwn(pages,k)&&k!=='settings'&&k!=='manual41');
    const directory=page==='tools51', config=Workspace51.preferences();
    const switching=`<div class="w50-nav-options" role="group" aria-label="切换导航">
      <button type="button" aria-pressed="${quick&&!directory}" ${quick?'data-a="home"':'data-a="allPages41"'}>${pinned?'常用':'工作台'}</button>
      <button type="button" aria-pressed="${directory}" data-w51="directory">找工具</button>
      <button type="button" aria-pressed="${!quick&&!directory}" ${quick?'data-a="allPages41"':''} title="按原功能名展开全部功能" aria-label="全部功能">${quick?icon('grid',14):'全部功能'}</button></div>`;
    const dailyLinks=Object.keys(pages).slice(0,Object.keys(pages).indexOf('cockpit35'));
    const sections={home:'行情与账户',review50:'复盘与推荐',cloud50:'模拟与训练'};
    side.classList.toggle('w50-personal-nav',quick);
    const favorites=quick&&!pinned&&config.showPins?(pref.pins||[]).filter(k=>!dailyLinks.includes(k)&&Object.hasOwn(window.RadarUI.pages(),k)):[];
    const pins=favorites.length?`<section class="s51-favs"><div class="w50-nav-label">我的常用<button data-a="finder35" title="管理常用">＋</button></div>${favorites.map(k=>`<button data-w51="favorite" data-id="${k}" class="${page===k?'on':''}">${icon('star',16)}${esc(pages[k]||secondaryTitles[k])}</button>`).join('')}</section>`:'';
    const markup=switching+(quick?(pinned?quickLinks:dailyLinks):Object.keys(pages).slice(0, -1).filter(k=>k!=='manual41')).map(k => {
      const label=!quick&&navGroups[k];
      if(label) group=k;
      const header=label?`<button data-a="navGroup" data-v="group-${k}" aria-expanded="${!collapsed.has(group)}" class="nav-heading">${label}${icon('down',13)}</button>`:'';
      if(!quick&&collapsed.has(group))return header;
      const section=quick&&!pinned&&sections[k]?`<div class="w50-nav-label">${sections[k]}</div>`:'';
      const badge = k === 'star' ? D.watch.length : k === 'radar' ? D.rules.filter(r => r.enabled).length + D.subscriptions.filter(r=>r.enabled).length+D.multiWatch.filter(r=>r.enabled&&r.state!=='黑名单暂停').length :
      k==='schedule31'?D.scheduleAlerts31:0;
      return section + header + btn('nav', icon(k==='sweep'?'activity':k==='multi'?'spark':k, 19) + pages[k] + (badge ?
        `<small>${badge}</small>` : ''), k===active ? 'on' : '', '', k);
    }).join('')+pins;
    if(navMarkup!==markup){
      navMarkup=markup;
      side.innerHTML=markup;
      side.scrollTop=scroll;
    }
    const local = '<button data-a="finder35" title="查找功能和固定常用入口">'+icon('search',18)+'查找功能'+(hotkey!=='OFF'?'<kbd>⌃'+esc(hotkey)+'</kbd>':'')+'</button>'+btn('nav',icon('manual41',18)+'用户手册<kbd>F1</kbd>',page==='manual41'?'on':'','','manual41')+btn('nav', icon('settings', 19) + '系统设置', page === 'settings' ? 'on' : '', '',
        'settings') +
      '<button id="openUpdate46" data-update46="open" title="软件更新"><span>检查更新</span><span>v6.0.6</span></button>';
    if (local!==localMarkup) {
      $('local').innerHTML = localMarkup = local;
      window.updates46.sidebar();
    }
    document.body.classList.toggle('compact35',!!D.preferences35?.compact);
    const heading=modelOrigin==='cloud50'?'操盘模型设置':pages[page]||secondaryTitles[page]||multi.pages[page]||lab.pages[page]||'样本外验证';
    const related=Workspace51.context[page];
    Workspace51.update($('title'),related?`<button class="s51-related" data-w51="related" data-id="${page}" title="${esc(related.desc)}" aria-label="${esc(heading)}的相关工具">${esc(heading)}${icon('down',15)}</button>`:esc(heading));
    Workspace51.refreshPins();
    window.Guide51.sync();
    const isolated=page==='paper16'||['replay23','challenge59'].includes(page);
    $('shell').classList.toggle('paper16-shell',isolated);
    $('query').disabled=isolated;
    const stamp = live() ? D.time : D.quotes[0].time;
    $('date').textContent = stamp.slice(0, 10).replace('-', ' 年 ').replace('-', ' 月 ') + ' 日  周' + '日一二三四五六' [
      new Date(stamp.slice(0, 10) + 'T12:00:00').getDay()
    ];
    if(page==='cloud50'&&!live()) $('date').textContent='演示库 · 不调用云端模型';
    if(page==='paper16') $('date').textContent=lab.paperStamp();
    if(['replay23','challenge59'].includes(page)) $('date').textContent='独立训练账户 · 按训练进度显示行情';
    const deskSettings=['home','settings','market50','profile50','star','wallet','review50','ideas50','cloud50'].includes(page)?btn('dailySettings50','日常设置','w50-settings','settings'):'';
    const customize=page==='home'?`<button data-w51="custom" class="s51-custom" title="定制工作台" aria-label="定制工作台">${icon('grid',15)}<span>定制工作台</span></button>`:'';
    const tools = customize+deskSettings+btn('mode', '<i class="dot"></i>' + (live() ? '联网行情' : '模拟行情') + icon('down', 13),
        'mode ' + (live() ? 'real' : '')) +
      `<button title="刷新行情" data-a="refresh" class="tool ${D.jobs.length?'spin':''}">${icon('refresh',19)}</button>
    <button title="提醒中心" data-a="inbox" class="tool">${icon('bell',21)}${unread?'<i class="unread"></i>':''}</button>`;
    if(tools!==toolsMarkup) $('tools').innerHTML = toolsMarkup = tools;
    footer();
  }

  const timelyLabels=new Set(['模拟收盘','盘中','午间快照','收盘快照','上次收盘']);
  function personalStatus(){
    const wallet=page==='wallet',items=wallet?D.positions:D.watch,book=D.personal50;
    if(!book||book.mode!==D.mode)return;
    if(!items.length)return {label:wallet?'尚未录入持仓':'尚未添加自选',empty:true,hint:'可以按名称或代码查找股票'};
    // Reuse the row's quality label or the actual valuation decision. Workbench
    // updates can be newer than the local quotes used for monitoring rules.
    let first='',last='',count=0,period='';
    for(const {code} of items){
      const local=Q[code];
      if(!local)continue;
      const q=book.quotes?.[code]||local;
      if(wallet?book.positions?.[code]?.value==null:
        !timelyLabels.has(q.quality)||q.priceConflict||q.adjusted||q.suspended)continue;
      if(!q.time||q.time.slice(0,10)!==book.day)continue;
      count++;
      if(!first||q.time<first)first=q.time;
      if(!last||q.time>last)last=q.time;
      period=period&&period!==q.quality?'报价':q.quality;
    }
    const missing=items.length-count;
    const label=wallet?'持仓 · 已估值':count?'自选 · '+period:'自选 · 可用报价';
    const range=first===last?first:first+'–'+last.slice(11);
    const hint=missing?missing+' 只'+(wallet?'未估值，见持仓明细':'待补行情或核对报价时间'):
      D.opening?'按上次收盘统计，盘前参考价另列':'按全部'+(wallet?'持仓':'自选')+'统计，不受筛选影响';
    return {label:`${label} ${count}/${items.length} 只`,range,hint,missing};
  }

  // Shown on every page. A wrong clock also affects pages that hide quote times.
  function footer() {
    paintFooter();
    const clock=live()&&D.clock606;
    if(clock?.label)$('footer').insertAdjacentHTML('afterbegin',
      `<button type="button" class="link gold" id="clock606" data-a="clock606" title="${esc(clock.text)}">${icon('clock',14)} ${esc(clock.label)}</button>`);
  }

  function paintFooter() {
    const info=D.workBadge50,scope=info?.scope;
    if(live()&&(['market50','ideas50','review50','profile50'].includes(page)||page==='home'&&scope?.count&&!stocks.length&&!D.opening)){
      const report=['ideas50','review50'].includes(page), profile=page==='profile50';
      const label=report?'收盘研究':profile?'个股资料':scope?.count?'沪深快照':'本地行情';
      const detail=report?(info?.close?.n?'最新复盘 '+info.close.day+' · 页内可选日期与版本':'以已确认的收盘数据为准'):
        profile?'各项资料以所列日期和来源为准':scope?.count?
        `${scope.quality} · ${fixed(scope.count,0)} 只 · 报价截至 ${scope.last}`:'按需更新全市场，报价可能有延迟';
      $('footer').innerHTML=`<span class="flex smallGap ${!report&&!profile&&scope?.quality==='已过期'?'gold':'blue'}"><i class="dot"></i>${esc(label)}</span><span class="grow">${esc(detail)}</span><span>北京时间</span><span>${icon('database',13)} 本地存储</span>`;
      return;
    }
    if(page==='quant47'||page==='cloud50'){
      $('footer').innerHTML='<span class="flex smallGap blue"><i class="dot"></i>'+ (live()?'联网模拟':'合成演示')+'</span><span class="grow">独立虚拟账本 · 北京时间 · 不连接券商</span><span>'+icon('database',13)+' 本地存储</span>';
      return;
    }
    if(['replay23','challenge59'].includes(page)){
      $('footer').innerHTML=`<span class="flex smallGap blue"><i class="dot"></i>历史回放</span><span class="grow">按已收盘日线练习 · 训练记录与持仓、模拟账户分开保存</span><span>${icon('database',13)} 本地存储</span>`;
      return;
    }
    const personal=live()&&(page==='star'||page==='wallet')&&personalStatus();
    const local=live()&&page==='home'&&!D.opening;
    const stamp=latestQuoteTime;
    const delayed=personal?!!personal.missing:!stamp||
      Date.parse(D.time.replace(' ', 'T'))-Date.parse(stamp.replace(' ', 'T'))>120000;
    const status=personal?.label||D.opening?.label||(live()?D.phase+(D.stale?' · '+(local?'本地 ':'')+D.stale+' 只过期或无日期':''):'离线演示');
    const when=personal?.empty?'':personal?(personal.range?'报价 '+personal.range+' CST':'暂无可用报价'):
      page==='paper16'?'按账户日期结算 · 仅模拟资金':
      (D.opening?'盘前数据　':local?'本地报价　':'最新报价　')+(stamp||'—')+' CST';
    const hint=personal?.hint||(!live()?'模拟数据仅供体验':D.opening&&stamp?'盘前数据仅供参考':
      local&&stamp?'自选与持仓的报价时间见明细':stamp?'行情源可能延迟，请核对报价时间':'等待数据');
    const running=D.jobs.includes('replay32')?'正在逐日核对历史池和日线':D.jobs.includes('refresh30')?'正在更新关注数据':D.jobs.includes('calendar31')?'正在统计历史覆盖':D.jobs.includes('joint30')?'正在核对联合回测数据':D.jobs.includes('buildResearch29')?'正在核对报告依据':D.jobs.includes('generateAI29')?'正在等待模型解读':D.jobs.includes('tester26')?'策略工坊 · 回测计算中':D.jobs.includes('maintain25')?'行情增强 · 正在维护本地数据':D.jobs.some(k=>k==='screen21'||k==='screen26')?(screenProgress||'正在计算选股条件…'):D.jobs.includes('study22')?'正在检验历史信号，可在信号检验查看进度':D.jobs.includes('validation20')?'样本外验证中，可在策略回测查看进度':D.jobs.includes('history17')?'日线更新中，可在数据中心查看进度或暂停':D.jobs.includes('backtest16')?'正在回测，可在策略回测页查看进度':D.jobs.includes('rank15')?'正在计算多策略信号…':D.jobs.includes('sweep')?D.scan.stage+'  '+(D.scan.done||0)+' / '+(D.scan.total||'…'):'';
    const detail=esc(running||progress||D.status||hint);
    $('footer').innerHTML =
      `<span class="flex smallGap ${live()&&delayed?'gold':'blue'}"><i class="dot"></i>${esc(status)}</span>
   <span>${esc(when)}</span><span class="grow" title="${detail}">${detail}</span>
   ${D.jobs.includes('sweep')?btn('nav','扫描进度','link','','sweep'):D.jobs.some(k=>['refresh','tick','scan','market','detail'].includes(k))?btn('stop','停止更新','link'):''}<span class="flex smallGap">${icon('database',13)} 本地存储</span><span>监测规则　${D.rules.filter(r=>r.enabled).length+D.subscriptions.filter(r=>r.enabled).length+D.multiWatch.filter(r=>r.enabled&&r.state!=='黑名单暂停').length}</span>`;
  }

  function refreshMarket() {
    // Keep the latest snapshot for forms, coalescing covered page paints.
    if ($('overlay').querySelector('form[data-form]')) {
      deferredPage = page;
      footer();
    } else render();
  }

  function render() {
    deferredPage = null;
    shell();
    if (page==='home') return home();
    if (page==='tools51')return Workspace51.directory();
    if (page==='star'||page==='wallet')return portfolio.paint(page);
    $('main').innerHTML =
      `<div class="stack">${extensions[page]?window[extensions[page].page]():page==='plan19'?window.plan19Page():page==='minute18'?window.minute18Page(D):page==='center17'?window.center17Page():lab.pages[page]?lab.view(page):multi.pages[page]?multi.view(page):deskPages.includes(page)?desk.view(page):({market,select,sweep,radar,study,record,settings})[page]()}</div>`;
  }

  function navigate(k,params={},mark=null) {
    if(changingMode)return;
    if(k==='tools51')allPages41=D.preferences35?.nav==='all';
    const back=DeskReturn50.visit(page,k,D.mode,mark);
    extensions[page]?.leave?.();
    if (page === 'minute18') window.leaveMinute18();
    if (['profile50','market50'].includes(page)&&page!==k) window.Work50.leave();
    if (page === 'ideas50') window.IdeaTape50.detach();
    if (page === 'replay23') window.leaveReplay23();
    closeModal();
    clearTimeout(noticeTimer);
    $('toast').textContent='';
    if((page==='star'||page==='wallet')&&page!==k)portfolio.leave();
    modelOrigin=k==='model29'&&params?.from==='cloud50'?'cloud50':null;
    page = k;
    let group;
    for(const key in pages){
      if(navGroups[key])group=key;
      if(key===navParent(page)){collapsed.delete(group);break;}
    }
    offset = 0;
    if (k !== 'market') sectorFilter = '';
    extensions[k]?.willEnter?.(params);
    render();
    $('main').scrollTop = 0;
    $('nav').querySelector('[data-a=nav].on')?.scrollIntoView({block:'nearest'});
    $('popup').replaceChildren();
    desk.enter(k);
    multi.enter(k);
    lab.enter(k);
    const enter=extensions[k]&&window[extensions[k].enter];
    const entered=enter&&(back?enter(params,true):enter(params));
    if(back)DeskReturn50.finish(back,entered,portfolio).catch(()=>toast('未能恢复列表位置'));
    if(k==='plan19')window.enterPlan19(params);
    if(k==='minute18')window.enterMinute18(params);
    if(k==='center17')window.enterCenter17();
  }

  function spark(q) {
    const vals = q.line;
    if (vals.length < 2) return '';
    const hi = Math.max(...vals),
      lo = Math.min(...vals);
    const points = vals.map((p, i) =>
      `${(i*160/(vals.length-1)).toFixed(1)},${(60-53*(p-lo)/(hi-lo||1)).toFixed(2)}`).join(' ');
    const col = ratio(q) >= 0 ? '#ff5867' : '#20cd9e';
    return `<svg class="spark" viewBox="0 0 160 74" preserveAspectRatio="none">
    <defs><linearGradient id="grad${q.code}" x1="0" x2="0" y1="0" y2="1"><stop stop-color="${col}" stop-opacity=".30"/><stop offset="1" stop-color="${col}" stop-opacity="0"/></linearGradient></defs>
    <path d="M0,74 L${points} L160,74 Z" fill="url(#grad${q.code})"/>
    <polyline points="${points}" stroke="${col}" stroke-width="1.55" vector-effect="non-scaling-stroke" fill="none" stroke-linejoin="round"/></svg>`;
  }

  function indices() {
    if (!D.indices.length) return '';
    return `<section class="indices">${D.indices.map(q=>`<button class="card" data-code="${q.code}" title="${q.period} · ${esc(quoteTime(q))}">
  <div class="indexTitle">${esc(q.name)} ${icon('right',14)}</div>
  <div class="${color(ratio(q))}"><div class="indexPrice">${fixed(q.price)}</div>
  <div class="delta num"><span>${sign(q.price-q.prev)}</span><span>${pct(ratio(q))}</span></div></div>${spark(q)}</button>`).join('')}</section>`;
  }

  const scoreProgress=({remaining,total,issue})=>issue||`正在核对经典评分 · ${fixed(total-remaining,0)} / ${fixed(total,0)} 只`;
  function pickTable(list, mini = false) {
    if(D.scoreStatus)return `<div class="sr-empty" role="status"><span data-ratings50>${esc(scoreProgress(D.scoreStatus))}</span><small>完成后显示完整排名，可先查看行情和每日推荐。</small></div>`;
    if (!list.length) return empty(live()&&D.stale?'暂无符合时效与策略要求的样本':'本期暂无符合筛选条件的股票', btn('nav', '查看筛选配置', 'link', '', 'settings'));
    return table(['股票名称', '最新价', '涨跌幅', '策略类型', '评分', ...(mini ? [] : ['风险']), '当前状态', '自选'], list.map((s,
    i) => {
      const q = Q[s.code];
      return row(s.code, [
        `<div class="flex">${mini?`<span class="rank">${String(i+1).padStart(2,'0')}</span>`:''}${named(q)}</div>`,
        `<span class="num">${fixed(q.price)}</span>`, num(ratio(q)), strategyTag(s), score(s.score),
        ...(mini ? [] : [s.risk]), stateTag(s.status), star(s.code)
      ],s.style);
    }));
  }

  function alertList(rows, start) {
    const items = rows.slice(start, start+5);
    if (!items.length) return empty('还没有触发记录，输入股票可设置监测');
    return `<div class="dynamic">${items.map(a=>{
   const q=Q[a.code]||{name:a.code}, msg=a.message.split(' · ').at(-1),fall=/跌幅|低于|回撤/.test(msg), percent=msg.includes('%');
   return `<button data-code="${a.code}" class="alert" title="${esc(a.message)}">
   <span class="badge ${percent?'pulse':fall?'fall':''}">${icon(percent?'activity':fall?'drop':'up',18)}</span>
   <div class="info"><div class="line"><span class="stockname">${esc(q.name)}</span><span class="num">${a.time.slice(11,16)}</span></div>
   <small>${esc(msg.split('，')[0])}</small></div></button>`;
 }).join('')}</div>`;
  }

  function sectors() {
    const groups = new Map();
    for (const q of stocks.filter(validSample)) {
      const name = q.sector || (q.code.startsWith('68') ? '科创板' : q.code.startsWith('30') ? '创业板' : q.code
        .startsWith('6') ? '沪市主板' : '深市主板');
      if (!groups.has(name)) groups.set(name, []);
      groups.get(name).push(q);
    }
    return [...groups.entries()].map(([name, list]) => ({
      name,
      list,
      change: list.reduce((a, q) => a + ratio(q), 0) / list.length
    })).sort((a, b) => b.change - a.change);
  }

  function heat() {
    const items = sectors().slice(0, 12);
    if (!items.length) return empty('暂无行情，获取股票数据后查看分组表现');
    return `<div class="heat ${items.length===12?'full':items.length<=4?'compact':''}">${items.map((s,i)=>{
  const r=Math.min(1,Math.abs(s.change)/4);
  return `<button class="tile ${i<2&&[10,12].includes(items.length)?'big':''}" data-a="sector" data-v="${esc(s.name)}"
   style="background:hsl(${s.change>=0?353:164},${48+r*14}%,${s.change>=0?28+r*20:23+r*14}%)">
   ${esc(s.name)}<span class="num">${pct(s.change)}</span></button>`;
 }).join('')}</div>`;
  }
  const palette = ['#548cff', '#43c7c6', '#997bff', '#ffb456', '#ea7799', '#7299c3'];

  function personalQuote(code){
    const custom=D.personal50?.quotes?.[code];
    return custom&&Q[code]?{...Q[code],...custom}:Q[code];
  }

  function holdings(positions = D.positions) {
    const book=D.personal50||{};
    const items=positions.map(p=>{
      const a=book.positions?.[p.code];
      return {...p,q:personalQuote(p.code),mv:a?.value,gain:a?.floating,today:a?.dayPnl,status:a?.status||''};
    }).sort((a,b)=>(b.mv||0)-(a.mv||0));
    const list=items.filter(p=>p.mv>0);
    const sum=(rows,k)=>rows.length?rows.reduce((n,p)=>n+Math.round(p[k]*100),0)/100:null;
    const marked=list.filter(p=>p.gain!=null),daily=list.filter(p=>p.today!=null);
    const basis=marked.reduce((v,p)=>v+p.qty*p.cost,0);
    return {
      items,list,day:book.day||'',basis,
      mv:sum(list,'mv'),gain:sum(marked,'gain'),today:sum(daily,'today'),
      gainCount:marked.length,dayCount:daily.length
    };
  }

  function balance(positions, filtered) {
    const {items,list,mv,gain,today,day,dayCount,gainCount}=holdings(positions);
    if (!positions.length) return empty('输入股票可录入手工持仓，查看市值和浮动盈亏');
    if (!list.length) return empty(positions.length+' 只持仓待补行情或核对时间，暂不估值',btn('nav','查看持仓','link','','wallet'));
    const pending=positions.length-list.length,missing=items.filter(p=>!p.q).length;
    const visible=value=>hideBalance?'••••':num(value,false);
    const hide=`<button class="dim" data-a="hide" aria-label="${hideBalance?'显示金额':'隐藏金额'}">${icon(hideBalance?'eyeoff':'eye',15)}</button>`;
    const mix=hideBalance?'':`<div class="scalebar">${list.map((p,i)=>`<i style="width:${p.mv/mv*100}%;background:${palette[i%6]}"></i>`).join('')}</div>
      <div class="legend">${list.slice(0,4).map((p,i)=>`<span><i class="dot" style="color:${palette[i%6]}"></i>${esc(p.q.name)}</span>`).join('')}</div>`;
    const coverage=`${esc(day.slice(5))} · 已估值 ${list.length} 只 · 当日可比 ${dayCount} 只`+
      (missing?` · 另有 ${missing} 只待补行情`:'')+(pending>missing?` · ${pending-missing} 只待核价`:'');
    return `<div class="balance"><div class="flex smallGap"><small>${filtered?'匹配持仓市值':'持仓市值'}（元）</small>${hide}</div>
      <div class="value num">${hideBalance?'••••••':fixed(mv)}</div>
      <div class="split"><div><small>当日参考盈亏</small><h3>${visible(today)}</h3></div><div><small>累计浮盈亏${gainCount<list.length?' · 部分':''}</small><h3>${visible(gain)}</h3></div></div>
      <small class="${pending||dayCount<list.length?'gold':'dim'}">${coverage}</small>${mix}</div>`;
  }

  function validSample(q) {
    return !['已过期','日期未知'].includes(q.quality) && q.volume>0 && q.price>0 && q.prev>0;
  }
  function breadth(scope) {
    const list=scope?[]:stocks.filter(validSample), n=scope?.count||list.length;
    const up=scope?scope.up:list.filter(q=>q.price>q.prev).length;
    const down=scope?scope.down:list.filter(q=>q.price<q.prev).length;
    const flat=n-up-down, c=D.calendar;
    return panel(`<div class="srMarketBar"><strong>${scope?'沪深快照':'样本涨跌'}</strong>
        ${n?`<span class="up">涨 ${up}</span><div class="srMeter">${[up,flat,down].map((count,i)=>count?`<i style="flex:${count};background:var(--${['red','muted','green'][i]})"></i>`:'').join('')}</div>
          <span class="dim">平 ${flat}</span><span class="dn">跌 ${down}</span>`:'<div class="grow dim">暂无有效样本</div>'}
        ${scope?tag(scope.quality+' · '+scope.last.slice(5,16),scope.quality==='已过期'?'wait':''):live()?tag(c.label,c.session?'good':'wait')+`<small class="srNext">下个交易日 ${c.next}${c.nextVerified?'':'（推算）'}</small>`:tag('模拟样本','wait')}
        ${scope?more('market50','查看行情'):more('mood','市场情绪')}${more('review50','收盘复盘')}</div>`);
  }
  function homeIndices(scope){
    if(!scope?.indices?.length||D.indices.length&&D.indices.some(q=>q.time>=scope.last))return indices();
    return `<section class="indices">${scope.indices.map(q=>`<div class="card" title="${esc(q.source+' · '+q.time)}">
      <div class="indexTitle">${esc(q.name)} <small>${esc(q.time.slice(11,16))}</small></div>
      <div class="${color(ratio(q))}"><div class="indexPrice">${fixed(q.price)}</div>
      <div class="delta num"><span>${sign(q.price-q.prev)}</span><span>${pct(ratio(q))}</span></div></div></div>`).join('')}</section>`;
  }

  function homeIdeas(r){
    const kinds={short:'短线',swing:'波段',long:'长线'};
    const rows=Object.entries(kinds).map(([kind,title])=>{
      const p=r.leaders[kind]?.[0];
      const open=btn('homeIdea50',tag(title,kind==='swing'?'violet':kind==='long'?'good':''),'w50-kind','',kind);
      if(!p)return `<div class="w50-idea">${open}<span class="dim">暂无达标候选</span><div class="grow"></div>${btn('homeIdea50','核对数据','link','',kind)}</div>`;
      return `<div class="w50-idea">${open}${window.Work50.name(p)}
        <button data-a="homeIdea50" data-v="${kind}" class="w50-reason" title="${esc(p.risk)}">
          <b>${esc(p.points.slice(0,2).join(' · '))}</b><small>${esc(p.watch)}</small></button>
        <div class="w50-close"><b>${fixed(p.price)}</b>${num(p.change)}</div>${window.Work50.watch(p.code)}</div>`;
    }).join('');
    return top('每日推荐',btn('homeSwitch50','经典精选','more','','classic')+more('ideas50'),'ideas50',tag(r.day+' 收盘'))+
      `<div class="w50 w50-home-leads">${rows}<small>各周期展示 1 只。点选依据查看同组候选与风险，价格取当日收盘。</small></div>`;
  }

  function homeFollow(scope){
    const term=$('s51watch')?.value.trim().toLowerCase()||'';
    const list=D.watch.filter(w=>w.group!=='黑名单'&&(!term||w.code.includes(term)||Q[w.code]?.name?.toLowerCase().includes(term)));
    const liquid=!term&&!list.length&&scope?.liquid?.length;
    const data=liquid?scope.liquid:list.slice(0,7).map(w=>({...D.watchLines51?.[w.code],...(personalQuote(w.code)||D.workBadge50?.unpriced?.[w.code]||{code:w.code,name:'待补行情'})}));
    const title=liquid?'成交活跃':'我的自选';
    const tools=(stocks.length?btn('homeSwitch50','板块热度','more','','heat'):'')+
      btn('watch','添加自选','more','add')+more('star',liquid?'我的自选':'查看全部');
    const info=liquid?tag('快照 · '+scope.last.slice(5,16)):tag(list.length+' 只');
    return top(liquid?title:'',tools,liquid?'market50':'',info)+(!data.length?empty(term?'没有匹配的自选股票。':'加入自选后，可在这里看价格与涨跌。',btn('nav','浏览沪深行情','link','','market50')):
      table(['名称','最新价','涨跌幅',liquid?'成交额':'报价时点','操作'],data.map(q=>row(Q[q.code]?q.code:'',[
        window.Work50.name(q),fixed(q.price),q.price&&q.prev?num(ratio(q)):'—',liquid?fixed(q.amount/1e8)+' 亿':q.time?
          `<div class="s51-spark" title="${esc(q.period||'历史样本')}">${q.line?.length>1?spark(q):''}${clockLabel(q)}</div>`:'—',
        liquid?window.Work50.watch(q.code):btn('profile50','资料','link','',q.code)+(q.price?'　'+btn('rule','监测','link','',q.code):'　'+btn('watch','编辑','link','',q.code))
      ]))));
  }

  function home() {
    const experiment=live()&&D.quantBadge47?'<div class="line">'+btn('nav','AI 自动交易 · '+esc(D.quantBadge47),'link','quant47','quant47')+'<small>独立模拟账户</small></div>':'';
    const calendarHint=experiment+(live()&&D.calendar.notice?'<div class="line"><small>'+esc(D.calendar.notice)+'</small>'+more('center17','交易日历')+'</div>':'');
    // Keep the search fields and drafts mounted across market snapshots.
    if (!$('home471') || $('home471').dataset.mode !== D.mode) {
      const card = (op,title,right,ico) => `<section class="panel home-card" data-home-card="${op}">
        ${top(title,btn(op,op==='rule'?'添加监测':'添加持仓','more home-add','add')+right,ico)}
        ${homeCards.field(op)}</section>`;
      $('main').innerHTML=Workspace51.homeShell(D.mode,
        card('rule','',btn('inbox','查看全部'+icon('right',14),'more'),'radar'),
        card('position','',more('wallet','持仓详情'),'wallet'));
      $('s51watch').oninput=ev=>{
        if(ev.isComposing)return;
        tabs.homeHeat='watch';
        $('homeHeat471').innerHTML=homeFollow(D.workBadge50?.scope);
      };
    }
    const scope=D.workBadge50?.scope;
    const hasWide=live()&&scope?.count>0;
    const wide=hasWide&&(scope.quality!=='已过期'||!stocks.some(validSample))?scope:null;
    const recommendation=D.workBadge50?.close;
    const unloaded=live()&&!stocks.length&&!hasWide&&!recommendation?.n;
    const firstVisit=unloaded&&D.opening&&!D.opening.rows.some(r=>r.close||r.prev||r.halt||r.matched||r.indicative);
    const opening=window.opening461.panel(firstVisit);
    $('home471').classList.toggle('home-unloaded',unloaded);
    if (unloaded) {
      const notice=D.calendar.session ? esc(D.phase)+' · 点击「获取行情」同步报价和日线。'
        : esc(D.calendar.label)+'　·　下个交易日 '+esc(D.calendar.next)+(D.calendar.nextVerified?'':'（推算）')+'。休市期间可手动刷新，查看上次收盘数据。';
      $('homeIntro471').innerHTML=opening ? opening+calendarHint+(firstVisit?window.DeskPrefs50.empty():'')
        : calendarHint+warn(notice)+window.DeskPrefs50.empty();
      $('s51indices').replaceChildren();
      $('homePicks471').innerHTML=empty('获取上次收盘数据后可生成每日推荐。',more('ideas50','打开每日推荐'));
      $('homeHeat471').innerHTML=homeFollow(null);
    } else {
      const intro=live()||D.preferences35?.guide41?'':panel(
        '<div><h3>先试一次看盘与复盘</h3><small>当前是合成行情。切换联网后，可以按交易日自动复盘，或开设独立的云端模拟账户。</small></div>'+
        btn('startGuide41','快速上手','primary','manual41')+btn('switchLive50','切换联网','btn','database','live')+btn('dismissGuide41','不再显示','link'),'welcome41');
      $('homeIntro471').innerHTML=opening+intro+calendarHint+closeNotice();
      $('s51indices').innerHTML=homeIndices(wide)+breadth(wide);
      const daily=recommendation?.n&&(tabs.homeIdeas?tabs.homeIdeas==='daily':live());
      $('homePicks471').innerHTML=daily?homeIdeas(recommendation):
        top('经典精选',(recommendation?.n?btn('homeSwitch50','每日推荐','more','','daily'):'')+more('multi','多策略选股'),'spark',tab('home'))+
        pickTable(filter('home',D.picks).slice(0,5),true);
      const showWatch=tabs.homeHeat!=='heat';
      $('homeHeat471').innerHTML=showWatch||!stocks.length?homeFollow(wide):
        top('板块热度',btn('homeSwitch50','我的自选','more','','watch')+more('sector'),'grid')+heat();
    }
    window.Work50.refreshHome(D);
    homeCards.refresh();
    Workspace51.focus();
    Workspace51.arrange();
  }

  function noData() {
    return panel(empty(D.jobs.some(k=>['tick','market','refresh','scan'].includes(k)) ? '正在获取沪深行情…' : esc(D.status || '联网库中还没有报价'),
      `<div class="btns">${btn('refresh','获取行情','primary','refresh')}${live()?btn('nav','检查行情源','btn','activity','center17')+btn('lastCloseHelp41','上次收盘帮助','btn','manual41'):''}${btn('import','导入日线 CSV') + btn('switch','返回演示','btn','','demo')}</div>`
      ));
  }


  function pagination(n) {
    return `<div class="line pagination"><small>共 ${n} 条　当前第 ${Math.floor(offset/50)+1} / ${Math.max(1,Math.ceil(n/50))} 页</small><div class="flex">
 <button data-a="prev" class="btn" ${!offset?'disabled':''}>上一页</button><button data-a="next" class="btn" ${n<=offset+50?'disabled':''}>下一页</button></div></div>`;
  }

  function market() {
    const opening=window.opening461.panel();
    if (opening&&!stocks.length) return opening;
    const list = sectorFilter ? (sectors().find(s => s.name === sectorFilter)?.list || []) : [...stocks];
    const get = q => sort === 'change' ? ratio(q) : q[sort];
    list.sort((a, b) => (ascending ? 1 : -1) * (get(a) - get(b)));
    const sortBtn = (key, label) => btn('sort', label + (sort === key ? (ascending ? ' ↑' : ' ↓') : ''), '', '',
      key);
    return opening+indices() +
      `<div class="toolbar"><h2>${sectorFilter?esc(sectorFilter):'沪深股票'}</h2>
 ${sectorFilter?btn('sector','清除板块筛选','link','close',''):''}
 <span class="dim">共 ${list.length} 只</span><div class="grow"></div>
 ${live()?btn('nav','盘后扫描','btn','activity','sweep')+btn('market','下载沪深列表','btn','save')+btn('scan','扫描成交活跃股','primary','select'):btn('mode','切换数据源','btn','database')}</div>` +
      (live() ? warn('快速扫描使用最近 5 分钟内下载的列表，按关注优先和成交额排序，最多 60 只。无日期报价仅供浏览。全量任务见「盘后扫描」。') : '') +
      (list.length ? panel(table(['股票名称', '板块', sortBtn('price', '最新价'), sortBtn('change', '涨跌幅'), '最高', '最低',
        sortBtn('amount', '成交额（亿）'), '报价时间', '自选'
      ], list.slice(offset, offset + 50).map(q =>
        row(q.code, [named(q), esc(q.sector || '—'), fixed(q.price), num(ratio(q)), fixed(q.high), fixed(q
          .low), q.amount ? fixed(q.amount / 1e8) : '—', clockLabel(q), star(q
          .code)]))) + pagination(list.length)) : noData());
  }

  function select() {
    const isAll = tabs.scope === '评分列表',
      base = isAll ? [...D.signals].sort((a, b) => b.score - a.score) : D.picks;
    const list = filter('select', base);
    offset=Math.min(offset,Math.max(0,Math.floor((list.length-1)/50)*50));
    return `<div class="toolbar">${tab('scope',['策略精选','评分列表'])}${tab('select')}<div class="grow"></div>${btn('nav','盘后全市场扫描','btn','activity','sweep')+btn('nav','筛选配置','btn','settings','settings') + (live()?btn('scan','扫描成交活跃股','primary','select'):'')}</div>` +
      stats([
        ['精选数量', D.scoreStatus?'—':D.picks.length],
        ['条件满足', D.scoreStatus?'—':D.picks.filter(s => s.status === '条件满足').length],
        ['已评分股票', D.scoreStatus?'计算中':new Set(D.signals.map(s => s.code)).size],
        ['入选门槛', D.config.minScore + ' 分']
      ]) +
      warn(`本地样本 · ${D.phase} ${esc(D.latest||'')}。仅从已载入且时效合格的股票中筛选，每种风格最多 5 只。完整扫描结果见「盘后扫描」。`) +
      panel(top(isAll ? '全部评分' : '策略精选',
        `<small>共 ${list.length} 条 · 已载入 ${stocks.length} 只，日线不足 60 根等情况不参与评分</small>`) + pickTable(list.slice(
        offset, offset + 50)) + (list.length > 50 ? pagination(list.length) : ''));
  }


  function clockLabel(q){
    const stale=!timelyLabels.has(q.quality);
    return `<div class="stamp ${stale?'gold':'dim'}" title="${esc(quoteTime(q))} · ${esc(q.source||'来源待核对')}">${esc(q.quality)}　${esc(q.time?.slice(5)||q.ticktime||'—')}</div>`;
  }

  function closeNotice(){
    const c=D.closing;
    if(!live()||!c?.day||c.day!==D.time.slice(0,10)||c.complete||D.jobs.includes('refresh')||!c.missing.length)return '';
    return `<div class="notice line"><div>收盘更新还缺 ${c.missing.length} 只 · ${esc(c.missing.slice(0,6).join('、'))}${c.missing.length>6?' …':''}
    <div class="small">${c.next?'将于 '+esc(c.next)+' 自动补查':'本轮自动补查已结束，请检查行情源或停牌状态'}</div></div>
    ${btn('refresh','重新获取','btn','refresh')}</div>`;
  }

  function sweepView(){
    const s=D.scan||{};
    const active=D.jobs.includes('sweep');
    const pct=s.total?Math.floor(100*s.done/s.total):0;
    const complete=s.status==='complete';
    const available=s.status==='paused'||s.status==='partial';
    const runLabel=complete?'重新扫描':available?(s.status==='partial'?'补扫失败项':'继续扫描'):(live()?'开始盘后扫描':'运行模拟扫描');
    const actions=active?btn('pauseSweep','暂停扫描','btn','clock'):
      ((available?btn('restartSweep','从头扫描','btn','refresh'):'')+btn(complete?'restartSweep':'sweep',runLabel,'primary',complete?'refresh':'select'));
    const cells=[['列表范围',s.total],['已处理',s.done],['日线充足',s.ready],['已评分',s.scored],['已排除 / 停牌',(s.excluded||0)+' / '+(s.suspended||0)],['待重试',s.failed]];
    const panelBody=`<div class="sweepHead line"><div class="flex"><h2>${live()?'沪深盘后扫描':'离线扫描演练'}</h2>${tag(active?'扫描中':complete?'扫描完成':s.status==='partial'?'部分完成':s.status==='error'?'需要重试':s.status==='paused'?'已暂停':'待开始',active?'':complete?'good':available?'wait':'')}</div><div class="btns">${actions}</div></div>
      <div class="scanGrid"><div class="scanRing" style="--part:${pct}%;--arc:${complete?'#2bcaa6':'#5999ff'}"><div><strong>${pct}<span>%</span></strong><small>处理进度</small></div></div>
      <div class="scanCells">${cells.map(([name,value],i)=>`<div><small>${name}</small><b class="num ${i===3?'blue':i===5&&value?'gold':''}">${typeof value==='string'?value:fixed(value||0,0)}</b></div>`).join('')}</div>
      <div class="scanState"><div class="flex">${icon('activity',17)} <b>${esc(s.stage||'等待开始')}</b></div>
      <div class="help">${esc(s.message||(active?'每批数据保存后更新计数，暂停后可继续。':live()?'先校验收盘日期，再按交易日增量更新。':'使用本机样本走完扫描流程，不发起联网请求。'))}</div>
      <small>行情日　${esc(s.date||'待核验')}</small></div></div>
      <div class="scanFoot line"><small>已下载 ${s.downloaded||0} 只　·　沪深主板${(s.config?.growth??D.config.growth)?'、创业板':''}${(s.config?.tech??D.config.tech)?'、科创板':''}　·　其中日线不足 ${s.short||0} 只</small>
      ${s.failed?btn('scanFailures','查看失败代码','link','right'):btn('nav',live()?(D.config.auto&&D.config.autoSweep?'已开启 15:30 自动扫描':'设置自动扫描'):'筛选设置','link','settings','settings')}</div>`;
    return panel(panelBody,'sweepPanel');
  }

  function sweep(){
    const r=D.report;
    const body=!r?empty('完成全部批次后生成下一交易日观察名单。<br>暂停和部分失败时不会提前发布排名。'):
     (!filter('report',r.picks).length?empty('当前分组没有符合条件的股票。'):
     table(['股票名称','收盘价','风格','触发策略','匹配分','入选状态','查看依据','跟踪'],
     filter('report',r.picks).map(s=>row(s.code,[named(s),fixed(s.price),s.style,strategyTag(s),score(s.score),stateTag(s.status),
       btn('reportInfo','当日快照','link','eye',r.picks.indexOf(s)),btn('follow','策略提醒','link','bell',s.code+'|'+s.style)],s.style))));
    return `<div id="sweepView">${sweepView()}</div>`+closeNotice()+
      warn(live()?'交易日收盘后可扫描，周末和节假日只接受上一交易日收盘。首次扫描需逐股加载日线，可能耗时数小时。可暂停并保留已完成的批次。':'这里使用 48 只模拟股票，结果仅供体验。切换到联网行情后可扫描沪深市场。')+
      panel(top('经典次日观察名单',btn('nav','多策略档案','btn','archive','multiArchive')+(r?tab('report'):''),'star',r?`<small>${esc(r.date)} · 首次完整结果 · 已评分 ${r.scored} 只 · ≥ ${r.minScore} 分</small>`:'')+body);
  }

  function follow(value){
    if(!stocks.length)return toast('请先加载个股');
    const [code,style]=String(value||'').split('|');
    if(code&&!Q[code])return toast('当前未载入这只股票，请先刷新行情');
    const q=Q[code]||stocks[0];
    const sub=D.subscriptions.find(r=>r.code===q.code&&r.style===(style||'短线'));
    const stock=code?`<div class="line">${named(q)}${clockLabel(q)}</div><input type="hidden" name="code" value="${q.code}">`:
        field('股票',StockInput.field(q.code));
    modal('策略状态提醒',`<form data-form="subscribe">${stock}
      ${field('跟踪策略',`<select name="style">${options([['短线','短线 · 放量突破'],['波段','波段 · MA20 回踩']],style)}</select>`)}
      <label class="check"><input name="closeOnly" type="checkbox" ${sub?.closeOnly?'checked':''}>仅在收盘确认后提醒</label>
      ${warn('先记录初始状态。从等待确认变为条件满足时提醒一次。确认后，若跌破当时的失效参考价或风险升高，会提示原条件失效。')}
      <small>${live()?'软件运行时生效。相同股票和策略再次保存会更新已有订阅。':'演示模式只记录当前模拟状态，不会推送真实行情。'}</small>
      <div class="line"><button type="button" class="btn" data-a="close">取消</button><button class="primary">保存策略提醒</button></div></form>`);
  }

  function strategyTable(){
    const entries=D.subscriptions;
    if(!entries.length)return empty('还未设置策略提醒。选择一只股票，跟踪确认和失效两个时点。',btn('follow','添加策略提醒','primary','bell'));
    return table(['股票名称','风格','提醒时点','当前状态','原失效参考','最近观察','操作'],entries.map(s=>row(s.code,[
      named(Q[s.code]||{code:s.code,name:'待更新'}),s.style,s.closeOnly?'仅收盘':'盘中及收盘',s.enabled?stateTag(s.status):tag('已暂停','wait'),
      fixed(s.stop),`<small>${esc(s.time?.slice(5)||'等待有效报价')}</small>`,
      btn('toggleStrategy',s.enabled?'暂停':'启用','link','',s.id)+'　'+btn('follow','设置','link','',s.code+'|'+s.style)+'　'+btn('removeStrategy','移除','link','',s.id)
    ],s.style)));
  }

  function follow18(value) {
    if(!stocks.length)return toast('请先载入股票');
    const [code,strategy]=String(value||'').split('|');
    const c=code||stocks[0].code,rule=strategy||D.strategyNames[0];
    const item=D.multiWatch.find(r=>r.code===c&&r.strategy===rule);
    modal('多策略提醒',`<form data-form="watch18">
      ${field('监测股票',StockInput.field(c,'监测股票'))}
      ${field('策略',`<select name="strategy">${options(D.strategyNames.map((k,i)=>[k,(i<6?'短线':'波段')+' · '+k]),rule)}</select>`)}
      <label class="check"><input type="checkbox" name="closeOnly" ${item?.closeOnly?'checked':''}>仅在收盘确认后提醒</label>
      ${warn('首次取得有效数据时记录状态。之后条件满足、风险升高或跌破锁定的失效参考时提醒。演示行情只供预览。')}
      <div class="line"><button type="button" class="btn" data-a="close">取消</button><button class="primary" type="submit">保存并启用</button></div>
    </form>`);
  }
  function radar(){
    if(tabs.radar==='多策略提醒'){
      const list=D.multiWatch;
      return `<div class="toolbar">${tab('radar',['监测规则','策略提醒','多策略提醒','触发记录'])}${btn('nav','自定义策略提醒','link','','alerts26')}<div class="grow"></div>${btn('subscribe18','订阅策略','primary','add')}</div>`+
        warn('跟踪 12 项策略。初次观察建立基线，后续仅提醒状态变化。未加载日线、竞价或板块数据时，部分策略需等待数据。')+
        panel(top('多策略订阅',`<small>共 ${list.length} 条</small>`)+(!list.length?empty('可从多策略选股的评分依据中直接订阅，也可在此添加。',btn('nav','多策略选股','btn','spark','multi')):
          table(['股票','策略','提醒时点','状态','失效参考','最近观察','操作'],list.map((s,i)=>row(s.code,[
            named(Q[s.code]||{code:s.code,name:'待更新'}),esc(s.strategy),s.closeOnly?'仅收盘':'盘中及收盘',stateTag(s.state),fixed(s.stop),
            `<small>${esc(s.last?.slice(5,16)||'—')}</small>`,btn('toggle18',s.enabled?'暂停':'启用','link','',i)+'　'+btn('subscribe18','设置','link','',s.code+'|'+s.strategy)+'　'+btn('remove18','移除','link','',s.code+'|'+s.strategy)
          ])))));
    }
    const events=tabs.radar==='触发记录', strategy=tabs.radar==='策略提醒';
    const list=events?D.alerts:strategy?D.subscriptions:D.rules;
    const info=strategy?'只关注状态变化。确认时锁定失效参考，首次收到数据只建立基线。进入触发记录可还原当时的价格、成交量和依据。':live()?'普通价格规则仅检查交易时间内的有效报价，过期报价不会触发提醒。':'当前为静态模拟行情。普通规则会用模拟收盘价检查一次。';
    const title=events?'触发记录':strategy?'策略跟踪':'我的监测';
    return `<div class="toolbar">${tab('radar',['监测规则','策略提醒','多策略提醒','触发记录'])}${btn('nav','自定义策略提醒','link','','alerts26')}<div class="grow"></div>${events?btn('read','全部已读','btn','check'):''}${strategy?btn('follow','添加策略提醒','primary','add'):btn('rule','添加监测','primary','add')}</div>`+
      (events&&D.scheduleAlerts31?warn('有 '+D.scheduleAlerts31+' 条自动维护提醒待处理　'+btn('nav','查看并重试','link','schedule31','schedule31')):'')+
      warn(info)+panel(top(title,`<small>${events?'展示最近 200 条':'已启用 '+list.filter(r=>r.enabled).length+' 条'}</small>`)+
        (strategy?strategyTable():!list.length?empty(events?'尚无触发记录':'请添加第一条监测规则'):events?
         table(['股票名称','~提醒内容','触发时间','依据','状态'],list.map(a=>row(a.code,[named(Q[a.code]||{code:a.code,name:'待更新'}),'~'+esc(a.message.startsWith(Q[a.code]?.name+' · ')?a.message.slice(Q[a.code].name.length+3):a.message),a.time,a.evidence?btn('evidence','信号快照','link','eye',a.id):'—',a.read?'已读':tag('未读')],a.evidence?.style))):
         table(['股票名称','监测条件','最新价','冷却时间','状态','操作'],list.map(r=>row(r.code,[named(Q[r.code]||{code:r.code,name:'待更新'}),types[r.kind]+' '+r.value+(['above','below'].includes(r.kind)?' 元':'%'),fixed(Q[r.code]?.price),r.cooldown+' 分钟',tag(r.enabled?'已启用':'已暂停',r.enabled?'good':'wait'),
          `<div class="btns" style="justify-content:end">${btn('toggle',r.enabled?'暂停':'启用','link','',r.id)+btn('editRule','编辑','link','',r.id)+btn('remove','删除','link','',r.id)}</div>`])))));
  }

  const batchEntries=window.makeEntries50({
    state:()=>D,modal,call,esc,tag,groups:()=>groups,closeModal,
    done:(result,group)=>{
      if(group&&page==='star')tabs.watch=group;
      const input=$('termPersonal50');
      if(input)input.value='';
      if($('personal50'))$('personal50').at=1;
      update(result);
    }
  });
  const portfolio=window.makePortfolio50({
    state:()=>D,quote:personalQuote,positions:()=>holdings(),hidden:()=>hideBalance,starred,
    groups:()=>tab('watch',['全部',...groups]),tab:()=>tabs.watch,
    clockLabel,star,tag,top,table,row,panel,named,empty,stats,warn,num,ratio,icon,btn,fixed,esc
  });
  const horizons = ['1', '3', '5', '10', '20'];
  let studyRows = [];

  function historyTable(list, isStudy = false) {
    if (!isStudy) return historySummary(list, false);
    studyRows = list;
    if (!list.length) return panel(empty('没有达到该分数的历史样本，请调整条件或加载更多已收盘日线。'));
    const statuses = ['全部', '条件满足', '等待确认', '风险升高'];
    if (list.some(r => r.status === '持续观察')) statuses.push('持续观察');
    const buttons = statuses.map(status => {
      const count = studySubset(status).length;
      return `<button data-a="studyStatus" data-v="${status}" aria-pressed="${status === '条件满足'}">
        ${status}<span class="num">${count}</span></button>`;
    }).join('');
    return `<div class="studyFilters" role="group" aria-label="按信号状态筛选">${buttons}</div>
      <div id="studySamples" class="stack">${historySummary(studySubset('条件满足'), true)}</div>`;
  }

  function studySubset(status) {
    return status === '全部' ? studyRows : studyRows.filter(r => r.status === status);
  }

  function selectStudyStatus(status) {
    document.querySelectorAll('.studyFilters button').forEach(button => {
      button.setAttribute('aria-pressed', button.dataset.v === status);
    });
    $('studySamples').innerHTML = historySummary(studySubset(status), true);
  }

  function historySummary(list, isStudy) {
    if (!list.length) return isStudy
      ? panel(empty('此状态下暂无样本。', btn('studyStatus', '查看全部状态', 'link', '', '全部')))
      : panel(empty('暂无记录。联网库在收盘后刷新时记下当日精选。'));
    const pending = (r, n) => r.pending?.includes(n);
    const vals = list.filter(r => !pending(r, '5')).map(r => r.returns['5']).filter(Number.isFinite);
    // 每条涨跌幅已保留两位小数，先按基点求和，避免涨跌相抵后显示带符号的零。
    const basisPoints = vals.reduce((sum, n) => sum + Math.round(n * 100), 0);
    const columns = isStudy ? ['信号日期', '策略', '状态', '风险'] : ['股票名称', '记录日期', '策略'];
    const rows = list.map(r => {
      const info = isStudy
        ? [esc(r.date), tag(r.strategy), stateTag(r.status), esc(r.risk)]
        : [named(r), esc(r.date), btn('snapshot', tag(r.strategy), '', '', D.records.indexOf(r))];
      const changes = horizons.map(n => pending(r, n) ? tag('待确认', 'wait') : num(r.returns[n]));
      return row(isStudy ? '' : r.code, [...info, score(r.score), fixed(r.price), ...changes]);
    });
    return stats([
        [isStudy ? '所选样本' : '记录总数', list.length],
        ['满 5 日样本', vals.length],
        ['5 日上涨比例', vals.length ? fixed(vals.filter(n => n > 0).length / vals.length * 100, 1) + '%' : '—'],
        ['5 日平均涨跌幅', vals.length ? num(basisPoints / (100 * vals.length)) : '—']
      ]) +
      panel(table([...columns, '评分', '基准价', ...horizons.map(n => n + ' 日后')], rows), 'history');
  }

  function record() {
    const list = filter('record', D.records);
    return `<div class="toolbar">${tab('record')}<div class="grow"></div><small>${live()?'联网记录':'模拟记录'} · 同一交易日每股每类只记首次入选</small></div>` +
      warn('以记录价为基准，按后续未复权收盘价计算。待收盘或收盘价未经确认时显示「待确认」，缺少数据时显示横线，两者均不计入相应周期统计。点击策略标签查看入选快照。未计成交限制和费用。') + historyTable(list);
  }

  function options(list, sel) {
    return list.map(([val, text]) =>
      `<option value="${esc(val)}" ${String(val)===String(sel)?'selected':''}>${esc(text)}</option>`).join('')
  }

  function study() {
    if (!stocks.length) return noData();
    return panel(top('单股历史信号研究', '', 'study') + `<form class="toolbar pad" data-form="study">
 ${StockInput.field(tabs.studyCode||D.picks[0]?.code||stocks[0].code,'研究股票')}
 <select name="style" aria-label="策略风格">${options([['短线','短线 · 放量突破'],['波段','波段 · MA20 回踩']],tabs.studyStyle)}</select>
 最低评分 <input aria-label="最低评分" name="minScore" required type="number" min="1" max="100" value="${D.config.minScore}" style="width:84px">
 <button class="primary">运行研究</button></form>`) +
      warn('达到评分门槛的样本按当日状态分组，默认仅看「条件满足」。涨跌幅统计只使用所选分组中已确认的收盘价。价格未复权，样本可能重叠，未模拟买卖或交易成本。') +
      `<div id="studyResult" class="stack">${panel(empty('请先选择股票并运行研究。至少需要 60 根已确认收盘的日线。'))}</div>`;
  }
  const field = (label, editor) => `<label class="field">${label}${editor}</label>`;
  const check = (key, text) =>
    `<label class="check"><input type="checkbox" name="${key}" ${D.config[key]?'checked':''}>${text}</label>`;

  function settings() {
    return `<div class="split">
 <div class="stack" style="align-content:start">
 ${panel(top('行情与本地数据',more('tools','数据管理与恢复'),'database')+`<div class="pad stack"><div class="line"><h3>${live()?'联网行情':'模拟行情'}</h3>${btn('switch',live()?'切换到演示':'切换到联网行情','btn','',live()?'demo':'live')}</div>
 <p class="help">联网库与模拟库分别保存数据。查询公开行情、资金、财务和公告会向相应服务发送证券代码等查询参数。公开接口可能延迟或中断。</p>
 <div class="line"><h3>后台任务与多台电脑</h3>${btn('nav','运行与换机','btn','settings','runtime60')}</div>
 <div class="line"><h3>密码、备份与快捷键</h3>${btn('nav','安全与偏好','btn','vault41','vault41')}</div>
 ${(D.health41||[]).filter(r=>!r.ok).map(r=>warn(esc(r.name+' · '+r.item))).join('')}
 <div class="line"><h3>收盘后归档</h3>${btn('nav','自动维护','btn','schedule31','schedule31')}</div>
 <p class="help">默认关闭。开启后，运行中的联网库会在交易日收盘后更新所选范围。${btn('nav','查看覆盖日历','link','','calendar31')}</p>
 <div class="line"><h3>AI 投研助手</h3>${btn('nav','模型设置','btn','model29','model29')}</div><p class="help">云端默认关闭。调用模型前会显示请求内容和目标。持仓及日志摘要可能含个人财务数据，请核对后决定是否发送。</p>
 ${live()?`<div class="line"><h3>云端 AI 操盘</h3>${btn('cloudSettings50','操盘模型','btn','cloud50')}</div>
 <p class="help">独立配置，研究助手无法使用这里的会话密钥。保存设置不会发起模型请求。切换或关闭操盘模型会暂停当前实验。</p>`:''}
 <div class="line"><span>已载入股票</span><span>${stocks.length} 只</span></div>
 <div class="line"><span>参与评分</span><span>${new Set(D.signals.map(s=>s.code)).size} 只</span></div>
 <div class="help textselect">数据目录　${esc(D.path)}<br>${esc(D.status)}</div>
 <div class="btns">${btn('backup','导出数据库','btn','save')+(live()?btn('import','导入日线 CSV','btn','add'):'')}</div>
 <p class="help">CSV 使用 UTF-8、不复权价格和以股为单位的成交量，至少两个日期。表头如下，后两列可省略。</p><code class="textselect">code,name,date,open,high,low,close,volume,amount,sector</code></div>`)}
 ${panel(top('关于观潮','<button class="btn" data-update46="open">软件更新</button>')+'<div class="pad help">StockRadar 6.0.6　·　'+(D.platform==='Windows'?'Windows 64 位':'Linux')+' 桌面版<br>演示库使用虚构数据，联网库采用公开行情，报价可能延迟。每日推荐按规则计算。云端 AI 操盘须自行授权，模型调用可能计费。所有交易均为模拟，软件不连接券商。</div>')}
 </div>
 ${panel(top('筛选与监测设置','','settings')+`<form class="pad" data-form="settings">
 ${field('精选最低评分（50–100）',`<input type="number" min="50" max="100" required name="minScore" value="${D.config.minScore}">`)}
 <div class="help">多策略入选至少 75 分，与经典选股和每日推荐共用板块范围。联网库默认沪深主板。云端操盘独立选择沪深全市场。</div>
 ${check('growth','纳入创业板')+check('tech','纳入科创板')}
 ${field('交易时段轮询间隔',`<select name="interval">${options([15,30,60,120].map(n=>[n,n+' 秒']),D.config.interval)}</select>`)}
 ${check('auto','联网模式自动刷新')+(live()?check('autoSweep','自动刷新时，15:30 后启动盘后全市场扫描')+'<small>首次扫描耗时较长，保持程序运行即可。已暂停的当日任务须手动继续。</small>':'')+check('desktop','桌面通知')+check('sound','触发时播放系统提示音')+check('tray','关闭窗口时最小化到托盘')}
 <small>${D.hasTray?'系统托盘可用。':'当前桌面未检测到系统托盘，关闭窗口将退出，桌面通知不可用。'} 设置分别保存在当前模式。</small>
 <button class="primary">保存设置</button></form>`)}</div>`;
  }

  let detailRevision = 0;
  function closeModal() {
    StockInput.close();
    ++detailRevision;
    if (chartCleanup) chartCleanup();
    chartCleanup = null;
    detailCode = '';
    currentDetail = null;
    $('overlay').innerHTML = '';
    $('popup').innerHTML = '';
    if (deferredPage) requestAnimationFrame(() => {
      if (page === deferredPage && !$('overlay').firstChild) render();
    });
  }

  function modal(title, body, cls = '') {
    closeModal();
    $('overlay').innerHTML =
      `<div class="modal ${cls}" role="dialog" aria-modal="true">${top(title,btn('close',icon('close',20),'dim'))}<div class="pad">${body}</div></div>`;
  }

  function signalInfo(s) {
    return `<div class="stack"><div class="line"><h3>${esc(s.strategy)}</h3>${stateTag(s.status)}<span>${score(s.score)} 分</span></div>
 <div class="stack" style="gap:5px">${Object.entries(s.parts).map(([k,v])=>`<div class="flex small"><span style="min-width:45px">${esc(k)}</span><div class="meter"><i style="width:${v}%"></i></div>${v}</div>`).join('')}</div>
 <div class="levels">${[['支撑参考',s.support],['上方参考',s.resistance],['失效参考',s.stop]].map(([k,v])=>`<div><small>${k}</small>${fixed(v)}</div>`).join('')}</div>
 <div><h3>评分依据</h3><div class="evidence">${s.reasons.map(t=>`<p>${esc(t)}</p>`).join('')}</div></div>
 <div><h3>风险观察　${tag(s.risk+'风险',s.risk==='高'?'bad':s.risk==='中'?'wait':'good')}</h3>
 <div class="evidence">${(s.risks.length?s.risks:['暂未命中额外风险项，仍需留意市场波动。']).map(t=>`<p class="caution">${esc(t)}</p>`).join('')}</div></div></div>`;
  }
  async function detail(code, refresh = true, preference = '') {
    const need = live() && refresh;
    const revision = ++detailRevision;
    if (!Q[code]) {
      if (D.opening?.rows.some(r=>r.code===code&&(r.time||r.close||r.halt||!refresh))) {
        return window.opening461.detail(code);
      }
      if (!need) return toast('未找到股票');
      modal('获取行情', empty('正在查询 ' + esc(code) + '…'));
      detailCode = code;
      await call('load', {
        code
      });
      return;
    }
    const data = await call('detail', {
        code
      }),
      q = data.quote;
    if (!refresh && detailCode === code) await chartCleanup?.dragEnd();
    if (revision !== detailRevision) return;
    const sameView = !refresh && detailCode === code;
    const scroll = sameView && $('overlay').querySelector('.modal')?.scrollTop;
    const focused = sameView && document.activeElement?.matches('#chart canvas');
    const isIndex = !/^\d{6}$/.test(code),
      p = D.positions.find(p => p.code === code);
    const chosen=preference||(!refresh&&detailCode===code?tabs.detail:'');
    const style=data.signals.find(s=>s.style===chosen)?.style||data.signals.slice().sort((a,b)=>b.score-a.score)[0]?.style;
    const title =
      `${esc(q.name)} <small class="num">${code}</small><span class="num ${color(ratio(q))}" style="font-size:20px">${fixed(q.price)}</span>${num(ratio(q))}`;
    const actions =
      `<div class="btns">${live()?btn('load','更新数据','btn','refresh',code):''}${!isIndex?
  btn('compare15','多策略','btn','spark',code)+btn('watch',starred(code)?'编辑自选':'加入自选','btn','star',code)+btn('position',p?'编辑持仓':'添加持仓','btn','wallet',code)+btn('rule','添加监测','primary','bell',code):''}</div>`;
    const info =
      `<div class="line"><small>${esc(q.quality)} · ${esc(q.source)}　${esc(quoteTime(q))}　·　报价与评分不复权</small>${actions}</div>
 <div class="flex wrap" style="gap:22px">${[['今开',fixed(q.open)],['最高',fixed(q.high)],['最低',fixed(q.low)],['昨收',fixed(q.prev)],['成交额',q.amount?fixed(q.amount/1e8)+' 亿':'—'],['成交量',fixed(q.volume/10000)+' 万股']].map(([k,v])=>`<span><small>${k} </small> ${v}</span>`).join('')}</div>`;
    tabs.detail = style;
    modal(title, `<div class="stack">${info}<div class="${isIndex?'':'detailGrid'}">
 <div class="stack" style="align-content:start"><div id="chart"></div>
 ${isIndex?'':`<div class="btns wrap">${btn('profile50','个股资料','btn','profile50',code)+btn('stockFrom29','AI 投研','btn','ai29',code)}${btn('fundsFrom28','资金','btn','funds28',code)}${btn('financeFrom28','财务','btn','finance28',code)}${btn('eventsFrom29','公告','btn','events29',code)}${btn('reviewFrom20','个股诊断','btn','review20',code)}${btn('replayFrom23','盲盘训练','btn','replay23',code)}${btn('minuteFrom18','分钟 K','btn','minute18',code)}${btn('subscribe18','多策略提醒','btn','bell',code)}${btn('planFrom19','制定计划','btn','plan19',code)}</div>`}
 <small>日线按已有交易日显示。参考价和评分由技术规则计算，不代表上涨概率。</small>
 ${isIndex?'':`<div class="flex wrap smallGap"><small>行业与概念</small>${tag(data.industry||'未分类')}${(data.themes||[]).map(t=>tag(t,'violet')).join('')}${!data.themes?.length?'<small>暂无概念资料</small>':''}</div>`}
 ${starred(code)?.note?warn('我的笔记　'+esc(starred(code).note)):''}</div>
 ${isIndex?'':`<div class="stack" style="align-content:start"><div class="line"><div id="styleTab">${tab('detail',['短线','波段'])}</div>${btn('followDetail','策略提醒','link','bell')}</div>
 <div id="signal">${style?signalInfo(data.signals.find(s=>s.style===style)):warn('缺少有效日线或不符合评分条件。')}</div></div>`}
 </div></div>`, 'xl');
    detailCode = code;
    currentDetail = data;
    chartCleanup = window.renderAdjust17($('chart'), {
      ...data,
      prev: q.prev,
      cost: p?.cost,
      markers: D.records.filter(r => r.code === code).map(r => r.date)
    });
    if (scroll) $('overlay').querySelector('.modal').scrollTop = scroll;
    if (focused) $('chart').querySelector('canvas')?.focus({preventScroll:true});
    if (need) await call('load', {
      code
    });
  }

  function ideaAlert50(q,hint) {
    const reference=hint.value?`${hint.day} · ${hint.label} ${hint.value} 元 · 固定价，可改`:hint.issue;
    const choices=['below','above'].map(k=>[k,types[k]]);
    modal('设置股价提醒',`<form data-form="rule" data-idea-price>
      <input type="hidden" name="code" value="${esc(q.code)}">
      <div class="line">${named(q)}<strong>${fixed(q.price)} 元</strong></div>
      <small>打开时的报价 · ${esc(quoteTime(q))} · ${esc(q.source)}</small>
      <div class="notice">${esc(reference)}</div>
      ${field('触发条件',`<select name="kind">${options(choices,'below')}</select>`)}
      ${field('提醒价（元）',`<input name="value" type="number" min="0.01" step="0.01" required value="${esc(hint.value||'')}">`)}
      ${field('冷却时间（分钟）','<input name="cooldown" type="number" min="1" max="1440" required value="30">')}
      <small>${live()?(D.config.auto?'程序运行时，按后续有效报价监测。':'自动刷新已关闭，需主动更新行情。'):'演示提醒只在模拟库生效。'}不会买卖股票。</small>
      <div role="status" data-notice></div>
      <div class="btns"><div class="grow"></div><button type="button" data-a="close" class="btn">取消</button>
        <button type="submit" class="primary">保存提醒</button></div>
    </form>`);
    const form=$('overlay').querySelector('[data-idea-price]');
    const {kind,value}=form.elements;
    const change=()=>{
      const price=value.valueAsNumber;
      const existing=D.rules.find(r=>r.code===q.code&&r.kind===kind.value);
      const match=kind.value==='below'?q.price<=price:q.price>=price;
      const info=existing?`已有${existing.enabled?'':'已停用的'}同向提醒 · ${fixed(existing.value)} 元　`+
        btn('editRule','编辑原规则','link','',existing.id):match?'打开时的报价已满足条件，请核对方向和价格。':'';
      form.querySelector('[data-notice]').innerHTML=info;
      form.querySelector('[type=submit]').disabled=!!existing;
    };
    change();
    form.addEventListener('input',change);
    form.addEventListener('change',change);
    value.focus();
    value.select();
  }

  function editor(op, code, rule, inline = false) {
    const manual=live()&&['watch','position'].includes(op);
    if(!manual&&!stocks.length&&!D.workBadge50?.scope?.count)return toast('当前没有股票，请先在沪深行情更新全市场或在顶部输入代码查询');
    const pending=manual&&!!code&&!Q[code]&&StockInput.marketCode(code);
    const q = Q[code]||(pending?(D.workBadge50?.unpriced?.[code]||{code,name:'待补行情'}):null);
    if (code && !q) return toast('当前未载入这只股票，请先刷新行情');
    const p = D.positions.find(p => p.code === code), w = starred(code);
    let title, body;
    if (op === 'watch') {
      title = code && w ? '编辑自选' : '添加自选';
      body = field('分组', `<select name="group">${options(groups.map(g=>[g,g]),w?.group)}</select>`) +
        field('关注原因与计划',
          `<textarea name="note" maxlength="300" rows="4" placeholder="记录关注理由、风险或计划价位…">${esc(w?.note||'')}</textarea>`
          );
    } else if (op === 'position') {
      title = code && p ? '编辑持仓' : '添加持仓';
      body = field('每股成本（元）',
          `<input name="cost" type="number" min="0.0001" max="1000000000" step="any" required value="${p?.cost??q?.price??''}">`
          ) +
        field('持股数量（股）',
          `<input name="qty" type="number" min="1" max="1000000000" step="1" required value="${p?.qty??(pending?'':100)}">`) +
        '<small>保存后将替换该股票原有持仓，盈亏根据最新报价估算。</small>';
    } else {
      title = rule ? '编辑监测' : '添加监测';
      body = field('触发条件',
          `<select name="kind">${options(Object.entries(types).map(([k,v])=>[k,v+(['above','below'].includes(k)?'（元）':'（%）')]),rule?.kind)}</select>`
          ) +
        field('阈值（元或百分数，填正值）',
          `<input name="value" type="number" min=".0001" step="any" required value="${rule?.value??q?.price??''}">`) +
        field('冷却时间（分钟）',
          `<input name="cooldown" type="number" min="1" max="1440" required value="${rule?.cooldown??30}">`) +
        '<small>涨跌幅相对昨收，回撤从规则建立后观测到的最高价计算。相同股票与条件会更新原规则。</small>';
    }
    const removal = code && op === 'position' && p ? btn('clearPos', '移除持仓', 'danger', '', code) : code && op ===
      'watch' && w ? btn('clearWatch', '移除自选', 'danger', '', code) : '';
    const picker = code ?
      `<div class="line">${named(q)}<strong>${fixed(q.price)}</strong></div><input type="hidden" name="code" value="${q.code}">` :
      field('股票', StockInput.field(''))+(manual&&!stocks.length?'<small>暂无报价也可以输入沪深六位代码，从候选中选定后记录。</small>':'');
    const caution=manual?`${pending?`<input type="hidden" name="manualCode50" value="${q.code}">`:''}<small class="gold" data-manual-warning50 ${pending?'':'hidden'}>请核对代码，刷新时将查询行情。${op==='position'?'暂不计入市值和盈亏。':'暂不显示价格。'}</small>`:'';
    if (inline&&!pending) return `<form data-form="${op}" data-inline-home>
      <div class="home-stock"><strong>${esc(q.name)}</strong><small>${q.code}</small><span>${title}</span></div>
      <input type="hidden" name="code" value="${q.code}">${body}
      <div class="btns"><button type="button" class="btn" data-cancel-home>取消</button>
        <button type="submit" class="primary">保存</button></div></form>`;
    modal(title,
      `<form data-form="${op}">${rule?`<input type="hidden" name="id" value="${rule.id}">`:''}${picker}${caution}${body}<div class="btns">${removal}<div class="grow"></div><button type="button" data-a="close" class="btn">取消</button><button class="primary">保存</button></div></form>`
      );
    StockInput.focus($('overlay').querySelector('[data-stock-input]'));
    if(pending&&!D.workBadge50?.unpriced?.[code]&&D.workBadge50?.scope?.listed){
      const label=$('overlay').querySelector('.stockname');
      call('market50',{term:code}).then(result=>{
        const item=result.rows.find(row=>row.code===code);
        if(item?.name&&label?.isConnected)label.textContent=item.name;
      }).catch(()=>{}); // Keep the code if the local catalogue changes during editing.
    }
  }

  function popup(rect, body, width = 245) {
    const y=Math.max(10,Math.min(rect.bottom+9,innerHeight-148));
    $('popup').innerHTML =
      `<div class="popover" style="top:${y}px;max-height:${innerHeight-y-14}px;overflow:auto;width:${width}px;left:${Math.max(8,Math.min(rect.left,innerWidth-width-20))}px">${body}</div>`;
  }

  let queryDelay;
  function search() {
    clearTimeout(queryDelay);
    const v = $('query').value.normalize('NFKC').trim().toUpperCase();
    const refs = !D.opening||!v ? [] : StockInput.find(D.opening.rows,v,
      r=>!Q[r.code]&&(r.time||r.close||r.halt),8);
    const list = v ? StockInput.find(D.quotes,v,null,8) : D.watch.map(w => Q[w.code]).filter(Boolean).slice(0,8);
    const load = live() && StockInput.marketCode(v) && !Q[v] && !refs.some(r=>r.code===v);
    const b=D.workBadge50,p=b?.progress||{};
    const searchNames=live()&&v&&!load&&v.length<=48&&!refs.length&&!list.length&&!b?.scope?.listed;
    const shortcut=!searchNames?'':p.wide50&&!b.namesOnly?empty('正在更新全市场，请稍候'):p.wide50?`<button data-a="stopNames50">正在获取沪深名录 <span class="grow"></span><small>停止</small></button>`:
      p.cache50?empty('正在打开上次行情'):p.close50||p.reports50||p.studyBars50||p.expand50?empty('正在整理行情，稍后可取名录'):
      `<button data-a="loadNames50">获取沪深名录 <span class="grow"></span><small>仅在本地搜索</small></button>`;
    popup($('search').getBoundingClientRect(), (refs.map(r=>`<button data-code="${esc(r.code)}">${esc(r.name||r.code)} <small>${esc(r.code)}</small><span class="grow"></span>盘前数据</button>`).join('')+list.map(q =>
        `<button data-code="${q.code}">${esc(q.name)} <small>${q.code}</small><span class="grow"></span>${num(ratio(q))}</button>`
        ).join('') +
      (load ? `<button data-code="${v}">联网查询 ${v}</button>` : shortcut)) || empty(live() ? '输入沪深六位代码查询未载入股票' :
      '未匹配到模拟股票'), 340);
    const box=$('popup').firstElementChild;
    if(!live()||!v||v.length>48||list.length>=8||!D.workBadge50?.scope?.listed)return;
    // Only query the local market cache, and never reopen a dismissed or superseded popup.
    const skip=new Set([...refs,...list].map(q=>q.code));
    queryDelay=setTimeout(async()=>{
      let result;
      try{result=await call('market50',{term:v});}catch{return;}
      if(!box.isConnected||!live()||$('query').value.normalize('NFKC').trim().toUpperCase()!==v)return;
      const matches=result.rows.filter(q=>!skip.has(q.code)).slice(0,8-list.length);
      if(!matches.length)return;
      if(!skip.size)box.replaceChildren();
      const link=matches.map(q=>`<button data-a="cached50" data-v="${esc(q.code)}">${esc(q.name)} <small>${esc(q.code)}</small>
        <span class="grow"></span><small>${q.price?fixed(q.price):'暂无报价'} · 资料</small></button>`).join('');
      box.insertAdjacentHTML('beforeend',link);
    },85);
  }

  function update(result, msg) {
    if (result.quotes) {
      setData(result);
      render()
    }
    if (msg) toast(msg);
  }
  async function handle(a, v, el) {
    switch (a) {
      case 'op461Filter':
      case 'op461Prev':
      case 'op461Next': return window.opening461.move(a,v);
      case 'op461Detail': return window.opening461.detail(v);
      case 'op461Chart': return detail(v,false);
      case 'op461Update':
        detailCode=v;
        return call('load',{code:v});
      case 'loadNames50':
      case 'stopNames50':
        if(document.activeElement===$('query'))search();else $('query').focus();
        await window.DeskPrefs50.wide(a==='stopNames50',true);
        if(document.activeElement===$('query')&&$('popup').firstElementChild)search();
        return;
      case 'cached50':
        $('query').value='';$('query').blur();
        return navigate('profile50',{code:v});
      case 'homeSwitch50':
        tabs[['watch','heat'].includes(v)?'homeHeat':'homeIdeas']=v;
        return home();
      case 'homeIdea50':{
        const r=D.workBadge50?.close;
        return navigate('ideas50',{horizon:v,day:r?.day,revision:r?.revision});
      }
      case 'profile50':return navigate('profile50',{code:v});
      case 'direct50':return security50(el.dataset.op,v);
      case 'detail':return detail(v,true,el.dataset.style);
      case 'studyStatus': return selectStudyStatus(v);
      case 'sweep':
      case 'restartSweep':
      case 'pauseSweep':
        await call(a==='pauseSweep'?a:'sweep',{restart:a==='restartSweep'});
        return;
      case 'scanFailures':
        return modal('待重试代码', `<div class="stack"><p class="help">部分标的未取得完整日线或有效收盘价，补扫将跳过已完成标的。</p><div class="textselect num">${esc(D.scan.failedCodes.join('　'))}</div></div>`, 'md');
      case 'follow':return follow(v);
      case 'followDetail':return follow(detailCode+'|'+(tabs.detail||'短线'));
      case 'toggleStrategy':
        return update(await call(a,{id:Number(v),enabled:!D.subscriptions.find(s=>s.id===Number(v)).enabled}),'策略提醒已更新');
      case 'removeStrategy':
        return modal('移除策略提醒',`<div class="stack"><p>移除后将停止跟踪，已保存的触发记录会保留。</p><div class="line">${btn('close','取消')}${btn('deleteSubscription','确认移除','danger','',v)}</div></div>`);
      case 'deleteSubscription':
        closeModal();return update(await call('removeStrategy',{id:Number(v)}),'已移除');
      case 'reportInfo':{
        const item=D.report.picks[Number(v)];
        return modal('收盘快照 · '+esc(item.name),`<div class="stack"><small>${D.report.date} · ${fixed(item.price)} 元</small>${signalInfo(item)}</div>`,'md');
      }
      case 'evidence':{
        const alert=D.alerts.find(a=>a.id===Number(v)),ev=alert.evidence;
        return modal('触发快照 · '+esc(Q[alert.code].name),`<div class="stack"><div class="line"><small>${esc(alert.time)}　${ev.final?'收盘确认':'盘中观察'}</small>${tag(ev.event)}</div>
          <div class="notice">${esc(ev.reason)}<br>价格 ${fixed(ev.price)} 元　成交量 ${fixed(ev.volume/10000)} 万股　锁定的失效参考 ${fixed(ev.stop)} 元</div>${signalInfo(ev.signal)}</div>`,'md');
      }
      case 'fundsFrom28':return navigate('funds28',{code:v});
      case 'financeFrom28':return navigate('finance28',{code:v});
      case 'stockFrom29':return navigate('ai29',{kind:'stock',code:v});
      case 'eventsFrom29':return navigate('events29',{code:v});
      case 'qualityFrom30':return navigate('quality30',{scope:v});
      case 'riskFrom29':return navigate('ai29',{kind:'risk'});
      case 'diaryFrom29':return navigate('ai29',{kind:'diary'});
      case 'replayFrom23':return navigate('replay23',{code:v});
      case 'stressFrom24':return navigate('stress24',{account:Number(v)});
      case 'reviewFrom20':return navigate('review20',{code:v});
      case 'diaryFrom20':{
        const [account,planId,code]=v.split('|');
        return navigate('diary20',{account:Number(account),planId:planId?Number(planId):undefined,code:code||''});
      }
      case 'planFrom19':{
        const [code,strategy='']=v.split('|');
        return navigate('plan19',{code,strategy});
      }
      case 'minuteFrom18':return navigate('minute18',{code:v});
      case 'subscribe18':return follow18(v);
      case 'toggle18':{
        const s=D.multiWatch[Number(v)];
        return update(await call('watch18',{code:s.code,strategy:s.strategy,enabled:!s.enabled}),'多策略提醒已更新');
      }
      case 'remove18':return modal('移除多策略提醒',`<div class="stack"><p>停止跟踪该股票的这项策略，保留此前的触发记录。</p><div class="line">${btn('close','取消')}${btn('removeConfirmed18','确认移除','danger','',v)}</div></div>`);
      case 'removeConfirmed18':{
        const [code,strategy]=v.split('|');
        closeModal();return update(await call('watch18',{code,strategy,remove:true}),'已移除');
      }
      case 'check17':
        await desk.action('toolSection','health');
        navigate('tools');
        if(!D.jobs.includes('quality'))await desk.action('runQuality');
        return;
      case 'backList50':return DeskReturn50.go();
      case 'finder35':return window.openFinder35();
      case 'startMarket50':return window.DeskPrefs50.wide(false);
      case 'stopMarket50':return window.DeskPrefs50.wide(true);
      case 'dailySettings50':return window.DeskPrefs50.show(v);
      case 'dailyChange50':return window.DeskPrefs50.change(v,el,setData);
      case 'allPages41':{
        const keep=el===document.activeElement;
        allPages41=!allPages41;
        if(page==='tools51')navigate('home');
        shell();$('nav').scrollTop=0;
        if(keep)$('nav').querySelector('.w50-nav-options [aria-pressed=true]')?.focus({preventScroll:true});
        return;
      }
      case 'navGroup':{
        const group=v.slice(6);
        if(collapsed.has(group))collapsed.delete(group);
        else collapsed.add(group);
        shell();
        $('nav').querySelector(`[data-v="${v}"]`)?.focus({preventScroll:true});
        return;
      }
      case 'startGuide41':
        return navigate('manual41',{chapter:0});
      case 'lastCloseHelp41':
        return navigate('manual41',{topic:'周末和节假日'});
      case 'dismissGuide41': {
        const current=D.mode,prefs=await call('pref35',{guide41:true});
        if(D.mode===current){D.preferences35=prefs;if(page==='home')render();}
        return;
      }
      case 'nav':
        return navigate(v);
      case 'home':
        return navigate('home');
      case 'mode':
        return popup(el.getBoundingClientRect(), ['demo', 'live'].map(k => btn('switch', (k === 'demo' ?
          '模拟行情 · 离线' : '联网行情 · 沪深') + (k === D.mode ? '　✓' : ''), '', '', k)).join(''), 202);
      case 'cloudSettings50':if(live())return navigate('model29',{from:'cloud50'});return;
      case 'switchDesk50':
        if(live()||!el.closest('main')||!['market50','profile50','ideas50','review50','cloud50'].includes(page))return;
        return handle('switch','live',el);
      case 'switchLive50':return handle('switch','live',el);
      case 'switch': {
        if (v === D.mode||changingMode) return;
        const transition=changingMode={next:el.dataset.a==='switchDesk50'?page:''};
        const shell=$('shell');
        const main=$('main'),previous=document.createDocumentFragment();
        previous.append(...main.childNodes);
        main.innerHTML=empty('正在切换到'+(v==='live'?'联网行情':'模拟行情')+'…');
        shell.inert=true;
        shell.setAttribute('aria-busy','true');
        const hint=setTimeout(()=>toast('正在切换到'+(v==='live'?'联网行情':'模拟行情')+'…'),250);
        try{
          const state=await switchMode50(v,transition,hint);
          progress='';
          tabs={};
          sectorFilter='';
          $('query').value='';
          setData(state);
        }catch(error){
          main.replaceChildren(previous);
          throw error;
        }finally{
          clearTimeout(hint);
          changingMode=null;
          shell.inert=false;
          shell.removeAttribute('aria-busy');
        }
        navigate(transition.next||(D.preferences35?.home==='cockpit35'?'cockpit35':'home'));
        return;
      }
      case 'clock606':
        if(D.clock606?.label)modal(esc(D.clock606.label),`<div class="stack"><p>${esc(D.clock606.text)}</p>
          <p>请在操作系统的「日期和时间」设置中开启自动校时。校准后，这条提示会在下次更新行情时消失。</p>
          <p class="help">观潮只比对行情服务器返回的时间，不会修改系统时间或行情时间。</p>
          <div class="line">${btn('close','知道了','primary')}</div></div>`);
        break;
      case 'inbox':
        tabs.radar = '触发记录';
        return navigate('radar');
      case 'sector':
        sectorFilter = v;
        return navigate('market');
      case 'sort':
        ascending = sort === v ? !ascending : false;
        sort = v;
        offset = 0;
        return render();
      case 'prev':
      case 'next':
        offset += a === 'prev' ? -50 : 50;
        render();
        $('main').scrollTop = 0;
        return;
      case 'tab': {
        const [k, val] = v.split('|');
        tabs[k] = val;
        offset = 0;
        if (k === 'detail') {
          $('styleTab').innerHTML = tab('detail', ['短线', '波段']);
          const s = currentDetail.signals.find(s => s.style === val);
          if (s) $('signal').innerHTML = signalInfo(s);
          return;
        }
        return render();
      }
      case 'snapshot': {
        const r = D.records[Number(v)];
        return modal('入选快照 · ' + esc(r.name), '<div class="stack"><div class="dim">' + r.date + '　基准价 ' +
          fixed(r.price) + ' 元</div>' + signalInfo(r.signal) + '</div>', 'md');
      }
      case 'close':
        return closeModal();
      case 'hide': {
        const mode=D.mode,hidden=hideBalance=!hideBalance;
        render();
        try{
          const prefs=await call('pref35',{hideBalance:hidden});
          if(mode===D.mode&&hidden===hideBalance)D.preferences35=prefs;
        }catch(error){
          if(mode===D.mode)toast('本次已切换，未能记住金额显示偏好 · '+error.message);
        }
        return;
      }
      case 'refresh':
      case 'market':
      case 'scan':
      case 'load':
        await call(a, {
          code: v
        });
        return;
      case 'stop':
        progress = '';
        if (detailCode && !Q[detailCode]) closeModal();
        update(await call('stop'), '已停止更新');
        if(page==='multi') multi.loadPicks();
        return;
      case 'backup':
        await call('backup');
        return;
      case 'import':
        update(await call('import'));
        return;
      case 'bulkPersonal50': return batchEntries(page==='wallet');
      case 'watch':
      case 'position':
      case 'rule':
        return editor(a, v);
      case 'editRule': {
        const rule = D.rules.find(r => r.id === Number(v));
        return editor('rule', rule.code, rule);
      }
      case 'star':
        if (starred(v)?.note) return editor('watch', v);
        update(await call('watch', {
          code: v,
          group: starred(v) ? '' : '自选'
        }), starred(v) ? '已从自选移除' : '已加入自选');
        return;
      case 'read':
        update(await call('read'), '已全部标为已读');
        return;
      case 'toggle':
        update(await call('toggle', {
          id: v,
          enabled: !D.rules.find(r => r.id === Number(v)).enabled
        }));
        return;
      case 'remove':
      case 'clearPos':
      case 'clearWatch':
        return modal('确认移除',
          `<div class="stack"><p>${a==='remove'?'删除这条监测规则？已触发的记录会保留。':a==='clearPos'?'移除本地持仓记录？这不会发生证券交易。':'从自选移除这只股票及其笔记？'}</p><div class="line">${btn('close','取消')}${btn('confirm','确认移除','danger','',a+'|'+v)}</div></div>`
          );
      case 'confirm': {
        const [key, c] = v.split('|');
        const result = key === 'remove' ? await call('delete', {
          id: c
        }) : key === 'clearPos' ? await call('position', {
          code: c,
          cost: 1,
          qty: 0
        }) : await call('watch', {
          code: c,
          group: ''
        });
        closeModal();
        update(result, '已移除');
        return;
      }
      default: return a.endsWith('16')?lab.action(a,v):a.endsWith('15')?multi.action(a,v):desk.action(a,v);
    }
  }
  // Only a plain destination can cross the library boundary. Never replay an old form,
  // selection, instrument or confirmation against the newly opened database.
  for(const type of ['click','submit','keydown'])document.addEventListener(type,ev=>{
    if(!changingMode)return;
    if(ev.target.closest?.('#waitDemo50')&&(ev.type==='click'||['Enter',' ','Tab','Escape'].includes(ev.key)))return;
    ev.preventDefault();
    ev.stopImmediatePropagation();
    const dest=type==='click'&&ev.target.closest?.('aside [data-a=nav]')?.dataset.v;
    if(dest&&Object.hasOwn(pages,dest))changingMode.next=dest;
  },true);
  document.addEventListener('click', async e => {
    const el = e.target.closest('[data-a],[data-code]');
    if (!e.target.closest('#search')) $('popup').innerHTML = '';
    if (e.target === $('overlay')) return closeModal();
    if (!el) return;
    try {
      if (el.dataset.code) {
        $('query').value = '';
        $('query').blur();
        await detail(el.dataset.code,true,el.dataset.style);
      } else {
        if (el.closest('form')) e.preventDefault();
        await handle(el.dataset.a, el.dataset.v, el);
      }
    } catch (err) {
      toast(err.message)
    }
  });
  document.addEventListener('submit', async e => {
    e.preventDefault();
    if (!e.target.dataset.form) return;
    const f = e.target,
      op = f.dataset.form,
      params = Object.fromEntries(new FormData(f));
    if (f.hasAttribute('data-inline-home')) return homeCards.save(f,params);
    const selected=f.querySelector('[data-stock-input]')?.dataset.manualCode50;
    if(selected&&selected===params.code)params.manualCode50=selected;
    try {
      if(op==='rule'&&params.id)params.id=Number(params.id);
      if(op==='rule'&&f.hasAttribute('data-idea-price'))params.createOnly=true;
      if(op==='watch18') {
        params.enabled=true;params.closeOnly=f.elements.closeOnly.checked;
        const result=await call(op,params);
        closeModal();setData(result);tabs.radar='多策略提醒';navigate('radar');toast('已保存多策略提醒');return;
      }
      if(op==='subscribe') params.closeOnly=f.elements.closeOnly.checked;
      if (op === 'settings') f.querySelectorAll('[type=checkbox]').forEach(i => params[i.name] = i
      .checked);
      if (op === 'study') {
        tabs.studyCode = params.code;
        tabs.studyStyle = params.style;
        const rows = await call(op, params);
        $('studyResult').innerHTML =
          `<h2>${esc(Q[params.code].name)} · ${params.style} · ≥ ${Number(params.minScore)} 分</h2>` +
          historyTable(rows.reverse(), true);
        return;
      }
      const res = await call(op, params);
      if(op==='rule'&&params.createOnly){
        if(res.mode!==D.mode)return;
        if(f.isConnected)closeModal();
        setData(res);shell();toast('已保存股价提醒，可在「监测雷达」管理');return;
      }
      closeModal();
      update(res,params.manualCode50&&!res.quotes.some(q=>q.code===params.code)?'已记录，待补行情':'已保存');
    } catch (err) {
      toast(err.message)
    }
  });
  // Don't display an old stock's cost next to a new query. Keep edits if
  // the user cancels the change and selects the original code again.
  const previousInputs = new WeakMap();
  document.addEventListener('input', ({target:el}) => {
    const f=el.form;
    if (!f || el.name!=='code' || !el.dataset.chosen) return;
    const fields = f.dataset.form==='position' ? ['cost','qty'] :
      f.dataset.form==='rule' && ['above','below'].includes(f.elements.kind.value) ? ['value'] : [];
    if (!el.validity.valid && fields.length && !previousInputs.has(el)) {
      const prior = {code:el.dataset.chosen};
      for (const key of fields) {
        prior[key] = f.elements[key].value;
        f.elements[key].value = '';
      }
      previousInputs.set(el, prior);
    } else if (el.validity.valid && previousInputs.has(el)) {
      const prior = previousInputs.get(el);
      if (el.value===prior.code) for (const key of fields) f.elements[key].value = prior[key];
      previousInputs.delete(el);
    }
  });
  document.addEventListener('change', e => {
    const f = e.target.form;
    if (!f) return;
    const field = e.target.name;
    if (field === 'code' && e.target.dataset.stockInput) {
      if ((!Q[e.target.value] && e.target.dataset.manualCode50!==e.target.value) || e.target.dataset.linked===e.target.value) return;
      e.target.dataset.linked = e.target.value;
    }
    if (f.dataset.form==='watch18' && ['code','strategy'].includes(field)) {
      const item=D.multiWatch.find(r=>r.code===f.elements.code.value&&r.strategy===f.elements.strategy.value);
      f.elements.closeOnly.checked=!!item?.closeOnly;
    }
    if(f.dataset.form==='subscribe' && ['code','style'].includes(field)){
      const r=D.subscriptions.find(s=>s.code===f.elements.code.value && s.style===f.elements.style.value);
      f.elements.closeOnly.checked=!!r?.closeOnly;
    }
    if (field === 'code' && f.dataset.form === 'position') {
      const p = D.positions.find(p => p.code === e.target.value);
      const q=Q[e.target.value];
      f.elements.cost.value = p?.cost ?? q?.price ?? '';
      f.elements.qty.value = p?.qty ?? (q?100:'');
    }
    if (field === 'code' && f.dataset.form === 'watch') {
      const w = starred(e.target.value);
      f.elements.group.value = w?.group || '自选';
      f.elements.note.value = w?.note || '';
    }
    if ((field === 'kind' || field === 'code') && f.dataset.form === 'rule' && !f.hasAttribute('data-idea-price')) {
      f.elements.value.value = ['above', 'below'].includes(f.elements.kind.value) ? Q[f.elements.code.value]?.price ?? '' : 3;
    }
  });
  document.addEventListener('keydown', e => {
    if (e.defaultPrevented) return;
    if(e.ctrlKey&&e.shiftKey&&!e.altKey&&!e.metaKey&&!e.repeat&&!e.isComposing&&e.key.toLowerCase()==='b'&&
       !e.target.closest?.('input,textarea,select,[contenteditable]')&&!$('overlay').firstChild&&!document.querySelector('dialog[open]')){
      e.preventDefault();if(page!=='runtime60')navigate('runtime60');return;
    }
    if(page==='profile50'&&e.key==='ArrowLeft'&&e.altKey&&!e.isComposing&&!e.repeat&&!e.ctrlKey&&!e.metaKey&&!e.shiftKey&&
        !e.target.closest?.('input,select,textarea,[contenteditable],[role=slider]')&&
        !$('overlay').firstChild&&!document.querySelector('dialog[open]')&&$('main').querySelector('.w50-back')){
      e.preventDefault();DeskReturn50.go();return;
    }
    if(!e.isComposing&&!e.altKey&&!e.ctrlKey&&!e.metaKey&&!e.shiftKey&&
        e.target.closest?.('.w50-nav-options')&&['ArrowLeft','ArrowRight'].includes(e.key)){
      e.preventDefault();
      const group=e.target.closest('.w50-nav-options');
      const target=e.key==='ArrowLeft'?group.firstElementChild:group.lastElementChild;
      target.focus({preventScroll:true});target.click();return;
    }
    if (e.key === 'Escape' && !document.querySelector('dialog[open]')) {
      if ($('popup').innerHTML) {
        $('popup').innerHTML = '';
        $('query').blur()
      } else closeModal();
    }
    if (!['paper16','replay23','challenge59'].includes(page) && !document.querySelector('dialog[open]') && e.key === '/' && !e.target.matches('input,textarea,select') && !$('overlay').innerHTML) {
      e.preventDefault();
      $('query').focus();
    }
    if(e.target===$('query')&&!e.isComposing){
      const buttons=[...$('popup').querySelectorAll('button')],active=buttons.findIndex(b=>b.classList.contains('chosen50'));
      if(buttons.length&&['ArrowDown','ArrowUp'].includes(e.key)){
        e.preventDefault();
        buttons[active]?.classList.remove('chosen50');
        const next=buttons[e.key==='ArrowDown'?(active+1)%buttons.length:active<=0?buttons.length-1:active-1];
        next.classList.add('chosen50');next.scrollIntoView({block:'nearest'});
      }else if(e.key==='Enter'){
        const first=buttons[Math.max(0,active)];
        if(active>=0||!['loadNames50','stopNames50'].includes(first?.dataset.a))first?.click();
      }
    }
  });
  // Only the ordered changed signal forms the reference chain. A synchronous operation
  // (adding a position, for example) can replace D without changing this reference.
  let lastFrame50=null,recovering50=false;
  function unpack50(msg){
    const patch=msg.personalDelta50;
    if(patch){
      const book=(msg.state||msg).personal50,original=lastFrame50?.personal;
      if(!book||!original||book.mode!==lastFrame50.mode||patch.base!==lastFrame50.id||!Array.isArray(patch.drop)||!patch.updates)return false;
      const changed=patch.drop.length||Object.keys(patch.updates).length;
      if(changed){
        book.quotes={...original,...patch.updates};
        for(const code of patch.drop)delete book.quotes[code];
        if(Object.keys(book.quotes).length!==patch.count)return false;
      }else book.quotes=original;
    }
    if(!msg.state)return true;
    const {frame50:f,state:s}=msg;
    if(!f){lastFrame50=null;return true;}
    if(f.base&&(lastFrame50?.id!==f.base||lastFrame50.mode!==s.mode))return false;
    for(const key of ['quotes','signals','watch','positions']){
      const changes=f.changes[key];
      if(changes){
        const previous=lastFrame50?.[key];
        if(!Array.isArray(previous)||!Array.isArray(changes))return false;
        const updated=changes.length?previous.slice():previous;
        for(const [i,row] of changes){
          if(!Number.isInteger(i)||i<0||i>=updated.length||!row)return false;
          updated[i]=row;
        }
        s[key]=updated;
      }else if(!Array.isArray(s[key]))return false;
    }
    lastFrame50={id:f.id,mode:s.mode,quotes:s.quotes,signals:s.signals,watch:s.watch,positions:s.positions,personal:s.personal50?.quotes};
    return true;
  }
  async function startup(bridge) {
    api = bridge;
    let activity=0;
    const touch=ev=>{
      if(!ev.isTrusted||Date.now()-activity<3000)return;
      activity=Date.now();
      bridge.activity41?.();
    };
    for(const name of ['pointerdown','pointermove','keydown','wheel','touchstart'])document.addEventListener(name,touch,{capture:true,passive:true});
    $('search').innerHTML = icon('search', 17) +
      '<input id="query" autocomplete="off" placeholder="搜索名称、代码或首字母" maxlength="48" aria-label="搜索股票"><kbd>/</kbd>';
    $('query').oninput = search;
    $('query').onfocus = search;
    api.changed.connect(raw => {
      const msg = JSON.parse(raw);
      window.Guide51.receive(msg);
      if(msg.tool?.name==='backupLocal'&&msg.tool.mode==='demo')
        changingMode?.onBackup?.(msg.tool.data||{});
      if(!unpack50(msg)){
        lastFrame50=null;
        if(!recovering50){
          recovering50=true;
          call('restoreFrame50').catch(err=>toast(err.message)).finally(()=>{recovering50=false;});
        }
        return;
      }
      if(msg.update46){window.updates46.receive(msg.update46);return;}
      if ('progress' in msg) progress = msg.progress;
      if(msg.screenProgress21||msg.screenProgress26)screenProgress=msg.screenProgress21||msg.screenProgress26;
      if(msg.screenResult26&&pendingScreen)pendingScreen(msg.screenResult26);
      if(msg.screenResult21&&pendingScreen)pendingScreen(msg.screenResult21);
      if (msg.message && (page!=='sweep'||msg.state?.scan?.status!=='complete')) toast(msg.message);
      if (!D) return;
      if(msg.scoreProgress50&&D.scoreStatus){
        D.scoreStatus=msg.scoreProgress50;
        document.querySelectorAll('[data-ratings50]').forEach(el=>{el.textContent=scoreProgress(msg.scoreProgress50);});
      }
      if(Number.isInteger(msg.scheduleAlerts31))D.scheduleAlerts31=msg.scheduleAlerts31;
      if(msg.cloudBadge50)D.cloudBadge50=msg.cloudBadge50;
      if(msg.workBadge50){
        const wasBusy=!!D.workBadge50?.progress?.wide50;
        D.workBadge50=msg.workBadge50;
        if(document.activeElement===$('query')&&$('popup').firstElementChild&&
            (wasBusy!==!!msg.workBadge50.progress?.wide50||['listing','wide50','cache50','close50','reports50','studyBars50','expand50'].includes(msg.workChanged50)))search();
      }
      const personal=!msg.state&&msg.personal50?.mode===D.mode;
      if(personal)D.personal50=msg.personal50;
      if(!msg.state&&['star','wallet'].includes(page)&&(personal||['listing','cache50','wide50'].includes(msg.workChanged50)))portfolio.paint(page);
      if(msg.workProgress50&&D.workBadge50)D.workBadge50.progress=msg.workProgress50;
      if((msg.cloudBadge50||msg.workBadge50||msg.workProgress50)&&page==='home'&&!msg.state){
        window.Work50.refreshHome(D);
        if(personal||['listing','cache50','wide50','close50'].includes(msg.workChanged50))home();
      }
      if(typeof msg.quantBadge47==='string'&&D.quantBadge47!==msg.quantBadge47){
        D.quantBadge47=msg.quantBadge47;
        if(page==='home'&&!msg.state)refreshMarket();
      }
      if(msg.scan) {
        D.scan=msg.scan;
        if($('sweepView'))$('sweepView').innerHTML=sweepView();
      }
      if (msg.state) {
        setData(msg.state);
        if (extensions[page]||['center17','minute18','plan19'].includes(page)||lab.pages[page]||multi.pages[page]||deskPages.includes(page)||page === 'settings' || (page === 'study' && $('studyResult'))) shell();
        else refreshMarket();
      } else if (msg.jobs) {
        D.jobs = msg.jobs;
        if(page==='home')window.DeskPrefs50.paint(D);
        shell()
      } else if(Number.isInteger(msg.scheduleAlerts31)){
        if(page==='radar'&&tabs.radar==='触发记录')refreshMarket();else shell();
      } else footer();
      if(msg.state&&page==='plan19')window.refreshRisk19();
      for(const ext of Object.values(extensions))window[ext.receive]?.(msg);
      window.receiveMinute18(msg);
      window.receiveCenter17(msg);
      window.receiveAdjust17(msg);
      desk.receive(msg);
      multi.receive(msg);
      lab.receive(msg);
      if(msg.state&&page==='archive'&&msg.state.scan?.status==='complete'&&msg.state.report?.date!==document.querySelector('[data-archive-filter=date]')?.value&&msg.message)desk.loadArchive();
      const preview=$('overlay').querySelector('[data-op461]')?.dataset.op461;
      if (preview && msg.state && !window.opening461.detail(preview)) closeModal();
      if (!preview && msg.detail === detailCode && detailCode) detail(msg.detail, false).catch(e => toast(e.message));
      if (msg.message && detailCode && !Q[detailCode] && !D.jobs.includes('detail')) closeModal();
    });
    try {
      setData(await call('init',{frames50:true}));
      if(D.preferences35?.home==='cockpit35')navigate('cockpit35');else render();
      window.updates46.receive(await call('updates46',{action:'status'}));
    } catch (err) {
      toast(err.message)
    }
  }
  new QWebChannel(qt.webChannelTransport, channel => startup(channel.objects.radar));

})();
