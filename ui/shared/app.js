(() => {
  'use strict';
  const {icon}=RadarUI;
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
    quality30: '数据状态',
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
    schedule31: '自动更新',
    collector41: '后台积累',
    calendar31: '覆盖日历',
    ledger32: '股票池与日线',
    data25: '行情增强',
    tools: '数据管理',
    vault41: '安全与备份',
    manual41: '用户手册',
    settings: '偏好设置'
  };
  const secondaryTitles={model29:'模型设置',tester26:'策略优化与回测',alerts26:'自定义策略提醒',
    coverage52:'历史数据体检',factor53:'多因子策略库',strategy54:'我的策略',lab55:'AI 历史操盘',arena56:'同场对照',
    learn57:'机器学习与组合',challenge59:'实验对照练习',habits59:'交易行为复盘',runtime60:'运行与换机'};
  const extensions=RadarUI.Studio.pages;
  const {register}=RadarUI.Studio;
  const types = {
    above: '股价达到或高于',
    below: '股价达到或低于',
    gain: '涨幅达到',
    loss: '跌幅达到',
    drawdown: '从峰值回撤'
  };
  const groups = ['自选', '重点关注', '等待回调', '等待突破', '黑名单'];
  const styles = ['全部', '短线', '波段'];
  let D, Q, api, stocks, progress = '', noticeTimer;
  let page = 'home', tabs = {}, hideBalance = false;
  let latestQuoteTime, deferredPage, modelOrigin;
  let pendingScreen = null, screenProgress = '', changingMode = null;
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
  // The old identifier belongs to stored quotes and source checks only.
  const sourceLabel = value => typeof value==='string'?value.replaceAll('模拟行情','示例数据'):value;
  const live = () => D.mode === 'live';
  const timelyLabels=new Set(['模拟收盘','盘中','午间快照','收盘快照','上次收盘']);
  function options(list, sel) {
    return list.map(([val, text]) =>
      `<option value="${esc(val)}" ${String(val)===String(sel)?'selected':''}>${esc(text)}</option>`).join('')
  }

  const field = (label, editor) => `<label class="field">${label}${editor}</label>`;

  // Read through to the current library. Neither a form nor a delayed paint should
  // retain the old quotes or selections after a successful library change.
  const model = {
    get data() { return D; },
    get quotes() { return Q; },
    get stocks() { return stocks; },
    get tabs() { return tabs; },
    get page() { return page; },
    get hidden() { return hideBalance; },
    get latestQuoteTime() { return latestQuoteTime; },
    get deferredPage() { return deferredPage; },
    get modelOrigin() { return modelOrigin; },
    get progress() { return progress; },
    get screenProgress() { return screenProgress; }
  };
  const controls = {
    $, icon, esc, btn, empty, warn, top, panel, stats, table, row, tab, filter, named, more, tag,
    strategyTag, stateTag, score, star, starred, fixed, sign, pct, color, ratio, num, live,
    quoteTime, sourceLabel, timelyLabels, types, groups, options, field
  };

  const lab = RadarUI.makeLab16({state:()=>D,here:()=>page,render,navigate,call,toast,btn,live,esc,empty,fixed,pct,icon});
  const stockDialog = RadarUI.makeStockDialog({model, controls, render, toast, call});
  const {modal, closeModal, editor, detail, signalInfo, ideaAlert50} = stockDialog;
  const board = RadarUI.makeMarketBoard({model, controls, modal, editor, toast, call, update});
  const {home, personalQuote, holdings, clockLabel, scoreProgress, sweepView} = board;
  const updateButton =
      '<button id="openUpdate46" data-update46="open" title="软件更新"><span>检查更新</span><span>v7.0.0</span></button>';
  const {shell, footer, search, popup} = RadarUI.makeShell({
    model, controls, call, navigate, closeModal, paperStamp:lab.paperStamp, updateButton
  });
  const desk=RadarUI.makeDesk({state:()=>D,here:()=>page,render,shell,call,update,modal,closeModal,
    navigate,toast,btn,panel,top,stats,warn,empty,row,table,tag,esc,fixed,live});
  const multi = RadarUI.makeWorkbench({state:()=>D,here:()=>page,render,navigate,call,toast,modal,
    closeModal,btn,live,esc,empty});
  const batchEntries=RadarUI.makeEntries50({
    state:()=>D,modal,call,esc,tag,groups:()=>groups,closeModal,
    done:(result,group)=>{
      if(group&&page==='star')tabs.watch=group;
      const input=$('termPersonal50');
      if(input)input.value='';
      if($('personal50'))$('personal50').at=1;
      update(result);
    }
  });
  const portfolio=RadarUI.makePortfolio50({
    state:()=>D,quote:personalQuote,positions:()=>holdings(),hidden:()=>hideBalance,starred,
    groups:()=>tab('watch',['全部',...groups]),tab:()=>tabs.watch,
    clockLabel,star,tag,top,table,row,panel,named,empty,stats,warn,num,ratio,icon,btn,fixed,esc
  });

  register('settings', {page: settings});
  for (const key of ['star', 'wallet']) {
    register(key, {
      paint: () => portfolio.paint(key),
      leave(next) { if (next !== key) portfolio.leave(); },
      refreshOnQuote: true
    });
  }
  for (const key of ['tools', 'mood', 'sector', 'archive']) {
    register(key, {
      page: () => desk.view(key),
      willEnter: key === 'tools' ? params => desk.toolsTab(params?.tab) : undefined,
      enter: () => desk.enter(key)
    });
  }
  for (const group of [multi, lab]) {
    for (const [key, title] of Object.entries(group.pages)) {
      register(key, {
        title, inner: !Object.hasOwn(pages, key),
        page: () => group.view(key), enter: () => group.enter(key)
      });
    }
  }
  const routes = RadarUI.Studio.prepare({...pages, ...secondaryTitles});
  Object.assign(RadarUI, {
    refreshLayout:shell, state:()=>D, here:()=>page, pages:routes.titles, shell, render, navigate,
    modal, closeModal, esc, sourceLabel, fmt:fixed, pct, btn, tag, live, signalInfo, star, starred,
    call, toast, hideBalance:()=>hideBalance, security50, adopt50, loadArchive:desk.loadArchive,
    loadPicks:multi.loadPicks, loadJournal:multi.loadJournal, loadPaper:lab.loadPaper, resetLab:lab.clear,
    resetTools() { RadarUI.IdeaTape50.detach(); routes.reset(); }
  });
  // The old tools page became a dialog. It is still a valid pin and Alt shortcut.
  RadarUI.destinations=()=>({...RadarUI.pages(),tools51:'查找功能'});
  RadarUI.quote51=personalQuote;

  function toast(msg) {
    $('toast').textContent = msg;
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => $('toast').textContent = '', 3800);
  }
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
    dialog.innerHTML='<h2 id="waitDemoHeading50">正在备份示例数据</h2>'+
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
    const unwatch=RadarUI.events.on('visibilitychange',hide);
    try{
      const result=await done;
      if(result.cancelled||transition!==changingMode||D.mode!=='demo')
        throw Error('已取消切换，仍在示例数据');
      if(result.timeout||Date.now()>=deadline)
        throw Error('等待备份超时，仍在示例数据。请在备份完成后重新切换');
      if(!result.daily||result.error)
        throw Error('备份未成功，仍在示例数据。请在「备份与迁移」检查后重试');
    }finally{
      clearTimeout(reveal);
      clearTimeout(expire);
      unwatch();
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
        if(item.dataset.v===code)item.outerHTML=RadarUI.Work50.watch(code);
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
    if(switched||D?.opening?.previous!==state.opening?.previous)RadarUI.opening461.reset();
    if(switched||D?.watch!==state.watch)watches=new Map(state.watch.map(x=>[x.code,x]));
    D = state;
    if(D.platform && document.body.dataset.platform!==D.platform)document.body.dataset.platform=D.platform;
    if(switched){RadarUI.Forms62.reset();hideBalance=D.preferences35?.hideBalance===true;delete tabs.homeIdeas;delete tabs.homeHeat;}
    if(switched&&pendingScreen){
      pendingScreen({error:'已切换行情库'});pendingScreen=null;screenProgress='';
    }
    if(switched){RadarUI.Workspace51.reset();portfolio.leave();RadarUI.DeskReturn50.clear();RadarUI.StockInput.close();desk.clear();multi.clear();lab.clear();RadarUI.resetTools();}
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
    const entry = extensions[page], main = $('main');
    if (main.dataset.page !== page) main.dataset.page = page;
    if (entry.paint) return entry.paint();
    main.innerHTML = `<div class="stack">${entry.page()}</div>`;
  }

  function navigate(k,params={},mark=null) {
    if(!D||changingMode)return;
    if(k==='collector41'&&params?.tab==='settings')k='schedule31';
    if(k==='tools51')return RadarUI.openFinder35();
    const tasks=k==='cockpit35';
    if(tasks)k='home';
    const back=RadarUI.DeskReturn50.visit(page,k,D.mode,mark);
    extensions[page].leave?.(k);
    closeModal();
    clearTimeout(noticeTimer);
    $('toast').textContent='';
    modelOrigin=k==='model29'&&params?.from==='cloud50'?'cloud50':null;
    if(k==='home'&&!tasks&&page==='home')RadarUI.Today65.close(false);
    page = k;
    board.resetList(k);
    extensions[k].willEnter?.(params,!!back);
    render();
    $('main').scrollTop = 0;
    $('nav').querySelector('[data-a=nav].on')?.scrollIntoView({block:'nearest'});
    $('popup').replaceChildren();
    const entered = tasks || back?.tasks65
      ? RadarUI.Today65.open(back?.tasks65 ? {resume65:true} : params)
      : extensions[k].enter?.(params, !!back);
    if(back)RadarUI.DeskReturn50.finish(back,entered,portfolio).catch(()=>toast('未能恢复列表位置'));
  }

  const check = (key, text) =>
    `<label class="check"><input type="checkbox" name="${key}" ${D.config[key]?'checked':''}>${text}</label>`;

  function settings() {
    const source=live()?'联网行情':'示例数据';
    const daily=panel(top('日常设置',btn('switch',live()?'切到示例库':'切到联网库','link','',live()?'demo':'live'),'settings')+
      RadarUI.DeskPrefs50.inline());
    const system=panel(top('筛选与监测','<small>修改后点保存</small>','radar')+`<form class="pad" data-form="settings">
      ${field('精选最低评分（50–100）',`<input type="number" min="50" max="100" required name="minScore" value="${D.config.minScore}">`)}
      <small>适用于经典选股。多策略选股至少 75 分，板块范围与每日推荐共用。</small>
      ${field('交易时段轮询间隔',`<select name="interval">${options([15,30,60,120].map(n=>[n,n+' 秒']),D.config.interval)}</select>`)}
      ${live()?check('autoSweep','自动刷新时，15:30 后扫描全市场')+'<small>首次扫描可能需要较长时间。暂停后需手动继续。</small>':''}
      ${check('desktop','桌面通知')+check('sound','触发时播放系统提示音')}
      ${D.hasTray?'':'<small>当前桌面不支持系统托盘和桌面通知。</small>'}
      <button class="primary">保存设置</button></form>`);
    const models=panel(top('模型与授权','','model29')+`<div class="pad stack">
      <div class="line">AI 投研助手${btn('nav','模型设置','btn','','model29')}</div>
      ${live()?`<div class="line">云端 AI 操盘${btn('cloudSettings50','操盘模型','btn')}</div>`:''}
      <small>云端默认关闭。投研与操盘单独配置。请在发送前核对资料和费用。${live()?'切换或关闭操盘模型会暂停当前实验。':''}</small></div>`);
    const files=panel(top('本机资料',more('tools','备份与恢复'),'database')+`<div class="pad stack">
      ${(D.health41||[]).filter(r=>!r.ok).map(r=>warn(esc(r.name+' · '+r.item))).join('')}
      <div>${source} · 已载入 ${stocks.length} 只 · 参与评分 ${new Set(D.signals.map(s=>s.code)).size} 只</div>
      <small>联网库与示例库分别保存。联网查询时会向公开来源发送证券代码等查询参数，资料可能延迟。</small>
      <div class="btns">${btn('nav','运行与换机','btn','','runtime60')+btn('nav','锁定与加密','btn','','vault41')}</div>
      <details><summary>资料目录、导出与导入</summary>
        <div class="help textselect">${esc(D.path)}<br>${esc(D.status)}</div>
        <div class="btns">${btn('backup','导出数据库','btn','save')+(live()?btn('import','导入日线 CSV','btn','add'):'')}</div>
        ${live()?'<p class="help">使用 UTF-8、不复权价格和以股为单位的成交量，至少两个日期。最后两列可省略。</p><code class="textselect">code,name,date,open,high,low,close,volume,amount,sector</code>':''}
      </details></div>`);
    const about=panel(top('关于观潮','<button class="btn" data-update46="open">软件更新</button>')+
      `<div class="pad help">StockRadar 7.0.0　·　${D.platform==='Windows'?'Windows 64 位':'Linux'} 桌面版<br>每日推荐按规则计算。所有交易均为模拟，软件不连接券商。</div>`);
    return `<div id="prefs63"><div class="stack">${daily}${models}</div><div class="stack">${system}${files}${about}</div></div>`;
  }

  function update(result, msg) {
    if (result.quotes) {
      setData(result);
      render()
    }
    if (msg) toast(msg);
  }

  function acceptDemoChoice() {
    if(live()||D.preferences35?.guide41)return false;
    // A menu selection has the same meaning as the example button on the welcome page.
    // Persist only this flag. A late reply must not replace newer preferences.
    const prefs=D.preferences35={...D.preferences35,guide41:true};
    call('pref35',{guide41:true}).catch(err=>{
      if(D.preferences35===prefs)toast('已进入示例，未能记住选择 · '+err.message);
    });
    return true;
  }

  async function changeLibrary(v, el) {
    if(changingMode)return;
    if(v===D.mode){
      if(acceptDemoChoice()&&page==='home')render();
      return;
    }
    const transition=changingMode={next:el.dataset.a==='switchDesk50'?page:''};
    const shell=$('shell');
    const main=$('main'),previous=document.createDocumentFragment();
    previous.append(...main.childNodes);
    main.innerHTML=empty('正在切换到'+(v==='live'?'联网行情':'示例数据')+'…');
    shell.inert=true;
    shell.setAttribute('aria-busy','true');
    const hint=setTimeout(()=>toast('正在切换到'+(v==='live'?'联网行情':'示例数据')+'…'),250);
    try{
      const state=await switchMode50(v,transition,hint);
      progress='';
      tabs={};
      board.resetList();
      $('query').value='';
      setData(state);
      // Retire any detached password fields after the switch succeeds.
      for(const input of previous.querySelectorAll('input[type="password"]'))input.value='';
    }catch(error){
      main.replaceChildren(previous);
      transition.restored=true;
      throw error;
    }finally{
      clearTimeout(hint);
      changingMode=null;
      shell.inert=false;
      shell.removeAttribute('aria-busy');
      if(transition.restored)extensions[page].switchFailed?.();
    }
    acceptDemoChoice();
    navigate(transition.next||(D.preferences35?.home==='cockpit35'?'cockpit35':'home'));
  }

  async function toggleBalance() {
    const mode=D.mode,hidden=hideBalance=!hideBalance;
    render();
    try{
      const prefs=await call('pref35',{hideBalance:hidden});
      if(mode===D.mode&&hidden===hideBalance)D.preferences35=prefs;
    }catch(error){
      if(mode===D.mode)toast('本次已切换，未能记住金额显示偏好 · '+error.message);
    }
  }

  async function stopUpdates() {
    progress = '';
    if (stockDialog.code && !Q[stockDialog.code]) closeModal();
    update(await call('stop'), '已停止更新');
    if(page==='multi') multi.loadPicks();
  }

  // Only a plain destination can cross the library boundary. Never replay an old form,
  // selection, instrument or confirmation against the newly opened database.
  for(const type of ['click','submit','keydown'])RadarUI.events.on(type,ev=>{
    if(!changingMode)return;
    if(ev.target.closest?.('#waitDemo50')&&(ev.type==='click'||['Enter',' ','Tab','Escape'].includes(ev.key)))return;
    ev.preventDefault();
    RadarUI.events.stop(ev);
    const dest=type==='click'&&ev.target.closest?.('aside [data-a=nav]')?.dataset.v;
    if(dest&&Object.hasOwn(pages,dest))changingMode.next=dest;
  },true);

  RadarUI.bindCommands({
    model, controls, board, stockDialog, desk, multi, lab, batchEntries, call, navigate, render,
    popup, search, update, shell, setData, toast, security50, changeLibrary, toggleBalance, stopUpdates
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
    for(const name of ['pointerdown','pointermove','keydown','wheel','touchstart'])RadarUI.events.on(name,touch,{capture:true,passive:true});
    $('search').innerHTML = icon('search', 17) +
      '<input id="query" disabled autocomplete="off" placeholder="搜索名称、代码或首字母" maxlength="48" aria-label="搜索股票"><kbd>/</kbd>';
    $('query').oninput = search;
    $('query').onfocus = search;
    api.changed.connect(raw => {
      const msg = JSON.parse(raw);
      RadarUI.Guide51.receive(msg);
      // A standalone research delta has no page, footer or market state to refresh.
      if(msg.agentProgress662&&Object.keys(msg).length===1)return;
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
      if(msg.update46){RadarUI.updates46.receive(msg.update46);return;}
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
        RadarUI.Work50.refreshHome(D);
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
        if (extensions[page].refreshOnQuote && !(page === 'study' && $('studyResult'))) refreshMarket();
        else shell();
      } else if (msg.jobs) {
        D.jobs = msg.jobs;
        if(page==='home')RadarUI.DeskPrefs50.paint(D);
        shell()
      } else if(Number.isInteger(msg.scheduleAlerts31)){
        if(page==='radar'&&tabs.radar==='触发记录')refreshMarket();else shell();
      } else footer();
      if(msg.state)extensions[page].refresh?.();
      routes.receive(msg);
      RadarUI.receiveAdjust17(msg);
      desk.receive(msg);
      multi.receive(msg);
      lab.receive(msg);
      if(msg.state&&page==='archive'&&msg.state.scan?.status==='complete'&&msg.state.report?.date!==document.querySelector('[data-archive-filter=date]')?.value&&msg.message)desk.loadArchive();
      stockDialog.receive(msg);
    });
    try {
      setData(await call('init',{frames50:true}));
      $('query').disabled=false;
      if(D.preferences35?.home==='cockpit35')navigate('cockpit35');else render();
      RadarUI.updates46.receive(await call('updates46',{action:'status'}));
    } catch (err) {
      toast(err.message)
    }
  }
  new QWebChannel(qt.webChannelTransport, channel => startup(channel.objects.radar));

})();
