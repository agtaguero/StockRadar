/* Section failures are local. Keep the lookup field and the selected tab alive during downloads. */
(() => {
  'use strict';
  const {api,e,n,delta,status,note,btn,go,line,block,empty,stats,table,tabs,form,submit,register}=RadarUI.Studio;
  const {head,direct,watch,name,jobs,apply,progress,stop,follow,leave,fmt}=RadarUI.Work50;
  const categories={trend:'走势与盘口',brief:'研究摘要',report:'财务估值',funds:'资金与两融',news:'公司与公告',press:'相关资讯'};
  const labels={quote:'行情盘口',bars:'日线',company:'概况',stock:'个股资金',finance:'财报',news:'公告',press:'资讯',margin:'两融',dragon:'龙虎榜'};
  const unit=(v,suffix='',d=2)=>v==null?'—':n(v,d)+suffix;
  const change=(v,scale=1)=>v==null?'—':delta(v/scale,'');
  const yi=v=>v==null?'—':n(v/1e8);
  const percent=v=>unit(v,'%');
  const source=(r,label='报告期')=>!r?.period?'尚无'+label+'资料':
    label+' '+r.period+(r.notice?' · '+r.notice+' 披露':'')+' · '+r.source+(r.observed?' · '+r.observed+' 取得':'');
  const quoteStamp=(q,badge)=>q.price?[q.time||'日期未知',api().sourceLabel(q.source),badge===q.quality?'':q.quality].filter(Boolean).join(' · '):'暂无有效报价';
  const pairs=(rows,cls='')=>`<div class="w50-facts ${cls}">${rows.map(([k,v])=>`<div><small>${e(k)}</small><b>${v}</b></div>`).join('')}</div>`;
  const evidence=(d,key)=>d.sections[key]?note(labels[key]+' · '+d.sections[key]):'';
  function lookup(s){
    return form('lookup',RadarUI.DeskReturn50.button()+`<input name="term" value="${e(s.draft||'')}" required maxlength="48" placeholder="代码、名称或首字母" aria-label="查找沪深股票" type="search">`+
        submit('查找',false,'btn')+(RadarUI.DeskReturn50.from('market50')?'':go('market50','沪深行情'))+
        (RadarUI.DeskReturn50.from('star')?'':go('star','我的自选')),'w50-lookup');
  }
  function comparisonRows(d){
    const entries=[
      ['所属板块',r=>e(r.board)],['行业',r=>e(r.industry||'—')],['最新价',r=>n(r.quote.price)],['涨跌幅',r=>delta(r.quote.change)],
      ['行情时间',r=>e(r.quote.time||'—')],['来源与状态',r=>r.noTrade?e(api().sourceLabel(r.noTrade.source)+' · 无成交 '+r.noTrade.time):e([api().sourceLabel(r.quote.source),r.quote.quality].filter(Boolean).join(' · ')||'缺报价')],
      ['当日均价 / 元',r=>n(r.quote.vwap,4)],['较当日均价',r=>delta(r.quote.vwapGapPct)],
      ['成交额 / 亿',r=>yi(r.quote.amount)],['换手率',r=>percent(r.quote.turnoverPct)],['总市值 / 亿',r=>n(r.quote.capYi)],
      ['日线截止日',r=>e(r.tech.seriesDay||'—')],['近 5 日涨跌',r=>delta(r.tech.pct5)],['近 20 日涨跌',r=>delta(r.tech.pct20)],
      ['距 60 日高点',r=>delta(r.tech.drawdown60)],['主力净额 / 万',r=>change(r.flows.stock[0]?.main,1e4)],
      ['资金日',r=>e(r.flows.stock[0]?.day||'—')],['报价 PE',r=>n(r.quote.peHint)],['报价 PB',r=>n(r.quote.pbHint)],
      ['估值日',r=>e(r.finance.latest.value.period||'—')],['PE · TTM',r=>n(r.finance.metrics.pe)],['PB · MRQ',r=>n(r.finance.metrics.pb)],
      ['报告期',r=>e(r.finance.latest.report.period||'—')],['加权 ROE',r=>percent(r.finance.metrics.roe)],
      ['营收同比',r=>delta(r.finance.metrics.revenueGrowth)],['归母净利同比',r=>delta(r.finance.metrics.profitGrowth)],
      ['经营现金流 / 亿',r=>yi(r.finance.metrics.cashflow)],['资产负债率',r=>percent(r.finance.metrics.debt)],
      ['毛利率',r=>percent(r.finance.metrics.margin)],['风险与缺项',r=>note(r.flags.join(' · ')||'暂无标记')],
      ['操作',r=>r.quote.price?watch(r.code):go('profile50','查看资料','link',{code:r.code})]
    ];
    const rows=entries.map(([k,get])=>[e(k),...d.items.map(get)]);
    rows.splice(-2,0,...RadarUI.Work50.reportValues(d.items.map(r=>r.finance.figures)));
    return rows;
  }
  function compare(d){
    const stocks=d.items.map(r=>`<th scope="col">${name(r)}</th>`).join('');
    const rows=comparisonRows(d).map(row=>'<tr>'+row.map(cell=>`<td>${cell}</td>`).join('')+'</tr>').join('');
    const fromPicks=RadarUI.DeskReturn50.from('ideas50');
    return block('横向对照',RadarUI.Work50.speed()+note(fromPicks?
      '本表按各股最近可得资料展示。请核对各项日期，入选时的价格和依据可返回每日推荐查看。':
      '按各自最近可得资料展示，请先核对日期和口径。点击股票可以查看来源或补充资料。')+
      `<div id="compareStatus50">${jobs(['viewport50'])}</div>
       <div class="tablewrap sr-table"><table aria-label="多股指标对照"><thead><tr><th scope="col">指标</th>${stocks}</tr></thead>
       <tbody>${rows}</tbody></table></div>`,go('market50',fromPicks?'另选股票':'返回选择','btn'),'w50 w50-compare');
  }
  function priceLine(q,badge){
    return `<div class="w50-value ${q.change>0?'up':q.change<0?'dn':''}">${n(q.price)}</div>${delta(q.change)}
        ${status(badge||'待更新',/过期|未知|冲突/.test(badge||'未知')?'wait':'')}${note(quoteStamp(q,badge))}`;
  }
  function priceFacts(q){
    const hint=q.vwap==null?'当前快照的成交额与股数不足以核实当日均价':
      `同一报价的成交额 ${n(q.amount)} 元 ÷ 成交量 ${n(q.volume,0)} 股，按累计数据估算，部分来源按手取整`;
    return pairs([['今开',n(q.open)],['昨收',n(q.prev)],['最高',n(q.high)],['最低',n(q.low)],
      ['当日均价 / 元',`<span title="${e(hint)}">${n(q.vwap,4)}</span>`],['较当日均价',delta(q.vwapGapPct)],['成交额 / 亿',yi(q.amount)],
      ['成交量 / 万股',q.volume==null?'—':n(q.volume/1e4)],['换手率',percent(q.turnoverPct)],['流通市值 / 亿',n(q.floatCapYi)],
      ['总市值 / 亿',n(q.capYi)],['报价 PE / PB',n(q.peHint)+' / '+n(q.pbHint)]]);
  }
  function warnings(d){
    return d.flags.length?`<div class="w50-chips">${d.flags.map(t=>status(t,'wait')).join('')}</div>`:'';
  }
  function activity(d){
    if(!d.noTrade)return '';
    const filing=(d.news?.rows||[]).find(r=>r.ref&&/停牌|复牌|停复牌/.test(r.title));
    return line(note(`${api().sourceLabel(d.noTrade.source)} · 截至 ${d.noTrade.time} 当日未见成交。${d.quote.price?'所列价格为此前报价。':''}停复牌以公告为准。`),
      btn('section','核对公司及公告','btn','news',!!d.active))+
      (filing?line(note(`相关公告 · ${filing.date} · ${filing.title}`),btn('sourcePDF','原文 PDF ↗','link',filing.ref)):'');
  }
  function mast(d){
    const q=d.quote,c=d.code,active=d.active===c;
    const badge=d.demo?'模拟收盘':d.noTrade&&!q.price?'无成交':q.quality;
    const commands=d.demo?api().btn('switchDesk50','切换联网','btn','database'):
      active?btn('stop50','停止更新','btn','detail50'):
      btn('quick','刷新盘口','btn','',false,'refresh')+btn('all','补充全部资料','primary','',false,'database');
    const shortcuts=q.price?watch(c)+direct('position',c,'持仓')+direct('rule',c,'监测')+direct('detail',c,'K 线','btn','market')+
      direct('replay23',c,'盲盘训练')+direct('ai29',c,'AI 投研'):RadarUI.Work50.personal(d);
    const state=Object.entries(d.sections).map(([k,v])=>status(labels[k]+' · '+v,/未|缺|失败|停止|超时|错误|冲突/.test(v)?'wait':'')).join('');
    const trace=state?`<details class="w50-sources" ${active&&!d.reading?'open':''}><summary>分项更新记录 · ${e(c)}</summary><div class="w50-chips">${state}</div></details>`:'';
    return block('',head('profile50',d.name,`${c} · ${d.board}${d.industry?' · '+d.industry:''}`,commands)+
      activity(d)+
      line(`<div id="price50">${priceLine(q,badge)}</div>`,shortcuts)+
      `<div id="facts50">${priceFacts(q)}</div><div id="stockJobs50">${jobs(['detail50','viewport50'])}</div>`+trace+
      (d.demo?note('示例库为合成数据。联网后可按需补充个股行情、公开财报与公告。'):
         line(RadarUI.Work50.speed()+RadarUI.Work50.profileRate(),!d.active&&!d.sections.quote?note('补充全部资料会访问行情、财报、公告和资讯等公开来源。'):''))+
      `<div id="stockFlags50">${warnings(d)}</div>`,
      '','w50 w50-mast');
  }
  const tracing=s=>s.kind==='trend'&&s.span==='minute'&&s.data?.code;
  function plot(s){
    return tracing(s)?RadarUI.Timeline50.intraday(s.data,s):RadarUI.Timeline50.graph(s.data,s.span);
  }
  function keepFocus(s,fn){
    const field=profile.root()?.querySelector('.w50-field');
    const active=field&&document.activeElement===field;
    fn();
    if(active)profile.root()?.querySelector('.w50-field')?.focus({preventScroll:true});
  }
  function lineView(s,data){
    const el=profile.root()?.querySelector('#w50-graph');
    if(!el||!tracing(s))return;
    s.line=data;
    keepFocus(s,()=>{el.innerHTML=plot(s);});
  }
  async function followChart(s,action){
    if(!profile.root()||s!==profile.state())return;
    if(s.data.items){follow(s.data.items.map(r=>r.code),false,'profile50');return;}
    if(!s.data.code){leave();return;}
    const code=s.data.code, trace=!!tracing(s),seq=s.seq;
    await follow([code],true,'profile50',trace,s.kind==='funds',s.kind);
    if(!trace||!current(s,seq)||tracing(s)!==code||document.hidden)return;
    const revision=++s.lineSeq;
    const snapshot=await api().call('timeline50',{code,action});
    if(current(s,seq)&&tracing(s)===code&&revision===s.lineSeq)s.line=snapshot;
  }
  async function refreshLine(s){
    const code=tracing(s);
    if(!code||document.hidden||!profile.root()||s!==profile.state())return;
    const revision=++s.lineSeq;
    try{
      const next=await api().call('timeline50',{code});
      if(s===profile.state()&&tracing(s)===code&&revision===s.lineSeq)lineView(s,next);
    }catch(err){
      if(!document.hidden&&s===profile.state()&&tracing(s)===code&&revision===s.lineSeq&&profile.root())api().toast(err.message);
    }
  }
  function book(q){
    const sides=q.depth;
    if(!sides)return empty(api().live()?'暂无五档数据。可点「刷新盘口」重试，部分来源只提供价格。':'演示样本没有五档数据。');
    if(['已过期','日期未知','报价冲突'].includes(q.quality))
      return empty('暂不显示过期或冲突的盘口。可刷新后重试。')+note(quoteStamp(q));
    const summary=q.bookStats;
    const max=Math.max(1,...sides.asks.map(x=>x.qty),...sides.bids.map(x=>x.qty));
    const show=(side,k)=>side.map(({price,qty},i)=>`<div class="w50-level"><small>${k}${i+1}</small>
      <b class="${price>q.prev?'up':price<q.prev?'dn':''}">${n(price)}</b>
      <span style="--qty:${qty/max*100}%">${fmt(qty)}</span></div>`);
    const spread=summary?`<div class="w50-depth">
      <div><span>买卖价差 <b>${n(summary.spreadYuan)} 元</b></span><span>委比 ${delta(summary.imbalance5)}</span></div>
      <i aria-hidden="true" style="--bid:${(100+summary.imbalance5)/2}%"></i>
      <div><span>五档买 ${fmt(summary.bidShares5)}</span><span>五档卖 ${fmt(summary.askShares5)}</span></div>
      </div>`:note('五档不全或有异常，暂不计算价差与委比。');
    const unit=q.source==='腾讯证券'?'单位为股，按手换算，数量可能取整。':'数量单位为股。';
    return note(quoteStamp(q))+spread+
      `<div class="w50-book">${show(sides.asks,'卖').reverse().join('')}<hr>${show(sides.bids,'买').join('')}</div>`+
      note(unit+'挂单可撤，不能据此确认成交。');
  }
  function sectorComparison(d){
    const r=d.peers,b=r?.summary;
    if(!b)return '';
    const stamp=b.first+(b.first===b.last?'':'–'+b.last.slice(11));
    const exact=(value,suffix='%')=>{
      const v=n(value,4).replace(/(\.\d\d\d?)0$/,'$1').replace(/(\.\d\d)0$/,'$1');
      return `<span class="${value>0?'up':value<0?'dn':'dim'}">${value>0?'+':''}${v}${suffix}</span>`;
    };
    return block('同行涨跌 · '+b.title,
      stats([['快照时本股涨跌',exact(r.pct),'报价 '+r.at.slice(11)],['其他公司中位数',exact(r.other),fmt(b.count-1)+' 家 · 排除本股'],
        ['相差百分点',exact(r.gap,''),'本股减去同行中位数'],['涨幅排名',fmt(r.rank)+' / '+fmt(b.count),'涨幅相同并列']])+
      note(`报价 ${stamp} · ${r.source}（${r.directoryDay}）。排名按快照计算，顶部报价可能更新。`)+
      `<details><summary>查看同行样本与报价时间</summary>${table(['股票','当时涨跌幅','报价时间'],
        r.examples.map(x=>[name(x),exact(x.pct),e(x.at)]))}
        ${note('按涨幅取本门类靠前和靠后的各 3 家，已去重并剔除本股。')}</details>`,
      go('market50','浏览本门类','link',{sector:r.key}),'w50 w50-peers');
  }
  function trend(d,s){
    const t=d.tech;
    const info=pairs([5,10,20,60].map(k=>[`${k} 日涨跌`,delta(t['pct'+k])])
      .concat([5,10,20,60].map(k=>[`MA${k}`,n(t['ma'+k])])));
    const minute=!!tracing(s);
    return `<div class="w50-trend">${block(minute?'分时走势':'收盘走势',`<div id="w50-graph">${plot(s)}</div>`+info+
        note(t.seriesDay?`最近连续有效日线截至 ${t.seriesDay} · 当日成交量 / 前 5 日均量 ${n(t.volRatio)} · 距 60 日最高收盘 ${percent(t.drawdown60)}`:'最近收盘缺有效日线，暂不计算指标。')+
        evidence(d,'bars'),tabs('span',{minute:'分时',d20:'20 日',d60:'60 日',d120:'120 日'},minute?'minute':'d'+s.span),'w50')}
      ${block('五档盘口',`<div id="book50">${book(d.quote)}</div>`+evidence(d,'quote'),d.quote.price?direct('minute18',d.code,'分钟 K'):'','w50')}</div>`+sectorComparison(d);
  }
  function filingFigures(f){
    const rows=f.trend.filter(r=>r.source==='东方财富');
    const columns=items=>{
      const extra=RadarUI.Work50.reportValues(items);
      if(!extra.length)return '';
      const dates=items.map(r=>e(r.period)),disclosure=['披露日',...items.map(r=>e(r.notice||'—'))];
      return table(['指标',...dates],[...extra,disclosure]);
    };
    const recent=columns(rows.slice(0,5));
    const earlier=[5,9].map(i=>columns(rows.slice(i,i+4))).join('');
    if(!recent&&!earlier)return '';
    return RadarUI.Work50.profitContext(f.figures)+`<details class="w50-evidence w50-figures" data-reading50="figures">
      <summary>营收、归母与扣非净利润、每股指标　<small>公开财报 ${rows.length} 期</small></summary>
      <div class="w50-v">${recent}
      ${earlier&&recent?`<details><summary>更早的财报原值</summary>${earlier}</details>`:earlier}
      ${note('东方财富 · 人民币。每股净资产取期末值。收入、利润和每股收益为年初起累计。悬停查看原数，横线代表缺项。')}</div></details>`;
  }
  function financial(d){
    const f=d.finance,m=f.metrics,l=f.latest,p=f.peers;
    return block('经营与盈利能力',note(source(l.report))+
      pairs([['加权 ROE',percent(m.roe)],['营收同比',delta(m.revenueGrowth)],['归母净利同比',delta(m.profitGrowth)],['资产负债率',percent(m.debt)],
        ['经营现金流 / 亿',yi(m.cashflow)],['毛利率',percent(m.margin)],['毛利率同比',delta(m.marginChange,' 个百分点')]])+
      filingFigures(f)+
      table(['报告期','披露日期','加权 ROE','营收同比','归母净利同比','毛利率','经营现金流 / 亿','来源'],
        f.trend.slice(0,5).map(r=>[e(r.period),e(r.notice||'—'),percent(r.roe),delta(r.revenueGrowth),delta(r.profitGrowth),percent(r.margin),yi(r.cashflow),e(r.source)]),'暂无已披露财报')+
      note('财报为年初至报告期末累计，ROE 未年化。')+evidence(d,'finance'),go('finance28','财务明细','link',{code:d.code}),'w50')+
      block('同行估值'+(l.value.industry?' · '+l.value.industry:''),note(source(l.value,'估值日'))+
        table(['指标','本股','同行中位','本股分位','可比公司'],['pe','pb'].map(k=>[k==='pe'?'PE · TTM':'PB · MRQ',
          n(m[k]),n(p[k].median),unit(p.rank?.[k],'%',1),fmt(p[k].n)+' 家']))+
        note('比较同日、同源、同行业的其他股票正值。至少 3 家才计算分位，数值越高表示该倍数相对越高。估值样本可能含停牌股，口径可能与行情栏不同。')+
        (p.examples.length?`<details data-reading50="valuation"><summary>查看同行样本 · 按代码列前 ${p.examples.length} 家</summary>${table(['股票','PE · TTM','PB · MRQ'],p.examples.map(r=>[name(r),n(r.pe),n(r.pb)]))}</details>`:
          note('可在「收盘复盘 → 数据范围」补充行业估值。')),
        d.demo?'':go('review50','收盘复盘','link'),'w50')+
      block('股东与机构',stats([['股东户数',fmt(m.holders),source(l.holders,'统计日')],['机构持流通股比例',percent(m.institution),source(l.institution)]])+
        line(note('与上期相比'),`股东户数 ${delta(m.holderChange)}　机构占比 ${delta(m.institutionChange,' 个百分点')}`)+
        (l.forecast.forecast?`<div class="w50-copy">${f.historical?status('历史预告 · 已有正式报告','wait'):status('业绩预告')} ${e(l.forecast.forecast)}${note(source(l.forecast,'预告期'))}</div>`:note('未取得业绩预告。')),'','w50');
  }
  function intradayFlow(d){
    const f=d.liveFlow;
    if(!f)return '';
    const hint=f.pending?'核对中':f.mismatch?'与当前报价不匹配或数据已过期':
      f.issue||(f.auto?'暂无可核对的资金资料':'自动更新已关闭');
    const data=f.liveFlowAt?pairs([['主力净额',change(f.liveMainWan)],['大单',change(f.liveBigWan)],['超大单',change(f.liveSuperWan)]])+
      note('东方财富按成交单大小估算，主力为大单和超大单合计。'):note(hint+
        (f.retry?'，最早 '+f.retry.slice(11)+' 可再查。':!f.pending&&!f.auto?'，点击「仅更新本栏」可查。':''));
    return block('盘中累计 · 万元',data,f.liveFlowAt?status(f.liveFlowAt+' · 已核对'):status('东方财富','wait'),'w50');
  }
  function funds(d){
    const {stock,margin,dragon}=d.flows;
    return `<div id="moneyNow50">${intradayFlow(d)}</div>`+block('收盘资金流向 · 万元',
      table(['交易日','主力净额','大单','超大单','连续流入','5 日净额','来源'],stock.map(r=>[e(r.day),change(r.main,1e4),change(r.big,1e4),change(r.super,1e4),
        unit(r.streak,' 日',0),change(r.net5,1e4),e(r.source)]),'未取得收盘资金记录')+note('主力资金按数据源对成交单的划分估算。连续流入需有连续交易日样本。')+
        evidence(d,'stock'),go('funds28','查看资金明细','link',{code:d.code}),'w50')+
      block('融资融券 · 万元',table(['交易日','融资余额','融资变化','融券余额','融券变化','来源'],margin.map(r=>[e(r.day),n(r.finance/1e4),change(r.df,1e4),r.short==null?'—':n(r.short/1e4),change(r.ds,1e4),e(r.source)]),'暂无融资融券资料')+evidence(d,'margin'),'','w50')+
      block('龙虎榜 · 万元',table(['交易日','买入','卖出','净买入','原因','来源'],dragon.map(r=>[e(r.day),n(r.buy/1e4),n(r.sell/1e4),change(r.net,1e4),note(r.reason),e(r.source)]),
        '暂无本地龙虎榜记录，是否上榜请以交易所为准。')+evidence(d,'dragon'),'','w50');
  }
  function detailIdentity(l){
    return `<details><summary>查看${e(l.source)}上市名录</summary>${pairs([['证券简称',e(l.name)],['公司全称',e(l.full)],['行业门类',e(l.industry||'—')],['上市日期',e(l.listed||'—')]])}
      ${note(l.source+' · '+l.observed+' 取得。交易所门类和行情行业分类口径可能不同。')}</details>`;
  }
  function company(d){
    const m=d.company,rows=d.news.rows||[],l=d.listing||{};
    const reference=l.full&&l.source!==m.source?detailIdentity(l):'';
    const desc=m.full?pairs([[l.full&&l.source===m.source?'行业门类':'行业',e(m.industry||'—')],['所在地',e(m.province||'—')],['成立日期',e(m.founded||'—')],['上市日期',e(m.listed||'—')]])+
      `<div class="w50-copy">${e(m.business||'暂无主营业务描述')}</div>`+
      (m.intro?`<details><summary>公司简介</summary><div class="w50-copy">${e(m.intro)}</div></details>`:'')+note(m.source+' · '+m.observed+' 取得'):
      note(d.demo?'合成样本不含上市公司介绍。':'暂无公司资料，可点「仅更新本栏」查询。');
    const events=rows.length?rows.map(r=>`<article class="w50-news"><div>${status(r.kind)}${e(r.title)}</div>
       ${line(note(`${r.at?'发布 '+r.at+' · ':''}公告日 ${r.date} · ${r.source}`),
          r.ref&&!d.demo?btn('detailSource','公告详情 ↗','link',r.ref)+btn('sourcePDF','原文 PDF ↗','link',r.ref):'')}</article>`).join('')+note('获取于 '+d.news.time):empty('尚未取得公开公告标题');
    return block(m.full||'公司概况',desc+reference+evidence(d,'company'),'','w50')+
      block('最近公告',events+evidence(d,'news'),go('events29','公告与事件分析','link',{code:d.code}),'w50')+
      (d.localFacts.length?block('本地事件记录',d.localFacts.map(r=>`<div class="w50-copy">${e(r.title)}${note('保存于 '+r.day)}</div>`).join(''),'','w50'):'');
  }
  function headlines(d,s){
    const p=d.press||{},rows=p.rows||[],named=rows.filter(r=>r.mentions);
    const subset=s.directNews?named:rows;
    const hint=d.demo?'示例库不下载媒体报道。切换联网后可手动查询。':
      p.time?`新浪财经 · 北京时间 · ${p.time} 取得 · ${p.name}（${d.code}）`:
      '点「仅更新本栏」查询新浪财经的个股资讯。此列表不会随股价自动刷新。';
    const controls=rows.length?tabs('mentions',{all:'全部 '+rows.length,match:'标题含简称 '+named.length},s.directNews?'match':'all'):'';
    const list=subset.map(r=>`<article class="w50-news"><div>${status(r.mentions?'含简称':'相关报道',r.mentions?'good':'')}${e(r.title)}</div>
      ${line(note(r.at),btn('pressSource','原文 ↗','link',r.ref)+btn('pressMaterial','带入事件分析','link',r.ref))}</article>`).join('');
    const none=rows.length?'本页暂无标题含「'+p.name+'」的报道':p.time?'本次查询没有返回资讯':'尚未取得个股资讯';
    return block('相关资讯',note(hint)+evidence(d,'press')+
      note('可能包括行业消息、转载与评论。含简称只表示标题出现该名称，请以公司公告为准。带入事件分析只复制标题和来源。')+
      (list||empty(none)),controls,'w50 w50-press');
  }
  function content(s){
    const d=s.data;
    if(d.items)return compare(d);
    if(!d.code)return block('',empty('搜索沪深 A 股，或从行情、自选、推荐中打开个股资料。',go('market50','浏览沪深行情','btn')));
    const tabs50=tabs('kind',categories,s.kind);
    const tail={trend,brief:RadarUI.Evidence58.profile,report:financial,funds,news:company,press:headlines}[s.kind](d,s);
    const reload=d.demo||s.kind==='brief'?'':btn('section','仅更新本栏','btn',s.kind,!!d.active,'refresh');
    return mast(d)+line(tabs50,reload+go('manual41','使用说明','link',{topic:'个股资料'}))+tail;
  }
  const request=param=>param.codes?api().call('compare50',{codes:param.codes}):param.code?api().call('profile50',{code:param.code}):{};
  // Studio reuses the page state. A new lookup can supersede an action between awaits.
  const current=(s,seq)=>s===profile.state()&&seq===s.seq&&profile.root();
  async function load(s,params){
    const state=api().state(),seq=s.seq,from=state.watch.find(w=>RadarUI.StockInput.marketCode(w.code));
    if(!params.code&&!params.codes)params={code:s.data?.code||s.lastCode||from?.code||state.quotes.find(q=>RadarUI.StockInput.marketCode(q.code))?.code};
    const d=await request(params);
    if(!current(s,seq))return;
    if(s.query?.code!==params.code)s.directNews=false;
    s.query=params;
    s.full=false;s.draft='';s.changed=(s.changed||0)+1;
    s.data=d;
    RadarUI.Guide51?.sync();
    if(categories[params.kind])s.kind=params.kind;
    s.line=null;++s.lineSeq;
    await followChart(s,api().state().config.auto?'show':'view');
  }
  const list=d=>d.items||[d];
  const readyForTick=(old,packet)=>list(old).every((r,i)=>{
    const item=packet.items[i];
    return item?.code===r.code&&packet.day===r.day&&item.noTrade?.time===r.noTrade?.time&&item.noTrade?.source===r.noTrade?.source&&
      !!item.quote.price===!!r.quote.price&&(!item.quote.name||item.quote.name===r.name)&&
      item.quote.sector===r.quote.sector;
  });
  function paint(prices,d,root){
    const put=(k,html)=>{
      const el=root().querySelector(k);
      if(el&&el.innerHTML!==html)el.innerHTML=html;
    };
    const before=d.items&&comparisonRows(d);
    const records=list(d);
    prices.items.forEach(({quote,priceFlags,liveFlow},i)=>{
      records[i].quote=quote;records[i].liveFlow=liveFlow;
      records[i].flags=[...new Set([...priceFlags,...records[i].infoFlags])];
    });
    RadarUI.Work50.paintRate();
    if(d.items){
      const rows=root().querySelectorAll('.w50-compare tbody tr');
      comparisonRows(d).forEach((cells,i)=>cells.forEach((value,j)=>{
        if(before[i][j]!==value&&rows[i]?.cells[j])rows[i].cells[j].innerHTML=value;
      }));
      put('#compareStatus50',jobs(['viewport50']));
      return;
    }
    put('#price50',priceLine(d.quote,d.noTrade&&!d.quote.price?'无成交':d.quote.quality));
    put('#facts50',priceFacts(d.quote));
    put('#book50',book(d.quote));
    put('#moneyNow50',intradayFlow(d));
    put('#stockJobs50',jobs(['detail50','viewport50']));
    put('#stockFlags50',warnings(d));
  }
  RadarUI.guideStock51=()=>profile.root()&&!profile.state().data?.items?profile.state().data?.quote:null;
  const profile=register('profile50',{
    // A new lookup replaces the old company even if the destination key is unchanged.
    leave(s){clearTimeout(s.tick);clearTimeout(s.resumeLine);s.visibleTick=null;leave();},
    willEnter(s){
      s.lastCode=s.data?.code||s.query?.code;
      s.data=null;s.line=null;
      ++s.changed;++s.lineSeq;
    },
    initial:()=>({kind:'trend',span:'60',query:{},changed:0,lineSeq:0}),
    load,
    view:s=>lookup(s)+`<div class="w50-inner stack">${content(s)}</div>`,
    async action(s,a,v){
      const seq=s.seq;
      if(a==='lookup'){
        const text=v.term.normalize('NFKC').trim();
        let code=text;
        if(!RadarUI.StockInput.marketCode(code)){
          if(!text)throw Error('请填写名称、代码或拼音首字母');
          const found=await api().call('market50',{term:text});
          if(!current(s,seq))return false;
          if(found.total!==1){api().navigate('market50',{term:text});return false;}
          code=found.rows[0].code;
        }
        await load(s,{code});return;
      }
      if(a==='mentions'){s.directNews=v==='match';return;}
      if(a==='pressSource'||a==='pressMaterial'){
        const code=s.data.code;
        const material=await api().call(a==='pressSource'?'sourcePress50':'pressMaterial50',{code,ref:v});
        if(a==='pressMaterial'&&current(s,seq)&&s.data?.code===code)
          api().navigate('events29',{code,material});
        return false;
      }
      if(a==='detailSource'||a==='sourcePDF'){
        await api().call('sourceNotice50',{code:s.data.code,ref:v,doc:a==='sourcePDF'?'pdf':'detail'});return false;
      }
      if(a==='span'||a==='kind'){
        if(a==='span')s.span=v==='minute'?v:v.slice(1);
        else s.kind=v;
        await followChart(s,a==='span'||api().state().config.auto?'show':'view');return;
      }
      if(a==='refreshLine'||a==='stopLine'){
        await followChart(s,a==='stopLine'?'stop':'refresh');return;
      }
      if(a==='stop50')await stop(v);
      else {
        const code=s.data.code,group=a==='section'?v:a==='quick'?'quick':'all';
        if(group==='news'&&s.kind!=='news'){
          s.kind='news';await followChart(s,'view');
          if(s!==profile.state())return false;
        }
        const badge=await api().call('updateProfile50',{code,group});
        if(s===profile.state())apply(badge);
      }
      if(!current(s,seq))return false;
      const data=await request(s.query);
      if(current(s,seq))s.data=data;
    },
    receive(s,msg,draw,work,root){
      if(!root()||!(s.data?.code||s.data?.items))return;
      progress(root,msg);
      if(msg.timelineChanged50&&msg.timelineChanged50===tracing(s))refreshLine(s);
      const full=msg.profileChanged50&&list(s.data).some(r=>r.code===msg.profileChanged50)||
        ['detail50','reports50','studyBars50','expand50','wide50','cache50','close50'].includes(msg.workChanged50);
      if(!(full||msg.viewportChanged50||msg.workChanged50==='viewport50'))return;
      clearTimeout(s.tick);
      s.full=s.full||full;
      const serial=++s.changed;
      const stale=()=>!root()||profile.state()!==s||s.changed!==serial;
      const tick=async()=>{
        if(stale())return;
        if(document.hidden){s.visibleTick=tick;return;}
        if(s.busy){s.tick=setTimeout(tick,120);return;}
        const seq=s.seq;
        const overtaken=()=>{
          if(stale())return true;
          if(s.seq===seq&&!s.busy)return false;
          s.tick=setTimeout(tick,120);return true;
        };
        try{
          if(!s.full&&api().live()){
            const prices=await api().call('profileTicks50',{codes:list(s.data).map(r=>r.code)});
            if(overtaken())return;
            if(readyForTick(s.data,prices)){
              paint(prices,s.data,root);
              return;
            }
            if(document.hidden){s.full=true;s.visibleTick=tick;return;}
          }
          const d=await request(s.query);
          if(overtaken())return;
          s.data=d;s.full=false;
          keepFocus(s,()=>RadarUI.Work50.preserve(root,()=>{root().querySelector('.w50-inner').innerHTML=content(s);}));
        }catch(err){if(!stale())api().toast(err.message);}
      };
      s.tick=setTimeout(tick,90);
    }
  });
  RadarUI.events.onPage('profile50', 'visibilitychange',()=>{
    const s=profile.state();
    clearTimeout(s.resumeLine);
    if(document.hidden||!profile.root())return;
    s.visibleTick?.();s.visibleTick=null;
    s.resumeLine=setTimeout(()=>refreshLine(s),100);
  });
  RadarUI.events.onPage('profile50', 'input',ev=>{
    if(ev.target.matches('#profile50View [name=term]'))profile.state().draft=ev.target.value;
  });
})();
