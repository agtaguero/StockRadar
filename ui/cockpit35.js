(() => {
  'use strict';
  const {api,e,n,delta,status,note,warn,btn,go,tabs,line,block,empty,submit,form,stats,table,pageTable,register}=RadarUI.Studio;
  const periods={before:'盘前',during:'盘中',after:'盘后'};
  const keys={数据质量:'quality30',自动维护:'schedule31',系统设置:'settings',安全与偏好:'vault41',云端:'cloud50',操盘:'cloud50',模拟操盘:'cloud50',大模型:'cloud50',openai:'cloud50',模拟炒股:'cloud50',十万:'cloud50',一周:'cloud50',五日:'cloud50',实时行情:'market50',全市场:'market50',看盘:'market50',盲盘:'replay23',学习:'replay23',历史练习:'replay23',股票资料:'profile50',五档:'profile50',推荐:'ideas50',长线:'ideas50',短线:'ideas50',波段:'ideas50',盘终:'review50',每日复盘:'review50',入门:'manual41',帮助:'manual41',指南:'manual41',教程:'manual41',密码:'vault41',更新:'vault41',下载:'center17',导入:'account37',画像:'profile40',提醒:'radar',行情:'market',新闻:'events29',选股:'multi',股票:'star',资金:'funds28',回测:'lab16',日历:'calendar31',交割:'account37',账单:'account37',成交:'account37',备份:'vault41',快捷键:'vault41',推送:'focus34',手机:'focus34',盯盘:'focus34',分红:'rights33',复权:'rights33',常用:'cockpit35',首页:'cockpit35',收盘:'sweep',模拟:'paper16',量化:'quant47',虚拟:'quant47',机器学习:'quant47',自动交易:'quant47'};
  const context=()=>api().state().preferences35;
  const pins=()=>context().pins.filter(k=>Object.hasOwn(api().destinations(),k));
  const save=async x=>{const current=api().state(),prefs=await api().call('pref35',x);if(api().state().mode!==current.mode)return;api().state().preferences35=prefs;api().shell();return prefs;};
  function listFinder(){
    const input=document.getElementById('find35');if(!input)return;
    const dest=document.getElementById('results35');
    const query=input.value.trim().toLowerCase(),pages=api().destinations(),pinned=pins();
    const items=['找工具','全部功能','查找功能','tools51'].includes(query)?['tools51']:[...new Set([...RadarUI.Workspace51.match(query,pages),...[...pinned,...Object.keys(pages)].filter(k=>[pages[k],k,...Object.keys(keys).filter(x=>keys[x]===k)].join(' ').toLowerCase().includes(query))])];
    const star=k=>'<button class="pin35 '+(pinned.includes(k)?'chosen':'')+'" data-pin35="'+k+'" title="'+(pinned.includes(k)?'取消固定':'固定到左侧和今日待办')+'" aria-label="'+(pinned.includes(k)?'取消固定':'固定')+e(pages[k])+'">'+api().icon('star',16,pinned.includes(k)?'currentColor':'none')+'</button>';
    const row=(k,where)=>'<div><button data-find35="'+k+'"><b>'+e(pages[k])+'</b><small>'+(where?e(RadarUI.Menu61.place(k))+' · ':'')+e(RadarUI.Workspace51.hints[k]||'')+'</small></button>'+star(k)+'</div>';
    // Without a query this is the full map, in the same order as the sidebar and its tabs.
    dest.innerHTML=query?items.map(k=>row(k,k!=='tools51')).join('')||empty('没有匹配的功能。可以搜「提醒」「数据」或原来的页面名。'):
      RadarUI.Menu61.list.map(s=>'<h3>'+e(s.title)+'</h3>'+RadarUI.Menu61.keys(s).map(k=>row(k)).join('')).join('');
    dest.scrollTop=0;
  }
  RadarUI.openFinder35=()=>{
    api().modal('查找功能','<div class="stack"><input id="find35" aria-label="查找功能" placeholder="试试「股价到 18 元提醒我」或「多因子选股」，回车打开首项" autocomplete="off">'+note('星标可固定到左侧和今日待办，最多 8 项。按 Esc 返回。')+'<div id="results35"></div></div>','finder35');
    listFinder();document.getElementById('find35').focus();
  };
  document.addEventListener('click',async ev=>{
    const button=ev.target.closest('[data-find35],[data-pin35]');if(!button)return;
    if(button.dataset.find35){api().navigate(button.dataset.find35);return;}
    const k=button.dataset.pin35,p=pins(),items=p.includes(k)?p.filter(i=>i!==k):[...p,k];
    try{
      const saved=await save({pins:items});if(saved){listFinder();if(view.root())view.draw();}
    }catch(error){api().toast(error.message);}
  });
  document.addEventListener('input',ev=>{
    if(ev.target.id==='find35')listFinder();
    if(ev.target.id==='tomorrow35')view.state().draft=ev.target.value;
  });
  document.addEventListener('keydown',ev=>{
    if(!RadarUI?.state()||ev.isComposing||ev.defaultPrevented||document.querySelector('dialog[open]'))return;
    if(ev.target.id==='find35'&&ev.key==='Enter'){ev.preventDefault();document.querySelector('#results35 [data-find35]')?.click();return;}
    if(document.querySelector('#overlay>*')||ev.repeat)return;
    if(ev.altKey&&!ev.ctrlKey&&!ev.shiftKey&&!ev.metaKey&&/^Digit[1-6]$/.test(ev.code)&&!ev.target.matches('input,textarea,select,[contenteditable=true]')){
      const key=context().quick?.[Number(ev.code.slice(-1))-1];
      if(key&&Object.hasOwn(api().destinations(),key)){ev.preventDefault();api().navigate(key);}
    }
    if(ev.ctrlKey&&!ev.metaKey&&!ev.altKey&&!ev.shiftKey&&ev.key.toLowerCase()===(context().finder||'k')){
      ev.preventDefault();RadarUI.openFinder35();
    }
  });
  const protectedValue=x=>api().hideBalance()?'••••':x;
  function banner(d){
    const m=d.brief,links=pins().map(k=>go(k,api().destinations()[k],'btn')).join('');
    return block('',line(status(d.demo?'示例库 · '+d.day:(d.session?'交易日':'休市')+' · '+d.day,d.demo?'wait':'good')+
      note((d.demo?'合成样例':d.phase)+'　候选行情 '+(d.latest||'待更新')),links+btn('find','常用入口','link'))+
      stats([['本地行情样本',n(m.total,0)+' 只','排除过期及无成交报价'],['上涨占比',m.ratio==null?'—':n(m.ratio,1)+'%',m.up+' 涨 · '+m.down+' 跌 · '+m.state],
        ['日线候选',d.picks.length+' 项','共评估 '+d.signals+' 个信号'],['持仓市值',protectedValue(n(d.risk.marketValue)),'手工持仓 · '+d.risk.positions.length+' 只'],['今日未读',n(d.unread,0)+' 条','重点监测 · '+d.monitor]])+
      line(note(m.hot.length?'行业样本均涨幅　'+m.hot.map(r=>r.name+' '+(r.pct>=0?'+':'')+n(r.pct)+'%（'+r.count+'）').join('　'):'行业行情暂缺'),go('sector','板块详情')),'','sr-tint');
  }
  function flags(s){
    const d=s.data,prio=['优先','核对','留意'];
    return block('待办与提醒',pageTable(s,'flags',['优先级','来源','内容',''],d.flags,r=>[
      status(prio[r.level],['bad','wait',''][r.level]),e(r.title),'<div class="text35">'+
        (api().hideBalance()&&r.target==='plan19'?'有待核对的持仓风险，金额和比例已隐藏。':e(r.text))+'</div>',
      r.target==='inbox'?'<button class="link" data-a="inbox">查看</button>':go(r.target,'核对')
    ],'暂无新提醒。行情不全时仍需检查资料覆盖。',s.tab==='during'?6:2),go('focus34','监测状态')+go('quality30','检查数据'),'flags65');
  }
  function pick(d,style){
    const subset=d.picks.filter(x=>x.style===style);
    return block(style+'候选',subset.map(p=>'<div class="pick35">'+line('<button class="link" data-code="'+p.code+'" data-style="'+e(p.style)+'">'+e(p.name)+'</button>'+note(p.code+' · '+p.strategy),status(p.status,p.status==='条件满足'?'good':'wait')+ '<b>'+n(p.score,0)+' 分</b>')+note(p.reasons[0]||'请打开个股详情查看条件')+
      note('现价 '+n(p.price)+'　失效参考 '+n(p.stop)+'　'+p.risk+'风险')+'</div>').join('')||empty('本轮没有满足条件的候选'),go('select','全部条件'));
  }
  function plans(d){
    return block('交易条件与持仓',table(['手工持仓','成本','价格','浮动','跟踪参考'],d.risk.positions.map(p=>[e(p.name||p.code)+note(p.code),protectedValue(n(p.cost)),n(p.price),protectedValue(delta(p.returnPct)),n(p.trail)]),'暂无手工持仓，与模拟账户分开。')+
      (d.plans.length?d.plans.slice(0,5).map(p=>line(status(p.status)+e(p.code)+'　'+e(p.strategy),n(p.zoneLow)+' – '+n(p.zoneHigh))+note(p.confirm+' · 失效 '+n(p.stop))).join(''):note('尚未制定未结束的手工计划。')),go('plan19','计划与风控'));
  }
  function events(d){
    return block('已存事件',d.events.map(r=>'<div>'+e(r.title)+note((r.code||'市场')+'　保存于 '+r.saved)+'</div>').join('')||empty('尚未保存公告。可在「公告与新闻」中查询。'),go('events29','查公告'));
  }
  function after(s){
    const d=s.data;
    return '<div class="sr-split equal35 notes65">'+block('当日记录',table(['手工日志','方向','数量','平仓盈亏'],d.manual.map(r=>[e(r.code),e(r.side),protectedValue(n(r.qty,0)),protectedValue(delta(r.pnl,' 元'))]),'当日没有手工日志。')+
      (d.changes.length?d.changes.map(r=>note(r.time.slice(11)+'　'+r.code+protectedValue(' 持仓从 '+r.old+' 改为 '+r.qty+' 股'))).join(''):note('当日未调整手工持仓。'))+
      line(note(d.review?'已复盘 · '+d.review:'尚未保存当日复盘'),go('review20','打开复盘')),go('diary20','交易日志'))+
      block('明日观察',form('memo','<textarea id="tomorrow35" maxlength="1500" name="body" aria-label="明日观察" placeholder="记录重点股票、触发条件和失效依据">'+e(s.draft??d.body)+'</textarea>'+line(submit('保存观察'),note('只保存在当前库')),'stack'),go('star','自选清单'))+'</div>';
  }
  const view=register('cockpit35',{
    load:async(s,p)=>{
      const d=await api().call('cockpit35');
      if(d.day!==s.data?.day)s.draft=null;
      s.pages.flags=0;
      s.data=d;s.tab=p.tab&&periods[p.tab]?p.tab:d.tab;s.follow=!p.tab;
    },
    view(s){
      const d=s.data,home=context().home==='cockpit35';
      const toolbar=line(tabs('tab',periods,s.tab),note(s.follow?'跟随时段':'手动查看')+
        (!s.follow?btn('auto','跟随时段','link'):'')+btn('home',home?'恢复总览首页':'设为首页')+
        btn('update','刷新','btn','',false,'refresh')+btn('collapse65','收起待办','link'));
      const picks='<div class="sr-split equal35">'+pick(d,'短线')+pick(d,'波段')+'</div>';
      const prior=d.previous?block('上次观察 · '+d.previous.day,'<div class="sr-text">'+e(d.previous.body)+'</div>'):'';
      const risk='<div class="sr-split">'+plans(d)+events(d)+'</div>';
      const extras=`<section class="panel extras65">${d.extras.map(x=>line('<b>'+e(x.title)+'</b>'+note(x.text),go(x.key,x.link))).join('')}</section>`;
      const showRisk=context().prioritize||s.tab==='during';
      const section=(id,title,content)=>`<details class="panel fold65" data-reading50="task-${id}">
        <summary>${title}</summary><div class="stack">${content}</div></details>`;
      const tasks=flags(s)+(showRisk?risk:'')+(s.tab==='before'?prior:s.tab==='after'?after(s):'');
      const choices=s.tab==='before'?picks:section('candidates','短线候选与波段候选',picks);
      const market=section('market','本地市场与计划 · '+e(d.day),banner(d)+(showRisk?'':risk)+
          note('仅使用本机已载入的有效样本，行业表现与涨跌家数不代表全市场。模拟、手工和交割单账户各自独立。'));
      return toolbar+tasks+choices+extras+market;
    },
    async action(s,key,v){
      if(key==='collapse65'){close();return false;}
      if(key==='tab'){
        s.tab=v;s.pages.flags=0;s.follow=false;
        requestAnimationFrame(()=>view.root()?.querySelector('.sr-tabs .on')?.focus({preventScroll:true}));
        return;
      }
      if(key==='auto'){s.follow=true;s.tab=s.data.tab;return;}
      if(key==='find'){RadarUI.openFinder35();return false;}
      if(key==='home'){await save({home:context().home==='cockpit35'?'home':'cockpit35'});api().toast('已保存当前行情库的首页');return;}
      if(key==='memo'){await api().call('note35',{day:s.data.day,body:v.body});s.data.body=v.body;s.draft=null;api().toast('明日观察已保存');return;}
      s.data=await api().call('cockpit35');if(s.follow)s.tab=s.data.tab;
    },
    receive(s,msg,draw,work,root){
      const mounted=root();
      if(!mounted||!msg.state||s.busy||!s.data||s.fetching65||mounted.contains(document.activeElement))return;
      if(Date.now()-(s.refreshed||0)<4000)return;
      // The task bar shares Today's editors. Do not make a form inert or
      // rebuild it if the user focuses a field while a refresh is in flight.
      const seq=s.seq;
      s.fetching65=true;s.refreshed=Date.now();
      api().call('cockpit35').then(d=>{
        if(s!==view.state()||s.seq!==seq||root()!==mounted||mounted.contains(document.activeElement))return;
        if(d.day!==s.data.day&&s.draft!=null)return;
        s.data=d;
        if(s.follow)s.tab=d.tab;
        RadarUI.Work50.preserve(root,draw);
      }).catch(err=>{
        if(root()===mounted&&s===view.state())api().toast(err.message);
      }).finally(()=>{s.fetching65=false;});
    }
  });
  function close(focus=true){
    const holder=document.getElementById('tasks65');
    if(!holder||holder.hidden)return;
    holder.hidden=true;
    holder.replaceChildren();
    RadarUI.Workspace51.focus();
    RadarUI.Workspace51.arrange();
    if(focus){
      const button=document.querySelector('#s51today [data-v=cockpit35]');
      const target=button?.getClientRects().length?button:document.querySelector('[data-section=today]');
      target?.focus({preventScroll:true});
      target?.scrollIntoView({block:'nearest'});
    }
  }
  async function open(params={}){
    const holder=document.getElementById('tasks65');
    if(!holder)return;
    holder.hidden=false;
    if(!view.root())holder.innerHTML=view.page();
    RadarUI.Workspace51.arrange();
    RadarUI.Workspace51.focus();
    const tab=params.resume65?view.state().tab:params.tab;
    await view.enter({tab});
    if(!holder.isConnected||holder.hidden||params.resume65)return;
    const field=params.tab==='after'&&document.getElementById('tomorrow35');
    (field||holder).focus({preventScroll:true});
    document.getElementById('s51today')?.scrollIntoView({block:'start'});
    if(field)field.scrollIntoView({block:'nearest'});
  }
  RadarUI.Today65={open,close};
})();
