/* Classic market pages and overview cards share one quote snapshot and list position. */
'use strict';
RadarUI.makeMarketBoard = ({model, controls, modal, editor, toast, call, update}) => {
  const {
    $, icon, esc, btn, empty, warn, top, panel, stats, table, row, tab, filter, named, more,
    tag, strategyTag, stateTag, score, star, fixed, sign, pct, color, ratio, num, live,
    quoteTime, sourceLabel, timelyLabels, types, options, field
  } = controls;
  let offset = 0, sectorFilter = '', sort = 'amount', ascending = false;
  const homeCards=RadarUI.makeHomeCards471({
    state:()=>model.data, stocks:()=>model.stocks, quote:code=>model.quotes[code], icon, esc,
    alertList, balance, editor, toast, call, update
  });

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
    if (!model.data.indices.length) return '';
    return `<section class="indices">${model.data.indices.map(q=>`<button class="card" data-code="${q.code}" title="${q.period} · ${esc(quoteTime(q))}">
  <div class="indexTitle">${esc(q.name)} ${icon('right',14)}</div>
  <div class="${color(ratio(q))}"><div class="indexPrice">${fixed(q.price)}</div>
  <div class="delta num"><span>${sign(q.price-q.prev)}</span><span>${pct(ratio(q))}</span></div></div>${spark(q)}</button>`).join('')}</section>`;
  }

  const scoreProgress=({remaining,total,issue})=>issue||`正在核对经典评分 · ${fixed(total-remaining,0)} / ${fixed(total,0)} 只`;
  function pickTable(list, mini = false) {
    if(model.data.scoreStatus)return `<div class="sr-empty" role="status"><span data-ratings50>${esc(scoreProgress(model.data.scoreStatus))}</span><small>完成后显示完整排名，可先查看行情和每日推荐。</small></div>`;
    if (!list.length) return empty(live()&&model.data.stale?'暂无符合时效与策略要求的样本':'本期暂无符合筛选条件的股票', btn('nav', '查看筛选配置', 'link', '', 'settings'));
    return table(['股票名称', '最新价', '涨跌幅', '策略类型', '评分', ...(mini ? [] : ['风险']), '当前状态', '自选'], list.map((s,
    i) => {
      const q = model.quotes[s.code];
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
   const q=model.quotes[a.code]||{name:a.code}, msg=a.message.split(' · ').at(-1),fall=/跌幅|低于|回撤/.test(msg), percent=msg.includes('%');
   return `<button data-code="${a.code}" class="alert" title="${esc(a.message)}">
   <span class="badge ${percent?'pulse':fall?'fall':''}">${icon(percent?'activity':fall?'drop':'up',18)}</span>
   <div class="info"><div class="line"><span class="stockname">${esc(q.name)}</span><span class="num">${a.time.slice(11,16)}</span></div>
   <small>${esc(msg.split('，')[0])}</small></div></button>`;
 }).join('')}</div>`;
  }

  function sectors() {
    const groups = new Map();
    for (const q of model.stocks.filter(validSample)) {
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
    const custom=model.data.personal50?.quotes?.[code];
    return custom&&model.quotes[code]?{...model.quotes[code],...custom}:model.quotes[code];
  }

  function holdings(positions = model.data.positions) {
    const book=model.data.personal50||{};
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
    const visible=value=>model.hidden?'••••':num(value,false);
    const hide=`<button class="dim" data-a="hide" aria-label="${model.hidden?'显示金额':'隐藏金额'}">${icon(model.hidden?'eyeoff':'eye',15)}</button>`;
    const mix=model.hidden?'':`<div class="scalebar">${list.map((p,i)=>`<i style="width:${p.mv/mv*100}%;background:${palette[i%6]}"></i>`).join('')}</div>
      <div class="legend">${list.slice(0,4).map((p,i)=>`<span><i class="dot" style="color:${palette[i%6]}"></i>${esc(p.q.name)}</span>`).join('')}</div>`;
    const coverage=`${esc(day.slice(5))} · 已估值 ${list.length} 只 · 当日可比 ${dayCount} 只`+
      (missing?` · 另有 ${missing} 只待补行情`:'')+(pending>missing?` · ${pending-missing} 只待核价`:'');
    return `<div class="balance"><div class="flex smallGap"><small>${filtered?'匹配持仓市值':'持仓市值'}（元）</small>${hide}</div>
      <div class="value num">${model.hidden?'••••••':fixed(mv)}</div>
      <div class="split"><div><small>当日参考盈亏</small><h3>${visible(today)}</h3></div><div><small>累计浮盈亏${gainCount<list.length?' · 部分':''}</small><h3>${visible(gain)}</h3></div></div>
      <small class="${pending||dayCount<list.length?'gold':'dim'}">${coverage}</small>${mix}</div>`;
  }

  function validSample(q) {
    return !['已过期','日期未知'].includes(q.quality) && q.volume>0 && q.price>0 && q.prev>0;
  }
  function breadth(scope) {
    const list=scope?[]:model.stocks.filter(validSample), n=scope?.count||list.length;
    const up=scope?scope.up:list.filter(q=>q.price>q.prev).length;
    const down=scope?scope.down:list.filter(q=>q.price<q.prev).length;
    const flat=n-up-down, c=model.data.calendar;
    return panel(`<div class="srMarketBar"><strong>${scope?'沪深快照':'样本涨跌'}</strong>
        ${n?`<span class="up">涨 ${up}</span><div class="srMeter">${[up,flat,down].map((count,i)=>count?`<i style="flex:${count};background:var(--${['red','muted','green'][i]})"></i>`:'').join('')}</div>
          <span class="dim">平 ${flat}</span><span class="dn">跌 ${down}</span>`:'<div class="grow dim">暂无有效样本</div>'}
        ${scope?tag(scope.quality+' · '+scope.last.slice(5,16),scope.quality==='已过期'?'wait':''):live()?tag(c.label,c.session?'good':'wait')+`<small class="srNext">下个交易日 ${c.next}${c.nextManual?'（手动）':c.nextVerified?'':'（推算）'}</small>`:tag('示例样本','wait')}
        </div>`);
  }
  function homeIndices(scope){
    if(!scope?.indices?.length||model.data.indices.length&&model.data.indices.some(q=>q.time>=scope.last))return indices();
    return `<section class="indices">${scope.indices.map(q=>`<div class="card" title="${esc(sourceLabel(q.source)+' · '+q.time)}">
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
      return `<div class="w50-idea">${open}${RadarUI.Work50.name(p)}
        <button data-a="homeIdea50" data-v="${kind}" class="w50-reason" title="${esc(p.risk)}">
          <b>${esc(p.points.slice(0,2).join(' · '))}</b><small>${esc(p.watch)}</small></button>
        <div class="w50-close"><b>${fixed(p.price)}</b>${num(p.change)}</div>${RadarUI.Work50.watch(p.code)}</div>`;
    }).join('');
    return top('每日推荐',btn('homeSwitch50','经典精选','more','','classic')+more('ideas50'),'ideas50',tag(r.day+' 收盘'))+
      `<div class="w50 w50-home-leads">${rows}<small>各周期展示 1 只。点选依据查看同组候选与风险，价格取当日收盘。</small></div>`;
  }

  function homeFollow(scope){
    const term=$('s51watch')?.value.trim().toLowerCase()||'';
    const list=model.data.watch.filter(w=>w.group!=='黑名单'&&(!term||w.code.includes(term)||model.quotes[w.code]?.name?.toLowerCase().includes(term)));
    const liquid=!term&&!list.length&&scope?.liquid?.length;
    const data=liquid?scope.liquid:list.slice(0,5).map(w=>({...model.data.watchLines51?.[w.code],...(personalQuote(w.code)||model.data.workBadge50?.unpriced?.[w.code]||{code:w.code,name:'待补行情'})}));
    const title=liquid?'成交活跃':'我的自选';
    // Names open the stock page. Only rows that need something get a button of their own.
    const act=liquid||data.some(q=>!q.price);
    const tools=(model.stocks.length?btn('homeSwitch50','板块热度','more','','heat'):'')+
      btn('watch','添加自选','more','add')+more('star',liquid?'我的自选':'查看全部');
    const info=liquid?tag('快照 · '+scope.last.slice(5,16)):tag(list.length+' 只');
    return top(liquid?title:'',tools,liquid?'market50':'',info)+(!data.length?empty(term?'没有匹配的自选股票。':'加入自选后，可在这里看价格与涨跌。',btn('nav','浏览沪深行情','link','','market50')):
      table(['名称','最新价','涨跌幅',liquid?'成交额':'报价时点',...(act?['操作']:[])],data.map(q=>row(model.quotes[q.code]?q.code:'',[
        RadarUI.Work50.name(q),fixed(q.price),q.price&&q.prev?num(ratio(q)):'—',liquid?fixed(q.amount/1e8)+' 亿':q.time?
          `<div class="s51-spark" title="${esc(q.period||'历史样本')}">${q.line?.length>1?spark(q):''}${clockLabel(q)}</div>`:'—',
        ...(!act?[]:[liquid?RadarUI.Work50.watch(q.code):q.price?'':btn('watch','编辑','link','',q.code)])
      ]))));
  }

  function home() {
    const experiment=live()&&model.data.quantBadge47?'<div class="line">'+btn('nav','AI 自动交易 · '+esc(model.data.quantBadge47),'link','quant47','quant47')+'<small>独立模拟账户</small></div>':'';
    const calendarHint=experiment+(live()&&model.data.calendar.notice?'<div class="line"><small>'+esc(model.data.calendar.notice)+'</small>'+more('center17','交易日历')+'</div>':'');
    // Keep the search fields and drafts mounted across market snapshots.
    if (!$('home471') || $('home471').dataset.mode !== model.data.mode) {
      const card = (op,title,right,ico) => `<section class="panel home-card" data-home-card="${op}">
        ${top(title,btn(op,op==='rule'?'添加监测':'添加持仓','more home-add','add')+right,ico)}
        ${homeCards.field(op)}</section>`;
      $('main').innerHTML=RadarUI.Workspace51.homeShell(model.data.mode,
        card('rule','',btn('inbox','查看全部'+icon('right',14),'more'),'radar'),
        card('position','',more('wallet','持仓详情'),'wallet'));
      $('s51watch').oninput=ev=>{
        if(ev.isComposing)return;
        model.tabs.homeHeat='watch';
        $('homeHeat471').innerHTML=homeFollow(model.data.workBadge50?.scope);
      };
    }
    const scope=model.data.workBadge50?.scope;
    const hasWide=live()&&scope?.count>0;
    const wide=hasWide&&(scope.quality!=='已过期'||!model.stocks.some(validSample))?scope:null;
    const recommendation=model.data.workBadge50?.close;
    const unloaded=live()&&!model.stocks.length&&!hasWide&&!recommendation?.n;
    const firstVisit=unloaded&&model.data.opening&&!model.data.opening.rows.some(r=>r.close||r.prev||r.halt||r.matched||r.indicative);
    const opening=RadarUI.opening461.panel(firstVisit);
    $('home471').classList.toggle('home-unloaded',unloaded);
    if (unloaded) {
      const notice=model.data.calendar.session ? esc(model.data.phase)+' · 点击「获取行情」同步报价和日线。'
        : esc(model.data.calendar.label)+'　·　下个交易日 '+esc(model.data.calendar.next)+(model.data.calendar.nextManual?'（手动）':model.data.calendar.nextVerified?'':'（推算）')+'。休市期间可手动刷新，查看上次收盘数据。';
      $('homeIntro471').innerHTML=opening ? opening+calendarHint+(firstVisit?RadarUI.DeskPrefs50.empty():'')
        : calendarHint+warn(notice)+RadarUI.DeskPrefs50.empty();
      $('s51indices').replaceChildren();
      $('homePicks471').innerHTML=empty('获取上次收盘数据后可生成每日推荐。',more('ideas50','打开每日推荐'));
      $('homeHeat471').innerHTML=homeFollow(null);
    } else {
      const first=!live()&&!model.data.preferences35?.guide41;
      $('home471').classList.toggle('home-first',first);
      const choice=(op,name,text,ico,primary='')=>`<button type="button" data-a="${op}" class="m61-choice ${primary}">${icon(ico,26)}<b>${name}</b><small>${text}</small></button>`;
      const intro=first?panel(`<h2>想从哪里开始？</h2><div class="m61-choices">
        ${choice('firstLive61','看真实行情','联网获取沪深公开行情。没有数据时会先引导同步，免费行情可能有延迟。','market50','main')}
        ${choice('dismissGuide41','先看示例','用虚构的股票数据熟悉功能，不联网。随时可在右上角切换。','replay23')}</div>
        <small>两种数据分开保存，自选和持仓互不影响。</small>${btn('startGuide41','查看快速上手','link','manual41')}`,'welcome41'):'';
      $('homeIntro471').innerHTML=opening+intro+calendarHint+closeNotice();
      // Onboarding hides every card. The chosen library renders them after the choice is saved.
      if(first)return RadarUI.Workspace51.arrange();
      $('s51indices').innerHTML=homeIndices(wide)+breadth(wide);
      const daily=recommendation?.n&&(model.tabs.homeIdeas?model.tabs.homeIdeas==='daily':live());
      $('homePicks471').innerHTML=daily?homeIdeas(recommendation):
        top('经典精选',(recommendation?.n?btn('homeSwitch50','每日推荐','more','','daily'):'')+more('multi','多策略选股'),'spark',tab('home'))+
        pickTable(filter('home',model.data.picks).slice(0,5),true);
      const showWatch=model.tabs.homeHeat!=='heat';
      $('homeHeat471').innerHTML=showWatch||!model.stocks.length?homeFollow(wide):
        top('板块热度',btn('homeSwitch50','我的自选','more','','watch')+more('sector'),'grid')+heat();
    }
    RadarUI.Work50.refreshHome(model.data);
    homeCards.refresh();
    RadarUI.Workspace51.focus();
    RadarUI.Workspace51.arrange();
  }

  function noData() {
    return panel(empty(model.data.jobs.some(k=>['tick','market','refresh','scan'].includes(k)) ? '正在获取沪深行情…' : esc(model.data.status || '联网库中还没有报价'),
      `<div class="btns">${btn('refresh','获取行情','primary','refresh')}${live()?btn('nav','检查行情源','btn','activity','center17')+btn('lastCloseHelp41','上次收盘帮助','btn','manual41'):''}${btn('import','导入日线 CSV') + btn('switch','返回演示','btn','','demo')}</div>`
      ));
  }


  function pagination(n) {
    return `<div class="line pagination"><small>共 ${n} 条　当前第 ${Math.floor(offset/50)+1} / ${Math.max(1,Math.ceil(n/50))} 页</small><div class="flex">
 <button data-a="prev" class="btn" ${!offset?'disabled':''}>上一页</button><button data-a="next" class="btn" ${n<=offset+50?'disabled':''}>下一页</button></div></div>`;
  }

  function market() {
    const opening=RadarUI.opening461.panel();
    if (opening&&!model.stocks.length) return opening;
    const list = sectorFilter ? (sectors().find(s => s.name === sectorFilter)?.list || []) : [...model.stocks];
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
    const isAll = model.tabs.scope === '评分列表',
      base = isAll ? [...model.data.signals].sort((a, b) => b.score - a.score) : model.data.picks;
    const list = filter('select', base);
    offset=Math.min(offset,Math.max(0,Math.floor((list.length-1)/50)*50));
    return `<div class="toolbar">${tab('scope',['策略精选','评分列表'])}${tab('select')}<div class="grow"></div>${btn('nav','盘后全市场扫描','btn','activity','sweep')+btn('nav','筛选配置','btn','settings','settings') + (live()?btn('scan','扫描成交活跃股','primary','select'):'')}</div>` +
      stats([
        ['精选数量', model.data.scoreStatus?'—':model.data.picks.length],
        ['条件满足', model.data.scoreStatus?'—':model.data.picks.filter(s => s.status === '条件满足').length],
        ['已评分股票', model.data.scoreStatus?'计算中':new Set(model.data.signals.map(s => s.code)).size],
        ['入选门槛', model.data.config.minScore + ' 分']
      ]) +
      warn(`本地样本 · ${model.data.phase} ${esc(model.data.latest||'')}。仅从已载入且时效合格的股票中筛选，每种风格最多 5 只。完整扫描结果见「盘后扫描」。`) +
      panel(top(isAll ? '全部评分' : '策略精选',
        `<small>共 ${list.length} 条 · 已载入 ${model.stocks.length} 只，日线不足 60 根等情况不参与评分</small>`) + pickTable(list.slice(
        offset, offset + 50)) + (list.length > 50 ? pagination(list.length) : ''));
  }


  function clockLabel(q){
    const stale=!timelyLabels.has(q.quality);
    return `<div class="stamp ${stale?'gold':'dim'}" title="${esc(quoteTime(q))} · ${esc(sourceLabel(q.source)||'来源待核对')}">${esc(q.quality)}　${esc(q.time?.slice(5)||q.ticktime||'—')}</div>`;
  }

  function closeNotice(){
    const c=model.data.closing;
    if(!live()||!c?.day||c.day!==model.data.time.slice(0,10)||c.complete||model.data.jobs.includes('refresh')||!c.missing.length)return '';
    return `<div class="notice line"><div>收盘更新还缺 ${c.missing.length} 只 · ${esc(c.missing.slice(0,6).join('、'))}${c.missing.length>6?' …':''}
    <div class="small">${c.next?'将于 '+esc(c.next)+' 自动补查':'本轮自动补查已结束，请检查行情源或停牌状态'}</div></div>
    ${btn('refresh','重新获取','btn','refresh')}</div>`;
  }

  function sweepView(){
    const s=model.data.scan||{};
    const active=model.data.jobs.includes('sweep');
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
      <div class="scanFoot line"><small>已下载 ${s.downloaded||0} 只　·　沪深主板${(s.config?.growth??model.data.config.growth)?'、创业板':''}${(s.config?.tech??model.data.config.tech)?'、科创板':''}　·　其中日线不足 ${s.short||0} 只</small>
      ${s.failed?btn('scanFailures','查看失败代码','link','right'):btn('nav',live()?(model.data.config.auto&&model.data.config.autoSweep?'已开启 15:30 自动扫描':'设置自动扫描'):'筛选设置','link','settings','settings')}</div>`;
    return panel(panelBody,'sweepPanel');
  }

  function sweep(){
    const r=model.data.report;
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
    if(!model.stocks.length)return toast('请先加载个股');
    const [code,style]=String(value||'').split('|');
    if(code&&!model.quotes[code])return toast('当前未载入这只股票，请先刷新行情');
    const q=model.quotes[code]||model.stocks[0];
    const sub=model.data.subscriptions.find(r=>r.code===q.code&&r.style===(style||'短线'));
    const stock=code?`<div class="line">${named(q)}${clockLabel(q)}</div><input type="hidden" name="code" value="${q.code}">`:
        field('股票',RadarUI.StockInput.field(q.code));
    modal('策略状态提醒',`<form data-form="subscribe">${stock}
      ${field('跟踪策略',`<select name="style">${options([['短线','短线 · 放量突破'],['波段','波段 · MA20 回踩']],style)}</select>`)}
      <label class="check"><input name="closeOnly" type="checkbox" ${sub?.closeOnly?'checked':''}>仅在收盘确认后提醒</label>
      ${warn('先记录初始状态。从等待确认变为条件满足时提醒一次。确认后，若跌破当时的失效参考价或风险升高，会提示原条件失效。')}
      <small>${live()?'软件运行时生效。相同股票和策略再次保存会更新已有订阅。':'演示模式只记录当前模拟状态，不会推送真实行情。'}</small>
      <div class="line"><button type="button" class="btn" data-a="close">取消</button><button class="primary">保存策略提醒</button></div></form>`);
  }

  function strategyTable(){
    const entries=model.data.subscriptions;
    if(!entries.length)return empty('还未设置策略提醒。选择一只股票，跟踪确认和失效两个时点。',btn('follow','添加策略提醒','primary','bell'));
    return table(['股票名称','风格','提醒时点','当前状态','原失效参考','最近观察','操作'],entries.map(s=>row(s.code,[
      named(model.quotes[s.code]||{code:s.code,name:'待更新'}),s.style,s.closeOnly?'仅收盘':'盘中及收盘',s.enabled?stateTag(s.status):tag('已暂停','wait'),
      fixed(s.stop),`<small>${esc(s.time?.slice(5)||'等待有效报价')}</small>`,
      btn('toggleStrategy',s.enabled?'暂停':'启用','link','',s.id)+'　'+btn('follow','设置','link','',s.code+'|'+s.style)+'　'+btn('removeStrategy','移除','link','',s.id)
    ],s.style)));
  }

  function follow18(value) {
    if(!model.stocks.length)return toast('请先载入股票');
    const [code,strategy]=String(value||'').split('|');
    const c=code||model.stocks[0].code,rule=strategy||model.data.strategyNames[0];
    const item=model.data.multiWatch.find(r=>r.code===c&&r.strategy===rule);
    modal('多策略提醒',`<form data-form="watch18">
      ${field('监测股票',RadarUI.StockInput.field(c,'监测股票'))}
      ${field('策略',`<select name="strategy">${options(model.data.strategyNames.map((k,i)=>[k,(i<6?'短线':'波段')+' · '+k]),rule)}</select>`)}
      <label class="check"><input type="checkbox" name="closeOnly" ${item?.closeOnly?'checked':''}>仅在收盘确认后提醒</label>
      ${warn('首次取得有效数据时记录状态。之后条件满足、风险升高或跌破锁定的失效参考时提醒。示例数据只供预览。')}
      <div class="line"><button type="button" class="btn" data-a="close">取消</button><button class="primary" type="submit">保存并启用</button></div>
    </form>`);
  }
  function radar(){
    if(model.tabs.radar==='多策略提醒'){
      const list=model.data.multiWatch;
      return `<div class="toolbar">${tab('radar',['监测规则','策略提醒','多策略提醒','触发记录'])}${btn('nav','自定义策略提醒','link','','alerts26')}<div class="grow"></div>${btn('subscribe18','订阅策略','primary','add')}</div>`+
        warn('跟踪 12 项策略。初次观察建立基线，后续仅提醒状态变化。未加载日线、竞价或板块数据时，部分策略需等待数据。')+
        panel(top('多策略订阅',`<small>共 ${list.length} 条</small>`)+(!list.length?empty('可从多策略选股的评分依据中直接订阅，也可在此添加。',btn('nav','多策略选股','btn','spark','multi')):
          table(['股票','策略','提醒时点','状态','失效参考','最近观察','操作'],list.map((s,i)=>row(s.code,[
            named(model.quotes[s.code]||{code:s.code,name:'待更新'}),esc(s.strategy),s.closeOnly?'仅收盘':'盘中及收盘',stateTag(s.state),fixed(s.stop),
            `<small>${esc(s.last?.slice(5,16)||'—')}</small>`,btn('toggle18',s.enabled?'暂停':'启用','link','',i)+'　'+btn('subscribe18','设置','link','',s.code+'|'+s.strategy)+'　'+btn('remove18','移除','link','',s.code+'|'+s.strategy)
          ])))));
    }
    const events=model.tabs.radar==='触发记录', strategy=model.tabs.radar==='策略提醒';
    const list=events?model.data.alerts:strategy?model.data.subscriptions:model.data.rules;
    const info=strategy?'只关注状态变化。确认时锁定失效参考，首次收到数据只建立基线。进入触发记录可还原当时的价格、成交量和依据。':live()?'普通价格规则仅检查交易时间内的有效报价，过期报价不会触发提醒。':'当前为静态示例数据。普通规则会用模拟收盘价检查一次。';
    const title=events?'触发记录':strategy?'策略跟踪':'我的监测';
    return `<div class="toolbar">${tab('radar',['监测规则','策略提醒','多策略提醒','触发记录'])}${btn('nav','自定义策略提醒','link','','alerts26')}<div class="grow"></div>${events?btn('read','全部已读','btn','check'):''}${strategy?btn('follow','添加策略提醒','primary','add'):btn('rule','添加监测','primary','add')}</div>`+
      (events&&model.data.scheduleAlerts31?warn('有 '+model.data.scheduleAlerts31+' 条自动更新提醒待处理　'+btn('nav','查看并重试','link','schedule31','schedule31')):'')+
      warn(info)+panel(top(title,`<small>${events?'展示最近 200 条':'已启用 '+list.filter(r=>r.enabled).length+' 条'}</small>`)+
        (strategy?strategyTable():!list.length?empty(events?'尚无触发记录':'请添加第一条监测规则'):events?
         table(['股票名称','~提醒内容','触发时间','依据','状态'],list.map(a=>row(a.code,[named(model.quotes[a.code]||{code:a.code,name:'待更新'}),'~'+esc(a.message.startsWith(model.quotes[a.code]?.name+' · ')?a.message.slice(model.quotes[a.code].name.length+3):a.message),a.time,a.evidence?btn('evidence','信号快照','link','eye',a.id):'—',a.read?'已读':tag('未读')],a.evidence?.style))):
         table(['股票名称','监测条件','最新价','冷却时间','状态','操作'],list.map(r=>row(r.code,[named(model.quotes[r.code]||{code:r.code,name:'待更新'}),types[r.kind]+' '+r.value+(['above','below'].includes(r.kind)?' 元':'%'),fixed(model.quotes[r.code]?.price),r.cooldown+' 分钟',tag(r.enabled?'已启用':'已暂停',r.enabled?'good':'wait'),
          `<div class="btns" style="justify-content:end">${btn('toggle',r.enabled?'暂停':'启用','link','',r.id)+btn('editRule','编辑','link','',r.id)+btn('remove','删除','link','',r.id)}</div>`])))));
  }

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
        : [named(r), esc(r.date), btn('snapshot', tag(r.strategy), '', '', model.data.records.indexOf(r))];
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
    const list = filter('record', model.data.records);
    return `<div class="toolbar">${tab('record')}<div class="grow"></div><small>${live()?'联网记录':'模拟记录'} · 同一交易日每股每类只记首次入选</small></div>` +
      warn('以记录价为基准，按后续未复权收盘价计算。待收盘或收盘价未经确认时显示「待确认」，缺少数据时显示横线，两者均不计入相应周期统计。点击策略标签查看入选快照。未计成交限制和费用。') + historyTable(list);
  }

  function study() {
    if (!model.stocks.length) return noData();
    return panel(top('单股历史信号研究', '', 'study') + `<form class="toolbar pad" data-form="study">
 ${RadarUI.StockInput.field(model.tabs.studyCode||model.data.picks[0]?.code||model.stocks[0].code,'研究股票')}
 <select name="style" aria-label="策略风格">${options([['短线','短线 · 放量突破'],['波段','波段 · MA20 回踩']],model.tabs.studyStyle)}</select>
 最低评分 <input aria-label="最低评分" name="minScore" required type="number" min="1" max="100" value="${model.data.config.minScore}" style="width:84px">
 <button class="primary">运行研究</button></form>`) +
      warn('达到评分门槛的样本按当日状态分组，默认仅看「条件满足」。涨跌幅统计只使用所选分组中已确认的收盘价。价格未复权，样本可能重叠，未模拟买卖或交易成本。') +
      `<div id="studyResult" class="stack">${panel(empty('请先选择股票并运行研究。至少需要 60 根已确认收盘的日线。'))}</div>`;
  }

  RadarUI.Studio.register('home', {paint: home, refreshOnQuote: true});
  for (const [key, page] of Object.entries({market, select, sweep, radar, study, record})) {
    RadarUI.Studio.register(key, {page, refreshOnQuote: true});
  }
  return {
    home, homeCards, personalQuote, holdings, clockLabel, selectStudyStatus, historyTable,
    follow, follow18, scoreProgress, sweepView,
    resetList(key) {
      offset = 0;
      if (key !== 'market') sectorFilter = '';
    },
    sector(value) { sectorFilter = value; },
    sortBy(key) {
      ascending = sort === key ? !ascending : false;
      sort = key;
      offset = 0;
    },
    step(direction) { offset += direction === 'prev' ? -50 : 50; },
    firstPage() { offset = 0; }
  };
};
