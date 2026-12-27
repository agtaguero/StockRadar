/* Historical practice. While playing, every indicator derives exclusively from revealed bars. */
(() => {
  'use strict';
  const {e,n,delta,note,status,block,line,table,stats}=RadarUI.Studio;
  const verbs={buy:'买入',sell:'卖出',hold:'观望'};
  const money=v=>delta(v,'');
  const button=(day,text,cls='link')=>`<button type="button" class="${cls}" data-rp23="restart" data-val="${day}">${e(text)}</button>`;
  function observe(g){
    const seen=g.bars.slice(-21),last=seen.at(-1);
    if(g.finished||seen.length<21)return '';
    const prior=seen.slice(0,-1);
    const volume=5*last.volume/prior.slice(-5).reduce((sum,b)=>sum+b.volume,0);
    const level=Math.max(...prior.map(b=>b.high)),low=Math.min(...prior.map(b=>b.low));
    const change=k=>100*(last.close/seen.at(-1-k).close-1);
    const offset=100*(last.close/level-1);
    return block('决策前观察',
      stats([['近 5 日',delta(change(5))],['近 20 日',delta(change(20))],['相对前 5 日均量',n(volume)+' 倍'],
        ['距前 20 日最高价',delta(offset)],['前 20 日最低价',n(low)]])+
      note('只使用已揭晓的收盘数据。可先写下买卖依据、最大可承受亏损和改变判断的条件，再推进一天。'),
      status('仅用已收盘日线'),'w50 rp50');
  }
  function review(g){
    const r=g.lesson,c=r.comparison,p=r.passive;
    const links=button(1,'从首日重练','btn')+(r.worst!==1&&r.daily[r.worst-1].change<0?
      button(r.worst,'重练回撤日','btn'):'');
    const comparison=c?block('与原局 #'+c.id+' 对照',
      stats([['原局同期资产',n(c.equity)],['本局同期资产',n(g.equity)],['资产差额',money(c.difference)],['改变的决策',n(c.changes,0)+' 次']])+
      note(`第 ${c.day} 天开始重练，按相同的第 ${g.step} 天收盘比较。新局已经见过这段行情，结果仅用于练习。`),
      `<button type="button" data-rp23="open" data-val="${c.id}" class="link">查看原局</button>`,'w50 rp50'):'';
    const passive=g.assets?RadarUI.Basket50.passive(g):p.ok?line(note(`按本金和申报单位在首日开盘模拟买入 ${n(p.qty,0)} 股，计入费用和滑点 ${n(p.cost)} 元，持有到本局结算。`),
      `<b>可执行的持有对照　${delta(p.rate)}</b>`):note('持有对照首日无法执行 · '+p.reason);
    const notes=`<ul class="w50-list">${r.notes.map(t=>`<li>${e(t)}</li>`).join('')}</ul>`;
    const info=stats([['隔夜盈亏',money(r.overnight)],['日内盈亏',money(r.intraday)],['费用与滑点',n(r.friction)],
      ['收盘有持仓',r.invested+' 天'],['记录理由',r.documented+' / '+g.step+' 天']])+
      note('按元计算。隔夜按前收至当日开盘、日内按开盘至收盘，两项合计减费用与滑点等于累计盈亏。')+passive+notes+
      note('选择重练会另存新局，继承原有行情、费用，以及所选日期之前的操作。原局保持不变。');
    const history=table(['执行日','操作',...(c?['原局操作','资产差额']:[]),'隔夜','日内','成本','当日盈亏','收盘仓位','复盘'],
      r.daily.map((d,i)=>{
        const step=g.decisions[i],old=c?.steps[i];
        const label=v=>v.orders?RadarUI.Basket50.summary(v):verbs[v.action]+(v.qty?' '+n(v.qty,0):'');
        return [e(d.date),label(step),...(old?[label(old),money(step.equity-old.equity)]:[]),money(d.overnight),money(d.intraday),
          n(d.cost),money(d.change),n(d.exposure,1)+'%',button(d.day,'从这天重练')];
      }));
    return comparison+block('这段行情里，盈亏从何而来',info,links,'w50 rp50')+
      block('逐日影响与重练',history,note('重练从所选日期开盘前重新做决定'),'w50 rp50');
  }
  RadarUI.Lesson50={observe,review};
})();
