/* Local joint simulations. Keep the editable setup separate from each saved report. */
(() => {
  'use strict';
  const ui=()=>RadarUI, $=id=>document.getElementById(id), root=()=>$('joint30View');
  const esc=v=>ui().esc(v), icon=(k,n=16)=>ui().icon(k,n), fmt=(v,n=2)=>ui().fmt(v,n);
  const tag=(v,cls)=>ui().tag(v,cls), count=v=>fmt(v,0), pct=v=>v==null?'—':fmt(v)+'%';
  const delta=(v,suffix='%')=>v==null?'—':`<span class="${v>0?'up':v<0?'dn':'dim'}">${v>0?'+':''}${fmt(v)}${suffix}</span>`;
  const option=(k,t,v)=>`<option value="${esc(k)}" ${k===v?'selected':''}>${esc(t)}</option>`;
  const act=(key,text,cls='link',v='',off=false)=>`<button type="button" data-j30="${key}" data-val="${esc(v)}" class="${cls}" ${off?'disabled':''}>${text}</button>`;
  const tabs=(key,items,v)=>`<div class="seg">${Object.entries(items).map(([k,t])=>act(key,t,k===v?'on':'',k)).join('')}</div>`;
  const heading=(k,t)=>`<h2>${icon(k,18)}${t}</h2>`;
  const row=(left,right='')=>`<div class="j30-row">${left}<div class="grow"></div>${right}</div>`;
  const table=(headers,rows)=>`<div class="tablewrap"><table><thead><tr>${headers.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(c=>`<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  const pools={local:'本地股票',watch:'我的自选',positions:'手动持仓',custom:'指定代码'};
  const periods={D:'日',W:'周',M:'月'},ops={'>':'>','>=':'≥','<':'<','<=':'≤','=':'='};
  const kinds={stock:'资金',report:'财报',value:'估值'},kindClass={stock:'good',report:'violet',value:''};
  const fees={commissionBps:'佣金',minCommission:'最低佣金',stampBps:'卖出印花税',transferBps:'过户费',slippageBps:'单边滑点'};
  const filters={matched:'有信号',unmatched:'未通过',missing:'缺数据',all:'全部'};
  const supported=new Set(['main','big','super','net5','streak','industry','pe','pb','roe','profitGrowth','revenueGrowth','debt','cashflow','margin']);
  const perPage=15;
  RadarUI.canJoint30=d=>!!d&&!d.issues?.length&&Array.isArray(d.extra)&&d.extra.length<=10&&
    (d.rule?!!d.rule.buy:d.extra.length>0)&&d.extra.every(c=>supported.has(c.metric));
  let state;
  const resetPage=()=>{
    state={data:null,draft:null,report:null,view:'setup',panel:'signal',loading:false,running:false,stopping:false,
      pending:null,progress:'',request:0,error:'',note:'',sample:null,query:null,deal:'fills',page:1,feesOpen:false,
      checking:false,preview:null};
    root()?.replaceChildren();
  };
  resetPage();

  function draft(params){
    const {start,end,pool,codes,capital,maxPositions,costs,strategy,extra,rights,facts,scale}=structuredClone(params);
    return {start,end,pool,codes:Array.isArray(codes)?codes.join(', '):codes||'',capital,maxPositions,costs,strategy,extra,...(rights?{rights}:{}),...(facts?{facts}:{}),...(scale?{scale}:{})};
  }
  function setScope(s,params){
    s.preview=null;
    const x=s.draft,rule=params.strategy||params.rule,extra=params.extra;
    if(rule||extra?.length){
      if(!RadarUI.canJoint30({rule,extra:extra||[]}))throw Error('请核对技术买入条件，另选 1 至 10 条受支持的资金或基本面条件。');
      x.strategy=structuredClone(rule||s.data.defaults.strategy);
      if(extra?.length)x.extra=structuredClone(extra);
      s.note=!rule?'原筛选只含快照条件，已添加默认技术策略「'+x.strategy.name+'」。请核对买卖规则、止盈止损和区间后再运行。':
        extra?.length?'已带入技术及附加条件。请核对区间与交易成本。':'已带入技术策略，沿用下方资金与基本面条件。请逐项核对。';
    }
    if(params.code){
      x.pool='custom';x.codes=params.code;
    }else if(params.pool&&Object.hasOwn(pools,params.pool)){
      x.pool=params.pool;
      if(params.pool==='custom')x.codes=Array.isArray(params.codes)?params.codes.join(', '):params.codes||'';
    }
    if(params.end)x.end=params.end;
    else if(params.end==='')x.end=s.data.last;
    if(params.start)x.start=params.start;
    s.view='setup';
  }
  function describe(c,metrics){
    if(c.conditions){
      const children=c.conditions.map(n=>describe(n,metrics));
      return children.length===1?children[0]:'（'+children.join(c.logic==='all'?' 且 ':' 或 ')+'）';
    }
    const m=metrics.find(it=>it.key===c.metric),unit=periods[c.period];
    return esc((c.streak>1?'连续 '+c.streak+unit+' ':'')+(m?.label||c.metric)+'（'+(c.days?c.days+unit:unit+'线')+'） '+ops[c.op]+' '+c.value+(m?.unit||''));
  }
  function ruleSummary(strategy,metrics){
    return `<div class="j30-rules">
      <div>${tag('买入','bad')}<span>${describe(strategy.buy,metrics)}</span></div>
      <div>${tag('卖出','good')}<span>${strategy.sell?describe(strategy.sell,metrics):'未设技术卖出条件'}</span></div>
    </div>`;
  }
  function toolbar(s){
    const choices={setup:'回测设置',history:'历史报告'};
    if(s.report)choices.report='报告 #'+s.report.id;
    const badge=ui().live()?tag('联网库 · 本地计算','good'):tag('示例库 · 虚构数据','wait');
    const actions=s.view==='setup'?act('reset','恢复默认')+
      act('checkRange',icon('calendar31')+'检查可用区间','btn','',!s.data.last||s.data.first>=s.data.last):
      s.view==='report'?act('repeat',icon('undo')+'沿用参数','btn'):'';
    return row(tabs('view',choices,s.view)+badge,actions);
  }
  function num(k,label,value,min,max,step='any'){
    return `<label class="field">${label}<input name="${k}" type="number" required min="${min}" max="${max}" step="${step}" value="${esc(value)}"></label>`;
  }
  function strategyChoices(s){
    const list=[s.data.defaults.strategy,...s.data.templates,...s.data.strategies];
    if(!list.some(r=>JSON.stringify(r)===JSON.stringify(s.draft.strategy)))list.unshift(s.draft.strategy);
    return list;
  }
  function technical(s){
    const r=s.draft.strategy,list=strategyChoices(s);
    s.menu=list;
    const active=list.findIndex(it=>JSON.stringify(it)===JSON.stringify(r));
    return `<section class="panel j30-card j30-technical">
      ${row(RadarUI.Forms62.heading(1),act('edit','编辑技术规则 '+icon('right',14)))}
      <select name="strategy" aria-label="技术策略">${list.map((it,i)=>option(i,it.name+(it===r?' · 当前设置':it.id?' · 已保存':''),active)).join('')}</select>
      ${ruleSummary(r,s.data.metrics)}
      ${RadarUI.Forms62.fold('exit30','调整止盈止损',`<div class="j30-pair">${num('takeProfit','止盈（%）',r.takeProfit,0,1000)}${num('stopLoss','止损（%）',r.stopLoss,0,100)}</div>
      <small>止盈止损填 0 关闭。卖出按技术条件和止盈止损独立判断。</small>`,RadarUI.Forms62.exits(r))}
    </section>`;
  }
  function range(s){
    const x=s.draft,d=s.data;
    const date=(k,t)=>`<label class="field">${t}<input type="date" required name="${k}" value="${esc(x[k])}" min="${esc(d.first)}" max="${esc(d.last)}"></label>`;
    return `<section class="panel j30-card">
      ${row(RadarUI.Forms62.heading(2),d.last?act('dates','恢复默认区间'):'')}
      <select name="pool" aria-label="股票池">${Object.entries(pools).map(([k,t])=>option(k,t+(k==='custom'?'':' · '+count(d.poolCounts[k])+' 只'),x.pool)).join('')}</select>
      ${x.pool==='custom'?`<textarea rows="2" name="codes" required aria-label="指定股票代码" maxlength="1800" placeholder="填入六位股票代码，多个代码用逗号或空格分隔">${esc(x.codes)}</textarea>`:''}
      <div class="j30-pair">${date('start','开始日期')}${date('end','结束日期')}</div>
      <div class="j30-pair">${num('capital','初始资金（元）',x.capital,1,1e9,'.01')}${num('maxPositions','最多持仓（只）',x.maxPositions,1,50,1)}</div>
      <small>${d.last?'本地日线 '+esc(d.first)+' 至 '+esc(d.last)+'。':''}最多 200 只、650 个交易日。</small>
      ${row(`<small>${x.pool==='custom'?'指定代码没有历史成员。':'核对当时成分和日线'}</small>`,
        act('replay',icon('replay32')+'按历史池回测','btn','',x.pool==='custom'||!d.last||d.first>=d.last))}
    </section>`;
  }
  function factor(s,c,i){
    const list=s.data.extraMetrics,m=list.find(it=>it.key===c.metric);
    const text=c.metric==='industry',id='第 '+(i+1)+' 条';
    const menu=Object.entries(kinds).map(([k,t])=>`<optgroup label="${t}">${list.filter(it=>it.kind===k).map(it=>option(it.key,it.label,c.metric)).join('')}</optgroup>`).join('');
    return `<div class="j30-factor" data-index="${i}">
      ${tag(kinds[m.kind],kindClass[m.kind])}
      <select name="metric" aria-label="${id}指标">${menu}</select>
      <select name="op" aria-label="${id}比较符" ${text?'disabled':''}>${Object.entries(ops).map(([k,t])=>option(k,t,c.op)).join('')}</select>
      <label class="j30-value"><input name="value" aria-label="${id}阈值" required ${text?'type="text" maxlength="40" placeholder="行业名称"':'type="number" step="any" min="-1e16" max="1e16"'} value="${esc(c.value)}"><small>${esc(m.unit)}</small></label>
      ${act('remove','移除','link',i,s.draft.extra.length===1)}
    </div>`;
  }
  function extraText(s){
    return s.draft.extra.map(c=>{
      const m=s.data.extraMetrics.find(item=>item.key===c.metric);
      return `${m.label} ${ops[c.op]} ${c.value}${m.unit||''}`;
    }).join(' 且 ');
  }
  function conditions(s){
    const extra=s.draft.extra;
    return `<section class="panel j30-card">
      ${RadarUI.Forms62.fold('extra30','买入还须满足 · 资金与基本面',`<div class="j30-factors">${extra.map((c,i)=>factor(s,c,i)).join('')}</div>`+
        row('<small>买入需满足以上全部条件</small>',act('add',icon('add',15)+'添加条件','btn','',extra.length>=10)),extraText(s))}
      ${row('<small>截至信号日 23:59:59，只用已公开且本机已见的记录。财报仅有披露日时，次日起可用。</small>',
        act('quality',icon('quality30')+'数据状态')+act('archive',icon('history30')+'历史档案'))}
    </section>`;
  }
  function costFields(s){
    return `<details id="j30Fees" class="panel" ${s.feesOpen?'open':''}>
      <summary>${heading('settings','高级 · 费用与滑点')}<small>收盘后判断，次日开盘按 T+1 撮合。滑点计入成交价。</small><div class="grow"></div>${icon('down')}</summary>
      <div class="j30-fees">${Object.entries(fees).map(([k,t])=>num(k,t+(k==='minCommission'?'（元）':'（基点）'),s.draft.costs[k],0,k==='minCommission'?1e6:10000)).join('')}</div>
      <small>1 基点 = 0.01%。按持仓上限等额分配，同日按代码升序尝试买入。开盘涨停不买，跌停不卖。未成交卖单逐日重试。</small>
    </details>`;
  }
  function spanText(p){
    return p?esc(p.start)+(p.start===p.end?'':' 至 '+esc(p.end))+' · '+p.days+' 日':'暂无连续区间';
  }
  function rangeDay(point){
    return point.date+'　'+point.available+' / '+point.total+' 只可判断';
  }
  function previewPanel(s){
    const r=s.preview;
    if(!r)return '';
    const c=r.coverage, p=r.params, days=r.daily, best=r.suggested;
    const same=best&&best.start===p.start&&best.end===p.end;
    const link=g=>act('calendar',esc(g.code)+' · 首日日历'+icon('right',13),'link',g.code+'|'+g.start);
    const blocks=[];
    for(const d of days){
      const type=d.available===d.total?'full':d.available?'part':'none';
      if(blocks.at(-1)?.type===type)blocks.at(-1).length++;
      else blocks.push({type,length:1});
    }
    const n=days.length-1;
    const breakdown=(t,a)=>`<div><span>${t}</span><b>${count(a)} / ${count(c.total)}</b></div>`;
    return `<section id="j31Preview" class="panel j30-card">
      ${row(heading('calendar31','可用区间')+tag(p.poolName+' · '+p.codes.length+' 只')+
        '<small>仅检查数据，不生成回测报告</small>',act('hideRange','收起结果'))}
      <div class="j31-stats">
        <div><small>联合覆盖率</small><strong>${pct(c.coveragePct)}</strong><small>${count(c.available)} / ${count(c.total)} 个样本</small></div>
        <div><small>全池可判断</small><strong>${r.fullDays} 日</strong><small>所选股票均能判断</small></div>
        <div><small>部分可判断</small><strong>${r.partialDays} 日</strong><small>部分股票缺少数据</small></div>
        <div><small>全部缺数据</small><strong>${r.emptyDays} 日</strong><small>当天没有可用样本</small></div>
      </div>
      <div>
        <div id="j31Strip" tabindex="0" role="slider" aria-label="逐日可判断股票，使用左右方向键查看" aria-valuemin="0" aria-valuemax="${n}" aria-valuenow="${n}" aria-valuetext="${esc(rangeDay(days[n]))}">
          ${blocks.map(b=>`<i class="j31-${b.type}" style="flex:${b.length}"></i>`).join('')}<b></b>
        </div>
        <div class="j30-row"><small>${esc(p.start)}</small><div class="grow"></div><span id="j31Point">${esc(rangeDay(days[n]))}</span><div class="grow"></div><small>${esc(p.end)}</small></div>
      </div>
      <div class="j31-range">
        <div>${best?'最长全池连续区间　<b>'+spanText(best)+'</b>':'未找到连续两个交易日全池均可判断的区间'}
          <small>${best?(same?'已覆盖所选全部交易日。':'采用后只更改起止日，仍需手动启动回测。'):
            r.longestAny?'每天至少一只可判断的最长区间　'+spanText(r.longestAny):'请先在交易日收盘后积累档案，补采数据不能提前用于过去的信号。'}</small>
        </div>
        ${best&&!same?act('useRange','采用此区间','btn'):!best?act('quality','检查数据状态','btn'):tag('当前区间','good')}
      </div>
      <details id="j31Breakdown"><summary>${icon('down',15)}逐项覆盖与缺口　<small>${r.gaps.length?'有 '+r.gaps.length+' 段缺口':'无缺口'}</small></summary>
        <div class="j31-factors">${breakdown('技术买入',c.technical)}${c.factors.map(f=>breakdown(term(f),f.available)).join('')}</div>
        ${r.first?`<small>首个可用日 ${esc(r.first)}　·　最近可用日 ${esc(r.last)}　·　至少一只可判断的最长区间 ${spanText(r.longestAny)}</small>`:''}
        ${r.gaps.length?`<div class="j31-gaps">${r.gaps.map(g=>row('<span>'+spanText(g)+'</span><small>缺 '+count(g.missing)+' 个样本</small>',link(g))).join('')}</div>`:''}
        <small>每只股票每个交易日计一个样本。技术买入和所选附加条件均可判定才计入覆盖，未达到买入阈值也能计入。${r.gaps.length?'点击代码查看该段首日第一只缺项股票的基础资料。技术指标预热不足也可能影响判断。':''}</small>
      </details>
    </section>`;
  }
  function rangeCursor(i){
    const days=state.preview?.daily,bar=$('j31Strip');
    if(!bar||!days)return;
    i=Math.min(days.length-1,Math.max(0,i));
    const label=rangeDay(days[i]);
    $('j31Point').textContent=label;
    bar.setAttribute('aria-valuenow',i);
    bar.setAttribute('aria-valuetext',label);
    bar.lastElementChild.style.left=(i+.5)*100/days.length+'%';
  }
  function invalidate(s){
    if(!s.preview)return;
    s.preview=null;
    $('j31Preview')?.remove();
  }
  function setup(s){
    const empty=!s.data.last||s.data.first>=s.data.last;
    return `<form id="joint30Form">
      ${empty?`<div class="notice j30-warn">${row('需要至少两个交易日的有效收盘日线。请先更新或导入历史行情。',act('quality','检查数据状态')+act('bars','日线更新'))}</div>`:''}
      ${s.note?`<div class="notice">${esc(s.note)}</div>`:''}
      ${previewPanel(s)}
      <div class="j30-cols">${technical(s)}${range(s)}</div>
      ${conditions(s)}${costFields(s)}
      ${row(RadarUI.Forms62.heading(3),`<button class="primary" type="submit" form="joint30Form" ${empty?'disabled':''}>${icon('joint30')}开始联合回测</button>`)}
    </form>`;
  }
  function history(s){
    const extras=r=>(r.extra||[]).map(c=>term({...s.data.extraMetrics.find(m=>m.key===c.metric),...c})).join('，');
    const items=s.data.runs.map(r=>[
      `<b>${esc(r.title)}</b><small class="j30-extra">${extras(r)}</small><small>#${esc(r.id)} · ${esc(r.created)}</small>`,
      esc(r.start)+' 至 '+esc(r.end),esc(r.poolName)+(r.stockCount?' '+count(r.stockCount)+' 只':''),pct(r.coveragePct),count(r.signals),
      r.filled?delta(r.totalReturn):'—',act('open','查看报告','btn',r.id)
    ]);
    return `<section id="j30History" class="panel">
      <div class="panelTop">${heading('archive','历史报告')}<div class="grow"></div><small>当前行情库 · 最近 ${items.length} 份</small></div>
      ${items.length?table(['技术策略','回测区间','股票池','联合覆盖率','买入信号','累计收益',''],items):
        '<div class="empty">完成联合回测后，可在这里复查报告和当时的信号依据。'+act('view','新建回测','link','setup')+'</div>'}
    </section>`;
  }

  const stockName=t=>`<b>${esc(t.name||t.code)}</b>${t.name&&t.name!==t.code?`<small>${esc(t.code)}</small>`:''}`;
  const amount=(v,unit='')=>v==null?'—':esc(typeof v==='number'?v.toLocaleString('en-US',{maximumSignificantDigits:17}):v)+esc(unit);
  const term=c=>`${esc(c.label)} ${esc(ops[c.op])} ${amount(c.value,c.unit)}`;
  const outcome=v=>v==null?tag('缺数据','wait'):v?tag('满足','good'):tag('未满足');
  function summary(r){
    const p=r.params,m=r.run.metrics,c=r.coverage;
    const stats=[
      ['累计收益',m.filled?delta(m.totalReturn):'—','期末 '+fmt(m.final)+' 元'],
      ['最大回撤',m.filled?pct(m.maxDrawdown):'—','沪深 300 '+delta(m.benchmarkReturn)],
      ['平仓胜率',pct(m.winRate),'平仓 '+count(m.trades)+' 笔'],
      ['交易费用（元）',fmt(m.fees),'滑点成本 '+fmt(m.slippage)],
      ['联合覆盖率',pct(c.coveragePct),count(c.available)+' / '+count(c.total)+' 样本'],
      ['买入信号',count(c.matched),'买卖共成交 '+count(m.filled)+' 笔']
    ];
    return `<section class="panel j30-card j30-summary">
      ${row(heading('joint30',esc(r.title)),`<small>${esc(p.start)} 至 ${esc(p.end)}　·　${esc(p.poolName)} ${p.codes.length} 只　·　初始 ${fmt(p.capital)} 元</small>`)}
      <div class="j30-stats">${stats.map(([t,v,n])=>`<div><small>${t}</small><strong>${v}</strong><small>${n}</small></div>`).join('')}</div>
    </section>`;
  }
  function noTrades(s){
    const c=s.report.coverage,m=s.report.run.metrics;
    const code=c.stocks.length===1?c.stocks[0].code:'';
    const title=!c.available?'没有可用的联合样本':!c.matched?'没有买入信号':'有信号，未成交';
    const missing=c.factors.filter(it=>!it.available).map(it=>esc(it.label));
    if(!c.technical)missing.unshift('技术指标');
    const reason=!c.available?(missing.length?missing.join('、')+'在区间内缺少可用记录。':'没有股票在同一交易日同时具备全部所需数据。')+
      '回填和后续修订不能提前生效。可核对首次采集时间、披露时间和日线缺口，或改用已积累历史的区间。':
      !c.matched?'可判断的 '+count(c.available)+' 个样本均未同时满足买入条件。展开下方记录查看阈值与实测值。':
      '请核对信号日后是否还有交易日、每笔可用资金、开盘行情和涨跌停限制。';
    return `<section class="panel j30-card j30-empty">
      ${heading('eye',title)}<p>${reason}</p><small>本次未产生交易，收益率和回撤不作展示。</small>
      <div class="j30-row">${!c.available?act('quality','检查数据状态','btn',code)+act('archive','查看历史档案','btn',code):
        m.rejected?act('reject','查看拒单','btn'):act('panel','查看信号依据','btn','signal')}</div>
    </section>`;
  }
  function readout(pt){
    return `<b>${esc(pt.date)}</b>　策略 ${delta(pt.returnPct)}　沪深 300 ${delta(pt.benchmarkPct)}　回撤 ${pct(pt.drawdown)}　持仓 ${pt.positions} 只`;
  }
  function chart(s){
    const pts=s.report.run.curve,last=pts.length-1;
    const values=pts.flatMap(p=>[p.returnPct,p.benchmarkPct]).filter(v=>v!=null);
    const hi=Math.max(0.1,...values),lo=Math.min(-0.1,...values);
    const y=v=>7+140*(hi-v)/(hi-lo);
    const path=k=>pts.map((p,i)=>p[k]==null?'':((i&&pts[i-1][k]!=null?'L':'M')+(i*800/last).toFixed(2)+' '+y(p[k]).toFixed(2))).join(' ');
    const marks=[hi,(hi+lo)/2,lo];
    return `<section class="panel j30-card j30-chart">
      ${row(heading('tester26','累计收益'),'<small><i></i>策略　<i></i>沪深 300</small>')}
      <div class="j30-graph">
        <div>${marks.map(v=>`<small>${pct(v)}</small>`).join('')}</div>
        <svg id="j30Chart" role="slider" tabindex="0" aria-label="逐日收益，用左右方向键查看" aria-valuemin="0" aria-valuemax="${last}" aria-valuenow="${last}" viewBox="0 0 800 154" preserveAspectRatio="none">
          <defs><linearGradient id="j30Shade" x2="0" y2="1"><stop stop-color="#458cff" stop-opacity=".31"/><stop offset="1" stop-color="#458cff" stop-opacity=".015"/></linearGradient></defs>
          ${marks.map(v=>`<path d="M0 ${y(v)}H800" stroke="#273950"/>`).join('')}
          <path d="M0 ${y(0)}H800" stroke="#59718c" stroke-dasharray="4 5"/>
          <path d="${path('returnPct')} L800 154H0Z" fill="url(#j30Shade)"/>
          <path d="${path('benchmarkPct')}" fill="none" stroke="#e8b663" stroke-width="1.5" vector-effect="non-scaling-stroke"/>
          <path d="${path('returnPct')}" fill="none" stroke="#68a6ff" stroke-width="2" vector-effect="non-scaling-stroke"/>
          <path id="j30Cursor" stroke="#b1c8ed" stroke-dasharray="3 4"/>
        </svg>
        ${row(`<small>${esc(pts[0].date)}</small>`,`<small>${pts.length} 个交易日</small><div class="grow"></div><small>${esc(pts[last].date)}</small>`)}
      </div>
      <div id="j30Readout">${readout(pts[last])}</div>
    </section>`;
  }
  function cursor(i){
    const svg=$('j30Chart'),pts=state.report.run.curve,last=pts.length-1;
    const n=Math.min(last,Math.max(0,Math.round(i)));
    svg.setAttribute('aria-valuenow',n);
    $('j30Cursor').setAttribute('d','M'+n*800/last+' 0V154');
    $('j30Readout').innerHTML=readout(pts[n]);
    svg.setAttribute('aria-valuetext',$('j30Readout').textContent);
  }
  function coverage(r){
    const c=r.coverage;
    const bar=(title,n,total,text)=>{
      const rate=total?n/total*100:0;
      return `<div>${row(`<span>${title}</span>`,`<b>${count(n)}　${pct(rate)}</b>`)}
        <div class="j30-bar"><i style="width:${rate}%"></i></div><small>${text}</small></div>`;
    };
    return `<section class="panel j30-card">
      ${row(heading('quality30','逐项覆盖'),c.missing?act('missing','查缺项 '+count(c.missing)+icon('right',14)):'')}
      <div class="j30-bars">
        ${bar('技术买入',c.technical,c.total,'满足 '+count(c.technicalMatched)+' 次')}
        ${c.factors.map(f=>bar(term(f),f.available,c.total,'满足 '+count(f.passed)+' 次'+(f.first?'　·　可判断 '+esc(f.first)+' 至 '+esc(f.last):''))).join('')}
      </div>
      <small>每只股票每个交易日计一个样本。技术买入和全部附加条件均可判断才计入联合覆盖。</small>
    </section>`;
  }
  function pager(key,page,pages,total){
    return `<div class="pagination j30-row"><small>共 ${count(total)} 条${pages>1?'　·　第 '+count(page)+' / '+count(pages)+' 页':''}</small>
      ${pages>1?`<div class="grow"></div>${act(key,'上一页','btn',page-1,page<=1)}${act(key,'下一页','btn',page+1,page>=pages)}`:''}</div>`;
  }
  function flowWindow(items){
    if(!items?.length)return '';
    return `<details class="j30-window">
      <summary>资金窗口　${esc(items.at(-1).day)} 至 ${esc(items[0].day)} · ${items.length} 条记录 ${icon('down',13)}</summary>
      <div>${items.map(it=>`<div><b>${esc(it.day)}</b>　${amount(it.main,'元')}　${esc(it.source)} · 版本 ${esc(it.version)}<br>
        首次采集 ${esc(it.seen)}　可用 ${esc(it.available)}</div>`).join('')}</div>
    </details>`;
  }
  function checkTerm(c,code,day){
    const technical=c.kind==='technical';
    const source=technical||!c.asOf?'':`<small class="j30-source">
      ${esc(c.source||'来源未知')}${c.version?' · 版本 '+esc(c.version):''}${c.kind==='report'?'　披露 '+esc(c.noticeAt||c.notice||'未知'):''}　首次采集 ${esc(c.seen||'未知')}　可用 ${esc(c.available||'未知')}
    </small>`;
    const value=c.values?.length>1?c.values.map(v=>amount(v,c.unit)).join(' → '):amount(c.actual,c.unit);
    return `<div class="j30-check">
      <small>${esc(technical?c.path:kinds[c.kind])}<br>${esc(c.asOf||'日期未知')}</small>
      <div>${term(c)}${c.streak>1?' · 连续 '+esc(c.streak)+periods[c.period]:''}</div>
      <span>实测 ${c.floor?'≥ ':''}${value}</span>
      ${outcome(c.passed)}
      ${technical?'':act('archive','查档案','link',[code,day,c.kind].join('|'))}
      ${source}${flowWindow(c.window)}${c.reason?`<small class="j30-warning">${esc(c.reason)}</small>`:''}
    </div>`;
  }
  function exitSummary(r,item){
    const {code,day,close}=item,run=r.run;
    const t=run.trades.find(t=>t.code===code&&t.exitSignalDate===day)||
      run.positions.find(t=>t.code===code&&t.pendingDate===day);
    if(!t)return '';
    const reason=t.reason||t.pendingReason,rule=r.params.strategy;
    const threshold=reason==='止损'?' −'+rule.stopLoss+'%':reason==='止盈'?' +'+rule.takeProfit+'%':'';
    const change=close==null?null:(close/t.entryPrice-1)*100;
    return `<div class="j30-exit">${tag(reason+threshold,'wait')}　买入成交价 ${fmt(t.entryPrice)} 元，收盘相对涨跌 ${delta(change)}。
      ${t.exitDate?esc(t.exitDate)+' 开盘卖出。':'期末仍待卖出。'}</div>`;
  }
  function evidence(r,item,i){
    const {code,day,checks,sellChecks,matched,available}=item;
    const extra=checks.filter(c=>c.kind!=='technical');
    return `<details class="j30-signal" ${i?'':'open'}>
      <summary class="j30-grid">
        <span>${stockName(item)}</span><span>${esc(day)}</span><span>${fmt(item.close)}</span>
        <span>${outcome(item.technical)}</span><span>${extra.filter(c=>c.passed).length} / ${extra.length}</span>
        <span>${matched?tag('有信号','good'):available?tag('未通过'):tag('缺数据','wait')}</span>${icon('down',14)}
      </summary>
      <div class="j30-proof">
        ${row('<b>买入依据</b>'+(!available&&item.reason?`<small class="j30-warning">${esc(item.reason)}</small>`:''),act('quality','查数据状态','link',code))}
        ${checks.map(c=>checkTerm(c,code,day)).join('')}
        ${sellChecks?.length?`${row('<b>技术卖出</b>'+outcome(item.sellTechnical),'<small>另按持仓价检查止盈止损</small>')}${sellChecks.map(c=>checkTerm(c,code,day)).join('')}`:''}
        ${exitSummary(r,item)}
      </div>
    </details>`;
  }
  function signals(s){
    const q=s.query,a=s.sample,r=s.report;
    const code=`<select id="j30Code" aria-label="筛选股票">${option('','全部股票',q.code)}${r.coverage.stocks.map(t=>option(t.code,t.code+(t.name&&t.name!==t.code?' '+t.name:''),q.code)).join('')}</select>`;
    const day=`<select id="j30Day" aria-label="筛选交易日">${option('','全部日期',q.day)}${r.run.curve.map(t=>option(t.date,t.date,q.day)).reverse().join('')}</select>`;
    return `<div class="j30-filter j30-row">
      ${tabs('filter',filters,q.filter)}<div class="grow"></div>${code}${day}${act('clear','清除筛选','link','',!q.code&&!q.day&&q.filter==='all')}
    </div>
    ${a.rows.length?`<div class="j30-grid j30-head"><span>股票</span><span>信号日</span><span>收盘价</span><span>技术买入</span><span>附加满足</span><span>联合买入</span></div>
      ${a.rows.map((item,i)=>evidence(r,item,i)).join('')}${pager('more',a.page,a.pages,a.total)}`:
      `<div class="empty">当前筛选没有记录。${act('clear','查看全部依据')}</div>`}`;
  }
  function stockCoverage(s){
    const rows=s.report.coverage.stocks.map(t=>[
      stockName(t),count(t.total),count(t.available),pct(t.coveragePct),count(t.missing),count(t.matched),
      act('stock','查依据','link',t.code),act('archive','历史档案','link',t.code)
    ]);
    return table(['股票','样本数','可判断','联合覆盖率','缺数据','买入信号','',''],rows);
  }


  function deals(s){
    const run=s.report.run,m=run.metrics,k=s.deal;
    const titles={fills:'成交 '+count(m.filled),trades:'平仓 '+count(m.trades),positions:'期末持仓 '+count(run.positions.length),rejected:'拒单 '+count(m.rejected)};
    const rows=(k==='fills'||k==='rejected'?run.orders.filter(o=>o.ok===(k==='fills')):run[k].slice()).reverse();
    const heads={
      fills:['股票','信号日','成交日','方向','股数','成交价','费用','滑点成本','触发原因'],
      trades:['股票','买入日','卖出日','股数','买价 / 卖价','费用','净盈亏','收益率','卖出原因'],
      positions:['股票','买入日','股数','买入价','估值日','收盘价','浮动盈亏','待卖原因'],
      rejected:['股票','信号日','委托日','方向','触发原因','拒单原因']
    };
    const cells=rows.slice((s.page-1)*perPage,s.page*perPage).map(t=>{
      const name=stockName(t),side=t.side==='buy'?tag('买入','bad'):tag('卖出','good');
      const signal=act('trace',esc(t.signalDate),'link',t.code+'|'+t.signalDate);
      const entry=esc(t.entryDate)+`<small>${act('trace','查买入依据','link',t.code+'|'+t.signalDate)}</small>`;
      if(k==='trades')return [name,entry,esc(t.exitDate)+`<small>${act('trace','查卖出依据','link',t.code+'|'+t.exitSignalDate)}</small>`,count(t.qty),fmt(t.entryPrice)+' / '+fmt(t.exitPrice),fmt(t.fees),delta(t.pnl,''),delta(t.returnPct),esc(t.reason)];
      if(k==='positions')return [name,entry,count(t.qty),fmt(t.entryPrice),esc(t.priceDate),fmt(t.price),delta(t.pnl,''),esc(t.pendingReason)||'—'];
      if(k==='rejected')return [name,signal,esc(t.date),side,esc(t.trigger),esc(t.reason)];
      return [name,signal,esc(t.date),side,count(t.qty),fmt(t.price),fmt(t.fees),fmt(t.slippage),esc(t.trigger)];
    });
    const skipped=Object.entries(run.skipped).map(([k,v])=>esc(k)+' '+count(v)).join('、');
    return `${row(tabs('deal',titles,k),'<small>金额单位为元 · 价格已含滑点</small>')}
      ${cells.length?table(heads[k],cells)+pager('jump',s.page,Math.ceil(rows.length/perPage),rows.length):'<div class="empty">没有此类交易记录。</div>'}
      ${skipped?`<div class="j30-skipped">跳过 ${count(m.skipped)} 次　${skipped}</div>`:''}`;
  }
  function parameters(r){
    const p=r.params,m=r.run.metrics;
    return `<div class="j30-notes">
      ${heading('formula26','技术策略与买入限制')}${ruleSummary(p.strategy,r.metrics)}
      <div>附加条件　${r.coverage.factors.map(term).join('　且　')}</div>
      <div>止盈 ${p.strategy.takeProfit?p.strategy.takeProfit+'%':'关闭'}　止损 ${p.strategy.stopLoss?p.strategy.stopLoss+'%':'关闭'}　最多持仓 ${p.maxPositions} 只</div>
      <div>初始资金 ${fmt(p.capital)} 元　已实现盈亏 ${delta(m.realizedPnl,' 元')}　浮动盈亏 ${delta(m.unrealizedPnl,' 元')}</div>
      <div>平仓 ${count(m.trades)} 笔，盈利 ${count(m.wins)} 笔，亏损 ${count(m.losses)} 笔，持平 ${count(m.flat)} 笔。</div>
      <div>${Object.entries(fees).map(([k,t])=>t+' '+esc(p.costs[k])+(k==='minCommission'?' 元':' 基点')).join('　')}</div>
      <div>佣金 ${fmt(m.commission)} 元　印花税 ${fmt(m.stamp)} 元　过户费 ${fmt(m.transfer)} 元　滑点成本 ${fmt(m.slippage)} 元</div>
      <div>股票池快照　${esc(p.codes.join('、'))}</div>
      ${heading('clock','数据与撮合口径')}
      <div>截至信号日北京时间 23:59:59，只选已公开且本机当时已见的版本。仅有披露日期的财报从次日起可用。缺项不计为零。</div>
      <div>按持仓上限等额分配，次日开盘尝试成交。滑点已计入价格。期末按最近有效收盘估值，不强制平仓。</div>
      <div>日线缺口 ${count(r.info.missingBars)} 条。${esc(r.created)} 保存于当前行情库。</div>
      ${[...r.info.warnings,...r.run.warnings].map(w=>`<div class="j30-warning">${esc(w)}</div>`).join('')}
    </div>`;
  }
  function detail(s){
    const menu={signal:'信号依据',stocks:'个股覆盖',deals:'成交明细',params:'参数与口径'};
    const body=s.panel==='signal'?signals(s):s.panel==='stocks'?stockCoverage(s):s.panel==='deals'?deals(s):parameters(s.report);
    return `<section class="panel" id="j30Detail">
      ${row(tabs('panel',menu,s.panel),`<small>报告 #${s.report.id} · ${esc(s.report.created)}</small>`)}
      ${body}
    </section>`;
  }
  function report(s){
    const r=s.report,m=r.run.metrics;
    const warning=m.filled&&m.trades<20?'平仓不足 20 笔，结果可能不稳定。':'';
    return summary(r)+`<div class="j30-cols j30-analysis">${m.filled?chart(s):noTrades(s)}${coverage(r)}</div>`+
      detail(s)+`<small>${warning}使用当前股票池，存在幸存者偏差。历史表现不代表未来收益。${act('panel','查看数据限制与成本','link','params')}</small>`;
  }
  function progress(s){
    const parts=s.progress.match(/(\d+)\s*\/\s*(\d+)/);
    return `<div role="status" id="j30Progress">
      <progress ${parts&&Number(parts[2])?`max="${parts[2]}" value="${parts[1]}"`:''}></progress>
      ${esc(s.progress||'正在读取已确认日线…')}
    </div>`;
  }
  function markup(s){
    const warning=s.error?`<div class="notice j30-warn" role="alert">${row(esc(s.error),s.data?act('dismiss','关闭'):act('retry','重新读取'))}</div>`:'';
    if(!s.data)return warning||'<div class="empty">正在读取股票池和历史报告…</div>';
    if(s.running)return warning+`<section class="panel j30-card">
      ${row(heading('joint30',s.checking?'正在检查可用区间':'联合回测进行中'),act('stop',s.stopping?'正在停止…':s.checking?'停止检查':'停止回测','btn','',s.stopping))}
      ${progress(s)}
      <small>${s.checking?'正在逐日核对技术买入条件和每一项附加指标。完成后保留当前设置，不生成报告。':'可切换页面，计算完成后自动保存。停止后不会保存未完成的报告。'}</small>
    </section>`;
    return `${warning}<div class="j30-body" ${s.loading?'inert':''}>${toolbar(s)}
      ${s.view==='setup'?setup(s):s.view==='history'?history(s):report(s)}</div>`;
  }
  function draw(s,anchor){
    if(s!==state||!root())return;
    root().toggleAttribute('aria-busy',s.loading||s.running);
    root().innerHTML=markup(s);
    if(anchor==='top')$('main').scrollTop=0;
    if(anchor==='detail')$('j30Detail')?.scrollIntoView({block:'start'});
  }
  function fail(s,e){
    s.error=e.message||String(e);
    draw(s,'top');
  }
  // An older read or a late worker notification must never overwrite a different library.
  async function read(s,fn,anchor='top'){
    const id=++s.request;
    s.loading=true;s.error='';
    root()?.setAttribute('aria-busy','true');
    root()?.querySelector('.j30-body')?.setAttribute('inert','');
    try{
      const update=await fn();
      if(s!==state||s.request!==id)return;
      update();
      s.loading=false;
      draw(s,anchor);
    }catch(e){
      if(s!==state||s.request!==id)return;
      s.loading=false;
      fail(s,e);
    }
  }
  async function getReport(s,id){
    const r=await ui().call('reportJoint30',{id});
    if(s!==state)return;
    const c=r.coverage,query={id,filter:c.matched?'matched':c.available?'unmatched':'missing',page:1,code:'',day:''};
    const sample=await ui().call('pageJoint30',query);
    return ()=>Object.assign(s,{report:r,sample,query,view:'report',panel:'signal',deal:'fills',page:1});
  }
  function query(s,params){
    const q={...s.query,page:1,...params};
    return read(s,async()=>{
      const sample=await ui().call('pageJoint30',q);
      return ()=>Object.assign(s,{sample,query:q,panel:'signal'});
    },'detail');
  }
  const pageHtml=()=>`<div id="joint30View" ${state.loading||state.running?'aria-busy="true"':''}>${markup(state)}</div>`;
  const openPage=(params={})=>{
    const s=state;
    if(s.running){
      if(Object.keys(params).length)s.pending=params;
      return;
    }
    return read(s,async()=>{
      const data=await ui().call('joint30');
      if(s!==state)return;
      const open=params.id&&!data.busy?await getReport(s,params.id):null;
      return ()=>{
        s.data=data;s.running=data.busy;s.checking=data.checkingRange31;s.progress=data.progress||'';
        if(!s.draft)s.draft=draft(data.defaults);
        if(!s.draft.start&&!s.draft.end&&data.last)Object.assign(s.draft,{start:data.defaults.start,end:data.defaults.end});
        if(open)open();
        else if(params.draft){
          s.draft=draft(params.draft);s.preview=null;s.view='setup';
          s.note='已带入历史池回测的参数。此页默认使用当前成员和日线，按当时资料验证请点击「按历史池回测」。';
        }
        else if(params.strategy||params.rule||params.extra?.length||params.code||params.pool)setScope(s,params);
        if(params.message)s.error=params.message;
      };
    });
  };
  const onMessage=msg=>{
    const s=state;
    if(msg.jointProgress30&&s.running){
      s.progress=msg.jointProgress30;
      if($('j30Progress'))$('j30Progress').outerHTML=progress(s);
    }
    if(msg.refreshDone30||msg.financeDone28||msg.fundsNote28)invalidate(s);
    if(msg.jointReady30&&s.running){
      s.running=false;s.stopping=false;s.checking=false;
      const pending=s.pending,params=pending||{id:msg.jointId30};
      s.pending=null;
      if(msg.checkedRange31){
        s.preview=msg.range31||null;
        if(!pending){
          s.error=msg.jointError30||(!msg.range31&&msg.message)||'';
          return draw(s,'top');
        }
      }
      return openPage({...params,message:msg.jointError30||(!msg.jointId30&&msg.message)});
    }
    if(msg.state&&root()&&!s.data&&!s.loading)openPage();
  };
  async function run(s,checking=false){
    s.error='';s.note='';s.progress='';s.running=true;s.stopping=false;s.checking=checking;s.preview=null;
    draw(s,'top');
    try{await ui().call(checking?'checkRange31':'runJoint30',structuredClone(s.draft));}
    catch(e){
      if(s!==state||!s.running)return;
      s.running=false;s.checking=false;fail(s,e);
    }
  }


  function newFactor(metric){
    if(metric==='industry')return {metric,op:'=',value:''};
    if(metric==='streak')return {metric,op:'>=',value:2};
    return {metric,op:'>',value:0};
  }
  RadarUI.events.onPage('joint30', 'input',e=>{
    const t=e.target,s=state;
    if(!t.closest('#joint30Form')||s.running||s.loading||t.tagName==='SELECT')return;
    invalidate(s);
    const x=s.draft,k=t.name,v=t.type==='number'&&t.value!==''?t.valueAsNumber:t.value;
    if(k==='value'){x.extra[Number(t.closest('[data-index]').dataset.index)].value=v;RadarUI.Forms62.describe('extra30',extraText(s));}
    else if(Object.hasOwn(fees,k))x.costs[k]=v;
    else if(k==='takeProfit'||k==='stopLoss'){x.strategy[k]=v;RadarUI.Forms62.describe('exit30',RadarUI.Forms62.exits(x.strategy));}
    else x[k]=v;
  });
  RadarUI.events.onPage('joint30', 'change',e=>{
    const t=e.target,s=state;
    if(s.running||s.loading||t.tagName!=='SELECT')return;
    if(t.id==='j30Code')return query(s,{code:t.value});
    if(t.id==='j30Day')return query(s,{day:t.value});
    if(!t.closest('#joint30Form'))return;
    invalidate(s);
    const x=s.draft;
    if(t.name==='strategy'){
      x.strategy=structuredClone(s.menu[Number(t.value)]);
      s.note='';
    }else if(t.name==='pool')x.pool=t.value;
    else{
      const i=Number(t.closest('[data-index]').dataset.index);
      if(t.name==='op'){x.extra[i].op=t.value;RadarUI.Forms62.describe('extra30',extraText(s));return;}
      x.extra[i]=newFactor(t.value);
    }
    draw(s);
  });
  RadarUI.events.onPage('joint30', 'toggle',e=>{
    if(e.target.id==='j30Fees'&&e.target.isConnected)state.feesOpen=e.target.open;
  },true);
  RadarUI.events.onPage('joint30', 'invalid',e=>{
    if(e.target.closest('#j30Fees'))$('j30Fees').open=true;
  },true);
  RadarUI.events.onPage('joint30', 'submit',e=>{
    if(e.target.id!=='joint30Form')return;
    e.preventDefault();
    if(!state.running&&!state.loading)run(state);
  });
  RadarUI.events.onPage('joint30', 'pointermove',e=>{
    const strip=e.target.closest('#j31Strip');
    if(strip){
      const r=strip.getBoundingClientRect();
      return rangeCursor(Math.floor((e.clientX-r.left)*state.preview.daily.length/r.width));
    }
    const svg=e.target.closest('#j30Chart');
    if(!svg)return;
    const rect=svg.getBoundingClientRect();
    cursor((e.clientX-rect.left)/rect.width*(state.report.run.curve.length-1));
  });
  RadarUI.events.onPage('joint30', 'keydown',e=>{
    if(e.target.id==='j31Strip'){
      const n=Number(e.target.getAttribute('aria-valuenow'));
      const keys={ArrowLeft:n-1,ArrowRight:n+1,Home:0,End:state.preview.daily.length-1};
      if(Object.hasOwn(keys,e.key)){e.preventDefault();rangeCursor(keys[e.key]);}
      return;
    }
    if(e.target.id!=='j30Chart')return;
    const n=Number(e.target.getAttribute('aria-valuenow'));
    const key={ArrowRight:n+1,ArrowLeft:n-1,Home:0,End:state.report.run.curve.length-1};
    if(Object.hasOwn(key,e.key)){e.preventDefault();cursor(key[e.key]);}
  });
  RadarUI.events.onPage('joint30', 'click',async e=>{
    const b=e.target.closest('#joint30View [data-j30]'),s=state;
    if(!b||b.disabled||s.loading)return;
    const {j30:k,val:v}=b.dataset;
    if(k==='stop'&&s.running&&!s.stopping){
      s.stopping=true;draw(s);
      try{await ui().call('stopJoint30');}
      catch(err){if(s===state&&s.running){s.stopping=false;fail(s,err);}}
      return;
    }
    if(s.running)return;
    const x=s.draft;
    s.error='';
    if(['reset','dates','remove','add','repeat','hideRange'].includes(k))invalidate(s);
    switch(k){
      case 'checkRange':if($('joint30Form').reportValidity())return run(s,true);return;
      case 'replay':
        if(x.pool!=='custom'&&$('joint30Form').reportValidity()){
          return ui().navigate('replay32',{draft:{...structuredClone(x),codes:[]}});
        }
        return;
      case 'hideRange':return draw(s,'top');
      case 'useRange':{
        const best=s.preview?.suggested;
        if(!best)return;
        x.start=best.start;x.end=best.end;invalidate(s);
        s.note='已采用 '+x.start+' 至 '+x.end+'。核对其余设置后可开始联合回测。';
        return draw(s,'top');
      }
      case 'calendar':{
        const [code,day]=v.split('|');
        return ui().navigate('calendar31',{code,day});
      }
      case 'retry':return openPage();
      case 'dismiss':return draw(s);
      case 'view':s.view=v;return draw(s,'top');
      case 'quality':return ui().navigate('quality30',v?{code:v}:{});
      case 'archive':{
        const [code,day,kind]=v.split('|');
        return ui().navigate('history30',code?{code,day,kind}:{});
      }
      case 'bars':return ui().navigate('center17');
      case 'edit':{
        const form=$('joint30Form');
        if(!form.elements.takeProfit.reportValidity()||!form.elements.stopLoss.reportValidity())return;
        return ui().navigate('formula26',{strategy:structuredClone(x.strategy),pool:x.pool,codes:x.codes,end:x.end});
      }
      case 'reset':
        s.draft=draft(s.data.defaults);s.note='';s.feesOpen=false;return draw(s,'top');
      case 'dates':
        x.start=s.data.defaults.start;x.end=s.data.defaults.end;return draw(s);
      case 'remove':
        if(x.extra.length>1)x.extra.splice(Number(v),1);
        return draw(s);
      case 'add':{
        if(x.extra.length>=10)return;
        const chosen=new Set(x.extra.map(it=>it.metric));
        x.extra.push(newFactor(['main','roe','pe','big','super','profitGrowth','revenueGrowth','debt','cashflow','margin'].find(key=>!chosen.has(key))));
        draw(s);
        return root().querySelector('.j30-factor:last-child [name=metric]').focus();
      }
      case 'repeat':
        s.draft=draft({...s.report.params,pool:'custom'});s.view='setup';
        s.note='已沿用报告参数和原股票代码。再次运行时会按当前库的数据和过滤设置计算。';
        return draw(s,'top');
      case 'open':return read(s,()=>getReport(s,Number(v)));
      case 'clear':return query(s,{filter:'all',code:'',day:''});
      case 'missing':return query(s,{filter:'missing',code:'',day:''});
      case 'more':return query(s,{page:Number(v)});
      case 'filter':return query(s,{filter:v});
      case 'stock':return query(s,{filter:'all',code:v,day:''});
      case 'trace':{
        const [code,day]=v.split('|');
        return query(s,{filter:'all',code,day});
      }
      case 'panel':s.panel=v;break;
      case 'deal':s.deal=v;s.page=1;break;
      case 'jump':s.page=Number(v);break;
      case 'reject':s.panel='deals';s.deal='rejected';s.page=1;break;
      default:return;
    }
    draw(s,'detail');
  });

  RadarUI.joint30Display={ruleSummary,term,deals,fees,exitSummary};

  RadarUI.Studio.register('joint30', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
