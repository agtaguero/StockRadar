/* Keep the active input mounted while live quotes, sorting or page contents change. */
'use strict';
window.makePortfolio50=({state,quote,positions,hidden,starred,groups,clockLabel,star,tag,tab,top,table,row,panel,named,empty,stats,warn,num,ratio,icon,btn,fixed,esc})=>{
  const size=30;
  const byId=id=>document.getElementById(id);
  const norm=v=>String(v||'').normalize('NFKC').trim().toUpperCase();
  const pending=code=>state().workBadge50?.unpriced?.[code]||{code,name:'待补行情'};
  const shield=html=>hidden()?'••••':html;
  let requested='',waiting=0,following=false;
  function leave(){
    clearTimeout(waiting);
    requested='';
    if(following)window.Work50.leave();
    following=false;
  }
  function track(root,page,lines){
    const rate=root.querySelector('.personal-rate50');
    if(!rate)return;
    const {config,workBadge50}=state(),v=workBadge50?.viewport;
    const enabled=config.auto&&v?.seconds;
    const codes=enabled?lines.map(r=>r.code).filter(code=>code&&starred(code)?.group!=='黑名单').sort():[];
    const label=!config.auto?'自动刷新已关':!enabled?'跟随 '+config.interval+' 秒':
      !codes.length?'报价设置':v.retry?'重试 '+v.retry.slice(11):'本页约 '+v.seconds+' 秒';
    if(rate.textContent!==label)rate.textContent=label;
    const help=enabled&&!codes.length?'当前页没有可加快刷新的股票。':'';
    const title=help+'点击调整盘中报价间隔。只加快当前页已有报价的股票，跳过黑名单。';
    if(rate.title!==title)rate.title=title;
    const key=codes.length&&!root.composing?page+codes.join(','):'';
    if(requested===key)return;
    leave();
    if(!key)return;
    requested=key;
    // Wait for a filter or page change to settle. Only codes cross the bridge.
    waiting=setTimeout(()=>{
      if(requested!==key||!root.isConnected||window.RadarUI.here()!==page)return;
      following=true;
      window.Work50.follow(codes,false,page);
    },500);
  }
  function filters(wallet){
    const sort=wallet?{base:'按持仓市值',gain:'浮盈从高到低',loss:'浮亏从大到小',dailyGain:'当日盈利从高到低',dailyLoss:'当日亏损从大到小'}:{base:'默认顺序'};
    Object.assign(sort,{up:'涨幅从高到低',down:'跌幅从大到小',code:'按证券代码'});
    const hint=wallet?'名称、代码或首字母':'名称、代码、首字母或备注';
    const action=wallet?btn('position','添加持仓','primary','add'):btn('watch','添加自选','primary','add');
    return `<div class="toolbar personal-filters50">
      <label>${icon('search',16)}<input type="search" aria-label="筛选${wallet?'持仓':'自选'}" id="termPersonal50" maxlength="60" placeholder="${hint}" autocomplete="off"></label>
      <select id="sortPersonal50" aria-label="排序方式">${Object.entries(sort).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select>
      <div class="grow"></div>${btn('nav','沪深行情','link','market50','market50')}
      ${wallet?'':btn('qualityFrom30','数据质量','btn','quality30','watch')}${btn('bulkPersonal50','批量添加')}${action}</div>`;
  }
  // A live quote can change without modifying a note or the search terms.
  // Check all four values, even when a watch entry survives a price refresh.
  const index=new WeakMap();
  function matches(item,term,watch){
    const code=item.code, q=item.q||quote(code)||pending(code);
    const note=watch?item.note:'';
    let entry=index.get(item);
    if(!entry||entry.code!==code||entry.name!==q.name||entry.initials!==q.initials||entry.note!==note){
      const terms=[code,q.name,q.initials,note].map(norm).join('\n');
      entry={code,name:q.name,initials:q.initials,note,terms};
      index.set(item,entry);
    }
    return entry.terms.includes(term);
  }
  function query(items,s,watch=false){
    const mode=byId('sortPersonal50').value;
    // A quote may arrive while the input method still owns the text.
    if(!s.composing)s.committedTerm=norm(byId('termPersonal50').value);
    const term=s.committedTerm||'';
    const rows=term?items.filter(x=>matches(x,term,watch)):items.slice();
    if(mode==='code')rows.sort((a,b)=>a.code.localeCompare(b.code));
    if(['gain','loss','dailyGain','dailyLoss'].includes(mode)){
      const key=mode.startsWith('daily')?'today':'gain';
      const k=['gain','dailyGain'].includes(mode)?-1:1;
      rows.sort((a,b)=>a[key]==null||b[key]==null?Number(a[key]==null)-Number(b[key]==null):k*(a[key]-b[key]));
    }
    if(mode==='up'||mode==='down'){
      const change=new Map(),direction=mode==='up'?-1:1;
      for(const x of rows){
        const q=x.q||quote(x.code);
        change.set(x,q?direction*ratio(q):Infinity);
      }
      rows.sort((x,y)=>{
        const a=change.get(x),b=change.get(y);
        return a===b?0:a-b;
      });
    }
    const total=rows.length,pages=Math.max(1,Math.ceil(total/size));
    s.at=Math.max(1,Math.min(s.at,pages));
    const pager=pages===1?'':`<div class="line pagination"><small>第 ${s.at} / ${pages} 页</small>
      <div class="flex"><button class="btn" data-personal50="-1" ${s.at===1?'disabled':''}>上一页</button>
      <button class="btn" data-personal50="1" ${s.at===pages?'disabled':''}>下一页</button></div></div>`;
    const rate=state().mode==='live'?btn('dailySettings50','报价设置','link personal-rate50','','rate'):'';
    const count=`<small role="status">${term?'匹配 '+total+' / '+items.length:'共 '+total} 只</small>`+rate;
    return {rows:rows.slice((s.at-1)*size,s.at*size),total,count,pager,term};
  }
  const actions=(code,items)=>`<div class="personal-actions50">${items.map(([action,label])=>btn(action,label,'link','',code)).join('')}</div>`;
  const missingActions=(code,remove)=>actions(code,[['profile50','补充行情'],
    ...(state().mode==='live'?[[remove==='clearPos'?'position':'watch','编辑']]:[]),[remove,'移除']]);
  const blank=()=>empty('没有匹配的股票，试试其他名称或代码','<button class="link" type="button" data-personal50="clear">清空筛选</button>');
  // The price columns start at cell 2 and stop before priceEnd.
  const line=(code,cells,priceEnd=0)=>({code,cells,priceEnd,html:row(code,cells)});
  function watch(s){
    const group=tab();
    const all=state().watch;
    const list=group&&group!=='全部'?all.filter(x=>x.group===group):all;
    const {rows,count,pager,term}=query(list,s,true);
    const body=!rows.length?term?blank():empty('该分组还没有自选股',btn('nav','去沪深行情选股','link','','market50')):table([
      '股票名称','分组','最新价','涨跌幅','~我的笔记','操作'
    ],[]);
    const lines=rows.map(w=>{
      const q=quote(w.code);
      const text=`~<div class="personal-note50" title="${esc(w.note)}">${esc(w.note||'—')}</div>`;
      if(!q)return line('',[named(pending(w.code)),tag(w.group),tag('待补行情','wait'),'—',text,missingActions(w.code,'clearWatch')]);
      return line(w.code,[named(q),tag(w.group),fixed(q.price)+clockLabel(q),num(ratio(q)),text,
        actions(w.code,[['profile50','资料'],['planFrom19','计划'],['watch','编辑'],['rule','监测']])+star(w.code)],4);
    });
    return {frame:panel(body,'personal-panel50'),heading:top('我的自选',count,'star',groups()),lines,pager};
  }
  function wallet(s){
    const {items,list,mv,gain,today,day,dayCount,gainCount,basis}=positions();
    const missing=items.filter(p=>!p.q).length;
    const invalid=items.length-list.length-missing;
    const {rows,count,pager,term}=query(items,s);
    const noQuotes=(missing?`${missing} 只待补行情。`:'')+(invalid?`${invalid} 只报价需核对，未纳入估值。`:'');
    const message=term?'筛选只改变明细。统计和权重仍按整体有效持仓计算。':
      '当日参考按现有股数与昨收计算，持仓调整和除权除息暂不计入。手工持仓未计交易费用。';
    const held=!!list.length;
    const suffix=(num,total)=>num<total?' · '+num+' 只':'';
    const values=stats([
      ['持仓市值（元）',held?shield(fixed(mv)):'—'],
      ['当日参考盈亏'+suffix(dayCount,items.length),dayCount?shield(num(today,false)):'—'],
      ['累计浮盈亏'+suffix(gainCount,items.length),gainCount?shield(num(gain,false)):'—'],
      ['浮动盈亏率',basis>0?shield(num(gain/basis*100)):'—']
    ]);
    const tools=btn('qualityFrom30','数据质量','link','quality30','positions')+btn('riskFrom29','投研分析','link','ai29')+btn('stressFrom24','压力测试','link','stress24',0);
    const heading=top('持仓明细',tools,'wallet',count+btn('hide',hidden()?'显示金额':'隐藏金额','link',hidden()?'eyeoff':'eye'));
    const minor=html=>`<div class="stamp dim">${html}</div>`;
    const position=p=>{
      const heldQty=shield(fixed(p.qty,0))+minor(shield(fixed(p.cost,3)));
      if(!p.q)return line('',[named(pending(p.code)),heldQty,tag('待补行情','wait'),'—','—','—',missingActions(p.code,'clearPos')]);
      const stock=typeof p.mv==='number',priced=p.gain!=null;
      const value=stock?shield(fixed(p.mv))+minor(shield(fixed(p.mv/mv*100)+'%')):'—';
      const change=p.today!=null?shield(num(p.today,false)):p.status?tag(p.status,'wait'):'—';
      const profit=priced?shield(num(p.gain,false))+minor(shield(num((p.q.price/p.cost-1)*100))):'—';
      const price=fixed(p.q.price)+(stock?'　'+num(ratio(p.q)):'')+clockLabel(p.q);
      return line(p.code,[named(p.q),heldQty,price,value,change,profit,
        actions(p.code,[['position','编辑'],['profile50','资料'],['rule','监测'],['planFrom19','计划']])],6);
    };
    const body=rows.length?table(['股票名称','股数 / 成本','最新价 / 涨跌幅','市值 / 占比','当日参考盈亏','浮盈亏 / 比例','操作'],[]):
      term?blank():empty('尚未录入持仓',btn('position','添加持仓','link','add'));
    const coverage=items.length?`估值日 ${esc(day)} · 已估值 ${list.length} / ${items.length} 只 · 当日可比 ${dayCount} 只。`:'';
    const concentration=held&&!hidden()?panel(top('集中度观察',list.length>8?'<small>按市值展示前 8 只</small>':'')+
      `<div class="pad stack">${list.slice(0,8).map(p=>`<div class="flex">
        <span class="personal-label50">${esc(p.q.name)}</span><div class="meter"><i style="width:${100*p.mv/mv}%"></i></div>
        ${p.mv/mv>.35?tag('超过 35%','wait'):''} ${fixed(p.mv/mv*100)}%</div>`).join('')}</div>`):'';
    const prefix=values+warn(coverage+noQuotes+message);
    return {frame:panel(body,'personal-panel50'),prefix,concentration,heading,lines:rows.map(position),pager};
  }
  function updatePrices(tr,old,next){
    if(!next||old.html===next.html||tr.dataset.code!==old.code||old.priceEnd!==next.priceEnd)return old.html;
    const a=old.cells,b=next.cells;
    if(tr.cells.length!==a.length||a.length!==b.length)return old.html;
    // The name, group or share count, notes and action targets must still match.
    for(let i=0;i<b.length;i++)if((i<2||i>=next.priceEnd)&&a[i]!==b[i])return old.html;
    for(let i=2;i<next.priceEnd;i++)if(a[i]!==b[i])tr.cells[i].innerHTML=b[i];
    return next.html;
  }
  function paintLines(body,previous,desired){
    const lines=desired.map(r=>r.html);
    if(!previous.length||body.rows.length!==previous.length){
      body.innerHTML=lines.join('');
      return;
    }
    const perStock=new Map(desired.filter(r=>r.code).map(r=>[r.code,r]));
    const reusable=new Map(previous.map((r,i)=>{
      const tr=body.rows[i];
      return [updatePrices(tr,r,perStock.get(r.code)),tr];
    }));
    const needed=new Set(lines);
    const fresh=lines.filter(line=>!reusable.has(line));
    if(fresh.length===lines.length||reusable.size!==previous.length||
       needed.size!==lines.length){
      body.innerHTML=lines.join('');
      return;
    }
    if(fresh.length){
      const buffer=document.createElement('tbody');
      buffer.innerHTML=fresh.join('');
      fresh.forEach((line,i)=>reusable.set(line,buffer.rows[i]));
    }
    for(const [line,tr] of reusable)if(!needed.has(line))tr.remove();
    let current=body.firstElementChild;
    for(const line of lines){
      const next=reusable.get(line);
      if(current!==next)body.insertBefore(next,current);
      current=next.nextElementSibling;
    }
  }
  function updateRows(root,next){
    const target=byId('personalRows50'),last=root.previous;
    const same=last?.frame===next.frame;
    const sameRows=same&&last.lines.length===next.lines.length&&next.lines.every((r,i)=>r.html===last.lines[i].html);
    if(sameRows&&last.heading===next.heading&&last.pager===next.pager&&
       last.prefix===next.prefix&&last.concentration===next.concentration)return;
    const active=document.activeElement;
    const focused=target.contains(active)&&active.matches('button');
    const x=!same&&target.querySelector('.tablewrap')?.scrollLeft;
    if(!same)target.innerHTML=next.frame;
    const section=target.querySelector('.personal-panel50');
    // Totals and weights change even when the visible set of stocks stays put.
    if(!same||last.prefix!==next.prefix){
      while(section.previousSibling)section.previousSibling.remove();
      if(next.prefix)section.insertAdjacentHTML('beforebegin',next.prefix);
    }
    if(!same||last.concentration!==next.concentration){
      while(section.nextSibling)section.nextSibling.remove();
      if(next.concentration)section.insertAdjacentHTML('afterend',next.concentration);
    }
    if(!same||last.heading!==next.heading){
      section.querySelector('.panelTop')?.remove();
      section.insertAdjacentHTML('afterbegin',next.heading);
    }
    if(!same||last.pager!==next.pager){
      section.querySelector('.pagination')?.remove();
      if(next.pager)section.insertAdjacentHTML('beforeend',next.pager);
    }
    if(!sameRows&&next.lines.length)paintLines(section.querySelector('tbody'),same?last.lines:[],next.lines);
    root.previous=next;
    if(x&&next.lines.length)section.querySelector('.tablewrap').scrollLeft=x;
    if(focused&&active!==document.activeElement){
      const {a,v,personal50}=active.dataset;
      const match=[...section.querySelectorAll('button')].find(b=>b.dataset.a===a&&b.dataset.v===v&&b.dataset.personal50===personal50);
      if(match&&!match.disabled)match.focus({preventScroll:true});
    }
  }
  function paint(page){
    const main=byId('main'), walletPage=page==='wallet',mode=state().mode;
    let root=byId('personal50');
    if(!root||root.dataset.page!==page||root.dataset.mode!==mode){
      main.innerHTML=`<div id="personal50" class="stack" data-page="${page}" data-mode="${mode}">${filters(walletPage)}<div id="personalRows50" class="stack"></div></div>`;
      root=byId('personal50');
      root.at=1;
      const search=byId('termPersonal50');
      const apply=()=>{root.at=1;paint(page);};
      const composing=()=>{root.composing=true;leave();};
      search.addEventListener('compositionstart',composing);
      search.addEventListener('compositionend',()=>{root.composing=false;apply();});
      search.addEventListener('input',event=>{
        if(event.isComposing)composing();
        else if(!root.composing)apply();
      });
      byId('sortPersonal50').addEventListener('change',()=>{root.at=1;paint(page);});
      root.addEventListener('click',ev=>{
        const button=ev.target.closest('[data-personal50]');
        if(!button)return;
        if(button.dataset.personal50==='clear'){
          const input=byId('termPersonal50');input.value='';input.focus();root.at=1;
        }else root.at+=Number(button.dataset.personal50);
        paint(page);main.scrollTop=0;
      });
    }
    const next=walletPage?wallet(root):watch(root);
    updateRows(root,next);
    track(root,page,next.lines);
  }
  return {paint,leave};
};
