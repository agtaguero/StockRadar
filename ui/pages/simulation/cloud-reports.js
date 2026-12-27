/* Read-only account, decision trail, report and offline example renderers.
   Session authority and all requests stay in the trading controller. */
'use strict';
RadarUI.makeCloudReports = ({
  chips, detail, text, fen, pnl, summaryList, runtime, modelLine, simulation, consumption,
  pre, percent, points, practice, calculator, studyActions, help, costs
}) => {
  const {api,e,n,delta,status,note,warn,btn,go,line,tabs,block,empty,stats,table,pageTable} = RadarUI.Studio;
  const {head,name,fmt,icon,pager} = RadarUI.Work50;
  const category={all:'全部',trades:'决策与成交',market:'全市场初选',calls:'云端请求',issues:'异常',reports:'结算'};
  const kinds={start:'启动',consent:'本轮授权',scan:'全市场',request:'发起请求',scout:'初选判断',coverage:'覆盖情况',
    enrich:'补充资料',empty:'空仓',pause:'暂停',resume:'恢复',expire:'超时',decision:'模型判断',error:'异常',gap:'间断',
    price:'价位复查',usage:'服务用量',compare:'首轮对照',fill:'已成交',reject:'未执行',close:'日结',finish:'五日结算',end:'提前结束'};
  const kind=k=>status(kinds[k]||k,['error','reject','pause','expire','gap'].includes(k)?'wait':['fill','decision','finish'].includes(k)?'good':'');
  const viewNumber=n=>btn('number','判断 #'+n,'link',n);

  function proof(items=[],compact=false){
    const summary=chips(items.map(x=>status(x.label+' '+x.value)));
    if(compact||!items.some(x=>x.asof))return summary;
    const group=items.find(x=>x.comparison)?.comparison.group;
    const rows=items.map(x=>{
      const c=x.comparison;
      return [e(x.label),e(String(x.value)),e(x.asof||'—')+(x.published?note('披露 '+x.published):'')+(x.reference?note(x.reference):''),
        c?e(String(c.median))+note('另 '+fmt(c.count)+' 只'):'—',c?fmt(c.below)+' / '+fmt(c.equal):'—'];
    });
    return summary+`<div class="c50-proof">${detail('核对原始数值与时点'+(group?' · '+group:''),table(['指标','当时值','报价或资料日期','参照中位数','更低 / 相同'],rows)+
      note('取自当次请求。'+(group?'只比较同次请求中其他有值的股票，至少 3 只。资料按同一日期比较，不代表全市场或行业排名。':'没有适合横向比较的指标或样本不足。'))+
      note('模型文字属于判断。本机核实引用字段及部分明确数字，无法验证所有观点。'))}</div>`;
  }
  const origin=c=>c.origin?note(`入围快照 ${c.origin.at} · ${n(c.origin.price)} 元${c.origin.category?' · '+c.origin.category+' · 相对同行 '+(c.origin.gap>0?'+':'')+c.origin.gap+' 个百分点':''}`):'';
  function proposal(o,sample=false){
    const direction=o.side==='buy'?'买入 · 预算 '+fmt(o.amount)+' 元':o.side==='sell'?
      (o.sellQty?'卖出 '+fmt(o.sellQty)+' 股':'卖出全部可用股数'):'入围';
    return `<article class="c50-proposal" data-reading50="order-${e(o.code)}-${e(o.side||'pick')}-${e(o.accepted||o.origin?.at||'')}">${line((sample?status(o.name||'合成示例'):go('profile50',o.name?o.name+' '+o.code:o.code,'link',{code:o.code}))+status(direction,o.side==='sell'?'violet':'')+
      (o.accepted?note(o.accepted+' 提交 · '+o.expires.slice(11)+' 到期'):''))}
      ${text(o.why)}${origin(o)}${proof(o.evidence)}${o.risk?note('风险 · '+o.risk):''}</article>`;
  }
  const threshold=r=>(r.direction==='above'?'≥ ':'≤ ')+n(r.price)+' 元';
  function observePrices(answer){
    return (answer.levels||[]).map(r=>`<article class="c50-proposal" data-reading50="price-${e(r.code)}-${e(r.direction)}">${line(go('profile50',r.name+' '+r.code,'link',{code:r.code})+status('观察 '+threshold(r)))}
      ${text(r.why)}${proof(r.evidence)}</article>`).join('');
  }
  function liveLevels(w){
    const list=table(['代码','观察条件','判断时 / 元','最新采样 / 元','采样时间','状态'],w.items.map((r,i)=>[
      go('profile50',r.code,'link',{code:r.code}),e(threshold(r)),n(r.base),n(r.last),
      e(r.observed?.slice(11)||'—')+(r.source?note(RadarUI.sourceLabel(r.source)):''),r.invalid?status('原报价冲突','wait'):
      w.hits?.[i]?status('等待确认','wait'):r.fresh?status('未达到'):note(w.checks?'缺本次报价':'等待采样')]));
    return block('盘中观察价位',line(note(w.start.slice(11)+' 至 '+w.stop.slice(11)+' · 已采样 '+w.checks+' 次'),viewNumber(w.number))+list+
      note('两笔新报价都满足时提前请求一次判断。抽样可能错过短暂变化，观察价不能直接成交。'),'','w50');
  }
  function triggerInfo(signal){
    if(!signal)return '';
    const rows=signal.matches.map(r=>[e(r.code),e(threshold(r)),n(r.first)+note(r.sample),n(r.current)+note(r.confirmed)]);
    return line(status('价位提前复查'),viewNumber(signal.number))+table(['代码','原观察条件','首次触及 / 元','再次确认 / 元'],rows);
  }
  function reasoning(answer,sample=false){
    return text(answer.view)+(answer.risk?note('风险 · '+answer.risk):'')+
      (answer.next?line(status('申请 '+answer.next+' 分钟后复查')+(answer.rescan?status('申请重新扫描'):'')):'')+
      (answer.revisit?note('若所有批次都未入围且空仓，建议 '+answer.revisit+' 分钟后重新扫描。'):'')+
      ((answer.orders||answer.picks||[]).map(o=>proposal(o,sample)).join('')||note(answer.orders?'主动观望，没有委托。':'本批没有入围标的。'))+
      observePrices(answer)+(answer.levelStatus?note('当时安排 · '+answer.levelStatus):'')+triggerInfo(answer.priceTrigger);
  }
  function progressStats(t){
    return stats([['云端调用',fmt(t.calls)+' 次',`还可用 ${t.callsLeft} 次`],['决策',fmt(t.decisions)+' 次','主动观望 '+t.waits+' 次'+(t.advanced?' · 提前复查 '+t.advanced+' 次':'')],
      ['提交委托',fmt(t.orders)+' 笔','未执行 '+t.rejected+' 笔'],['盘中采样',fmt(t.frames)+' 次','间断 '+t.gaps+' 段'],['当日异常',fmt(t.errors)+' 次','可回查决策记录']]);
  }
  function inventory(a){
    const list=table(['股票','股数','含费成本价','估值价','市值 / 元','浮动盈亏','估值时间','来源','状态'],
      a.positions.map(p=>[name(p),fmt(p.qty),n(p.cost/100/p.qty,3),fen(p.mark),fen(p.mark*p.qty),pnl(p.mark*p.qty-p.cost),e(p.asof),e(RadarUI.sourceLabel(p.source)),
        a.frozen[p.code]?note(a.frozen[p.code]):p.available!=null?status('可卖 '+fmt(p.available)+' 股',p.available?'good':'wait'):
          status(p.opened.slice(0,10)===a.today.day?'当日买入':'已跨日')]),'当前虚拟账户没有股票');
    const lots=a.positions.flatMap(p=>(p.lots||[]).map(r=>[name(p),e(r.opened),fmt(r.qty),fen(r.cost),
      r.opened.slice(0,10)===a.today.day?status('当日买入','wait'):status('已跨日'),viewNumber(r.decision)]));
    const stockLots=lots.length?detail('查看剩余买入批次 · '+fmt(lots.length)+' 批',
      table(['股票','买入时间','剩余股数','含费成本 / 元','批次','买入依据'],lots)+
      note('按 '+a.today.day+' 计算 T+1 可卖数量。实际卖出还需核对行情、限价与成交量，按先买先卖分配成本。')):'';
    const r=a.result;
    return block('模拟持仓',stats([['可用现金',fen(r.cash)],['持仓市值',fen(r.market)],['已实现盈亏',pnl(r.realized)],['浮动盈亏',pnl(r.floating)]])+list+stockLots+
        (a.pending.length?detail('待成交委托 · '+a.pending.length,a.pending.map(o=>proposal(o)).join(''),true):''),
      note(a.positions.length+' / '+a.config.slots+' 只 · 单只上限 '+a.config.maxPct+'% · '+(a.config.rebalance?'分批调仓':'整仓卖出')+' · 单位为元'),'w50');
  }
  const effects=a=>(a?.daily||[]).flatMap(d=>d.impact?.rows||[]);
  const impactOf=(a,t)=>effects(a).find(r=>r.code===t.code&&r.decision===t.decision&&r.time===t.time);
  const sampleLabel=(at,price,source)=>fen(price)+note((at||'').slice(11)+' '+(api().sourceLabel(source)||''));
  function impactTrade(r,linked=true,teaching=false){
    const title=line((teaching?status(r.name):name(r))+status(r.side)+' '+fmt(r.qty)+' 股',linked?viewNumber(r.decision):note('判断 #'+r.decision));
    if(r.issue)return title+note('无法核对 · '+r.issue);
    const metrics=stats([['方向差',pnl(r.direction)],['等待影响',pnl(r.wait)],['滑点',pnl(r.slip)],['费用',pnl(r.expenses)],['操作差额',pnl(r.net)]]);
    const prices=table(['模型所见 / 元','收到判断','成交报价 / 元','成交价 / 元','当日收盘 / 元'],[[
      sampleLabel(r.sample,r.proposal,r.sampleSource),e(r.decided.slice(11)),sampleLabel(r.time,r.quote,r.source),
      fen(r.price),sampleLabel(r.close.time,r.close.price,r.close.source)]]);
    return `<article class="c50-proposal">${title}${metrics}${prices}${r.pnl==null?'':line(note('自买入到卖出的已实现盈亏 / 元')+pnl(r.pnl),note('操作差额只看卖出还是持有到当日收盘更有利。'))}</article>`;
  }
  function impactBlock(a){
    const v=a.impact;
    if(!v?.days)return '';
    const cover=status(`已核对 ${v.valid} / ${v.days} 天`,v.valid===v.days?'good':'wait');
    const totals=v.net==null?note(v.valid<v.days?'部分日期缺少可靠对照，不合计。':'已结算日没有成交，暂不评价操作。'):
      stats([['逐日差额合计',pnl(v.net),`${v.active} 天有成交，${v.improved} 天改善`],['方向差',pnl(v.direction)],['等待影响',pnl(v.wait)],['滑点',pnl(v.slip)],['费用',pnl(v.expenses)]]);
    const days=table(['交易日','不交易权益','实际权益','原持仓变动','操作差额','成交'],a.daily.map(d=>{
      const b=d.impact;
      return [e(d.day),fen(b?.baseline),fen(d.equity),pnl(b?.carry)+(b?.estimate?note('期初含估值'):''),
        b?.net==null?status('缺对照','wait'):pnl(b.net),fmt(d.buys+d.sells)+' 笔'];
    }));
    const data=a.daily.map(d=>{
      const b=d.impact;
      if(!b)return note(d.day+' · 缺开盘账本，无法比较。');
      const reason=b.issue?note(d.day+' · '+b.issue):'';
      return reason+(b.count?detail(d.day+' · 核对 '+b.count+' 笔成交',b.rows.map(r=>impactTrade(r)).join('')):'');
    }).join('');
    return block('当天操作与不交易对照',note('实际收盘权益减去当天不交易的收盘权益。正数表示操作改善结果，单位为元。')+
      totals+days+data+detail('如何计算操作差额',summaryList([
        '操作差额 = 实际权益 − 当天不交易的权益。原持仓变动加上操作差额，等于当日盈亏。期初有估值缺口时会单独标记。',
        '方向差按模型看到的报价到收盘的变化计算，买入看上涨，卖出看下跌。等待影响来自样本到可成交报价的变化。再减去滑点和费用，得到操作差额。',
        '买入与继续持有现金对比，卖出与继续持股对比。保持未卖出持仓，按确认收盘计价。逐日差额仅反映当天的选择，不能当作连续五天不交易的收益差。',
        '仅计入已结算的日期。缺收盘、报价冲突或账本不符时不给出相应比较。'
      ])),cover,'w50 c50-impact');
  }
  function trades(s,a){
    const table50=pageTable(s,'trades',['时间','股票','方向','股数','成交价','费用','滑点','已实现盈亏','当日操作差额','决策依据'],a.trades,
      t=>[e(t.time),name(t),status(t.side,t.side==='卖出'?'violet':''),fmt(t.qty),fen(t.price),fen(t.fees),fen(t.slippage),pnl(t.pnl),pnl(impactOf(a,t)?.net),viewNumber(t.decision)],'本轮尚无成交，可在决策记录中检查观望与拒单原因。',10);
    return block('模拟成交',table50+note('最近 50 笔，完整记录可按决策查阅。成交依据为判断后的新快照，费用和滑点已计入。操作差额在收盘核对后给出，详见日报。'),
      btn('section','查看决策记录','link','journal'),'w50');
  }
  function account(s){
    const a=s.data.session,t=a.today,last=a.lastDecision;
    const activity50=block(t.day+' · 运行情况',progressStats(t)+
      line(note(`最近估值 ${a.lastMark||'—'} · 本轮累计 ${fmt(a.serial)} 次请求`),
        btn('section','选股过程','link','universe'))+
      (['paused','running'].includes(a.status)?runtime(s.data.runtime,true):''),'','w50');
    const choice=last?block('最近判断 · '+last.time,reasoning(last),viewNumber(last.number),'w50'):'';
    return activity50+(a.watchLevels?liveLevels(a.watchLevels):'')+choice+inventory(a)+trades(s,a)+block('',modelLine(a.model)+simulation(),'','w50');
  }
  function distribution(scan){
    const mix=scan.distribution;
    if(!mix||mix.method!=='boards-v1')return '';
    const boards=Object.keys(mix.boards);
    return detail('各批股票数与板块分布',
      note('按交易日与代码确定分组，各板块轮流分入各批。批内顺序每日变化。入围上限按批计算，无法排除分组对模型判断的影响。')+
      table(['批次','股票总数',...boards,'答复'],mix.sizes.map((size,i)=>[
        i+1,fmt(size),...boards.map(k=>fmt(mix.boards[k][i])),i<scan.index?status('已核验','good'):'—'
      ])));
  }
  function sectors(scan){
    const rows=Object.values(scan.industries||{});
    if(!rows.length)return '';
    return detail('初选同行参照 · '+fmt(rows.reduce((n,r)=>n+r.count,0))+' 只',
      note('按本轮合格初选样本计算。表中数据包含本股，提供给模型的单股涨幅差值排除了本股，至少三家其他公司。交易所门类通常比细分行业更宽。')+
      table(['行业门类','样本','上涨','下跌','中位数','报价时段'],rows.map(r=>[e(r.title),fmt(r.count),fmt(r.up),fmt(r.down),n(r.median,4)+'%',e(r.first.slice(11)+(r.first===r.last?'':'–'+r.last.slice(11)))])));
  }
  function coverage(scan){
    if(!scan?.parts)return note('该时段尚无完整的市场快照。');
    const hint=scan.shortfall?'未达到 5,000 只，未发初选':scan.completed?'初选完成':scan.abandoned?'已中断，结果不用于交易':'正在分批研究';
    const exclusions=Object.entries(scan.excluded||{});
    return stats([['沪深清单',fmt(scan.listed)],['获取报价',fmt(scan.quoted)],['符合初选',fmt(scan.valid)],
      ['模型已答复',fmt(scan.seen),hint],['完成批次',fmt(scan.index)+' / '+fmt(scan.parts),'含重试请求 '+fmt(scan.attempts)+' 次']])+
      `<progress max="${scan.valid}" value="${scan.seen}" aria-label="已完成的股票数"></progress>`+
      note(RadarUI.sourceLabel(scan.source)+' · '+scan.started+' 至 '+scan.observed+(scan.completed?' · 模型完成于 '+scan.completed:''))+
      RadarUI.Work50.checkup(scan)+(scan.breadth?note(`初选时的有效样本 · 上涨 ${fmt(scan.breadth.up)} 只，持平 ${fmt(scan.breadth.flat)} 只，下跌 ${fmt(scan.breadth.down)} 只，涨跌中位数 ${n(scan.breadth.medianPct)}%`):'')+
      chips([status('未取到报价 '+fmt(scan.missing)),...exclusions.map(([k,v])=>status(k+' '+fmt(v),'wait')),
        ...Object.entries(scan.providers||{}).map(([k,v])=>status(k+' '+fmt(v)))])+
      note('已答复按通过校验的批次累计。异常请求计入上限，未产生完整结果的批次不计入已答复。')+distribution(scan)+sectors(scan);
  }
  function universe(s){
    const a=s.data.session;
    return block('最近一次全市场初选',coverage(a.scan)+
      note('按批交给模型独立初选。入围后，用更新的报价、可用的公开财务和技术数据，以及本轮虚拟持仓统一决策。'),
      btn('category','查看各批答复','link','market'),'w50')+
      block('最近完整一轮的候选',pageTable(s,'shortlist',['股票','入围理由','原始依据','查看'],a.candidates,
        c=>[name(c),text(c.why)+origin(c),`<div data-reading50="picked-${e(c.code)}-${e(c.number)}">${proof(c.evidence,true)}</div>`,viewNumber(c.number)],'暂无已完成的入围名单',10),
        status(fmt(a.candidates.length)+' 只 · 非排名'),'w50 c50-candidates')+
      block('调用量',consumption(a.today,a.config.tokenLimit)+stats([['当日输入字符',fmt(a.today.inputChars)],['有效返回及校验字符',fmt(a.today.outputChars)],
        ['当日剩余请求',fmt(a.today.callsLeft)],['当日完整初选',fmt(a.today.scans)+' / '+fmt(a.config.scans)]])+
        note('输入按预留请求计，输出不含未收到的答复。字符数与计费 token 不等，请以服务商账单为准。'),
        btn('category','查看请求原文','link','calls'),'w50');
  }
  function journal(s){
    const j=s.data.journal;
    return block('决策记录',tabs('category',category,s.filter)+
      (j.rows.length?`<div class="c50-journal">${j.rows.map(r=>`<button type="button" data-do="event" data-value="${r.id}">
         ${kind(r.kind)}<span><small>${e(r.time)}${r.number?'　#'+r.number:''}</small>${e(r.text)}</span>${icon('right',16)}</button>`).join('')}</div>`:empty('本类暂无记录'))+
      pager('journal',j.page,j.pages,j.total),note('点击一条记录，核对相关的报价、判断与执行结果。'),'w50');
  }
  const compareNote='首次有效判断时尚未持有的候选，按买入意向分组，含拒单。比较从提供给模型的报价到确认收盘的等权涨跌，不含费用和滑点。缺数或任一组为空时不计算差值。';
  function comparison(c,rows){
    const group=g=>g.total?delta(g.rate)+note(`${g.count} / ${g.total} 只有收盘，${g.up} 只上涨`):note('无样本');
    return table(['首次判断','有买入意向','未选入','差值 / 百分点','依据'],c.map(x=>[
      e(x.now),group(x.buy),group(x.other),delta(x.difference,''),x.buy.total+x.other.total?
       (rows?viewNumber(x.number):btn('compare','逐股核对','link',x.number)):viewNumber(x.number)]))+note(compareNote)+
      (rows?table(['股票','买入意向','判断前报价','样本时间','收盘价','涨跌幅','来源与确认时间'],
        rows.map(x=>[name(x),status(x.buy?'提出买入':'未选',x.buy?'violet':''),n(x.start),e(x.at),n(x.close),delta(x.rate),
         x.close?e(RadarUI.sourceLabel(x.source))+note(x.priceTime):note(x.issue||'缺确认收盘')])):'');
  }
  function trail(d,screen=false,a,review=false){
    const k=d.item,t=k.trade,o=k.order;
    let body='';
    if(k.answer)body+=reasoning(k.answer);
    if(k.levelStatus)body+=note('当时安排 · '+k.levelStatus);
    if(k.priceTrigger||k.request?.priceTrigger)body+=triggerInfo(k.priceTrigger||k.request.priceTrigger);
    if(k.nextNumber)body+=line(note('查看提前复查'),viewNumber(k.nextNumber));
    if(k.usage)body+=consumption({...k.usage,calls:1});
    if(o)body+=proposal(o);
    if(t)body+=line(name(t)+status(t.side)+note(RadarUI.sourceLabel(t.source)+' · '+t.time))+
      stats([['成交股数',fmt(t.qty)],['触发价 / 元',fen(t.quote)],['成交价 / 元',fen(t.price)],['费用 / 元',fen(t.fees)],['已实现盈亏',pnl(t.pnl)]])+
      line(note('原始判断 · '+t.decided+'　决策样本 · '+t.sample+'　报价 '+n(t.proposal)))+text(t.reason)+proof(t.evidence)+
      note('风险 · '+t.risk)+note(`佣金 ${fen(t.commission)} 元 · 印花税 ${fen(t.stamp)} 元 · 过户费 ${fen(t.transfer)} 元 · 滑点 ${fen(t.slippage)} 元`);
    if(t?.afterQty!=null)body+=line(note('持仓变化 · '+fmt(t.beforeQty)+' 股 → '+fmt(t.afterQty)+' 股'),
      note('成交后按 T+1 可卖 '+fmt(t.sellableAfter)+' 股'));
    if(t?.allocations?.length)body+=text('本次卖出分摊 · 元','strong')+
      table(['对应买入','买入时间','股数','含费成本','卖出费用','已实现盈亏'],
        t.allocations.map(b=>[viewNumber(b.decision),e(b.opened),fmt(b.qty),fen(b.cost),fen(b.fees),pnl(b.pnl)]))+
      note('按先买先卖匹配原始买入批次，本次卖出按总量收一次费用，再按股数分摊。');
    if(t||k.kind==='decision'){
      const linked=t?[impactOf(a,t)].filter(Boolean):effects(a).filter(r=>r.decision===d.number);
      if(linked.length)body+=text('与当日不交易对照 · 元','strong')+linked.map(r=>impactTrade(r,false)).join('');
    }
    if(k.scan)body+=coverage(k.scan);
    if(k.choice)body+=comparison([k.choice],k.rows);
    const links=d.links.map(x=>btn('event',(kinds[x.kind]||x.kind)+' · '+x.time.slice(11),'btn',x.id));
    const related=links.length?line(note('同一次调用'),links.join('')):'';
    const raw={...k};delete raw.request;
    const heading=k.kind==='scout'&&k.answer?.view&&k.text.endsWith(' · '+k.answer.view)?
      k.text.slice(0,-3-k.answer.view.length):k.text;
    return block('',line(kind(k.kind)+note(k.time+(d.number?' · #'+d.number:'')),btn('back',screen?'返回逐批核对':k.choice||review?'返回日报':'返回记录','btn'))+
      (k.answer?.view===heading?'':text(heading,'strong'))+related+body+detail('查看完整事件内容',pre(raw)),'','w50')+
      (k.request?inputs(d,k.request):'');
  }
  function feedback({account:a,previous:p}){
    if(!a)return '';
    const past=p?line(note('上次交易判断 · '+p.at),p.orders.length?chips(p.orders.map(o=>
      status(o.code+' '+(o.action==='buy'?'买入':'卖出')+' · '+o.result,o.result==='已成交'?'good':'wait'))):status('主动观望')):note('本轮首次交易判断');
    const ref=a.benchmark;
    return stats([['当时权益 / 元',n(a.equity)],['已实现 / 元',delta(a.realized,'')],['浮动 / 元',delta(a.floating,'')],
      ['采样最大回撤',percent(a.sampledMaxDrawdownPct)],['沪深 300',ref?delta(ref.returnPct):'—']])+
      (a.missingQuotes.length?warn('本次沿用旧估值或冻结的模拟持仓 · '+a.missingQuotes.join('、')):'')+
      (ref?note('沪深 300 采样区间 · '+ref.since+' 至 '+ref.asof):note('本次没有可比的基准起点或最新指数报价。'))+past;
  }
  function entryReview(entries,packet){
    if(packet.omitted?.includes('entryChecks'))return note('本次数据较多，未向模型附上买入依据回顾。可在原判断中查阅。');
    if(!entries?.length)return '';
    const reading=(v,at,published)=>v==null?note('本次缺项'):e(String(v))+note(at||'日期缺失')+(published?note('披露 '+published):'');
    const items=entries.map(x=>{
      const range=x.heldPeak==null?'':line(status('采样高点 '+n(x.heldPeak)+' 元')+status('采样低点 '+n(x.heldTrough)+' 元')+
        status('较高点 '+percent(x.fromHeldPeakPct),'wait'),note('高点 '+x.heldPeakAt+' · 低点 '+x.heldTroughAt));
      return `<article class="c50-proposal">
        ${line(name(x)+status('当时共 '+fmt(x.lotCount)+' 批'),viewNumber(x.decision))}
        ${note(x.opened+' 买入 · 成交价 '+n(x.fillYuan)+' 元 · 本次判断前该批剩余 '+fmt(x.remaining)+' 股')}
        ${table(['引用指标','买入判断时','本次判断时'],x.pairs.map(p=>[
          e(p.label),reading(p.value,p.asof,p.published),reading(p.current,p.when,p.publication)
        ]))}${range}</article>`;
    });
    return `<div class="c50-entry-review">${detail('回看买入依据 · '+entries.length+' 个批次',
      note('取当时仍持有的最早和最近批次。逐项核对日期，缺项不沿用旧值。可点判断编号查看买入理由。')+
      items.join('')+note('采样极值从最早剩余批次买入算到本次报价。可能错过盘中高低点，不能据此认定可以成交。'))}</div>`;
  }
  function inputs(d,packet){
    const columns=packet.columns;
    const list=columns?packet.rows.map(v=>Object.fromEntries(columns.map((k,i)=>[k,v[i]]))):packet.rows;
    const other={...packet};delete other.rows;
    const ids=['code','name','at'];
    const labels={heldPeakAt:'持仓采样高点时刻',heldTroughAt:'持仓采样低点时刻',industry:'交易所门类',scanAt:'入围报价时点',noticeAt:'公告采集时点',seriesDay:'技术截止日',flowDay:'上次收盘资金日期',liveFlowAt:'盘中资金时点',reportDay:'财报期',reportPublished:'财报披露日',valuationDay:'估值日期'};
    const head=['代码与简称','报价时间','原始输入'];
    const info=table(head,list.map(v=>[name(v),e(v.at),chips(Object.entries(v)
      .filter(([k,val])=>!ids.includes(k)&&val!=null)
      .map(([k,val])=>status((d.units[k]||labels[k]||k)+' '+val)))]),'未附个股样本');
    return block('发给模型的数据',note('按当次输入保留，日期和金额以字段单位为准。表格只展示非空项。')+
      (d.item.liveFlowCount!=null?note('盘中资金 '+fmt(d.item.liveFlowCount)+' / '+fmt(d.count)+' 只 · 东方财富按成交单大小估算，核对时以各行资金时点为准。'):'')+
      (d.item.liveFlowHint?note(d.item.liveFlowHint+'。未附金额不代表净额为零。'):'')+
      (list.some(r=>r.flowWan!=null)?note('上次收盘主力净额按东方财富成交单分类估算，请对照资金日期。'):'')+
      entryReview(d.entries,packet)+feedback(packet)+detail('查看批次或虚拟组合上下文',pre(other))+
      pager('snap',d.page,d.pages,d.count)+info+detail('本页原始样本',pre(packet.rows)),
      note('共 '+fmt(d.count)+' 只 · 每页 25 只'),'w50 c50-inputs');
  }
  function attribution(s,w){
    if(!w.attribution.length)return '';
    return block('个股盈亏贡献',pageTable(s,'attr',['股票','买 / 卖笔数','已实现','浮动','总盈亏','费用','贡献百分点','最近买入依据'],
      w.attribution,x=>[name(x),x.buys+' / '+x.sells,pnl(x.realized),pnl(x.floating),pnl(x.pnl),fen(x.fees),delta(x.weight,''),viewNumber(x.entryDecision)],'',10)+
      detail('对照最近一次买卖理由',w.attribution.map(x=>`<article class="c50-proposal">${line(name(x),viewNumber(x.entryDecision))}
        ${text('买入 · '+x.thesis)}${note(x.exit?'卖出 · '+x.exit:'尚未卖出')}</article>`).join('')),'','w50');
  }
  function paths(s,w){
    if(!w.paths?.length)return '';
    const point=x=>delta(x.change)+note(x.time.slice(5,16))+note(fen(x.price)+' 元 · '+RadarUI.sourceLabel(x.source));
    return block('持仓过程与离场时机',
      pageTable(s,'paths',['股票 / 判断','估值高点','估值低点','持仓盈亏 / 元','最佳可卖 / 元','与卖出差额 / 元'],w.paths,x=>[
        name(x)+note(fmt(x.qty)+' 股 · '+x.n+' 次采样')+viewNumber(x.number),point(x.high),point(x.low),
        pnl(x.net)+note(x.exit?'已卖出':'期末估值')+(x.exit?viewNumber(x.exit):''),
        x.best?pnl(x.best.pnl)+note(x.best.time.slice(5,16))+note('可卖 '+x.available+' 次'):note(x.split?'拆分或合并，不作比较':'无可卖报价'),
        x.gap==null?'—':fen(x.gap)],'',6)+
      note('高低点只取持有期间实际采到的报价，按含费买入成本计算。最佳可卖比较通过 T+1、时段、限价与成交量检查的报价，扣除卖出费用和滑点。')+
      note('差额是按最佳采样卖出与模型卖出的净盈亏之差。模型在交易时无法预知高低点，采样也可能遗漏实际波动。'),'','w50');
  }
  function marketMatch(d){
    const info=d.contrasts,a=d.session;
    const days=a.daily.filter(r=>r.scans>0).map(r=>r.day);
    if(!days.length||!info)return '';
    const rows=days.map(day=>info.rows.find(r=>r.day===day)||{day,issue:'缺当日收盘复盘'});
    const title=info.days?line(`<strong>逐日等权平均差 ${points(info.average)}</strong>`,status(info.days+' / '+days.length+' 日可比较')):
      note('暂时没有完整的同批对照。');
    return block('全市场初选对照',title+
      table(['初选日期','收盘核对','入围','入围均值','同批未入围','差值 / 点','高于同批','明细'],
        rows.map(x=>[e(x.day)+(x.revision?note('复盘 v'+x.revision):''),x.total?fmt(x.matched)+' / '+fmt(x.total):'—',
          x.selected??'—',delta(x.picks),delta(x.benchmark),points(x.difference),x.wins==null?'—':x.wins+' / '+x.selected,
          (x.issue?note(x.issue):'')+(x.total?btn('screen','逐批核对','link',x.day):'')]))+
      note(info.rule)+(info.days<days.length?line(note('缺收盘可在开盘前或收盘后更新收盘复盘。过往未采到的行情不会补造。'),go('review50','收盘复盘')):''),
      status('同批比较 · 非交易收益'),'w50 c50-screen');
  }
  function matchedDay(d){
    const s=d.summary,issues=Object.entries(s.issues).map(([k,v])=>k+' '+fmt(v)+' 只');
    const names=d.batches.flatMap(b=>b.picks.map(p=>[name(p),e(p.at),n(p.start),p.issue?note(p.issue):n(p.close)+note(RadarUI.sourceLabel(p.source)),
        delta(p.rate),delta(b.baseline),p.rate==null||b.baseline==null?'—':points(p.rate-b.baseline),
        btn('number','第 '+b.part+' 批','link',b.number)]));
    const totals=stats([['收盘已核对',fmt(s.matched)+' / '+fmt(s.total)],['入围',fmt(s.selected)+' 只'],
        ['入围均值',delta(s.picks)],['同批未入围',delta(s.benchmark)],['差值',points(s.difference)]]);
    return block('初选对照 · '+d.day,totals+note('收盘复盘 v'+d.revision+' · 输入报价 '+s.first+' – '+s.last+
      ' · 全部初选完成 '+s.completed.slice(11))+(s.issue?warn(s.issue+(issues.length?'。'+issues.join('，'):'')):'')+note(d.rule),
      btn('backReview','返回日报','btn'),'w50 c50-screen')+
      (names.length?block('逐只核对',table(['股票','采样','起点 / 元','收盘 / 元','涨跌幅','同批未入围','差值 / 点','依据'],names),
        note('点击批次查看模型原始入围理由。'),'w50'):'')+
      block('同批未入围样本',table(['批次','同批入围数','未入围核对','未入围均值','原始记录'],
        d.batches.map(b=>[b.part,b.picks.length,fmt(b.matched)+' / '+fmt(b.peers),delta(b.baseline),viewNumber(b.number)])),'','w50');
  }
  function statement(s){
    const a=s.data.session,w=a.weekly,r=a.result,t=w?.totals;
    const title=a.status==='ended'?'提前结束报告':'五日复盘';
    const questions=w?.checks?.length?`<div id="checks50">${w.checks.map(x=>
      `<div><b>${e(x.title)}</b><div><strong>${e(x.answer)}</strong>${note(x.detail)}</div></div>`
    ).join('')}</div>`+note('一次五日实验只说明这段时间的表现。比较多轮、不同市场环境和交易成本后，再评估能否重复。'):'';
    const own=['ended','finished'].includes(a.status)&&a.daily.some(d=>d.choice)?practice():'';
    const conclusion=w?block(title,stats([['已结算',w.days+' 日'],['云端请求',fmt(t.calls)],['有效决策',fmt(t.decisions)],['委托总数',fmt(t.orders)],['异常',fmt(t.errors)]])+
      (a.config.priceReview?note('提前复查 '+fmt(t.advanced||0)+' 次，已计入请求总数。'):'')+
      questions+detail('复盘说明与风险',summaryList(w.notes),!questions)+consumption(t)+calculator(s.data.parameters,null,t)+note('本轮输入 '+fmt(t.inputChars)+' 字符，返回 '+fmt(t.outputChars)+' 字符。实际用量和费用以服务商为准。'),
      own+studyActions(s.data)+btn('export','导出复盘文件','btn'),'w50'):block('五日复盘',note('第五个交易日结算后自动生成周报，实际覆盖时间和未成交原因会单独列示。'),
        own+status('已结算 '+a.daily.length+' / 5 日'),'w50');
    const report=block('逐日对照',table(['交易日','盈亏 / 元','期末权益','累计收益','沪深 300','买 / 卖','费用','有效决策','覆盖'],
      a.daily.map(d=>[e(d.day),pnl(d.change),fen(d.equity),delta(d.rate),delta(d.benchmark),d.buys+' / '+d.sells,fen(d.costs),fmt(d.decisions),
        d.notes.length?status('有缺口','wait'):status('已采样','good')]),'尚无结算日。等待交易日收盘后核对。')+
      a.daily.map(d=>detail(d.day+' · '+d.decisions+' 次判断 · '+d.held+' 只持仓',progressStats(d)+
        (d.notes.length?summaryList(d.notes):'')+(d.comparisonIssue?note('当日累计对照 · '+d.comparisonIssue):'')+note(`盘中首末采样 ${d.first||'—'} 至 ${d.last||'—'} · 期末持仓 ${d.holdings.join('、')||'无'}`)+
        coverage(d.marketReview))).join(''),'','w50');
    const perf=block('累计表现',stats([['已实现 / 元',pnl(r.realized)],['浮动 / 元',pnl(r.floating)],['卖出胜率',percent(r.winRate),`${r.wins} 胜 · ${r.losses} 负 · 共 ${r.exits} 笔`],
      ['费用 / 元',fen(r.fees)],['滑点 / 元',fen(r.slippage)]])+RadarUI.Trace50.render(s,a),
      status('虚拟账户')+status('沪深 300','wait'),'w50');
    const list=a.daily.map(d=>d.choice).filter(Boolean);
    const selection=list.length?block('首轮选股对照',comparison(list),note('意向表现 · 独立于模拟账本'),'w50'):'';
    return conclusion+perf+impactBlock(a)+marketMatch(s.data)+selection+(w?paths(s,w):'')+report+(w?attribution(s,w):'');
  }
  function example(s){
    const a=s.example,r=a.result;
    const bar=head('cloud50','五日示例周报','仅供教学 · 价格和指数均为虚构，操作与理由由人工预设。全程离线，不调用模型或写入档案。',
      practice(true)+btn('leaveExample','返回五日计划','btn')+help());
    const summary=block('',bar+stats([['期末权益 / 元',fen(r.equity),'本金 '+fmt(a.principal)+' 元'],
      ['累计盈亏 / 元',pnl(r.pnl),'已扣交易费用和滑点'],['收益率',delta(r.rate),'示例指数 '+percent(r.benchmark)],
      ['卖出胜率',percent(r.winRate),r.wins+' 胜 · '+r.losses+' 负']]),'','w50 c50-lesson');
    const at=s.exampleDay,d=a.daily[at],c=d.choice,tr=d.rows[0];
    const select=tabs('exampleDay',Object.fromEntries(a.daily.map((v,i)=>[String(i),'第 '+(i+1)+' 日'])),String(at));
    const action=tr?tr.side+' · '+tr.name:'观望';
    const take=[
      '当日买入的股票要到下一交易日才可卖出。预算还要覆盖佣金与过户费。',
      '卖出有盈利，收盘却比继续持有少赚了钱。已实现盈亏从买入算起，操作差额只看这一天。',
      '两只都没有买。当天没有操作差额，现金余额也不随股价变化。',
      '收盘回落，费用和滑点加重了浮亏。第四天的浮亏在第五天卖出时转为已实现盈亏，不能再扣一次。',
      '这笔卖出实现了亏损，但股价随后继续下跌。和当天不操作相比，卖出反而减少了损失。'
    ];
    const info=tr?proof(c.evidence,true):chips(c.info.map(q=>status(q.name+' '+n(q.price)+' 元 · '+percent(q.pct))));
    const scene=line(status('判断 #'+(at+1))+' '+e(c.time)+'　'+status(action,tr?'violet':'wait'),
      c.budget?note('含费预算 '+fmt(c.budget)+' 元'):'')+text(c.view)+info+note('风险 · '+c.risk);
    const question=at===1?'卖出赚了钱，为什么操作差额为负？':at===4?'卖出亏了钱，时机一定差吗？':'这一天发生了什么？';
    const exampleDay=block(question,scene+
      stats([['当日盈亏 / 元',pnl(d.change)],['收盘权益 / 元',fen(d.equity)],['当天不交易 / 元',fen(d.stay)],
        ['操作差额 / 元',pnl(d.delta),tr?.pnl!=null?'本笔已实现 '+fen(tr.pnl)+' 元':'']])+
      text(take[at],'strong')+
      (tr?detail('核对委托、费用与收盘报价',impactTrade(tr,false,true)+note(costs)):'')+
      line(note('离线教学 · 下一步可在曲线中定位成交，再点击判断编号。'),
        btn('exampleDay',at===4?'回到第一日':'看下一日','link',(at+1)%5)),select,'w50 c50-example-day');
    const chart=block('示例收益与回撤',RadarUI.Trace50.render(s,a),status('虚构数据 · 不代表模型表现','wait'),'w50');
    const daily=block('逐日核账',table(['交易日','操作','当日盈亏 / 元','收盘权益 / 元','浮动盈亏 / 元','操作差额 / 元','依据'],
      a.daily.map((v,i)=>[e(v.day),e(v.rows[0]?.side||'观望'),pnl(v.change),fen(v.equity),pnl(v.floating),pnl(v.delta),viewNumber(i+1)]))+
      note('本周交易费用 '+fen(r.fees)+' 元，滑点 '+fen(r.slippage)+' 元。逐日操作差额的对照是当天不交易，不能相加当成五日收益。')+
      line(note('示例无法检验模型能力。实际实验需要单独配置服务、核对费用和授权。'),btn('leaveExample','返回五日计划','btn')),
      status('离线教学'),'w50');
    return summary+exampleDay+chart+daily;
  }

  return {reasoning, example, trail, matchedDay, account, universe, journal, statement};
};
