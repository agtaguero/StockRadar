/* Shared, paged market view. Never push the complete exchange list through WebChannel on a tick. */
(() => {
  'use strict';
  const {api,e,n,delta,note,warn,status,btn,go,tabs,line,block,empty,field,select,table,register}=window.Studio;
  const fmt=v=>v==null?'—':n(v,0);
  const icon=(s,size=18)=>api().icon(s,size);
  const head=(symbol,title,sub,actions='')=>`<div class="w50-head">
    <span class="w50-sign">${icon(symbol,23)}</span><div><h2>${e(title)}</h2>${note(sub)}</div>
    <div class="w50-right">${actions}</div></div>`;
  const direct=(op,code,text,cls='link',ico='')=>`<button type="button" class="${cls}" data-a="direct50" data-op="${e(op)}" data-v="${e(code)}">${ico?icon(ico,15):''}${e(text)}</button>`;
  const name=r=>`<button type="button" class="w50-name" data-a="profile50" data-v="${e(r.code)}"><b>${e(r.name)}</b><small>${e(r.code)}</small></button>`;
  const watch=c=>direct('star',c,api().starred(c)?'已自选':'自选',api().starred(c)?'link gold':'link','star');
  const pager=(action,page,pages,count)=>line(note(`共 ${fmt(count)} 条　·　第 ${fmt(page)} / ${fmt(pages)} 页`),
    btn(action,'首页','btn',1,page<=1)+btn(action,'上一页','btn',page-1,page<=1)+
    btn(action,'下一页','btn',page+1,page>=pages)+btn(action,'末页','btn',pages,page>=pages));
  const jobNames={wide50:'全市场',cache50:'读取快照',close50:'复盘',reports50:'补充财报',studyBars50:'补充日线',detail50:'个股资料',viewport50:'可见行情'};
  function jobs(keys=['wide50','cache50','close50','reports50','studyBars50']){
    const b=api().state().workBadge50||{},p=b.progress||{},issues=b.issues||{};
    return keys.map(k=>p[k]?`<div class="w50-progress" role="status"><i></i><span data-progress50="${k}">${e(p[k])}</span>
      ${['cache50','viewport50'].includes(k)?'':btn('stop50','停止','link',k)}</div>`:issues[k]?warn(jobNames[k]+' · '+issues[k]):'').join('');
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
    const main=document.getElementById('main'), y=main.scrollTop;
    const expanded=[...el.querySelectorAll('details')].map(t=>t.open);
    const scroll=[...el.querySelectorAll('.tablewrap')].map(t=>[t.scrollTop,t.scrollLeft]);
    draw();
    root()?.querySelectorAll('details').forEach((t,i)=>{if(expanded[i]!=null)t.open=expanded[i];});
    root()?.querySelectorAll('.tablewrap').forEach((t,i)=>{if(scroll[i])[t.scrollTop,t.scrollLeft]=scroll[i];});
    main.scrollTop=y;
  }
  function refreshHome(s){
    const el=document.getElementById('workbench50');
    if(!el)return;
    const {close:r,scope,progress:p,config}=s.workBadge50||{}, live=s.mode==='live';
    const cloud=s.cloudBadge50||{};
    const card=(k,title,text,style='')=>`<button class="w50-shortcut ${style}" type="button" data-a="nav" data-v="${k}">
      <span>${icon(k,19)}</span><div><b>${e(title)}</b><small>${e(text)}</small></div>${icon('right',14)}</button>`;
    const market=scope?.count?`已收录 ${fmt(scope.count)} 只`:live?'查看全市场快照':'查看模拟样本';
    const info=r?.n?`${r.day.slice(5)} · ${r.trend}`:live?(config?.enabled?'收盘后自动生成':'查看过往报告'):'查看示例';
    const count=r?.counts;
    const ideas=count?`短 ${count.short}　波 ${count.swing}　长 ${count.long}`:'短线 · 波段 · 长线';
    const run=live?(cloud.issue||cloud.task||cloud.label||'10 万虚拟金 · 5 日'):'了解 10 万元实验';
    replace(el,card('market50','沪深行情',p?.wide50||market)+card('review50','收盘复盘',p?.close50||info)+
      card('ideas50','每日推荐',ideas,'amber')+card('cloud50','云端 AI 操盘',run,'teal'));
  }
  let heartbeat=0;
  const leave=()=>{
    clearInterval(heartbeat);
    if(heartbeat&&api().live())api().call('watchQuotes50',{codes:[]}).catch(()=>{});
    heartbeat=0;
  };
  function follow(codes,detail=false){
    clearInterval(heartbeat);
    heartbeat=0;
    if(!api().live())return;
    const refresh=()=>{
      if(document.hidden||api().here()!==(detail?'profile50':'market50'))return;
      api().call('watchQuotes50',{codes,detail}).catch(()=>{});
    };
    if(api().here()===(detail?'profile50':'market50')){
      refresh();
      heartbeat=setInterval(refresh,35000);
    }
  }
  window.Work50={head,direct,watch,name,fmt,icon,pager,jobs,stop,apply,progress,preserve,refreshHome,leave,follow};
  const sortNames={amount:'成交额从高到低',pct:'涨幅从高到低',fall:'跌幅从高到低',turnoverPct:'换手率从高到低',capYi:'总市值从高到低',price:'价格从高到低',code:'证券代码'};
  const sides={all:'全部',up:'上涨',down:'下跌',unknown:'无报价'};
  const query=s=>({term:s.term,side:s.side,by:s.by,page:s.at});
  async function pull(s){
    const version=++s.serial;
    const r=await api().call('market50',query(s));
    if(s!==market.state()||version!==s.serial)return false;
    s.data=r;s.at=r.page;
    apply(r.badge);
    if(market.root())follow(r.rows.map(t=>t.code));
    return true;
  }
  const ticker=r=>{
    const stale=['已过期','日期未知','无报价'].includes(r.quality);
    return `<span class="w50-price ${stale?'dim':''}">${n(r.price)}</span>`+
      `<small class="${stale?'gold':'dim'}">${e(stale?r.quality:(r.time||'').slice(11))}</small>`;
  };
  function toolbar(s){
    const b=api().state().workBadge50||{},p=b.progress||{},q=b.scope||{};
    const source=s.data.demo?'离线合成样本 · 仅供练习':q.observed?
      `${q.source} · ${fmt(q.count)} / ${fmt(q.listed)} 只 · 快照 ${q.observed}`:'已载入的本地行情 · 首次收齐全市场约需 2–4 分钟';
    const tools=go('star','我的自选','btn')+go('wallet','持仓管理','btn')+
      (s.data.demo?api().btn('mode','切换联网','primary','database'):btn('wide','更新全市场','primary','',!!(p.wide50||p.reports50||p.studyBars50||p.close50),'refresh'));
    return head('market50','沪深 A 股',source,tools)+jobs(['wide50','cache50','close50','reports50','studyBars50','viewport50'])+
      (q.warning?warn(q.warning):'')+line(note(s.data.demo?'可按名称、代码或拼音首字母查询。':`全市场按快照排序。${api().state().config.auto?'盘中自动刷新可见行，数据源可能延迟。':'自动刷新已关闭。'} 过期报价只供查阅。`),
      go('market','行情中心')+go('assets25','ETF 与北交所'));
  }
  const compareSelector=s=>line(note(s.selected.length?'已选 '+s.selected.join('、'):'勾选 2–5 只股票可横向对照'),
    (s.selected.length?btn('clear','清空','link'):'')+btn('compare','对比资料','btn','',s.selected.length<2));
  function results(s){
    const d=s.data;
    const content=table(['股票','最新价','涨跌幅','成交额 / 亿','换手率','PE','PB','总市值 / 亿','操作'],
      d.rows.map(r=>[
        `<div class="w50-cell"><input type="checkbox" data-compare50="${e(r.code)}" aria-label="对比 ${e(r.name)}" ${s.selected.includes(r.code)?'checked':''}>${name(r)}</div>`,
        ticker(r),delta(r.change),n(r.amount==null?null:r.amount/1e8),r.turnoverPct==null?'—':n(r.turnoverPct)+'%',
        n(r.peHint),n(r.pbHint),n(r.capYi),r.price?watch(r.code)+direct('detail',r.code,'K 线')+direct('position',r.code,'持仓'):
        btn('profile','查看','link',r.code)
      ]),'没有匹配的股票。可清空搜索条件或先更新行情。');
    const code=s.term.normalize('NFKC').trim(),shortcut=!d.total&&!d.demo&&StockInput.marketCode(code)?
      line(note('本地尚无此证券'),btn('profile','查看 '+code+' 的资料','primary',code)):'';
    return shortcut+content+pager('page',d.page,d.pages,d.total);
  }
  function marketView(s){
    return block('',`<div id="wideStatus50" class="w50-v">${toolbar(s)}</div>`,'','w50')+
      block('',`<div class="w50-filters">${field('search50','搜索股票',s.term,'search','maxlength="48" placeholder="股票名称、代码或首字母" autocomplete="off"')}
       ${tabs('side',sides,s.side)}${select('sort50','排序方式',sortNames,s.by)}</div>
       <div id="comparison50">${compareSelector(s)}</div>
       <div id="marketRows50" class="w50-v">${results(s)}</div>`,'','w50 w50-market');
  }
  async function paintMarket(s,reset=true){
    if(!market.root()||s.busy)return;
    try{
      if(!(await pull(s))||!market.root())return;
      const el=document.getElementById('marketRows50'),t=el.querySelector('.tablewrap'),y=reset?0:t?.scrollTop||0;
      el.innerHTML=results(s);
      if(el.querySelector('.tablewrap'))el.querySelector('.tablewrap').scrollTop=y;
      replace(document.getElementById('wideStatus50'),toolbar(s));
    }catch(err){api().toast(err.message);}
  }
  const market=register('market50',{
    initial:()=>({term:'',at:1,side:'all',by:'amount',serial:0,selected:[]}),
    async load(s,params){
      if(params.term!=null){s.term=String(params.term).slice(0,48);s.at=1;s.side='all';}
      await pull(s);
    },
    view:marketView,
    async action(s,a,v){
      if(a==='profile'){api().navigate('profile50',{code:v});return false;}
      if(a==='compare'){api().navigate('profile50',{codes:s.selected.slice()});return false;}
      if(a==='clear'){s.selected=[];return;}
      if(a==='wide'){apply(await api().call('updateMarket50',{review:true}));return;}
      if(a==='stop50'){await stop(v);return;}
      if(a==='page')s.at=Number(v);
      if(a==='side'){s.side=v;s.at=1;}
      await pull(s);
    },
    receive(s,msg,draw,work,root){
      if(!root()||!s.data)return;
      progress(root,msg);
      if(msg.workChanged50||msg.viewportChanged50){
        clearTimeout(s.refresh);
        s.refresh=setTimeout(()=>paintMarket(s,false),90);
      }else if(msg.workBadge50)replace(document.getElementById('wideStatus50'),toolbar(s));
    }
  });
  function search(el){
    const s=market.state();s.term=el.value;s.at=1;
    clearTimeout(s.debounce);
    s.debounce=setTimeout(()=>paintMarket(s),95);
  }
  for(const event of ['input','compositionend'])document.addEventListener(event,ev=>{
    if(!ev.isComposing&&ev.target.matches('#market50View [name=search50]'))search(ev.target);
  });
  document.addEventListener('change',ev=>{
    if(!market.root())return;
    const s=market.state(),t=ev.target;
    if(t.matches('#market50View [name=sort50]')){s.by=t.value;s.at=1;paintMarket(s);}
    if(t.dataset.compare50){
      const c=t.dataset.compare50;
      if(t.checked&&s.selected.length>=5){t.checked=false;api().toast('最多选择 5 只股票');return;}
      s.selected=t.checked?[...new Set([...s.selected,c])]:s.selected.filter(item=>item!==c);
      document.getElementById('comparison50').innerHTML=compareSelector(s);
    }
  });
})();
