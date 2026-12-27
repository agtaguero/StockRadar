/* Navigation chrome, status and keyboard controls use the current library on every paint. */
'use strict';
RadarUI.makeShell = ({model, controls, call, navigate, closeModal, paperStamp, updateButton}) => {
  const {$, icon, esc, btn, live, fixed, empty, num, ratio, timelyLabels} = controls;
  const extensions = RadarUI.Studio.pages;
  let navMarkup, subMarkup, localMarkup, toolsMarkup;
  // Pins that were never edited belong to the cockpit and should not lengthen a new sidebar.
  const DEFAULT_PINS='star,focus34,plan19,review20';
  function shell() {
    const unread = model.data.alerts.filter(a => !a.read).length + (model.data.scheduleAlerts31||0);
    const spot=model.modelOrigin==='cloud50'&&model.page==='model29'?'cloud50':model.page;
    const current=RadarUI.Menu61.of(spot)?.id;
    const side=$('nav'), scroll=side.scrollTop;
    const pref=model.data.preferences35||{}, hotkey=(pref.finder||'k').toUpperCase();
    const entry=s=>`<button data-a="nav" data-v="${s.tabs[0]}" data-section="${s.id}" ${s.id===current?'class="on" aria-current="true"':''}>${icon(s.icon,19)}${esc(s.title)}${s.id==='watch'&&model.data.watch.length?`<small>${model.data.watch.length}</small>`:s.id==='setup'&&model.data.scheduleAlerts31?`<small>${model.data.scheduleAlerts31}</small>`:''}</button>`;
    const destinations=RadarUI.destinations();
    const pinned=(pref.pins||[]).filter(k=>Object.hasOwn(destinations,k));
    const favorites=RadarUI.Workspace51.preferences().showPins&&pinned.join()!==DEFAULT_PINS?pinned:[];
    const pins=favorites.length?`<section class="s51-favs"><div class="w50-nav-label">我的常用<button data-a="finder35" title="管理常用">＋</button></div>${favorites.map(k=>`<button data-w51="favorite" data-id="${k}" class="${model.page===k?'on':''}">${icon('star',16)}${esc(destinations[k])}</button>`).join('')}</section>`:'';
    const markup=RadarUI.Menu61.list.filter(s=>!s.hidden&&!s.bottom).map(entry).join('')+pins;
    if(navMarkup!==markup){
      navMarkup=markup;
      side.innerHTML=markup;
      side.scrollTop=scroll;
    }
    const strip=RadarUI.Menu61.strip(spot);
    if(subMarkup!==strip){
      const focused=document.activeElement;
      const keep=$('subnav').contains(focused)&&focused.dataset.v;
      $('subnav').innerHTML=subMarkup=strip;
      $('subnav').hidden=!strip;
      if(keep)$('subnav').querySelector(`${focused.hasAttribute('data-mode62')?'[data-mode62]':''}[data-v="${keep}"]`)?.focus({preventScroll:true});
    }
    const local = entry(RadarUI.Menu61.list.find(s=>s.bottom))+'<button data-a="finder35" title="查找功能和固定常用入口">'+icon('search',18)+'查找功能'+(hotkey!=='OFF'?'<kbd>⌃'+esc(hotkey)+'</kbd>':'')+'</button>'+btn('nav',icon('manual41',18)+'用户手册<kbd>F1</kbd>',model.page==='manual41'?'on':'','','manual41') +
      updateButton;
    if (local!==localMarkup) {
      $('local').innerHTML = localMarkup = local;
      RadarUI.updates46.sidebar();
    }
    document.body.classList.toggle('compact35',!!model.data.preferences35?.compact);
    const heading=model.modelOrigin==='cloud50'?'操盘模型设置':extensions[model.page].title;
    RadarUI.Workspace51.update($('title'),esc(heading));
    RadarUI.Guide51.sync();
    const isolated=model.page==='paper16'||['replay23','challenge59'].includes(model.page);
    $('shell').classList.toggle('paper16-shell',isolated);
    $('query').disabled=isolated;
    const stamp = live() ? model.data.time : model.data.quotes[0].time;
    $('date').textContent = stamp.slice(0, 10).replace('-', ' 年 ').replace('-', ' 月 ') + ' 日  周' + '日一二三四五六' [
      new Date(stamp.slice(0, 10) + 'T12:00:00').getDay()
    ];
    if(model.page==='cloud50'&&!live()) $('date').textContent='示例库 · 不调用云端模型';
    if(model.page==='paper16') $('date').textContent=paperStamp();
    if(['replay23','challenge59'].includes(model.page)) $('date').textContent='独立训练账户 · 按训练进度显示行情';
    const deskSettings=['home','market50','profile50','star','wallet','review50','ideas50','cloud50'].includes(model.page)?btn('dailySettings50','日常设置','w50-settings','settings'):'';
    const customize=model.page==='home'?`<button data-w51="custom" class="s51-custom" title="定制工作台" aria-label="定制工作台">${icon('grid',15)}<span>定制工作台</span></button>`:'';
    const tools = customize+deskSettings+btn('mode', '<i class="dot"></i>' + (live() ? '联网行情' : '示例数据') + icon('down', 13),
        'mode ' + (live() ? 'real' : '')) +
      `<button title="刷新行情" data-a="refresh" class="tool ${model.data.jobs.length?'spin':''}">${icon('refresh',19)}</button>
    <button title="提醒中心" data-a="inbox" class="tool">${icon('bell',21)}${unread?'<i class="unread"></i>':''}</button>`;
    if(tools!==toolsMarkup) $('tools').innerHTML = toolsMarkup = tools;
    footer();
  }

  function personalStatus(){
    const wallet=model.page==='wallet',items=wallet?model.data.positions:model.data.watch,book=model.data.personal50;
    if(!book||book.mode!==model.data.mode)return;
    if(!items.length)return {label:wallet?'尚未录入持仓':'尚未添加自选',empty:true,hint:'可以按名称或代码查找股票'};
    // Reuse the row's quality label or the actual valuation decision. Workbench
    // updates can be newer than the local quotes used for monitoring rules.
    let first='',last='',count=0,period='';
    for(const {code} of items){
      const local=model.quotes[code];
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
      model.data.opening?'按上次收盘统计，盘前参考价另列':'按全部'+(wallet?'持仓':'自选')+'统计，不受筛选影响';
    return {label:`${label} ${count}/${items.length} 只`,range,hint,missing};
  }

  // Shown on every page. A wrong clock also affects pages that hide quote times.
  function footer() {
    paintFooter();
    const clock=live()&&model.data.clock606;
    if(clock?.label)$('footer').insertAdjacentHTML('afterbegin',
      `<button type="button" class="link gold" id="clock606" data-a="clock606" title="${esc(clock.text)}">${icon('clock',14)} ${esc(clock.label)}</button>`);
  }

  function paintFooter() {
    const info=model.data.workBadge50,scope=info?.scope;
    if(live()&&(['market50','ideas50','review50','profile50'].includes(model.page)||model.page==='home'&&scope?.count&&!model.stocks.length&&!model.data.opening)){
      const report=['ideas50','review50'].includes(model.page), profile=model.page==='profile50';
      const label=report?'收盘研究':profile?'个股资料':scope?.count?'沪深快照':'本地行情';
      const detail=report?(info?.close?.n?'最新复盘 '+info.close.day+' · 页内可选日期与版本':'以已确认的收盘数据为准'):
        profile?'各项资料以所列日期和来源为准':scope?.count?
        `${scope.quality} · ${fixed(scope.count,0)} 只 · 报价截至 ${scope.last}`:'按需更新全市场，报价可能有延迟';
      $('footer').innerHTML=`<span class="flex smallGap ${!report&&!profile&&scope?.quality==='已过期'?'gold':'blue'}"><i class="dot"></i>${esc(label)}</span><span class="grow">${esc(detail)}</span><span>北京时间</span><span>${icon('database',13)} 本地存储</span>`;
      return;
    }
    if(model.page==='quant47'||model.page==='cloud50'){
      $('footer').innerHTML='<span class="flex smallGap blue"><i class="dot"></i>'+ (live()?'联网模拟':'示例数据')+'</span><span class="grow">独立虚拟账本 · 北京时间 · 不连接券商</span><span>'+icon('database',13)+' 本地存储</span>';
      return;
    }
    if(['replay23','challenge59'].includes(model.page)){
      $('footer').innerHTML=`<span class="flex smallGap blue"><i class="dot"></i>历史回放</span><span class="grow">按已收盘日线练习 · 训练记录与持仓、模拟账户分开保存</span><span>${icon('database',13)} 本地存储</span>`;
      return;
    }
    const personal=live()&&(model.page==='star'||model.page==='wallet')&&personalStatus();
    const local=live()&&model.page==='home'&&!model.data.opening;
    const stamp=model.latestQuoteTime;
    const delayed=personal?!!personal.missing:!stamp||
      Date.parse(model.data.time.replace(' ', 'T'))-Date.parse(stamp.replace(' ', 'T'))>120000;
    const status=personal?.label||model.data.opening?.label||(live()?model.data.phase+(model.data.stale?' · '+(local?'本地 ':'')+model.data.stale+' 只过期或无日期':''):'示例数据');
    const when=personal?.empty?'':personal?(personal.range?'报价 '+personal.range+' CST':'暂无可用报价'):
      model.page==='paper16'?'按账户日期结算 · 仅模拟资金':
      (model.data.opening?'盘前数据　':local?'本地报价　':'最新报价　')+(stamp||'—')+' CST';
    const hint=personal?.hint||(!live()?'虚构数据仅供体验':model.data.opening&&stamp?'盘前数据仅供参考':
      local&&stamp?'自选与持仓的报价时间见明细':stamp?'行情源可能延迟，请核对报价时间':'等待数据');
    const running=model.data.jobs.includes('replay32')?'正在逐日核对历史池和日线':model.data.jobs.includes('refresh30')?'正在更新关注数据':model.data.jobs.includes('calendar31')?'正在统计历史覆盖':model.data.jobs.includes('joint30')?'正在核对联合回测数据':model.data.jobs.includes('buildResearch29')?'正在核对报告依据':model.data.jobs.includes('generateAI29')?'正在等待模型解读':model.data.jobs.includes('tester26')?'策略工坊 · 回测计算中':model.data.jobs.includes('maintain25')?'行情增强 · 正在维护本地数据':model.data.jobs.some(k=>k==='screen21'||k==='screen26')?(model.screenProgress||'正在计算选股条件…'):model.data.jobs.includes('study22')?'正在检验历史信号，可在信号检验查看进度':model.data.jobs.includes('validation20')?'样本外验证中，可在策略回测查看进度':model.data.jobs.includes('history17')?'日线更新中，可在数据中心查看进度或暂停':model.data.jobs.includes('backtest16')?'正在回测，可在策略回测页查看进度':model.data.jobs.includes('rank15')?'正在计算多策略信号…':model.data.jobs.includes('sweep')?model.data.scan.stage+'  '+(model.data.scan.done||0)+' / '+(model.data.scan.total||'…'):'';
    const detail=esc(running||model.progress||model.data.status||hint);
    $('footer').innerHTML =
      `<span class="flex smallGap ${live()&&delayed?'gold':'blue'}"><i class="dot"></i>${esc(status)}</span>
   <span>${esc(when)}</span><span class="grow" title="${detail}">${detail}</span>
   ${model.data.jobs.includes('sweep')?btn('nav','扫描进度','link','','sweep'):model.data.jobs.some(k=>['refresh','tick','scan','market','detail'].includes(k))?btn('stop','停止更新','link'):''}<span class="flex smallGap">${icon('database',13)} 本地存储</span><span>监测规则　${model.data.rules.filter(r=>r.enabled).length+model.data.subscriptions.filter(r=>r.enabled).length+model.data.multiWatch.filter(r=>r.enabled&&r.state!=='黑名单暂停').length}</span>`;
  }

  function popup(rect, body, width = 245) {
    const y=Math.max(10,Math.min(rect.bottom+9,innerHeight-148));
    $('popup').innerHTML =
      `<div class="popover" style="top:${y}px;max-height:${innerHeight-y-14}px;overflow:auto;width:${width}px;left:${Math.max(8,Math.min(rect.left,innerWidth-width-20))}px">${body}</div>`;
  }

  let queryDelay;
  function search() {
    if(!model.data)return;
    clearTimeout(queryDelay);
    const v = $('query').value.normalize('NFKC').trim().toUpperCase();
    const refs = !model.data.opening||!v ? [] : RadarUI.StockInput.find(model.data.opening.rows,v,
      r=>!model.quotes[r.code]&&(r.time||r.close||r.halt),8);
    const list = v ? RadarUI.StockInput.find(model.data.quotes,v,null,8) : model.data.watch.map(w => model.quotes[w.code]).filter(Boolean).slice(0,8);
    const load = live() && RadarUI.StockInput.marketCode(v) && !model.quotes[v] && !refs.some(r=>r.code===v);
    const b=model.data.workBadge50,p=b?.progress||{};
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
    if(!live()||!v||v.length>48||list.length>=8||!model.data.workBadge50?.scope?.listed)return;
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

  RadarUI.events.on('keydown', e => {
    if (!model.data || e.defaultPrevented) return;
    if(e.ctrlKey&&e.shiftKey&&!e.altKey&&!e.metaKey&&!e.repeat&&!e.isComposing&&e.key.toLowerCase()==='b'&&
       !e.target.closest?.('input,textarea,select,[contenteditable]')&&!$('overlay').firstChild&&!document.querySelector('dialog[open]')){
      e.preventDefault();if(model.page!=='runtime60')navigate('runtime60');return;
    }
    if(model.page==='profile50'&&e.key==='ArrowLeft'&&e.altKey&&!e.isComposing&&!e.repeat&&!e.ctrlKey&&!e.metaKey&&!e.shiftKey&&
        !e.target.closest?.('input,select,textarea,[contenteditable],[role=slider]')&&
        !$('overlay').firstChild&&!document.querySelector('dialog[open]')&&$('main').querySelector('.w50-back')){
      e.preventDefault();RadarUI.DeskReturn50.go();return;
    }
    if(!e.isComposing&&!e.altKey&&!e.ctrlKey&&!e.metaKey&&!e.shiftKey&&
        e.target.closest?.('#subnav')&&['ArrowLeft','ArrowRight'].includes(e.key)){
      e.preventDefault();
      const items=[...$('subnav').children];
      items[(items.indexOf(e.target.closest('button'))+(e.key==='ArrowLeft'?-1:1)+items.length)%items.length]?.focus();
      return;
    }
    if (e.key === 'Escape' && !document.querySelector('dialog[open]')) {
      if ($('popup').innerHTML) {
        const more=$('popup').contains(document.activeElement)&&$('subnav').querySelector('[aria-haspopup]');
        $('popup').innerHTML = '';
        $('query').blur();
        if(more)more.focus({preventScroll:true});
      } else closeModal();
    }
    if (!['paper16','replay23','challenge59'].includes(model.page) && !document.querySelector('dialog[open]') && e.key === '/' && !e.target.matches('input,textarea,select') && !$('overlay').innerHTML) {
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

  return {shell, footer, popup, search};
};
