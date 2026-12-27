/* Two private workspaces. Only anonymous rows reach an unfinished exercise. */
(() => {
  'use strict';
  const {api,e,n,delta,status,note,warn,line,tabs,block,field,select,btn,go,empty,form,submit,stats,table,pageTable,register}=RadarUI.Studio;
  const call=(op,x={})=>api().call(op,x);
  const busy=(d,job)=>d.active===job?line(`<span data-progress59 role="status">${e(d.progress)}</span>`,btn('stop59','停止','btn',job)):warn(d.errorText);
  const scroll=selector=>requestAnimationFrame(()=>document.querySelector(selector)?.scrollIntoView({block:'start'}));
  const num=(v,d=2)=>v==null?'—':n(v,d);
  const hide=()=>api().hideBalance(), money=v=>hide()?'••••':num(v), pnl=v=>hide()?'••••':delta(v,' 元');
  const pager=(d,act,prefix='')=>d.pages<=1?'':line(note(`第 ${d.page+1} / ${d.pages} 页`),
    btn(act,'上一页','btn',prefix+(d.page-1),d.page<=0)+btn(act,'下一页','btn',prefix+(d.page+1),d.page+1>=d.pages));
  const side=v=>v==='buy'?'买入':'卖出';
  function close(s,r){
    if(!r.personal.detail59)return note('旧版复盘仅保留当时的摘要和部分明细。');
    const q=s.detail59,d=q?.day===r.day&&q.revision===r.revision?q:null;
    const title={watch:'自选',holdings:'持仓',trades:'成交'};
    const buttons=tabs('detail59',{watch:'全部自选',holdings:'全部持仓',trades:'交割单成交'},d?.tab);
    const name=v=>e([v.name,v.code].filter(Boolean).join(' · '));
    let body='';
    if(d){
      const blank='本版没有对应的记录。';
      if(d.tab==='trades'){
        body=table(['股票','方向','笔数','股数','成交额','费用','收盘对照'],d.rows.map(v=>[
          e(v.code),side(v.side),v.count,hide()?'••••':num(v.qty,0),money(v.gross),v.unknown?'费用不全':money(v.fees),v.issue?e(v.issue):pnl(v.diff)
        ]),blank)+note('按股票和方向汇总已确认成交，按当日收盘价估算成交价差。模拟账户、手工持仓变动分开记录。');
      }else if(d.tab==='watch'){
        body=table(['股票','当时分组','收盘','当日涨跌','来源','行情时点'],d.rows.map(v=>[
          name(v),e(v.group),num(v.price),delta(v.change),e(v.source||'缺有效收盘'),e(v.time||'—')
        ]),blank);
      }else{
        body=table(['股票','收盘','股数','持仓市值','参考日盈亏','浮盈亏','说明'],d.rows.map(v=>[
          name(v),num(v.price),hide()?'••••':num(v.qty,0),money(v.value),pnl(v.dayPnl),pnl(v.floating),e(v.missing?'缺收盘或持仓已变':v.status||'已核价')
        ]),blank);
      }
      body=line(note(`${d.day} · 第 ${d.revision} 版 · ${title[d.tab]} ${d.total} 条`),btn('detail59','收起','link','hide'))+body+pager(d,'detail59',d.tab+'|');
    }
    return block('当时的完整明细',body||note('按本版生成时的记录查看，之后修改自选和持仓不会回写。'),buttons,'w50 s59-personal');
  }
  async function read(s,v){
    if(v==='hide'){s.detail59=null;return;}
    const {day,revision}=s.data.report,[tab,index='0']=v.split('|');
    s.detail59=await call('archive59',{day,revision,tab,page:Number(index)});
    if(index!=='0'||v.includes('|'))scroll('.s59-personal');
  }
  RadarUI.Study59={close,read};

  function observe(page,s,msg,work,root,job,next){
    if(!root())return;
    if(msg.studyTask59===job){
      const el=root().querySelector('[data-progress59]');
      if(el)el.textContent=msg.studyProgress59;
    }
    if(msg.ready59!==job)return;
    const reload=()=>{
      if(page.state()!==s||!root())return;
      if(s.busy){setTimeout(reload,60);return;}
      work(next);
    };
    reload();
  }
  const home=s=>{
    const d=s.data,options=Object.fromEntries(d.sources.map(v=>[v.id,`#${v.id} · ${v.name} · ${v.first} 至 ${v.last}`]));
    return block('如果换你来决定',line(status(api().live()?'历史资料':'示例数据','wait')+note('复用同一组历史行情与费用。你只看当日可见的匿名信息，下一交易日开盘尝试成交，最后揭晓双方的决策。'))+
      busy(d,'preparing59')+(d.sources.length?
        form('prepare59',select('source','已结算实验',options,s.source)+submit('准备练习',!!d.active),'sr-inline s59-start')+
        note('不调用模型。请先选一轮实验，旧资料无法验证时会暂停。看过答案或重练的结果只适合学习。'):
        empty('先完成一轮历史操盘。可以直接用本机规则，无需云端账号。',go('lab55','去做一次本机实验','primary',{kind:'fixed'}))),
      go('lab55','历史操盘')+go('replay23','K 线盲盘'))+
      block('我的练习',pageTable(s,'drills',['编号','来源','已决策','收益','最大回撤','最近保存',''],d.rounds,v=>[
        '#'+v.id+(v.parent?' · 重练 #'+v.parent:''),'实验 #'+v.source,`${v.step} / ${v.count}`,v.score?delta(v.score.returnPct):'待揭晓',
        v.score?num(v.score.maxDrawdown)+'%':'—',e(v.updated),btn('open59',v.score?'看对照':'继续练习','link',v.id,!!d.active)
      ],'每次提交会保存进度，退出后可接着练。',8),btn('refresh59','刷新','link'))+
      note('展示最近 100 次练习，实验从最近的 200 条记录中选择。');
  };
  const levels=(d,r)=>d.fields.map((k,i)=>`<span class="s59-level" data-grade="${r.bins?.[i]??0}" title="${e(d.labels[k])}">${r.bins?.[i]??'—'}</span>`);
  const headers=['当日','短期','趋势','活跃','资金','ROE','增长','估值','波动'];
  function trading(s){
    const d=s.data,g=s.game,r=g.rules,orders=s.picks;
    const add=(v,held)=>orders.some(p=>p.key===v.key)?btn('undo59','撤回','link',v.key):btn(held?'sell59':'buy59',held?'拟卖出':'拟买入','link',v.key,orders.length>=20);
    const previous=g.updates.length?note('开盘撮合　'+g.updates.map(x=>x.key+' '+side(x.side)+(x.ok?'已成交':'未成交')).join('、')+'。详细原因结算后可见。'):'';
    const actions=orders.map(o=>btn('undo59',side(o.side)+' '+o.key+(o.size?' '+o.size+'%':'')+' ×','btn',o.key)).join('');
    const ordersCard=block('本轮决定',line(actions||note('不下指令可选择观望，已有持仓继续持有。'))+
      form('advance59',select('tag','主要依据',d.reasons,s.tag)+
        field('note','思路（选填，仅本机）',s.note,'text','maxlength="220" placeholder="这一步为什么这样做？"')+
        submit(orders.length?`提交 ${orders.length} 条指令并推进`:g.held.length?'继续持有并推进':'观望并推进'),'sr-inline s59-commit')+
      note('提交后不能回退。未提交的内容在退出练习时清除。'),status(`第 ${g.step+1} / ${g.count} 次决策`,'wait'),'s59-choose');
    const exposure=g.held.length?block('当前持仓',table(['匿名编号','仓位','持有','浮动','',...headers],g.held.map(v=>[
      e(v.key)+`<small>${e(v.bucket)}</small>`,num(v.weight)+'%',v.days+' 日',delta(v.change)+(v.missing?' · 沿用旧价':''),add(v,true),...levels(d,v)
    ]))):'';
    const toolbar=form('search59',select('order','排列依据',d.labels,g.order)+select('desc','顺序',{'1':'由高到低','0':'由低到高'},g.desc?1:0)+
      field('term','编号筛选',g.term,'search','maxlength="18" placeholder="全部编号"')+submit('查看',false,'btn')+
      field('size','每笔拟买入（%）',s.size,'number',`min="1" max="${r.maxWeight}" step="1" required`),'sr-inline s59-filters');
    return block('匿名练习 #'+g.id,
      stats([['虚拟本金',num(r.capital,0)+' 元'],['累计收益',delta(g.nav)],['现金比例',num(g.cash,1)+'%'],['持仓数量',g.held.length+' / '+r.maxPositions]])+
      previous+note(`单股最多 ${r.maxWeight}%，同一行业最多 ${r.industryCap}%。拟买入以资产百分比计算，卖出为全部可卖数量。下一开盘受仓位、停牌和涨跌停等限制。`),
      btn('back59','返回记录','link'))+exposure+ordersCard+
      block('匿名候选',toolbar+
        note('1 到 5 档按当日横向位置排列。5 表示数值较高，估值列越高越便宜，波动列越高风险越大。ROE 表示净资产收益率，横线表示缺资料。')+
        table(['匿名编号','操作',...headers],g.rows.map(v=>[e(v.key)+`<small>${e(v.bucket)}</small>`,add(v,false),...levels(d,v)]),'没有可用的匹配项，可以清空编号再查，或提交观望。')+
        pager(g,'candidate59')+line(note(orders.length?`已选 ${orders.length} 条，点击上方指令可撤回。`:'每笔指令只对当前决策生效。'),btn('locate59','回到本轮决定','btn')),
        note(`匹配 ${g.matched} / ${g.total} 只`),'s59-candidates');
  }
  function settled(s){
    const g=s.game;
    const results=(o,t)=>[t,delta(o.returnPct),delta(o.pnl,' 元'),num(o.maxDrawdown)+'%',num(o.fees),o.filled+' / '+o.failed,o.held];
    const decision=(v,t)=>{
      const details=[...new Set(v.map(o=>o.why).filter(a=>a&&a!==t))].join(' · ');
      return `<div class="s59-reason">${v.length?v.map(o=>side(o.side)+' '+e(o.code)).join('、'):'不下单'}${note(t||'')}${details?note(details):''}</div>`;
    };
    return block('练习 #'+g.id+' · 已揭晓',line(status(g.kind)+e(`${g.first} 至 ${g.last}`),go('lab55','打开原实验 #'+g.source,'link',{id:g.source}))+
      table(['账户','收益','盈亏','最大回撤','费用','成交 / 未成交','期末持仓'],[results(g.metrics,'本次练习'),results(g.reference,'实验 #'+g.source)])+
      (g.comparable?line('收益差距　'+delta(g.gap,' 个百分点')+note('本次练习减原实验。已知的行情、重练或少量样本无法证明长期能力。')):warn('存在沿用旧报价的估值，暂不比较收益。'))+
      line(btn('retry59','重新练习','primary')+note('重练保留本次记录，更换匿名编号，行情和原实验不变。')),btn('back59','返回记录','link'))+
      block('逐日回看',note('对照收盘后给出的指令和下一交易日收盘时的累计收益。指令不代表实际成交。')+
        pageTable(s,'turns',['决策 → 结算','我的指令与理由','原实验指令与理由','我的累计','原实验累计'],g.turns,v=>[
          e(v.day)+'<br>→ '+e(v.next),decision(v.mine,v.note),decision(v.other,v.otherNote),delta(v.pnl),delta(v.original)
        ],'没有决策',6)+note('交易过的编号　'+(Object.entries(g.names).map(([k,c])=>k+' · '+c).join('，')||'无')))+
      block('本次练习账本',RadarUI.Ledger54.metrics(g)+RadarUI.Ledger54.ledger(g.ledger));
  }
  function openGame(s,game){
    Object.assign(s,{game,picks:[],tag:'review',note:'',size:Math.min(10,game?.rules?.maxWeight||10),pages:{}});
    scroll('#challenge59View');
  }
  async function fresh(s){
    s.data=await call('drill59');
    if(!s.data.sources.some(v=>v.id===s.source))s.source=s.data.sources[0]?.id;
  }
  const exercise=register('challenge59',{
    async load(s,params){
      s.game=null;s.pages={};s.picks=[];s.note='';s.source=params.source;
      await fresh(s);
    },
    view:s=>s.game?s.game.done?settled(s):trading(s):home(s),
    async action(s,a,v){
      if(a==='refresh59'||a==='back59'){
        await fresh(s);openGame(s,null);return;
      }
      if(a==='stop59'){await call(a,{job:v});return false;}
      if(a==='prepare59'){
        s.source=Number(v.source);await call(a,{source:s.source});await fresh(s);return;
      }
      if(a==='open59'){openGame(s,await call('play59',{id:Number(v)}));return;}
      const g=s.game,id=g.id;
      if(a==='retry59'){openGame(s,await call(a,{id}));return;}
      if(a==='buy59'||a==='sell59'){
        const size=Number(s.size);
        if(a==='buy59'&&(!Number.isInteger(size)||size<1||size>g.rules.maxWeight))
          throw Error('每笔买入请填写 1 到 '+g.rules.maxWeight+' 之间的整数');
        s.picks.push(a==='buy59'?{key:v,side:'buy',size}:{key:v,side:'sell'});return;
      }
      if(a==='undo59'){s.picks=s.picks.filter(o=>o.key!==v);return;}
      if(a==='locate59'){scroll('.s59-choose');return false;}
      if(a==='advance59'){
        const game=await call(a,{id,step:g.step,orders:s.picks,tag:v.tag,note:v.note});
        openGame(s,game);return;
      }
      if(a==='ledgerPage'||a==='ledgerTab'){
        const next=await call('play59',{id,tab:a==='ledgerTab'?v:g.ledger.tab,page:a==='ledgerPage'?Number(v):0});
        g.ledger=next.ledger;return;
      }
      if(a==='search59'||a==='candidate59'){
        const q=a==='search59'?{order:v.order,desc:v.desc==='1',term:v.term,page:0}:{order:g.order,desc:g.desc,term:g.term,page:Number(v)};
        s.game=await call('play59',{id,...q});scroll('.s59-candidates');
      }
    },
    leave(s){s.game=null;s.note='';s.picks=[];},
    receive(s,msg,draw,work,root){
      observe(exercise,s,msg,work,root,'preparing59',async owner=>{
        await fresh(owner);
        if(owner.data.game&&!owner.data.errorText)openGame(owner,await call('play59',{id:owner.data.game}));
      });
    }
  });
  function preserve(ev){
    const el=ev.target;
    if(!el.closest('#challenge59View')||!['tag','size','note','source'].includes(el.name))return;
    exercise.state()[el.name]=el.name==='source'?Number(el.value):el.value;
  }
  RadarUI.events.onPage('challenge59', 'input',preserve);
  RadarUI.events.onPage('challenge59', 'change',preserve);
  function changes(r){
    const v=r.alternative,a=r.plan;
    return (a?block('事前计划核对',stats([
      ['已锁定计划',a.planned+' 轮','只统计已平仓'],['发现执行偏差',a.deviations+' 轮'],['可重放',a.paired+' 轮'],['按计划与实际差额',pnl(a.difference),'按原计划减实际结果']
    ])+note('只对时间、计划及历史日线满足要求的交易估算。退出受当时的涨跌停等限制。'),go('profile40','核对每笔依据')):'')+
      block('如果亏损后暂停一天开新仓',note('仅核对一次买入、一次卖出且已结算的交易。上一笔亏损卖出后，下一个有交易日历的交易日不开新仓，现金留存，之后不另选股票。')+
        (v.count?stats([['符合条件',v.pairs+' 笔'],['跳过开仓',v.count+' 笔'],['原盈亏',pnl(v.actual)],['暂停后',pnl(v.instead)],['差额',pnl(v.gap)]])+
          table(['被跳过的股票','原买入','原卖出','原盈亏'],v.examples.map(t=>[e(t.code),e(t.entry),e(t.exit),pnl(t.pnl)])):
          empty(v.pairs?'可核对 '+v.pairs+' 笔，没有触发可比较的暂停。':'缺少可独立核对的买卖对。'))+
        note('列出最近 6 个受影响的例子。其余交易不变，不重新分配资金。只是假设对照，不能据此推断下一次的表现。'));
  }
  function results(s,r){
    const what=r.source==='personal'?'轮':'笔';
    const has=r.fills>0;
    const summary=block(has?`${r.start} 至 ${r.last} · ${r.days} 个成交日`:'当前记录',
      (has?stats([['已结算盈亏',pnl(r.net),`盈利 ${r.wins} · 亏损 ${r.losses} · 持平 ${r.closed-r.wins-r.losses}`],
        ['已结算',r.closed+what,`买入 ${r.buys} 笔 · 卖出 ${r.sells} 笔`],
        ['成交费用',money(r.fees),r.unknownFees?'费用不全':'占成交额 '+num(r.feePct,3)+'%'],
        ['未平仓',r.open==null?'无记录':r.open+' 只',r.floating==null?'未统计浮动盈亏':'浮盈亏 '+money(r.floating)+' 元']
      ])+line(note(`平均盈利 ${money(r.avgWin)} 元 · 平均亏损 ${money(r.avgLoss)} 元 · 成交最集中 ${r.busiest[0]} 有 ${r.busiest[1]} 笔`))+
        (r.slippage!=null?note('已计入滑点 '+money(r.slippage)+' 元'+(r.ending==null?'':' · 期末资产 '+money(r.ending)+' 元')):''):'')+
        r.messages.map(note).join('')+line(r.signals.map(t=>status(t.title+' · '+t.count,'wait')).join('')),status(s.data.labels[r.source]));
    if(!has)return summary;
    const details=block('交易明细',table(['代码','建仓','卖出','已结算盈亏','复盘依据'],r.rows.map(o=>[
      e(o.code),e(o.start||'—'),e(o.end||'未平仓'),pnl(o.pnl),
      `<div class="s59-reason">${e(o.state)}${o.check?note(o.check):''}${!hide()&&o.proof?.length?note(o.proof.join(' · ')):''}</div>`
    ]),'没有可归入已结算交易的明细。')+pager(r,'habitPage59'),'','s59-rows');
    const breakdown=block('成交集中度',table(['股票','双边成交额','占比'],r.weights.map(o=>[
      e(o.code),money(o.amount),hide()?'••••':n(o.weight,1)+'%'
    ]))+note('成交最多的 5 只。成交额占比反映交易频次和规模，不等同于持仓权重。')+
      note(r.exposure&&!hide()?`按持仓市值，期末最高是 ${r.exposure.code}，占已估值股票的 ${r.exposure.weight}%。`:'本页没有可显示的期末持仓权重。'))+
      block('按卖出月份',pageTable(s,'months',['月份','已结算','盈利','净盈亏'],r.months,
        o=>[e(o.month),o.n,o.wins,pnl(o.pnl)],'暂无可比较的卖出。',6));
    return summary+`<div class="sr-split">${breakdown}</div>`+changes(r)+details;
  }
  function habits(s){
    const d=s.data,k=s.source,choices=d.choices[k],labels=Object.fromEntries(choices.map(v=>[v.id,v.name]));
    const present=d.report?.source===k&&d.report?.id===s.id;
    return block('检查自己的交易',note('一次只读一个账本。手工日志、导入的交割单和各个虚拟账户分开统计，不会重复加总。')+
      busy(d,'habits59')+form('calc59',select('source','数据来源',d.labels,k)+
        (choices.length?select('id','当前记录',labels,s.id)+submit('开始复盘',!!d.active):note('没有可用的记录，请先打开来源。')),'sr-inline s59-commit')+
      note('只在本机计算。新成交或标签变动后，请重新复盘。'),
      go(d.routes[k],'打开来源','link',s.id?{id:s.id}:{}))+(present?results(s,d.report):'');
  }
  const review=register('habits59',{
    async load(s,p){
      s.data=await call('habits59');
      const r=s.data.report;
      s.source=Object.hasOwn(s.data.labels,p.source)?p.source:r?.source||'personal';
      const choices=s.data.choices[s.source],id=p.id??r?.id;
      s.id=choices.some(v=>v.id===id)?id:choices[0]?.id;
      s.pages={};
    },
    view:habits,
    async action(s,a,v){
      if(a==='stop59'){await call(a,{job:v});return false;}
      if(a==='calc59'){
        s.id=Number(v.id);s.pages={};
        await call(a,{source:s.source,id:s.id});s.data=await call('habits59');return;
      }
      if(a==='habitPage59'){
        s.data.report=await call(a,{source:s.source,id:s.id,page:Number(v)});scroll('.s59-rows');
      }
    },
    receive(s,msg,draw,work,root){
      observe(review,s,msg,work,root,'habits59',async owner=>{owner.data=await call('habits59');});
    }
  });
  RadarUI.events.onPage('habits59', 'change',ev=>{
    const el=ev.target;
    if(!el.closest('#habits59View [data-submit=calc59]'))return;
    const s=review.state();
    if(el.name==='source'){
      s.source=el.value;s.id=s.data.choices[s.source][0]?.id;
    }else if(el.name==='id')s.id=Number(el.value);
    review.draw();
  });
})();
