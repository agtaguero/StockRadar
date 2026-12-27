(() => {
  'use strict';
  const {api,e,n,status,delta,note,warn,btn,go,tabs,line,block,empty,field,select,submit,form,stats,table,pageTable,register}=RadarUI.Studio;
  const tracks={demo:'模拟演示',forward:'向前观察',archive:'历史归档'};
  const pct=x=>x==null?'—':n(x)+'%';
  const interval=r=>r.mature?n(r.interval[0],1)+'% – '+n(r.interval[1],1)+'%':'—';
  const count=r=>r.mature+' / '+r.total;
  const excess=(value,num)=>delta(value)+note('可比 '+num+' 条');
  const nav={totals:'总体效果',groups:'分组验证',rows:'逐条核查',days:'发布记录'};
  function controls(s){
    const d=s.data,p=d.params,final=d.demo?'demo':p.track;
    return block('',form('run',(d.demo?status('示例数据','wait'):select('track','样本库',{forward:tracks.forward,archive:tracks.archive},final))+
      select('origin','首发来源',d.demo?{daily:'演示收盘'}:d.origins,p.origin)+select('h','重点周期',{1:'1 日',3:'3 日',5:'5 日',10:'10 日',20:'20 日'},p.h)+
      field('until','观察截止',p.until,'date','required')+submit('核验效果',s.pending)+(s.pending?btn('stop','停止'):''))
      +note(d.demo?'示例库为历史合成样本，不计入联网观察。':'最近 60 个发布日。向前观察只收录本机当日实际发布的首份名单，收盘后更新关注行情或完成全市场扫描可积累样本。'),'','sr-tint');
  }
  function about(){
    return '<details><summary>成交、费用与统计口径</summary>'+note('每条独立使用 2 万元预算，下一交易日按开盘价尝试买入。开盘涨停、停牌、预算不足等不延后追入。可成交率的分母仅含能判断的样本，缺报及未到期另计。')+
      note('第 1 日受 T+1 限制仅按收盘价估值，扣买入费用。第 3、5、10、20 日按各自收盘价模拟卖出，计双边费用与滑点。跌停或股份冻结不假设卖出。极值使用持有期最高和最低价，含买入费用。')+
      note('收益含已知送转及税前应收。对比基准取相同区间沪深 300 价格涨幅，与锁定行业内其他股票的等权收益（前 40 只候选，次日开盘起计，含此后已知送转和税前应收，按每股连续计算）。日线缺口、疑似除权异常或方案迟到的同业不参与。行业、指数不计交易成本。')+
      note('胜率按净收益严格大于零计，区间为 95% Wilson 估计。重复个股与同日样本存在关联，结果仅供描述。分组的最近 20 条均值转负且比此前 20 条正均值低至少 2 个百分点时提示转弱。')+'</details>';
  }
  function totals(r){
    const row=r.totals[r.h];
    return block(r.h+' 日观察',stats([
      ['次日开盘可成交',pct(row.available),row.filled+' 只次 / 可判断 '+row.known+' 只次'],
      ['有效 / 全部',count(row),'未到期 '+row.pending+' 条'],
      [r.h===1?'平均估值变化':'平均净收益',delta(row.net),'扣费 · 等权'],
      ['正收益占比',pct(row.winPct),interval(row)]
    ])+(row.calendarPending?warn('有 '+row.calendarPending+' 条涉及未核验年份，请在数据中心核验交易日历。'):'')+(row.mature<30?warn('有效样本少于 30 条，暂不据此判断策略稳定性。'):'')+
      table(['持有期','有效 / 全部','均值','平均最大浮盈','平均最大浮亏','相对沪深 300','相对行业'],Object.entries(r.totals).map(([k,x])=>[k==='1'?'1 日估值':k+' 日',count(x),delta(x.net),delta(x.peak),delta(x.trough),excess(x.alpha,x.alphaN),excess(x.sectorAlpha,x.sectorN)]))+about(),
      btn('tab','查看明细','link','rows'));
  }
  function examples(s){
    const r=s.result,items=s.key?r.rows.filter(x=>x[s.key]===s.label):r.rows;
    return block((s.key?s.label+' · ':'')+r.h+' 日样本',pageTable(s,'items',['首发 / 名称','策略 / 评分','次日开盘','观察状态','净变化','沪深 300 超额','行业超额',''],items,(x,i)=>{
      const m=x.horizons[r.h];
      return [e(x.name)+note(x.day+' · '+x.code),e(x.strategy)+note(x.style+' · '+x.score+' 分'),x.entry?n(x.buy.price):x.entry===false?'未买入':'—',status(m.state,m.net==null?'wait':'good'),delta(m.net),delta(m.alpha),delta(m.sectorAlpha),btn('detail','依据','link',r.rows.indexOf(x))];
    },'暂无样本',15),s.key?btn('all','清除筛选','link'):'');
  }
  function detail(s){
    const x=s.result.rows[s.detail],meta=s.result.snapshots[x.day],sig=x.signal;
    return block(x.code+' '+x.name+' · '+x.strategy,
      line(status(x.day+'　'+x.score+' 分'),note('当时 '+x.regime+' · '+(x.sector||'行业未存')+' · '+(x.source||tracks[s.result.track])))+
      note('入选价格 '+n(x.price)+' 元，'+(x.entry?'次日开盘 '+n(x.buy.open)+'，模拟成交 '+n(x.buy.price)+' 元 × '+n(x.buy.qty,0)+' 股，买入费 '+n(x.buy.fees)+' 元':x.reason||'等待次日收盘确认'))+
      table(['周期','日期','状态','扣费后','浮盈 / 浮亏','费用','退出价','同业覆盖'],Object.entries(x.horizons).map(([k,t])=>[
        k+' 日',e(t.day),e(t.state)+note(t.reason||''),delta(t.net),delta(t.peak)+' / '+delta(t.trough),
        n(t.fees),n(t.exitPrice),t.peerN==null?'—':t.peerN+' / '+x.peerCount+(t.peerSkipped?note('资料待核 '+t.peerSkipped):'')]))+
      (sig.reasons||[]).slice(0,5).map(v=>note(typeof v==='string'?v:JSON.stringify(v))).join('')+
      '<details><summary>原始条件、权重与对照样本</summary><div class="sr-text">'+e(JSON.stringify({条件:meta.params,费用:meta.costs,同业:x.peers,信号:x.signal,锁定摘要:meta.digest||'无'},null,2))+'</div></details>'+go('ledger32','查看日线版本','link',{tab:'bars',code:x.code}),
      btn('back','返回样本'));
  }
  async function run(s,p){
    s.key=null;s.detail=null;s.pages={};s.pending=true;s.result=null;
    try{await api().call('measure36',p);}catch(err){s.pending=false;throw err;}
  }
  register('forward36',{
    initial:()=>({tab:'totals'}),
    load:async s=>{s.data=await api().call('forward36');if(!s.data.busy&&!s.result)await run(s,s.data.params);else if(s.data.busy)s.pending=true;},
    view(s){
      const r=s.result;
      if(!r)return controls(s)+empty(s.pending?'正在核对交易日、日线和锁定样本…':'请选择来源，再核验效果');
      if(s.detail!=null)return detail(s);
      let body='';
      if(!r.rows.length&&s.tab!=='days')body=empty('尚无此来源的入选样本。收盘后可完整扫描，旧版记录请选择历史归档。',go('sweep','盘后扫描','btn'));
      else if(s.tab==='totals')body=totals(r);
      else if(s.tab==='rows')body=examples(s);
      else if(s.tab==='groups')body=block('分组验证 · '+r.h+' 日',pageTable(s,'groups',['分组','有效 / 全部','均值','正收益占比','近期 / 前期','趋势',''],r.groups,(x,i)=>[
        e(x.name)+note(x.title),count(x),delta(x.net),pct(x.winPct)+note(interval(x)),delta(x.recent)+' / '+delta(x.prior),status(x.state,x.state==='近期转弱'?'bad':''),btn('group','样本','link',i)
      ])+about());
      else body=block('发布记录',pageTable(s,'pub',['入选日','首次锁定','入选数','市场样本','当时状态','摘要前 12 位'],Object.entries(r.snapshots),([day,v])=>[e(day),e(v.stamp||'未留存'),v.countPicks,v.count||'—',e(v.regime),e(v.digest.slice(0,12)||'—')]));
      return controls(s)+line(tabs('tab',nav,s.tab),status(tracks[r.track]+' · 截至 '+r.asof,r.track==='forward'?'good':'wait'))+
        (r.track==='archive'?warn('历史归档仅作回看，不计入向前观察。部分首发时间、参数、行业快照未留存。'):'')+body;
    },
    async action(s,key,v){
      if(key==='run'){s.tab='totals';await run(s,v);return;}
      if(key==='stop'){await api().call('stop36');return;}
      if(key==='tab'){s.tab=v;s.key=null;s.pages={};}
      if(key==='all'){s.key=null;s.pages={};}
      if(key==='group'){const g=s.result.groups[v];s.key=g.field;s.label=g.name;s.tab='rows';s.pages.items=0;}
      if(key==='detail'){s.detail=Number(v);document.getElementById('main').scrollTop=0;}
      if(key==='back')s.detail=null;
    },
    receive(s,msg,draw){
      const r=msg.result36;if(!r)return;
      s.pending=false;
      if(r.fault||r.cancelled){s.error=r.fault||'已停止核验';draw();return;}
      if(!s.data)return;
      s.result=r;s.data.params={...s.data.params,origin:r.origin,track:r.track,h:r.h,until:r.until};draw();
    }
  });
})();
