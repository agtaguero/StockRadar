/* Keep the active input mounted while live quotes, sorting or page contents change. */
'use strict';
window.makePortfolio50=({state,quote,positions,hidden,groups,clockLabel,star,tag,tab,top,table,row,panel,named,empty,stats,warn,num,ratio,icon,btn,fixed,esc})=>{
  const size=30;
  const byId=id=>document.getElementById(id);
  const norm=v=>String(v||'').normalize('NFKC').trim().toUpperCase();
  const pending=code=>state().workBadge50?.unpriced?.[code]||{code,name:'待补行情'};
  const shield=html=>hidden()?'••••':html;
  function filters(wallet){
    const sort=wallet?{base:'按持仓市值',gain:'浮盈从高到低',loss:'浮亏从大到小'}:{base:'默认顺序'};
    Object.assign(sort,{up:'涨幅从高到低',down:'跌幅从大到小',code:'按证券代码'});
    const hint=wallet?'名称、代码或首字母':'名称、代码、首字母或备注';
    const action=wallet?btn('position','添加持仓','primary','add'):btn('watch','添加自选','primary','add');
    return `<div class="toolbar personal-filters50">
      <label>${icon('search',16)}<input type="search" aria-label="筛选${wallet?'持仓':'自选'}" id="termPersonal50" maxlength="60" placeholder="${hint}" autocomplete="off"></label>
      <select id="sortPersonal50" aria-label="排序方式">${Object.entries(sort).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select>
      <div class="grow"></div>${btn('nav','沪深行情','link','market50','market50')}
      ${wallet?'':btn('qualityFrom30','数据质量','btn','quality30','watch')}${action}</div>`;
  }
  function query(items,s,watch=false){
    const mode=byId('sortPersonal50').value;
    const term=norm(byId('termPersonal50').value);
    const rows=items.filter(x=>{
      if(!term)return true;
      const q=quote(x.code)||pending(x.code);
      return [x.code,q?.name,q?.initials,watch?x.note:''].some(v=>norm(v).includes(term));
    });
    if(mode==='code')rows.sort((a,b)=>a.code.localeCompare(b.code));
    if(['gain','loss'].includes(mode))rows.sort((a,b)=>!a.q||!b.q?Number(!!b.q)-Number(!!a.q):(a.gain-b.gain)*(mode==='gain'?-1:1));
    if(mode==='up'||mode==='down'){
      rows.sort((x,y)=>{
        const a=quote(x.code),b=quote(y.code);
        if(!a||!b)return Number(!!b)-Number(!!a);
        return (ratio(a)-ratio(b))*(mode==='up'?-1:1);
      });
    }
    const total=rows.length,pages=Math.max(1,Math.ceil(total/size));
    s.at=Math.max(1,Math.min(s.at,pages));
    const pager=pages===1?'':`<div class="line pagination"><small>第 ${s.at} / ${pages} 页</small>
      <div class="flex"><button class="btn" data-personal50="-1" ${s.at===1?'disabled':''}>上一页</button>
      <button class="btn" data-personal50="1" ${s.at===pages?'disabled':''}>下一页</button></div></div>`;
    const count=`<small role="status">${term?'匹配 '+total+' / '+items.length:'共 '+total} 只</small>`;
    return {rows:rows.slice((s.at-1)*size,s.at*size),total,count,pager,term};
  }
  const actions=(code,items)=>`<div class="personal-actions50">${items.map(([action,label])=>btn(action,label,'link','',code)).join('')}</div>`;
  const missing=(code,remove)=>actions(code,[['profile50','补充行情'],
    ...(state().mode==='live'?[[remove==='clearPos'?'position':'watch','编辑']]:[]),[remove,'移除']]);
  const blank=()=>empty('没有匹配的股票，试试其他名称或代码','<button class="link" type="button" data-personal50="clear">清空筛选</button>');
  function watch(s){
    const group=tab();
    const list=state().watch.filter(x=>!group||group==='全部'||x.group===group);
    const {rows,count,pager,term}=query(list,s,true);
    const body=!rows.length?term?blank():empty('该分组还没有自选股',btn('nav','去沪深行情选股','link','','market50')):table([
      '股票名称','分组','最新价','涨跌幅','~我的笔记','操作'
    ],rows.map(w=>{
      const q=quote(w.code);
      const text=`~<div class="personal-note50" title="${esc(w.note)}">${esc(w.note||'—')}</div>`;
      if(!q)return row('',[named(pending(w.code)),tag(w.group),tag('待补行情','wait'),'—',text,missing(w.code,'clearWatch')]);
      return row(w.code,[named(q),tag(w.group),fixed(q.price)+clockLabel(q),num(ratio(q)),text,
        actions(w.code,[['profile50','资料'],['planFrom19','计划'],['watch','编辑'],['rule','监测']])+star(w.code)]);
    }));
    return panel(top('我的自选',count,'star',groups())+body+pager,'personal-panel50');
  }
  function wallet(s){
    const {list,mv,gain,today}=positions();
    const missingRows=state().positions.filter(p=>!quote(p.code));
    const {rows,count,pager,term}=query([...list,...missingRows],s);
    const noQuotes=missingRows.length?`${missingRows.length} 只待补行情，未纳入统计。`:'';
    const message=term?'当前仅筛选持仓明细。上方统计、权重和集中度仍按全部有报价的持仓计算。':
      '当日盈亏按现有股数和昨收估算，未计入日内交易、税费与分红。市值和权重按有报价的持仓计算。';
    const held=!!list.length;
    const stale=list.filter(p=>['已过期','日期未知'].includes(p.q.quality)).length;
    const values=stats([
      ['持仓市值（元）',held?shield(fixed(mv)):'—'],
      ['当日盈亏（元）',held?shield(num(today,false)):'—'],
      ['累计浮盈亏（元）',held?shield(num(gain,false)):'—'],
      ['浮动盈亏率',held&&mv>gain?shield(num(gain/(mv-gain)*100)):'—']
    ]);
    const tools=btn('qualityFrom30','数据质量','link','quality30','positions')+btn('riskFrom29','投研分析','link','ai29')+btn('stressFrom24','压力测试','link','stress24',0);
    const heading=top('持仓明细',tools,'wallet',count+btn('hide',hidden()?'显示金额':'隐藏金额','link',hidden()?'eyeoff':'eye'));
    const body=rows.length?table(['股票名称','股数','成本价','最新价','市值占比','浮盈亏','盈亏率','操作'],
      rows.map(p=>!p.q?row('',[named(pending(p.code)),shield(fixed(p.qty,0)),shield(fixed(p.cost,3)),
        tag('待补行情','wait'),'—','—','—',missing(p.code,'clearPos')]):row(p.code,[named(p.q),shield(fixed(p.qty,0)),shield(fixed(p.cost,3)),fixed(p.q.price)+clockLabel(p.q),
        shield(fixed(p.mv/mv*100)+'%'),shield(num(p.gain,false)),shield(num((p.q.price/p.cost-1)*100)),
        actions(p.code,[['position','编辑'],['profile50','资料'],['rule','监测'],['planFrom19','计划']])]))):
      term?blank():empty('尚未录入持仓',btn('position','添加持仓','link','add'));
    const concentration=held&&!hidden()?panel(top('集中度观察',list.length>8?'<small>按市值展示前 8 只</small>':'')+
      `<div class="pad stack">${list.slice(0,8).map(p=>`<div class="flex">
        <span class="personal-label50">${esc(p.q.name)}</span><div class="meter"><i style="width:${100*p.mv/mv}%"></i></div>
        ${p.mv/mv>.35?tag('超过 35%','wait'):''} ${fixed(p.mv/mv*100)}%</div>`).join('')}</div>`):'';
    return values+warn(noQuotes+(stale?stale+' 只估值使用较早报价，请核对时间。':'')+message)+
      panel(heading+body+pager,'personal-panel50')+concentration;
  }
  function paint(page){
    const main=byId('main'), walletPage=page==='wallet',mode=state().mode;
    let root=byId('personal50');
    if(!root||root.dataset.page!==page||root.dataset.mode!==mode){
      main.innerHTML=`<div id="personal50" class="stack" data-page="${page}" data-mode="${mode}">${filters(walletPage)}<div id="personalRows50" class="stack"></div></div>`;
      root=byId('personal50');
      root.at=1;
      byId('termPersonal50').addEventListener('input',()=>{root.at=1;paint(page);});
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
    const target=byId('personalRows50'), markup=walletPage?wallet(root):watch(root);
    if(markup===root.previous)return;
    const x=target.querySelector('.tablewrap')?.scrollLeft||0;
    target.innerHTML=markup;root.previous=markup;
    if(x&&target.querySelector('.tablewrap'))target.querySelector('.tablewrap').scrollLeft=x;
  }
  return {paint};
};
