/* Execution review. Every flag can be opened down to the statement lines. */
(()=>{
  'use strict';
  const {api,e,n,delta,status,note,warn,btn,go,tabs,line,block,empty,stats,table,pageTable,register}=RadarUI.Studio;
  const sections={review:'改进重点',group:'分组复盘',rounds:'逐轮核查',pairs:'计划对照'};
  const dimensions={strategy:'策略',length:'持有周期',industry:'行业',regime:'入场前市场'};
  const money=v=>delta(v,' 元');
  const win=r=>r.closed?n(r.wins*100/r.closed,1)+'%':'—';
  const asset=r=>e(r.name)+note(r.code);
  const conditions=()=>note('追高按买价高于相邻昨收至少 5% 观察。清仓后连续 5 个交易日内最高收盘价比本轮卖出均价高至少 5% 记为卖后上涨，仅作事后核查。止损按收盘触发、次日开盘可卖检查。连亏 2 轮后 3 个交易日内新开至少 3 轮提示频率。');
  const rules=()=>note('仅保留同一锁定计划区间内的实际买入，按实付成本。首次收盘触及失效价、目标价或持有期满，下一可成交开盘按默认费用和滑点整笔退出，忽略退出日及以后买入。区间外均不参与时情景盈亏为零。未模拟文字条件、资金复用和真实排队。差额为情景减实际，正值只代表该假设下更高。');
  const link=(r,i)=>btn('round','核查','link',i);
  function review(s){
    const d=s.data,z=d.summary;
    return block('执行概览',stats([
      ['已清仓',n(z.closed,0)+' 轮','持仓中 '+(z.count-z.closed)+' 轮'],
      ['已清仓盈亏',money(z.pnl),'盈利 '+z.wins+' 轮 · 胜率 '+win(z)],
      ['已清仓且有计划',z.planned+' 轮','其中偏离 '+z.deviations+' 轮'],
      ['情景差额',money(z.difference),'可对照 '+z.paired+' 轮']
    ])+(z.closed<20?note('已清仓不足 20 轮，样本较少。请优先逐笔核查，避免用少量样本判断策略优劣。'):'')+
      note('从空仓开仓到全部卖出计一轮，分批加减仓合并。持仓中的轮次、独立资金收支和无法归属的权益不计入已清仓盈亏。'+(d.extra?'另有未分摊事项 '+n(d.extra)+' 元。':'')),go('account37','交割单账本','btn'),'sr-tint')+
      block('优先复查',table(['观察项','涉及轮数','复查建议',''],d.guide.map(r=>[
        status(r.label,r.count?'wait':''),n(r.count,0)+(r.pending?note('含持仓中 '+r.pending+' 轮'):''),'<div class="profile-guide">'+e(r.text)+'</div>',r.count?btn('flag','筛选','link',r.key):'—'
      ]))+conditions()+note('复查包含未清仓轮次，一轮可有多条观察。缺失行情或计划时会跳过部分判断，零次提示不能证明从未发生。'),btn('tab','查看全部轮次','link','rounds'));
  }
  function groups(s){
    const rows=s.data.groups.filter(g=>g.key===s.dimension);
    return block('按已清仓轮次统计',line(tabs('dim',dimensions,s.dimension))+
      pageTable(s,'groups',[dimensions[s.dimension],'已清仓 / 全部','胜率','平均收益率','合计盈亏','偏离 / 有计划','情景差额',''],rows,(r,i)=>[
        e(r.name)+(r.closed<20?note('样本较少'):''),r.closed+' / '+r.count,win(r),delta(r.avg),money(r.pnl),r.deviations+' / '+r.planned,money(r.difference)+note(r.paired+' 轮'),btn('group','查看','link',i)
      ])+note('收益率为本轮已实现盈亏除以累计买入成本，按轮等权。行业优先用开仓当时的档案，缺失时标记当前分类。市场按入场前一交易日沪深 300 的 20 日变化，上下 5% 为界。'));
  }
  function rounds(s){
    const d=s.data,pairs=s.tab==='pairs',items=d.rows.map((r,i)=>({r,i})).filter(({r})=>{
      if(s.flag)return r.evidence.some(t=>t.key===s.flag);
      if(s.group)return r[s.group.key]===s.group.name;
      return !pairs||r.closed;
    });
    const title=s.flag?d.labels[s.flag]:s.group?.name;
    return block(pairs?'按原计划数值条件重算':(title||'全部轮次')+' · '+items.length+' 轮',
      (pairs?rules():'')+(pairs?pageTable(s,'pairs',['证券','开仓日','情景状态','实际盈亏','情景盈亏','差额',''],items,({r,i})=>[
        asset(r),e(r.start),e(r.scenario.state),money(r.pnl),money(r.scenario.net),money(r.scenario.difference),link(r,i)
      ],'还没有已清仓的轮次'):pageTable(s,'rounds',['证券','开仓 / 清仓','策略','持有日','已实现盈亏','观察项',''],items,({r,i})=>[
        asset(r),e(r.start)+note(r.finish||'持仓中'),e(r.strategy),r.days,money(r.pnl),[...new Set(r.evidence.map(t=>d.labels[t.key]))].map(k=>status(k,'wait')).join(' ')||'—',link(r,i)
      ])),title?btn('tab','清除筛选','btn','rounds'):go('account37','事前计划','link',{tab:'plans'}));
  }
  function detail(s,r){
    const p=r.plan,z=r.scenario,d=s.data;
    return block(r.name+' · '+r.code,line(status(r.start+' 至 '+(r.finish||'持仓中'))+status(r.strategy)+status(r.industry)+status(r.regime))+
      stats([['本轮已实现',money(r.pnl)],['累计买入成本',n(r.cost)],['持有交易日',r.days],['剩余数量',n(r.qty,0)]])+
      (r.evidence.length?table(['观察项','判断依据'],r.evidence.map(t=>[status(d.labels[t.key],'wait'),e(t.text)])):note('可判断的项目中暂无明显偏差。'))+
      r.notes.map(note).join(''),btn('back','返回列表','btn'),'sr-tint')+
      block('事前计划与情景',(!p?note('首次成交时无已锁定版本。'):line(status('#'+p.lockId)+e(p.strategy)+note(p.locked.slice(0,19)))+
        note('入场 '+n(p.zoneLow)+' 至 '+n(p.zoneHigh)+' 元，失效 '+n(p.stop)+' 元，目标 '+n(p.target)+' 元，持有 '+p.days+' 日。')+
        note('确认条件 · '+(p.confirm||'无')+'　风险 · '+(p.risks||'无')))+
        line(status(z.state)+e(z.why||'')+note(z.trigger||''))+
        (z.net==null?'':stats([['情景盈亏',money(z.net)],['情景减实际',money(z.difference)],['参与数量',n(z.qty,0)],['退出价格',n(z.exitPrice),z.exit||'没有买入']])+
        (z.exit?note('入场成本 '+n(z.entryCost)+' 元，卖出费用 '+n(z.fees)+' 元。未纳入 '+z.excluded+' 笔买入。'):''))+
        (z.skipped||[]).map(note).join('')+rules(),go('account37','锁定版本','link',{tab:'plans'}))+
      block('交割单依据',pageTable(s,'items',['流水 / 批次','成交时间','业务','价格','数量','费用','剩余','已实现','计划'],r.actions,t=>[
        '#'+e(t.id)+' / '+e(t.batch),e(t.date)+note(t.hasTime?t.time:'无时间'),e(d.types[t.side]),n(t.price||null,4),n(t.qty||null,0),t.unknown?'暂估':n(t.fees),n(t.after,0),money(t.pnl),t.plan?'#'+e(t.plan.lockId):'—'
      ])+(r.follow.length?note('卖出均价 '+n(r.avgExit,3)+' 元。后续收盘 · '+r.follow.map(x=>x.day+' '+n(x.close)).join('　')):'')+conditions());
  }
  register('profile40',{
    initial:()=>({tab:'review',dimension:'strategy'}),
    async load(s){s.data=await api().call('profile40');s.idx=s.group=s.flag=null;s.pages={};},
    view(s){
      const d=s.data;
      return line(status(d.demo?'演示账本 · 样例计划为合成数据':'本人交割单 · 仅限本地',d.demo?'wait':'good'),note('收盘资料截止 '+d.today+' · 仅供复盘'))+
        (!d.rows.length?block('从交割单建立画像',empty('尚无买入或期初持仓。可在交割单账本预览'+(d.demo?'演示样例或':'')+'导入本地流水。',go('account37','打开交割单账本','primary'))+note('锁定事前计划后，可逐轮比较实际结果和数值条件下的情景。')):s.idx!=null?detail(s,d.rows[s.idx]):
          line(tabs('tab',sections,s.tab),btn('retry','刷新'))+({review,group:groups,rounds,pairs:rounds}[s.tab])(s));
    },
    async action(s,key,v){
      if(key==='tab'){s.tab=v;s.group=s.flag=null;}
      if(key==='dim'){s.dimension=v;s.pages.groups=0;}
      if(key==='flag'){s.flag=v;s.group=null;s.tab='rounds';}
      if(key==='group'){s.group=s.data.groups.filter(g=>g.key===s.dimension)[Number(v)];s.flag=null;s.tab='rounds';}
      if(key==='round'){s.idx=Number(v);s.pages.items=0;}
      if(key==='back')s.idx=null;
      if(['tab','flag','group'].includes(key))s.pages.rounds=0;
      document.getElementById('main').scrollTop=0;
    }
  });
})();
