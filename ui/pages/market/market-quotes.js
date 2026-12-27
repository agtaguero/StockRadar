/* Shared, paged market view. Never push the complete exchange list through WebChannel on a tick. */
(() => {
  'use strict';
  const {api,e,n,delta,note,warn,btn,go,tabs,line,block,empty,field,select,register}=RadarUI.Studio;
  const fmt=v=>v==null?'—':n(v,0);
  function reportValues(rows){
    const amounts=[['revenue','营业总收入 / 亿'],['parentProfit','归母净利润 / 亿'],['coreProfit','扣非归母净利润 / 亿']];
    const fields=amounts.concat([['coreGrowth','扣非净利同比'],['basicEps','基本每股收益 / 元'],['bookPerShare','每股净资产 / 元']]);
    const has=(r,k)=>Number.isFinite(r?.[k]);
    const cell=(r,k)=>{
      if(!has(r,k))return '—';
      const v=r[k],amount=amounts.some(([key])=>key===k),val=amount?v/1e8:v;
      const precision=!v||Math.abs(val)>=.01?2:Math.min(12,1-Math.floor(Math.log10(Math.abs(val))));
      const show=n(val,precision)+(k==='coreGrowth'?'%':'');
      return `<span title="${e(v)}${k==='coreGrowth'?'%':' 元'}">${show}</span>`;
    };
    return fields.filter(([k])=>rows.some(r=>has(r,k))).map(([k,label])=>[label,...rows.map(r=>cell(r,k))]);
  }
  function profitContext(r){
    if(!Number.isFinite(r?.parentProfit)||!Number.isFinite(r?.coreProfit))return '';
    if(r.parentProfit>0&&r.coreProfit<0)return warn('归母净利润为正，扣除非经常性损益后为负。请核对本期非经常性损益明细。');
    if(r.parentProfit<0&&r.coreProfit>0)return warn('归母净利润为负，扣除非经常性损益后为正。请核对本期非经常性损益明细。');
    return '';
  }
  const icon=(s,size=18)=>api().icon(s,size);
  const head=(symbol,title,sub,actions='')=>`<div class="w50-head">
    <span class="w50-sign">${icon(symbol,23)}</span><div><h2>${e(title)}</h2>${note(sub)}</div>
    <div class="w50-right">${actions}</div></div>`;
  const direct=(op,code,text,cls='link',ico='')=>`<button type="button" class="${cls}" data-a="direct50" data-op="${e(op)}" data-v="${e(code)}">${ico?icon(ico,15):''}${e(text)}</button>`;
  const name=r=>`<button type="button" class="w50-name" data-a="profile50" data-v="${e(r.code)}"><b>${e(r.name)}</b><small>${e(r.code)}</small></button>`;
  const watch=c=>direct('star',c,api().starred(c)?'已自选':'自选',api().starred(c)?'link gold':'link','star');
  const personal=r=>!api().live()?'':api().btn('watch',api().starred(r.code)?'编辑':'自选','link','',r.code)+api().btn('position','持仓','link','',r.code);
  const pager=(action,page,pages,count)=>line(note(`共 ${fmt(count)} 条　·　第 ${fmt(page)} / ${fmt(pages)} 页`),
    btn(action,'首页','btn',1,page<=1)+btn(action,'上一页','btn',page-1,page<=1)+
    btn(action,'下一页','btn',page+1,page>=pages)+btn(action,'末页','btn',pages,page>=pages));
  const jobNames={checkPool50:'股票池检查',track50:'历次推荐',wide50:'全市场',boardCycle50:'定时排行',cache50:'读取快照',close50:'复盘',reports50:'补充财报',studyBars50:'补充日线',expand50:'自动补资料',detail50:'个股资料',viewport50:'可见行情'};
  function jobs(keys=['wide50','cache50','close50','reports50','studyBars50','expand50']){
    const b=api().state().workBadge50||{},p=b.progress||{},issues=b.issues||{};
    return keys.map(k=>p[k]?`<div class="w50-progress" role="status"><i></i><span data-progress50="${k}">${e(p[k])}</span>
      ${['cache50','viewport50'].includes(k)?'':btn('stop50',k==='boardCycle50'?'停止并关闭定时':'停止','link',k)}</div>`:issues[k]?warn(jobNames[k]+' · '+issues[k]):'').join('');
  }
  function checkup(d){
    const c=d?.checkup;
    if(!c||!(c.checked||c.expired||c.conflicts||c.smallBatches))return '';
    return note(`首轮有效报价 ${fmt(c.initial)} 只 · 补查 ${fmt(c.checked)} 只，补齐 ${fmt(c.recovered)} 只`+
      (c.smallBatches?' · 部分响应缺项，已改用小批查询':'')+
      (c.expired?` · 取齐前过期 ${fmt(c.expired)} 只`:'')+
      (c.conflicts?` · 排除同秒冲突 ${fmt(c.conflicts)} 只`:''));
  }
  function speedLabel(){
    const state=api().state(),v=state.workBadge50?.viewport;
    if(!state.config.auto)return '报价 · 盘中自动刷新已关';
    return '可见报价 · 盘中约 '+(v?.seconds||state.config.interval)+' 秒'+(v?.retry?' · 放慢至 '+v.retry.slice(11)+' 再试':'');
  }
  const speed=()=>api().live()?api().btn('dailySettings50',speedLabel(),'link w50-speed','','rate'):'';
  function rankingLabel(){
    const state=api().state(),r=state.workBadge50?.ranking;
    if(!r?.minutes)return '排行 · 手动';
    const next=!state.config.auto?'自动刷新已关':r.stopped?'本时段已暂停':
      r.running?'核对中':r.retry?r.retry.slice(11,16)+' 后重试':'';
    return '排行 · '+r.minutes+' 分钟'+(next?' · '+next:'');
  }
  const openLabel=()=>api().state().workBadge50?.autoProfile?'资料 · 打开时更新本栏':'资料 · 手动更新';
  const profileRate=()=>api().live()?api().btn('dailySettings50',openLabel(),'link w50-open-rate','','profile'):'';
  const ranking=()=>api().live()?api().btn('dailySettings50',rankingLabel(),'link w50-ranking','','ranking'):'';
  function paintRate(){
    for(const el of document.querySelectorAll('main .w50-open-rate'))el.textContent=openLabel();
    for(const el of document.querySelectorAll('main .w50-ranking')){
      const label=rankingLabel();
      if(el.textContent!==label)el.textContent=label;
    }
    for(const el of document.querySelectorAll('main .w50-speed')){
      const label=speedLabel();
      if(el.textContent!==label)el.textContent=label;
    }
  }
  const apply=badge=>{if(badge)api().state().workBadge50=badge;};
  const stop=async key=>apply(await api().call('stopWork50',{name:key}));
  const progress=(root,msg)=>{
    if(!root()||!msg.workProgress50)return;
    for(const el of root().querySelectorAll('[data-progress50]')){
      const text=msg.workProgress50[el.dataset.progress50];
      if(text)el.textContent=text;
    }
  };
  function replace(el,html){
    if(el&&el._markup!==html){el.innerHTML=html;el._markup=html;}
  }
  function preserve(root,draw){
    const el=root();
    if(!el)return;
    const view=RadarUI.DeskReturn50.reading(el);
    draw();
    RadarUI.DeskReturn50.restore(root(),view);
  }
  function refreshHome(s){
    RadarUI.Workspace51.pulse();
    const el=document.getElementById('workbench50');
    if(!el)return;
    RadarUI.DeskPrefs50.paint(s);
    const {close:r,scope,progress:p,config}=s.workBadge50||{}, live=s.mode==='live';
    const cloud=s.cloudBadge50||{};
    const card=(k,title,text,style='')=>`<button class="w50-shortcut ${style}" type="button" data-a="nav" data-v="${k}">
      <span>${icon(k,19)}</span><div><b>${e(title)}</b><small>${e(text)}</small></div>${icon('right',14)}</button>`;
    const market=scope?.count?`已收录 ${fmt(scope.count)} 只`:scope?.listed?`可查 ${fmt(scope.listed)} 只资料`:live?'查看全市场快照':'查看模拟样本';
    const info=r?.n?`${r.day.slice(5)} · ${r.trend}`:live?(config?.enabled?'收盘后自动生成':'查看过往报告'):'查看示例';
    const count=r?.selected;
    const ideas=count?`入选 短${count.short} 波${count.swing} 长${count.long}`:'短线 · 波段 · 长线';
    const stage=cloud.status==='paused'?'已暂停 · 查看恢复方式':cloud.status==='running'?'运行中 · 已结 '+cloud.days+' / 5 日':cloud.label;
    const run=live?(cloud.issue||cloud.task||stage||'10 万虚拟金 · 5 日'):'了解 10 万元实验';
    replace(el,card('market50','沪深行情',p?.wide50||market)+card('review50','收盘复盘',p?.close50||p?.expand50||info)+
      card('ideas50','每日推荐',ideas,'amber')+card('cloud50','云端 AI 操盘',run,'teal'));
  }
  let heartbeat=0,observe=null,settled=0,reading=null;
  function scheduleColumn(){
    clearTimeout(settled);
    if(!reading||!api().live()||!api().state().workBadge50?.autoProfile)return;
    const current=reading;
    const run=async()=>{
      if(current!==reading||api().here()!=='profile50'||!api().live()||document.hidden)return;
      try{
        const {wait}=await api().call('readVisible50',current);
        if(wait>0&&current===reading&&api().state().workBadge50?.autoProfile)
          settled=setTimeout(run,wait+80);
      }catch(err){if(current===reading)api().toast(err.message);}
    };
    settled=setTimeout(run,700);
  }
  const unfollow=()=>api().call('watchQuotes50',{codes:[]}).catch(()=>{});
  function clearHeartbeat(){
    const active=!!heartbeat;
    clearInterval(heartbeat);
    clearTimeout(settled);
    // A delayed readVisible50 reply belongs to the previous visit.
    heartbeat=0;reading=null;
    return active;
  }
  const suspend=()=>{if(clearHeartbeat()&&api().live())unfollow();};
  function leave(){
    observe?.();observe=null;
    suspend();
  }
  function follow(codes,detail=false,page=detail?'profile50':'market50',timeline=false,funds=false,column=''){
    if(!api().live()||api().here()!==page)return;
    observe?.();clearHeartbeat();
    const refresh=()=>{
      if(document.hidden||api().here()!==page||!api().live())return;
      const personal=page==='star'||page==='wallet'?page:'';
      return api().call('watchQuotes50',{codes,detail,timeline,funds,column,personal,ranking:page==='market50'}).catch(()=>{});
    };
    const enter=()=>{
      if(heartbeat||document.hidden)return;
      if(column&&detail)reading={code:codes[0],column};
      heartbeat=setInterval(refresh,35000);
      const task=refresh();scheduleColumn();return task;
    };
    observe=RadarUI.events.onPage(page,'visibilitychange',()=>document.hidden?suspend():enter());
    return enter();
  }
  RadarUI.Work50={reportValues,profitContext,checkup,head,direct,watch,name,fmt,icon,pager,jobs,stop,apply,progress,preserve,refreshHome,leave,follow,speed,paintRate,personal,profileRate,scheduleColumn};
  const sortNames={amount:'成交额',pct:'涨跌幅',price:'最新价',volume:'成交量',open:'今开',high:'最高',low:'最低',turnoverPct:'换手率',capYi:'总市值',peHint:'PE',pbHint:'PB',code:'证券代码'};
  const groups={tape:['open','high','low','volume'],value:['turnoverPct','peHint','pbHint','capYi']};
  const heads={...sortNames,code:'股票',amount:'成交额 / 亿',volume:'量 / 万股',capYi:'总市值 / 亿'};
  const sources={tape:'看开盘、最高、最低和累计成交量',value:'查看当次报价提供的换手率、PE、PB 和总市值'};
  const direction=s=>s.order==='desc'?'↓ 降序':'↑ 升序';
  const orderInput=s=>`<div class="sr-field w50-order"><span>排序方式</span><div>
      <select name="sort50" aria-label="排序方式">${Object.entries(sortNames).map(([k,v])=>`<option value="${k}" ${k===s.by?'selected':''}>${v}</option>`).join('')}</select>
      <button type="button" class="btn" data-market-order title="切换升降序">${direction(s)}</button></div></div>`;
  const columns=s=>`<div class="seg w50-fields" role="group" aria-label="行情列">
    ${[['tape','量价'],['value','估值']].map(([k,label])=>`<button type="button" class="${s.fields===k?'on':''}" data-market-fields="${k}" title="${sources[k]}" aria-pressed="${s.fields===k}">${label}</button>`).join('')}</div>`;
  const sides={all:'全部',up:'上涨',down:'下跌',unknown:'无报价'};
  const scopes={all:'全部股票',watch:'仅自选',held:'仅持仓'};
  const query=s=>({term:s.term,side:s.side,by:s.by,order:s.order,page:s.at,scope:s.scope,sector:s.sector,preview:true});
  async function pull(s,passive=false){
    const version=++s.serial;
    const r=await api().call('market50',query(s));
    if(s!==market.state()||version!==s.serial)return false;
    // Restoring the window already restarted the heartbeat for the displayed list.
    const codes=r.rows.map(t=>t.code),prior=s.data?.rows;
    const same=passive&&prior?.length===codes.length&&prior.every((row,i)=>row.code===codes[i]);
    s.data=r;s.at=r.page;
    // A new ranking may eject the highlighted stock. Never move an armed
    // action to another code unless the user changes the view or selects it.
    if(!r.rows.some(row=>row.code===s.active65))
      s.active65=passive&&s.active65!==''?null:r.rows[0]?.code||'';
    apply(r.badge);
    if(market.root()&&!same)follow(codes);
    return true;
  }
  const ticker=r=>{
    if(r.noTrade){
      const t=r.noTrade,info=`${RadarUI.sourceLabel(t.source)} · ${t.time} 量额均为 0，原因以公司公告为准`;
      return `<span class="w50-price" title="${e(info)}">${r.price?n(r.price):'—'}</span><small class="gold" title="${e(info)}">${r.price?'旧价 '+e(r.time.slice(5,10))+' · ':''}无成交</small>`;
    }
    const stale=['已过期','日期未知','无报价','报价冲突'].includes(r.quality);
    const hint=r.time?[RadarUI.sourceLabel(r.source)||'',r.time,r.quality,r.rankedAt&&r.rankedAt!==r.time?'排序报价 '+r.rankedAt:''].filter(Boolean).join(' · '):r.quality;
    const time=stale&&r.quality==='已过期'&&r.time?r.time.slice(5,10)+' 过期':stale?r.quality:(r.time||'').slice(11);
    return `<span class="w50-price ${stale?'dim':''}" title="${e(hint)}">${n(r.price)}</span>`+
      `<small title="${e(hint)}" class="${stale||r.preview?'gold':'dim'}">${r.preview?'核对中 · ':''}${e(time)}</small>`;
  };
  function toolbar(s){
    const b=api().state().workBadge50||{},p=b.progress||{},q=b.scope||{};
    const busy=!!(p.cache50||p.wide50||p.reports50||p.studyBars50||p.expand50||p.close50),cat=b.catalog||{};
    const pending=Math.max(0,q.listed-q.count-(q.zeroVolume||0));
    const source=s.data.demo?'离线合成样本 · 仅供练习':q.observed?
      `${RadarUI.sourceLabel(q.source)} · ${fmt(q.count)} / ${fmt(q.listed)} 只 · 快照 ${q.observed}`:
      q.listed?`${RadarUI.sourceLabel(q.source)} · ${q.date} · 可查 ${fmt(q.listed)} 只资料，${p.wide50&&!b.namesOnly?'正在分批核对报价':'暂无全市场报价'}`:'先取名录即可按名称搜索，也可直接更新全市场。';
    const tools=go('star','我的自选','btn')+go('wallet','持仓管理','btn')+
      (s.data.demo?api().btn('switchDesk50','切换联网','primary','database'):btn('names','只取名录','btn','',busy)+btn('wide','更新全市场','primary','',busy,'refresh'));
    return head('market50','沪深 A 股',source,tools)+jobs(['wide50','boardCycle50','cache50','close50','reports50','studyBars50','expand50','viewport50'])+
      (cat.listed&&q.observed&&cat.date!==q.date?note(`可查询 ${cat.date} 沪深名录 · ${fmt(cat.listed)} 只`):'')+
      (p.wide50&&!b.namesOnly?note('核对中的报价仅供查看，更新完成后才会重新排序。'):'')+
      (q.zeroVolume||pending?line(note([q.zeroVolume&&`${fmt(q.zeroVolume)} 只无成交`,pending&&`${fmt(pending)} 只未核实`].filter(Boolean).join(' · ')),btn('missing','查看无报价股票','link')):'')+
      checkup(q)+(cat.warning||q.warning?warn(cat.warning||q.warning):'')+line(speed()+ranking()+note(s.data.demo?'可按名称、代码或拼音首字母查询。':'按快照筛选和排序。过期报价只供查阅。'),
      go('market','行情中心')+go('assets25','ETF 与北交所'));
  }
  const compareSelector=s=>line(note(s.selected.length?'已选 '+s.selected.join('、'):'↑ ↓ 选股 · 回车查看 · 空格对比 2–5 只'),
    (s.selected.length?btn('clear','清空','link'):'')+btn('compare','对比资料','btn','',s.selected.length<2));
  const jump=({page,pages,total})=>`<form class="w50-jump" data-submit="jump">
    <small aria-live="polite">共 ${fmt(total)} 只</small>
    ${pages===1?'':btn('page','上一页','link',page-1,page<=1)+
      `<input name="to" inputmode="numeric" maxlength="4" value="${page}" autocomplete="off" aria-label="跳至第几页"><small>/ ${pages} 页</small>`+
      '<button type="submit" class="link">跳转</button>'+btn('page','下一页','link',page+1,page>=pages)}</form>`;
  const columnKeys=s=>['code','price','pct','amount',...groups[s.fields]];
  function header(s,k){
    const sorted=k===s.by,asc=sorted?s.order==='desc':k==='code';
    const title=`按${sortNames[k]}${asc?'升序':'降序'}排列 · 快照排序`;
    return `<th scope="col" ${sorted?'aria-sort="'+(asc?'descending':'ascending')+'"':''}><button type="button"
      data-quote-sort="${k}" title="${title}" aria-label="${title}">${heads[k]}<span aria-hidden="true">${sorted?(asc?'↓':'↑'):'↕'}</span></button></th>`;
  }
  const headings=s=>columnKeys(s).map(k=>header(s,k)).join('');
  function scaled(value,unit,label){
    if(!Number.isFinite(value))return '—';
    const shown=value/unit,places=shown>0&&shown<.01?Math.min(10,1-Math.floor(Math.log10(shown))):2;
    return `<span title="${e(n(value,label==='股'?0:2))} ${label}">${n(shown,places)}</span>`;
  }
  function optional(r,k){
    if(r.quality==='报价冲突')return '—';
    if(k==='volume')return r.volumeConflict?'<span class="gold" title="成交量单位与成交额、价格不符">待核对</span>':scaled(r.volume,1e4,'股');
    if(!Number.isFinite(r[k]))return '—';
    return n(r[k])+(k==='turnoverPct'?'%':'');
  }
  const cells=(r,s)=>[
    `<div class="w50-cell"><input type="checkbox" data-compare50="${e(r.code)}" aria-label="对比 ${e(r.name)}"
      tabindex="-1" ${s.selected.includes(r.code)?'checked':''}>
      <span class="w50-name" role="link" data-a="profile50" data-v="${e(r.code)}" title="查看个股资料">
        <b>${e(r.name)}</b><small>${e(r.code)}</small></span></div>`,
    ticker(r),delta(r.change),scaled(r.amount,1e8,'元'),...groups[s.fields].map(k=>optional(r,k))
  ];
  function marketRow(r,s){
    const current=r.code===s.active65;
    const stop=current||!s.active65&&r===s.data.rows[0];
    return `<tr data-market65="${e(r.code)}" tabindex="${stop?0:-1}" ${current?'aria-current="true"':''}
      aria-keyshortcuts="ArrowUp ArrowDown Home End Space Enter">
      ${cells(r,s).map(v=>'<td>'+v+'</td>').join('')}</tr>`;
  }
  function marketActions(s){
    const r=s.data.rows.find(item=>item.code===s.active65);
    if(!r)return s.data.rows.length?note('原股票已离开本页，请重新选中一行。'):'';
    const actions=r.noTrade?btn('profile','查公告','link',r.code)+personal(r):
      r.preview||r.quality==='报价冲突'?btn('profile','单独核对','link',r.code):
      r.price?watch(r.code)+direct('detail',r.code,'K 线')+direct('position',r.code,'持仓'):
      btn('profile','查看','link',r.code)+personal(r);
    return `<span aria-live="polite"><b>${e(r.name)}</b> ${e(r.code)}</span>${actions}`;
  }
  function paintActions(s){
    const bar=document.getElementById('marketActions65');
    if(!bar)return;
    // Keep a focused control mounted on ordinary price ticks.
    const html=marketActions(s);
    if(s.actions65===html)return;
    const old=bar.contains(document.activeElement)?document.activeElement.dataset:null;
    bar.innerHTML=s.actions65=html;
    if(old){
      const same=[...bar.querySelectorAll('button')].find(b=>
        b.dataset.v===old.v&&b.dataset.op===old.op&&b.dataset.a===old.a&&b.dataset.do===old.do);
      same?.focus({preventScroll:true});
    }
  }
  function chooseRow(row,focus){
    const s=market.state(),code=row.dataset.market65;
    if(!row.isConnected||s.busy||!s.data?.rows.some(r=>r.code===code))return;
    if(s.active65!==code){
      const previous=row.parentNode.querySelector('tr[tabindex="0"]');
      if(previous){previous.tabIndex=-1;previous.removeAttribute('aria-current');}
      row.tabIndex=0;
      row.setAttribute('aria-current','true');
      s.active65=code;
      paintActions(s);
    }
    if(focus){
      row.focus({preventScroll:true});
      row.scrollIntoView({block:'nearest',inline:'nearest'});
    }
  }
  RadarUI.events.onPage('market50', 'focusin',ev=>{
    const row=ev.target.closest?.('#marketRows50 tr[data-market65]');
    if(row&&!market.state().active65)chooseRow(row,false);
  });
  RadarUI.events.onPage('market50', 'click',ev=>{
    const row=ev.target.closest?.('#marketRows50 tr[data-market65]');
    if(row)chooseRow(row,!ev.target.closest('input,[role=link]'));
  },true);
  RadarUI.events.onPage('market50', 'keydown',ev=>{
    const row=ev.target.closest?.('#marketRows50 tr[data-market65]');
    if(!row||ev.isComposing||ev.defaultPrevented||ev.altKey||ev.ctrlKey||ev.metaKey||ev.shiftKey)return;
    if(ev.key===' '&&ev.target.matches('input'))return;
    const body=row.parentNode;
    const next={ArrowUp:row.previousElementSibling,ArrowDown:row.nextElementSibling,
      Home:body.firstElementChild,End:body.lastElementChild};
    if(!Object.hasOwn(next,ev.key)&&ev.key!=='Enter'&&ev.key!==' ')return;
    ev.preventDefault();
    chooseRow(next[ev.key]||row,true);
    if(!ev.repeat&&ev.key===' ')row.querySelector('[data-compare50]').click();
    if(!ev.repeat&&ev.key==='Enter')row.querySelector('.w50-name').click();
  });
  function marketMeta(s){
    const rows=s.data.rows;
    if(!rows.length||s.fields!=='value')return '';
    const some=rows.some(r=>r.quality!=='报价冲突'&&groups.value.some(k=>Number.isFinite(r[k])));
    return note(some?'估值与换手率取自各自报价，横线表示缺失。PE 可能为负，排序按数值。':
      '本页报价没有可用的换手率和估值。切到「量价」看交易数据，或点股票名查财报。');
  }
  function results(s){
    const d=s.data;
    const content=d.rows.length?`<div class="tablewrap sr-table"><table aria-label="沪深行情，按快照排序"><thead><tr>${headings(s)}</tr></thead>
      <tbody>${d.rows.map(r=>marketRow(r,s)).join('')}</tbody></table></div>`:
      empty(s.scope==='all'?'没有匹配的股票。可清空搜索条件或先更新行情。':'当前范围内没有符合条件的股票。请核对自选、持仓或切换到全部股票。');
    const code=s.term.normalize('NFKC').trim(),shortcut=!d.total&&!d.demo&&s.scope==='all'&&RadarUI.StockInput.marketCode(code)?
      line(note('本地尚无此证券'),btn('profile','查看 '+code+' 的资料','primary',code)):'';
    return shortcut+content+(d.pages>1?pager('page',d.page,d.pages,d.total):'');
  }
  function sectorInput(s){
    const choices=s.data.sectors||{};
    if(!s.sector&&!Object.keys(choices).length)return '';
    const missing=s.sector&&!choices[s.sector]?{[s.sector]:'门类暂无样本'}:{};
    return `<select name="sector50" aria-label="筛选同行样本">
      <option value="">全部门类</option>
      ${Object.entries({...choices,...missing}).map(([k,v])=>`<option value="${e(k)}" ${s.sector===k?'selected':''}>${e(v)}</option>`).join('')}
      </select>`;
  }
  function sectorHint(s){
    if(!s.sector)return '';
    const d=s.data.sector;
    return line(note(d?`${d.title} · 快照 ${d.first}${d.first===d.last?'':'–'+d.last.slice(11)} · 同门类 ${fmt(d.count)} 只，上涨 ${fmt(d.up)}，下跌 ${fmt(d.down)}，涨跌中位数 ${n(d.median,4)}%`:
      '本轮暂无该行业门类样本，请更新全市场。'),btn('allSectors','取消门类筛选','link'));
  }
  function marketView(s){
    s.actions65=marketActions(s);
    return block('',`<div id="wideStatus50" class="w50-v">${toolbar(s)}</div>`,'','w50')+
      block('',`<div class="w50-filters">${field('search50','搜索股票',s.term,'search','maxlength="48" placeholder="名称、代码或首字母" autocomplete="off"')}
       ${select('range50','范围',scopes,s.scope)}${tabs('side',sides,s.side)}${orderInput(s)}</div>
       <div class="w50-quick">${columns(s)}<div class="w50-jump"><div id="sectorInput50">${sectorInput(s)}</div><div id="jump50">${jump(s.data)}</div></div></div>
       <div id="sectorHint50">${sectorHint(s)}</div>
       <div class="marketBar65">
         <div id="marketActions65" role="group" aria-label="当前股票操作">${s.actions65}</div>
         <div id="comparison50">${compareSelector(s)}</div>
       </div>
       <div id="marketRows50" class="w50-v">${results(s)}</div>
       <div id="marketMeta50">${marketMeta(s)}</div>`,'','w50 w50-market');
  }
  function patchPrices(el,old,s){
    // Keep checkbox, focus, scroll position and pending page edits while a tick is processed.
    const d=s.data,tr=el.querySelectorAll('tbody tr');
    if(!tr.length||old.page!==d.page||old.total!==d.total||old.rows.length!==d.rows.length||tr.length!==d.rows.length||
        d.rows.some((r,i)=>r.code!==old.rows[i].code||r.name!==old.rows[i].name))return false;
    d.rows.forEach((r,i)=>{
      if(JSON.stringify(r)===JSON.stringify(old.rows[i]))return;
      const next=cells(r,s),prev=cells(old.rows[i],s);
      for(let j=1;j<next.length;j++){
        if(prev[j]!==next[j])tr[i].cells[j].innerHTML=next[j];
      }
    });
    return true;
  }
  function patchJump(old,data,reset){
    if(!reset&&old.page===data.page&&old.total===data.total&&old.pages===data.pages)return;
    const el=document.getElementById('jump50'),to=el.querySelector('input');
    if(!reset&&to&&data.pages>1&&old.page===data.page){
      const labels=el.querySelectorAll('small');
      labels[0].textContent='共 '+fmt(data.total)+' 只';
      labels[1].textContent='/ '+data.pages+' 页';
      el.querySelector('button:last-child').disabled=data.page>=data.pages;
      return;
    }
    el.innerHTML=jump(data);
  }
  async function paintMarket(s,reset=true){
    if(!market.root()||s.busy||s!==market.state())return;
    if(document.hidden){s.deferred={reset:reset||!!s.deferred?.reset};return;}
    s.deferred=null;
    try{
      const old=s.data;
      if(!(await pull(s,!reset))||!market.root()||s.busy)return;
      const el=document.getElementById('marketRows50'),t=el.querySelector('.tablewrap');
      if(reset||!patchPrices(el,old,s)){
        const y=reset?0:t?.scrollTop||0,x=t?.scrollLeft||0;
        const focus=!reset&&el.querySelector('tr[data-market65]:focus-within');
        const box=focus&&document.activeElement.matches('[data-compare50]');
        el.innerHTML=results(s);
        patchJump(old,s.data,reset);
        const next=el.querySelector('.tablewrap');
        if(next){next.scrollTop=y;next.scrollLeft=x;}
        if(focus&&focus.dataset.market65===s.active65){
          const current=el.querySelector('tr[aria-current]');
          (box?current?.querySelector('input'):current)?.focus({preventScroll:true});
          current?.scrollIntoView({block:'nearest',inline:'nearest'});
        }
      }
      paintActions(s);
      replace(document.getElementById('wideStatus50'),toolbar(s));
      if(JSON.stringify(old.sectors)!==JSON.stringify(s.data.sectors))replace(document.getElementById('sectorInput50'),sectorInput(s));
      replace(document.getElementById('sectorHint50'),sectorHint(s));
      replace(document.getElementById('marketMeta50'),marketMeta(s));
    }catch(err){api().toast(err.message);}
  }
  const market=register('market50',{
    leave(s){clearTimeout(s.refresh);clearTimeout(s.debounce);s.deferred=null;leave();},
    willEnter(s){s.data=null;s.serial++;},
    initial:()=>({term:'',at:1,scope:'all',sector:'',side:'all',by:'amount',order:'desc',fields:'tape',serial:0,selected:[],active65:''}),
    async load(s,params){
      if(params.term!=null||params.sector!=null){
        s.term=String(params.term||'').slice(0,48);s.at=1;s.side='all';s.scope='all';
        s.sector=params.sector||''; if(s.sector){s.by='pct';s.order='desc';}
      }
      await pull(s);
    },
    view:marketView,
    async action(s,a,v){
      if(a==='profile'){api().navigate('profile50',{code:v,kind:s.data.rows.find(r=>r.code===v)?.noTrade?'news':undefined});return false;}
      if(a==='compare'){api().navigate('profile50',{codes:s.selected.slice()});return false;}
      if(a==='clear'){s.selected=[];return;}
      if(a==='missing'){s.term='';s.scope='all';s.sector='';s.at=1;s.side='unknown';}
      if(a==='allSectors'){s.sector='';s.at=1;}
      if(a==='names'){apply(await api().call('updateMarket50',{namesOnly:true}));return;}
      if(a==='wide'){apply(await api().call('updateMarket50',{review:true}));return;}
      if(a==='stop50'){await stop(v);return;}
      if(a==='jump'){
        const value=String(v.to).normalize('NFKC').trim();
        if(!/^\d{1,4}$/.test(value)||+value<1||+value>s.data.pages)throw Error('页码范围为 1 至 '+s.data.pages);
        s.at=Number(value);
      }
      if(a==='page')s.at=Number(v);
      if(a==='side'){s.side=v;s.at=1;}
      await pull(s);
    },
    receive(s,msg,draw,work,root){
      if(!root()||!s.data)return;
      progress(root,msg);
      if(msg.workChanged50||msg.viewportChanged50||msg.previewQuotes50||msg.state){
        clearTimeout(s.refresh);
        s.refresh=setTimeout(()=>paintMarket(s,false),90);
      }else if(msg.workBadge50)replace(document.getElementById('wideStatus50'),toolbar(s));
    }
  });
  RadarUI.events.onPage('market50','visibilitychange',()=>{
    const s=market.state();
    if(!document.hidden&&s.deferred)paintMarket(s,s.deferred.reset);
  });
  function showFields(s,fields,sorting=false){
    const root=market.root(),changed=s.fields!==fields;
    if(!root||!s.data||!groups[fields]||!changed&&!sorting)return;
    s.fields=fields;
    root.querySelectorAll('[data-market-fields]').forEach(b=>{
      const selected=b.dataset.marketFields===fields;
      b.classList.toggle('on',selected);b.setAttribute('aria-pressed',String(selected));
    });
    const head=root.querySelector('#marketRows50 thead tr');
    if(head)head.innerHTML=headings(s);
    if(changed){
      root.querySelectorAll('#marketRows50 tbody tr').forEach((tr,i)=>{
        groups[fields].forEach((key,j)=>{tr.cells[4+j].innerHTML=optional(s.data.rows[i],key);});
      });
      replace(document.getElementById('marketMeta50'),marketMeta(s));
    }
  }
  async function sortQuotes(s,key,button){
    const root=market.root();
    if(!root||!Object.hasOwn(sortNames,key))return;
    const heading=button?.hasAttribute('data-quote-sort')&&document.activeElement===button;
    s.order=key===s.by?(s.order==='desc'?'asc':'desc'):(key==='code'?'asc':'desc');
    s.by=key;s.at=1;
    root.querySelector('[name=sort50]').value=key;
    root.querySelector('[data-market-order]').textContent=direction(s);
    showFields(s,groups.value.includes(key)?'value':groups.tape.includes(key)?'tape':s.fields,true);
    await paintMarket(s);
    if(heading&&market.root()===root&&document.activeElement===document.body&&s.by===key){
      root.querySelector(`[data-quote-sort="${key}"]`)?.focus({preventScroll:true});
    }
  }
  RadarUI.events.onPage('market50', 'click',ev=>{
    if(!market.root())return;
    const b=ev.target.closest('#market50View :is([data-market-order],[data-market-fields],[data-quote-sort])');
    if(!b)return;
    const s=market.state();
    if(b.hasAttribute('data-market-fields'))showFields(s,b.dataset.marketFields);
    else sortQuotes(s,b.dataset.quoteSort||s.by,b);
  });
  function search(el){
    const s=market.state();s.term=el.value;s.at=1;s.serial++;
    clearTimeout(s.debounce);
    s.debounce=setTimeout(()=>paintMarket(s),95);
  }
  for(const event of ['input','compositionend'])RadarUI.events.onPage('market50', event,ev=>{
    if(!ev.isComposing&&ev.target.matches('#market50View [name=search50]'))search(ev.target);
  });
  RadarUI.events.onPage('market50', 'change',ev=>{
    if(!market.root())return;
    const s=market.state(),t=ev.target;
    if(t.matches('#market50View [name=range50]')){s.scope=t.value;s.at=1;paintMarket(s);}
    if(t.matches('#market50View [name=sector50]')){s.sector=t.value;s.at=1;paintMarket(s);}
    if(t.matches('#market50View [name=sort50]'))sortQuotes(s,t.value);
    if(t.dataset.compare50){
      const c=t.dataset.compare50;
      if(t.checked&&s.selected.length>=5){t.checked=false;api().toast('最多选择 5 只股票');return;}
      s.selected=t.checked?[...new Set([...s.selected,c])]:s.selected.filter(item=>item!==c);
      document.getElementById('comparison50').innerHTML=compareSelector(s);
    }
  });
})();
