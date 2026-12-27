(() => {
  'use strict';
  const {api,e,n,delta,status,note,warn,btn,go,tabs,line,block,empty,field,select,submit,form,stats,table,pageTable,chart,values,register}=RadarUI.Studio;
  const views={setup:'回测设置',history:'历史报告',report:'回测结果'};
  const detail={curve:'权益曲线',signals:'信号依据',orders:'委托与成交',trades:'已平仓',coverage:'分钟质量',params:'参数与限制'};
  const fees={commissionBps:'佣金（基点）',minCommission:'最低佣金（元）',stampBps:'印花税（基点）',transferBps:'过户费（基点）',slippageBps:'单边滑点（基点）'};
  const fields={allocation:'单次预算（%）',participation:'量能上限（%）',stop:'止损（%）',take:'止盈（%）',trail:'回撤退出（%）',hold:'持有期（交易日）'};
  const textTime=t=>t?e(t.slice(0,10))+note(t.slice(11,16)):'—';
  const direction=o=>status(o.side==='sell'?'卖出':'买入',o.side==='sell'?'good':'wait');
  const ruleNames=d=>Object.fromEntries(Object.entries(d.rules).map(([k,a])=>[k,a[0]]));
  const mode=d=>status(d.demo?'合成分钟路径':'联网库 · 本地存档',d.demo?'wait':'');
  const grid=body=>'<div class="sr-grid">'+body+'</div>';
  const inputs=(obj,p)=>grid(Object.entries(obj).map(([k,label])=>field(k,label,p[k],'number','required step="any" min="0"')).join(''));
  function limitations(){
    return note('只在完整 K 线收盘后判定，下一可交易分钟按开盘价加减滑点估算。时间为分钟结束时刻。每只每天最多一次买入尝试，缺失下一分钟或部分买入时余量取消。')+
      note('持仓期间按已完成周期的收盘价判断止盈、止损及相对持仓高点的回撤。达到持有期后，14:45 起触发离场。卖出有 T+1 或未成交余量时顺延。期末不强平。')+
      note('每次最多占实际执行分钟成交量的设定比例，涨停不买、跌停不卖，不模拟集合竞价排队和逐笔盘口。普通沪深股票按 10%，创业板和科创板按 20% 估计，特殊交易日应另核。');
  }
  function coverage(s,r){
    return block('分钟质量 · '+r.params.period+' 分钟',line(status(r.count+' 条原始分钟'),status('缺 '+r.missing+' 分钟',r.missing?'wait':'good'))+
      pageTable(s,'cov',['交易日','首尾时间','原始 / 完整周期','昨收','缺分钟','缺金额','来源'],r.coverage,x=>[
        e(x.day),x.first?e(x.first+' – '+x.last):'—',x.raw+' / '+x.complete,n(x.prev),x.missing+note(x.gaps.join(' ')),x.noAmount,e(x.sources.join('、')||'—')
      ])+note('通常每天 240 条，收盘集合竞价从 14:57 直接到 15:00 时，完整日可为 238 条。无成交额时依赖均价的策略可能无信号。昨收缺失或来源冲突当日不成交。'));
  }
  function setup(s){
    const d=s.data,p=s.params,dates=d.dates;
    return block('',line(mode(d)+note(dates.length?'可用 '+dates[0]+' 至 '+dates.at(-1)+' · '+dates.length+' 个交易日':'该代码未存分钟线，请先归档或导入'),go('data25','分钟归档')+(d.demo?'':btn('file','导入分钟 CSV')))+
      (s.preview?line(warn('待导入 '+s.preview.count+' 条，跳过已有 '+s.preview.ignored+' 条，不覆盖原档案。'),btn('cancel','取消')+btn('apply','确认导入','primary','',!s.preview.count)):'')+
      form('run',RadarUI.Forms62.heading(1)+
        line(select('rule','入场策略',ruleNames(d),p.rule)+field('capital','本金（元）',p.capital,'number','required step="any" min="0"')+'<div id="rule39">'+note(d.rules[p.rule][1])+'</div>')+
        RadarUI.Forms62.heading(2)+line(field('code','股票代码',p.code,'text','required pattern="[0-9]{6}"')+btn('lookup','检查区间')+
        field('start','开始',p.start,'date','required')+field('end','结束',p.end,'date','required')+select('period','K 线周期',{1:'1 分钟',5:'5 分钟',15:'15 分钟'},p.period))+
        RadarUI.Forms62.fold('params39','高级 · 仓位、退出、费用与滑点',inputs(fields,p)+inputs(fees,p))+
        line(RadarUI.Forms62.heading(3)+note('单次 1 至 120 个交易日，量能上限 0.1% 至 30%'),btn('inspect','先检查数据','btn','',s.pending)+submit('运行回测',s.pending)),'stack')+
        (d.demo?note('演示路径由样例日线合成，供检验功能。切换至联网库后只使用本地实际归档的分钟。'):
          note('CSV 首行　代码,时间,开盘,最高,最低,收盘,成交量,成交额。时间按北京时间 YYYY-MM-DD HH:mm，量为股，额为元，已有记录跳过。'))+
        '<details><summary>成交边界与退出顺序</summary>'+limitations()+'</details>','','sr-tint')+(s.check?coverage(s,s.check):'');
  }
  function history(s){
    const d=s.data;
    return block('最近 100 份本机报告',pageTable(s,'history',['编号 / 保存','代码','入场策略','周期','交易区间','累计收益',''],d.history,r=>[
      '#'+r.id+note(r.stamp),e(r.code),e(d.rules[r.rule][0]),r.period+' 分钟',e(r.start)+note(r.end),delta(r.net),btn('report','打开','link',r.id)
    ]));
  }
  function result(s){
    const r=s.result,p=r.params,z=r.totals;
    const head=block('#'+r.id+'　'+p.code+' · '+s.data.rules[p.rule][0]+' · '+p.period+' 分钟',
      line(mode(s.data),note(p.start+' 至 '+p.end+'　日末持股 '+n(z.qty,0)+' 股'))+
      stats([['累计收益',delta(z.net),'权益 '+n(z.equity)],['最大回撤',n(z.maxDD)+'%','按可见分钟收盘'],['成交 / 部分成交',z.filled+' / '+z.partial,'未成交 '+z.rejected+' 次'],['平仓胜率',z.winPct==null?'—':n(z.winPct)+'%','平仓 '+r.trades.length+' 次'],['费用合计',n(z.fees),'滑点 '+n(z.slippage)]])+
      (r.missing||r.warnings.length?warn('原始分钟缺口 '+r.missing+' 个，提示 '+r.warnings.length+' 条。请查看分钟质量与限制。'):'')+
      (r.pending?note('期末仍有退出条件等待执行 · '+r.pending.why):''),btn('reuse','沿用参数'),'sr-tint');
    let body;
    if(s.reportTab==='curve')body=block('日末权益',chart(r.curve,'net')+pageTable(s,'curve',['交易日','权益','现金','应收','持股','累计收益','回撤'],r.curve,x=>[x.day,n(x.equity),n(x.cash),n(x.credit),n(x.qty,0),delta(x.net),delta(x.drawdown)]));
    if(s.reportTab==='signals')body=block('已完成周期形成的信号',pageTable(s,'signals',['信号','产生时间','方向','收盘 / 均价','成交量','依据','执行'],r.signals,x=>[
       '#'+x.signal,textTime(x.created),direction(x),n(x.close)+note('均价 '+n(x.vwap,3)),n(x.volume,0),'<div class="text35">'+e(x.why)+note(x.deferred?'T+1 或股份冻结，等待可卖':'')+'</div>',btn('signal','查委托','link',x.signal)
    ],'没有触发信号，请检查策略时段、行情完整性及所需成交额。'));
    if(s.reportTab==='orders')body=block(s.filter?'信号 #'+s.filter+' 的委托':'分钟委托',pageTable(s,'orders',['信号时间','执行分钟','方向','模拟成交 / 期望','成交价','量能上限','费用 / 滑点','结果'],r.orders.filter(x=>!s.filter||x.signal===s.filter),x=>[
      textTime(x.created),textTime(x.time),direction(x),n(x.qty,0)+' / '+n(x.wanted,0),n(x.price||null),n(x.capacity,0),n(x.fees)+' / '+n(x.slippage),
      x.ok?status(x.partial?'部分成交':'成交',x.partial?'wait':'good'):'<div class="text35">'+e(x.reason)+'</div>'
    ],'无可执行委托。若期末仍受 T+1 限制，退出将保留为待办。'),s.filter?btn('clear','全部委托','link'):'');
    if(s.reportTab==='trades')body=block('已平仓轮次',pageTable(s,'trades',['买入分钟','全部卖出','净盈亏','退出触发'],r.trades,x=>[textTime(x.entry),textTime(x.exit),delta(x.pnl,' 元'),e(x.reason)]));
    if(s.reportTab==='coverage')body=coverage(s,r)+r.warnings.map(note).join('');
    if(s.reportTab==='params')body=block('计算参数与输入依据',note(s.data.rules[p.rule][1])+table(['参数','设置'],Object.entries({capital:'本金（元）',...fields,...fees}).map(([key,label])=>[label,e(p[key]??p.costs[key])]))+
      note('数据摘要 SHA-256　'+r.digest)+limitations());
    return head+tabs('section',detail,s.reportTab)+body;
  }
  RadarUI.events.onPage('lab39', 'change',ev=>{
    if(ev.target.matches('#lab39View select[name=rule]'))document.getElementById('rule39').innerHTML=note(view.state().data.rules[ev.target.value][1]);
  });
  const view=register('lab39',{
    initial:()=>({tab:'setup',reportTab:'curve'}),
    load:async(s,p)=>{
      s.data=await api().call('lab39',{code:p.code||s.params?.code});s.params=s.data.defaults;
      s.tab='setup';s.check=s.preview=null;s.pending=s.data.busy;
    },
    view(s){
      return line(tabs('tabs',s.result?views:{setup:views.setup,history:views.history},s.tab),s.pending?btn('stop','停止计算'):go('replay32','历史池回测'))+
        (s.pending?empty('正在逐分钟核验信号、成交与止损…'):{setup,history,report:result}[s.tab](s));
    },
    async action(s,key,v,el){
      if(key==='tabs'){
        if(s.tab==='setup'&&el.closest('main').querySelector('form'))s.params=values(el.closest('main').querySelector('form'));
        if(v==='history')s.data=await api().call('lab39',{code:s.data.code});
        s.tab=v;return;
      }
      if(key==='section'){s.reportTab=v;s.filter=0;return;}
      if(key==='signal'){s.reportTab='orders';s.filter=Number(v);s.pages.orders=0;return;}
      if(key==='clear'){s.filter=0;return;}
      if(key==='cancel'){s.preview=null;return;}
      if(key==='file'){const p=await api().call('file39');if(!p.cancelled)s.preview=p;return;}
      if(key==='apply'){
        const r=await api().call('applyMinutes39',{token:s.preview.token,confirm:true});
        s.data=await api().call('lab39',{code:s.preview.codes[0]});s.params=s.data.defaults;s.preview=s.check=null;api().toast('已导入 '+r.count+' 条');return;
      }
      if(key==='lookup'){const form=el.closest('form'),p=values(form);s.data=await api().call('lab39',{code:p.code});s.params={...p,start:s.data.defaults.start,end:s.data.defaults.end};s.check=null;return;}
      if(key==='stop'){await api().call('stop39');return;}
      if(key==='report'){s.result=await api().call('report39',{id:Number(v)});s.tab='report';s.reportTab='curve';s.pages={};return;}
      if(key==='reuse'){s.params={...s.result.params,...s.result.params.costs};s.data=await api().call('lab39',{code:s.params.code});s.tab='setup';s.check=null;return;}
      if(key==='run'||key==='inspect'){
        s.params=key==='run'?v:values(el.closest('form'));s.pending=true;s.check=null;
        try{await api().call(key==='run'?'run39':'inspect39',s.params);}catch(err){s.pending=false;throw err;}
      }
    },
    receive(s,msg,draw){
      const r=msg.result39;if(!r)return;
      s.pending=false;s.pages={};s.filter=0;
      if(r.fault)s.error=r.fault;
      else if(r.totals){s.result=r;s.tab='report';s.reportTab='curve';}
      else s.check=r;
      draw();
    }
  });
})();
