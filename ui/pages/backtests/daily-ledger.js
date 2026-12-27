/* Reusable daily ledger. Keep only one visible page in the renderer. */
(() => {
  'use strict';
  const {e,n,note,warn,status,line,block,stats,table,tabs,btn,delta,chart}=RadarUI.Studio;
  const sections={orders:'委托与成交',decisions:'逐日决定',holdings:'期末持仓',trades:'卖出结果',curve:'每日净值',actions:'分红送转'};
  const side=k=>k==='sell'?'卖出':'买入';
  function grid(t){
    const rows=t.items;
    switch(t.tab){
      case 'orders':
        return table(['执行日','股票','买卖','结果','价格 × 股数','费用 / 滑点','成交后现金','说明'],rows.map(a=>[
          e(a.date)+note('决定 '+a.signal),e(a.code),e(side(a.side)),status(a.ok?'成交':'未成交',a.ok?'good':'wait'),
          a.ok?n(a.price)+' × '+n(a.qty,0):'—',a.ok?n(a.fees)+' / '+n(a.slippage):'—',n(a.cash),note([a.why,a.reason].filter(Boolean).join('，'))]),'这段时间没有到达执行日的委托。');
      case 'decisions':
        return table(['日期','决定','依据与限制'],rows.map(a=>[e(a.day),
          a.orders.length?a.orders.map(v=>e(side(v.side)+' '+v.code+(v.qty?' × '+v.qty:''))).join('<br>'):'观望',
          note([a.note,...a.orders.map(v=>v.code+' · '+v.why)].filter(Boolean).join('。'))]));
      case 'trades':
        return table(['股票','买入','卖出','股数','持有日数','盈亏','收益率','退出理由'],rows.map(a=>[e(a.code),e(a.entry),e(a.exit),n(a.qty,0),n(a.age,0),delta(a.pnl,' 元'),delta(a.pnlPct),note(a.reason)]),'没有卖出记录，未平仓盈亏见期末持仓。');
      case 'holdings':
        return table(['股票','进入日期','股数','标记价','金额','浮动盈亏','等待执行'],rows.map(a=>[
          e(a.name||a.code)+note(a.code),e(a.entry),n(a.qty,0),n(a.price)+note(a.priceDay),n(a.value),delta(a.pnl,' 元'),note(a.pending||'—')]),'期末没有持仓。');
      case 'curve':
        return table(['日期','总资产','现金','股票市值','应收','累计','回撤','沪深 300'],rows.map(a=>[
          e(a.date)+(a.missing.length?note('价格沿用 '+a.missing.length+' 只'):''),n(a.equity),n(a.cash),n(a.marketValue),n(a.receivable),delta(a.returnPct),n(a.drawdown)+'%',delta(a.benchmarkPct)]));
      case 'actions':
        return table(['股号','除权日','持有','新增','现金权益','参考价','来源'],rows.map(a=>[
          e(a.code),e(a.ex),n(a.qty,0),n(a.added,0),n(a.amount),n(a.reference),e(a.source)]),'本期持仓没有已知的公司行动，未留档的分红无法计入。');
    }
  }
  function ledger(t){
    return line(tabs('ledgerTab',sections,t.tab),line(note(t.count+' 条 · '+(t.page+1)+' / '+t.pages)+
      btn('ledgerPage','上一页','btn',t.page-1,t.page===0)+btn('ledgerPage','下一页','btn',t.page+1,t.page+1>=t.pages)))+grid(t);
  }
  function metrics(v){
    const m=v.metrics,excess=m.benchmarkPct==null?null:m.returnPct-m.benchmarkPct;
    return stats([
      ['期末虚拟资产',n(m.ending),'期初 '+n(m.capital,0)+' 元'],
      ['累计收益',delta(m.returnPct),'盈亏 '+n(m.pnl)+' 元'],
      ['最大回撤',n(m.maxDrawdown)+'%','基于每日收盘净值'],
      ['沪深 300',delta(m.benchmarkPct),excess==null?'对照资料不全':'差额 '+n(excess)+' 个百分点'],
      ['成交 / 未成交',m.filled+' / '+m.failed,'卖出获利 '+m.wins+' / '+m.closed+' 笔']
    ])+note('交易费 '+n(m.fees)+' 元 · 已计入价格的滑点 '+n(m.slippage)+' 元 · 期末持仓 '+m.held+' 只 · 下一开盘待执行 '+m.pending+' 笔。未强制平仓。')+
      (m.stale?warn('有 '+m.stale+' 个持仓交易日缺少可核对的收盘价，暂用上次价格估值。'):'')+
      chart(v.curve,'returnPct','%','累计收益');
  }
  function run(v){
    return block(v.spec.name+' · 版本 '+v.identity.revision+' · 账户记录 #'+v.runId,
      RadarUI.Research52.banner(v.meta)+(v.meta.received?note('虚拟跟踪已锁定实际读取时点 · '+Object.entries(v.meta.received).map(([d,t])=>d+' '+t.slice(11,19)).join('，')):'')+
      note('规则摘要 '+v.identity.fingerprint.slice(0,12)+' · '+v.ready+' / '+v.meta.days+' 天具备评分覆盖。信号在收盘产生，下一交易日开盘尝试成交。')+metrics(v)+ledger(v.ledger),'','s54-run');
  }
  RadarUI.Ledger54={run,ledger,metrics};
})();
