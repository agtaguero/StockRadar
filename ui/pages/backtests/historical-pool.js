/* Saved historical pool simulations. Only the point-in-time column drives orders. */
(() => {
  'use strict';
  const ui=()=>RadarUI, joint=()=>RadarUI.joint30Display;
  const $=id=>document.getElementById(id), root=()=>$('replay32View');
  const esc=v=>ui().esc(v), icon=(k,n=16)=>ui().icon(k,n), tag=(t,c)=>ui().tag(t,c);
  const fmt=(v,d=2)=>ui().fmt(v,d), count=v=>fmt(v,0), pct=v=>v==null?'—':fmt(v)+'%';
  const change=v=>v==null?'—':`<span class="${v>0?'up':v<0?'dn':'dim'}">${ui().pct(v)}</span>`;
  const button=(k,text,cls='link',v='',off=false)=>`<button type="button" data-r32="${k}" data-val="${esc(v)}" class="${cls}" ${off?'disabled':''}>${text}</button>`;
  const tabs=(k,options,value)=>`<div class="seg">${Object.entries(options).map(([v,label])=>button(k,label,v===value?'on':'',v)).join('')}</div>`;
  const option=(v,t,value)=>`<option value="${esc(v)}" ${value===v?'selected':''}>${esc(t)}</option>`;
  const row=(left,right='')=>`<div class="r32-row">${left}<div class="grow"></div>${right}</div>`;
  const heading=(k,t)=>`<h2>${icon(k,18)}${esc(t)}</h2>`;
  const table=(headers,rows)=>`<div class="tablewrap"><table><thead><tr>${headers.map(t=>'<th>'+t+'</th>').join('')}</tr></thead>
    <tbody>${rows.map(r=>'<tr>'+r.map(c=>'<td>'+c+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`;
  const span=p=>p.start&&p.end?esc(p.start)+' 至 '+esc(p.end):'暂无可用区间';
  const factModes={off:'沿用原回测',known:'仅排除当时已知限制',strict:'当时三项齐全',published:'事后按披露重建'};
  const pools={watch:'我的自选',local:'本地股票',positions:'手动持仓'};
  const filters={signalChanged:'信号变化',memberChanged:'成员变化',revised:'日线修订',late:'日线迟到',missing:'缺档或缺项',matched:'历史买入',all:'全部'};
  const panels={signals:'信号对比',days:'逐日覆盖',deals:'成交明细',params:'参数与口径'};
  let state;
  const resetPage=()=>{
    state={data:null,draft:null,view:'setup',report:null,query:null,sample:null,panel:'signals',
      loading:false,running:false,stopping:false,pending:null,progress:'',error:'',request:0,
      deal:'fills',page:1,dayPage:1};
    root()?.replaceChildren();
  };
  resetPage();

  function toolbar(s){
    const views={setup:'回测设置',history:'历史报告'};
    if(s.report)views.report='报告 #'+esc(s.report.id);
    const badge=ui().live()?tag('联网库 · 本地计算','good'):tag('示例库 · 虚构数据','wait');
    const edit=s.view==='report'?button('reuse',icon('undo')+'沿用参数','btn'):
      s.view==='setup'?button('reset','恢复默认'):'';
    return row(tabs('view',views,s.view)+badge,edit+button('pool',icon('ledger32')+'股票池与日线','btn'));
  }
  function parameters(d,p,editing=false){
    const {ruleSummary,term,fees}=joint();
    const conditions=p.extra.map(c=>term({...d.extraMetrics.find(m=>m.key===c.metric),...c})).join('　且　');
    const costs=Object.entries(fees).map(([k,label])=>`<span>${label} ${esc(p.costs[k])} ${k==='minCommission'?'元':'基点'}</span>`).join('');
    const st=p.strategy;
    return `<div class="r32-params">
      ${row(heading('formula26',st.name),tag(pools[p.pool]||'指定代码'))}
      ${editing?'':`<b>${span(p)}</b>`}
      ${ruleSummary(st,d.metrics)}
      <div class="r32-extra">${tag('附加','violet')}<span>${conditions}</span></div>
      <div>初始资金 ${fmt(p.capital)} 元　最多持仓 ${count(p.maxPositions)} 只<br>
        止盈 ${st.takeProfit?pct(st.takeProfit):'关闭'}　止损 ${st.stopLoss?pct(st.stopLoss):'关闭'}</div>
      ${editing?RadarUI.Forms62.fold('fees32','高级 · 费用与滑点',`<small class="r32-costs">${costs}</small><small>沿用联合回测的参数，可在「修改条件与区间」中调整后带入。</small>`,RadarUI.Forms62.fees(p.costs)):`<small class="r32-costs">${costs}</small>`}
    </div>`;
  }
  function rangeWarning(s){
    const p=s.draft,d=s.data,a=d.pools[p.pool];
    return !a?'指定代码没有每日成员档案。请选择已归档的股票池。':
      !d.last||d.first>=d.last?'回测需要至少两个交易日的已确认日线。请先在数据中心更新行情。':
      !p.start||!p.end||p.start>=p.end?'请选择先后两个不同日期。':
      !a.days?'本池尚无成员档案，运行只能查看当前池对照。请在交易日收盘后留档。':
      p.end<a.first||p.start>a.last?'回测区间与已保存的成员档案没有交集，运行只能查看当前池对照。':
      p.start<a.first||p.end>a.last?'区间内部分日期超出档案范围。没有快照的交易日无法判断历史成员。':'';
  }
  function setup(s){
    const p=s.draft,d=s.data,a=d.pools[p.pool];
    const noBars=!d.last||d.first>=d.last,warn=rangeWarning(s);
    const dates=['start','end'].map((k,i)=>`<label class="field">${i?'结束日期':'开始日期'}<input required type="date" name="${k}" value="${esc(p[k]||'')}" min="${esc(d.first||'')}" max="${esc(d.last||'')}"></label>`).join('');
    const options=RadarUI.rightsDisplay.picker(p)+
      row('<label>证券沿革　<select name="facts">'+Object.entries(factModes).map(([k,t])=>option(k,t,p.facts||'off')).join('')+'</select></label>',button('facts','核查沿革'))+
      '<small>当时三项齐全要求上市、风险标记与交易状态均已知。信号日查至当晚，成交日查至 09:25。已知退市、ST、停牌时暂停撮合。</small>';
    const list=Object.entries(pools).map(([key,title])=>{
      const t=d.pools[key];
      return `<button data-r32="pick" data-val="${key}" aria-pressed="${p.pool===key}">
        <span>${title}</span><small>${t.days?esc(t.first)+' 至 '+esc(t.last):'尚未留档'}</small><b>${count(t.days)} 日</b></button>`;
    }).join('');
    return `<div class="r32-pair">
      <section class="panel r32-card r32-tint">
        ${row(RadarUI.Forms62.heading(1),button('edit','修改条件与区间 '+icon('right',14)))}
        ${parameters(d,p,true)}
        ${RadarUI.Forms62.fold('facts32','公司行动与证券沿革',options,(RadarUI.rightsDisplay.modes[p.rights||'off']||'原始口径')+' · '+factModes[p.facts||'off'])}
      </section>
      <section class="panel r32-card">
        ${row(RadarUI.Forms62.heading(2),'<small>点击切换股票池</small>')}
        <div class="r32-pools">${list}</div>
        <div id="interval62" class="j30-pair">${dates}</div>
        <div class="notice r32-warn" id="range62" ${warn?'':'hidden'} role="status">${esc(warn)}</div>
        <small>普通模式限 200 只、3 万个股票交易日。扩展模式限 600 只、12 万个股票交易日。分批模式按每批 48 只核对，最多 12,000 只、24 万个股票交易日。区间内可能缺档。</small>
        ${row(`<label>计算规模　<select name="scale">${option('normal','普通',p.scale||'normal')}${option('wide','扩展',p.scale)}${option('batch','大池分批',p.scale)}</select></label>`,ui().btn('nav','历史数据体检','link','','coverage52'))}
        ${row(button('pool','查成员档案 '+icon('right',14)),noBars?button('center','更新日线','btn'):button('refresh',icon('refresh',14)+'刷新范围'))}
      </section>
    </div>
    <section class="panel r32-card">
      ${row(RadarUI.Forms62.heading(3),button('run',icon('replay32')+'运行历史回测','primary','',!a||noBars))}
      <div class="r32-three">
        <div><b>历史池 · 当时日线</b><small>用当日合格成员和截至信号日已知的日线判断。只有这组信号参与次日开盘撮合。</small></div>
        <div><b>历史池 · 最新日线</b><small>保留当日成员，用本次计算时的最新日线重算，核对后续修订与迟到资料的影响。</small></div>
        <div><b>当前池 · 最新日线</b><small>再替换为运行时的合格成员，可发现后来移出的股票。两组对照均不参与交易。</small></div>
      </div>
      <small>资金与基本面始终按信号日可见资料判断。移出后不再新增买入，已有持仓仍可退出。缺档不会按当前成员补齐。</small>
    </section>`;
  }
  function history(s){
    const items=s.data.runs.map(r=>[
      `<b>${esc(r.title)}</b><small>#${esc(r.id)} · ${esc(r.created)}</small>`,
      `${esc(r.poolName)} · 并集 ${count(r.stockCount)} 只<small>${span(r)}</small>`,
      pct(r.coveragePct)+`<small>缺档 ${count(r.missingDays)} 日</small>`,
      count(r.signals),count(r.signalChanged),r.filled?change(r.totalReturn):'—',button('open','查看报告','btn',r.id)
    ]);
    return `<section class="panel" id="r32History">
      <div class="panelTop">${heading('archive','历史报告')}<div class="grow"></div><small>当前行情库 · 最近 ${items.length} 份</small></div>
      ${items.length?table(['策略','股票池与区间','成员覆盖率','买入信号','信号变化','累计收益',''],items):
        '<div class="empty">本库尚未保存历史池回测报告。'+button('view','查看回测设置','link','setup')+'</div>'}
    </section>`;
  }
  function summary(r){
    const p=r.params,c=r.summary,m=r.run.metrics;
    const stats=[
      ['累计收益',m.filled?change(m.totalReturn):'—','期末 '+fmt(m.final)+' 元'],
      ['最大回撤',m.filled?pct(m.maxDrawdown):'—','沪深 300 '+(m.filled?change(m.benchmarkReturn):'—')],
      ['平仓胜率',pct(m.winRate),'平仓 '+count(m.trades)+' 笔'],
      ['交易费用（元）',fmt(m.fees),'滑点成本 '+fmt(m.slippage)],
      ['已留档 / 交易日',count(c.snapshotDays)+' / '+count(c.dayCount),c.missingDays?`<span class="gold">缺档 ${count(c.missingDays)} 日</span>`:'无缺档日'],
      ['成员覆盖率',pct(c.coveragePct),count(c.available)+' / '+count(c.members)+' 样本']
    ];
    return `<section class="panel r32-card r32-tint" id="r32Summary">
      ${row(heading('replay32',r.title),`<small>${span(p)}　·　${esc(pools[p.pool])}　·　历史与当前并集 ${count(c.stockCount)} 只</small>`)}
      <div class="r32-stats">${stats.map(([title,v,n])=>`<div><small>${title}</small><strong>${v}</strong><small>${n}</small></div>`).join('')}</div>
    </section>`;
  }
  function comparison(c){
    const signal=(label,v)=>`<div><small>${label}</small><strong>${count(v)}</strong></div>`;
    return `<section class="panel r32-card r32-compare">
      ${row(heading('joint30','买入信号'),'<small>仅第一组参与撮合</small>')}
      <div class="r32-three">
        ${signal('历史池 · 当时日线',c.matched)}
        ${signal('历史池 · 最新日线',c.correctedMatched)}
        ${signal('当前池 · 最新日线',c.currentMatched)}
      </div>
      <div class="r32-shortcuts">${['signalChanged','memberChanged','revised','late'].map(k=>
        button('filter',filters[k]+`<b>${count(c[k])} ${icon('right',13)}</b>`,'',k)).join('')}</div>
      <small>每只股票每个交易日计一次。变化可重叠，计数可点击查看。</small>
    </section>`;
  }
  function readout(pt){
    return `<b>${esc(pt.date)}</b>　策略 ${change(pt.returnPct)}　沪深 300 ${change(pt.benchmarkPct)}　回撤 ${pct(pt.drawdown)}　持仓 ${count(pt.positions)} 只`;
  }
  function chart(r){
    const c=r.summary,m=r.run.metrics;
    if(!m.filled){
      const note=!c.snapshotDays?'没有可用的成员快照，不能用今天的成分补齐过去。':
        !c.members?'已留档的日期中没有符合资格的成员。':
        !c.available?'历史成员没有可判断的联合样本。请检查信号日的资料缺口。':
        !c.matched?'可判断的样本均未同时满足买入条件。':'有买入信号，请核对下一交易日、开盘限制与拒单原因。';
      return `<section class="panel r32-card r32-empty">
        ${heading('eye','无成交，收益与回撤留空')}<p>${note}</p>
        ${row(button('panel','核对逐日覆盖','btn','days'),c.matched?button('panel','查委托记录','link','deals'):button('pool','查成员档案'))}
      </section>`;
    }
    const points=r.run.curve,last=points.length-1;
    const values=points.flatMap(t=>[t.returnPct,t.benchmarkPct]).filter(v=>v!=null);
    const hi=Math.max(.1,...values),lo=Math.min(-.1,...values),y=v=>(6+132*(hi-v)/(hi-lo)).toFixed(2);
    const path=k=>points.map((t,i)=>t[k]==null?'':(i&&points[i-1][k]!=null?'L':'M')+(i*800/last).toFixed(2)+' '+y(t[k])).join(' ');
    const marks=[hi,(hi+lo)/2,lo];
    return `<section class="panel r32-card r32-chart">
      ${row(heading('tester26','累计收益'),'<small><i></i>历史池　<i></i>沪深 300</small>')}
      <div class="r32-graph">
        <div>${marks.map(v=>'<small>'+pct(v)+'</small>').join('')}</div>
        <svg id="r32Chart" role="slider" tabindex="0" aria-label="用左右方向键查看每日收益，回车查看当日信号" aria-valuemin="0" aria-valuemax="${last}" aria-valuenow="${last}" viewBox="0 0 800 144" preserveAspectRatio="none">
          <defs><linearGradient id="r32Shade" x2="0" y2="1"><stop stop-color="#458cff" stop-opacity=".35"/><stop offset="1" stop-color="#458cff" stop-opacity=".01"/></linearGradient></defs>
          ${marks.map(v=>`<path d="M0 ${y(v)}H800" stroke="#273950"/>`).join('')}
          <path d="M0 ${y(0)}H800" stroke="#59718c" stroke-dasharray="4 5"/>
          <path d="${path('returnPct')} L800 144H0Z" fill="url(#r32Shade)"/>
          <path d="${path('benchmarkPct')}" fill="none" stroke="#e8b663" stroke-width="1.5" vector-effect="non-scaling-stroke"/>
          <path d="${path('returnPct')}" fill="none" stroke="#68a6ff" stroke-width="2" vector-effect="non-scaling-stroke"/>
          <path id="r32Cursor" stroke="#b1c8ed" stroke-dasharray="3 4"/>
        </svg>
        ${row('<small>'+esc(points[0].date)+'</small>','<small>点击曲线查当日信号</small><div class="grow"></div><small>'+esc(points[last].date)+'</small>')}
      </div>
      <div id="r32Readout">${readout(points[last])}</div>
    </section>`;
  }
  function cursor(i){
    const svg=$('r32Chart'),points=state.report.run.curve,last=points.length-1;
    const n=Math.min(last,Math.max(0,Math.round(i)));
    svg.setAttribute('aria-valuenow',n);
    $('r32Cursor').setAttribute('d','M'+n*800/last+' 0V144');
    $('r32Readout').innerHTML=readout(points[n]);
    svg.setAttribute('aria-valuetext',$('r32Readout').textContent);
  }

  function pager(key,page,pages,total){
    return `<div class="pagination r32-row"><small>共 ${count(total)} 条</small><div class="grow"></div>
      ${pages>1?button(key,'上一页','btn',page-1,page<=1)+
        `<form data-r32-page="${key}"><input aria-label="页码" type="number" required min="1" max="${pages}" value="${page}"> / ${pages} 页<button class="link">跳转</button></form>`+
        button(key,'下一页','btn',page+1,page>=pages):''}
    </div>`;
  }
  function days(s){
    const page=s.dayPage,a=s.report.days,rows=a.slice((page-1)*20,page*20).map(d=>{
      const known=d.snapshotId!=null;
      return [
        button('day',esc(d.day),'link',d.day),
        known?button('pool','第 '+esc(d.snapshotId)+' 版','link',d.day+'||'+d.snapshotId):tag('未留档','wait'),
        known?count(d.members):'—',known?count(d.available):'—',known?count(d.missing):'—',known?count(d.matched):'—',
        known?count(d.memberChanged):'—',count(d.revised),count(d.late),known?count(d.signalChanged):'—'
      ];
    });
    return `<div class="r32-pad"><small>点击日期查看当天所有信号，点击档案版本核对成员。可判断数只统计当日有资格且各项买入条件都有结果的股票。</small></div>`+
      table(['交易日','成员档案','合格成员','可判断','缺项','买入','成员变化','日线修订','日线迟到','信号变化'],rows)+
      pager('dayPage',page,Math.ceil(a.length/20),a.length);
  }
  const buy=(v,member)=>member==null?tag('未留档','wait'):!member?tag('不可选'):v==null?tag('缺项','wait'):v?tag('买入','good'):'未通过';
  const memberText=v=>v==null?'未知':v?'可选':'不可选';
  const price=(close,v)=>(close==null?'—':fmt(close)+' 元')+(v==null?'':' · v'+esc(v));
  function proofLine(line){
    const split=line.indexOf(' · ');
    if(split<1||split>20)return `<p>${esc(line)}</p>`;
    return `<p><b>${esc(line.slice(0,split))}</b>${esc(line.slice(split+3))}</p>`;
  }
  function evidence(r,t,i){
    const key=t.code+'|'+t.day;
    const members=memberText(t.member)+' → '+memberText(t.currentMember);
    const flags=['signalChanged','memberChanged','revised','late'].filter(k=>t[k]);
    const reason=t.reason||flags.map(k=>filters[k]).join(' · ')||'—';
    const versionLink=(title,v)=>button('bars',title,'link',key+'|'+(v??''));
    const sources=button('pool','查成员','link',[t.day,t.code,t.snapshotId].join('|'))+versionLink(t.version?'查当时日线':'查日线档案',t.version)+
      (t.version&&t.latestVersion!=null&&t.version!==t.latestVersion?versionLink('查最新日线',t.latestVersion):'')+
      button('funds','查资金与财报','link',key);
    return `<details class="r32-signal" ${i===0?'open':''}>
      <summary class="r32-grid">
        <span><b>${esc(t.name||t.code)}</b>${t.name&&t.name!==t.code?'<small>'+esc(t.code)+'</small>':''}</span>
        <span>${esc(t.day)}</span>
        <span class="${t.memberChanged?'gold':''}">${members}</span>
        <span>${buy(t.matched,t.member)}</span><span>${buy(t.corrected,t.member)}</span><span>${buy(t.current,t.currentMember)}</span>
        <span class="${t.signalChanged?'r32-accent':''}">${esc(reason)}</span>${icon('down',14)}
      </summary>
      <div class="r32-proof">
        ${row('<b>信号依据</b>'+(t.snapshotId==null?tag('成员档案缺失','wait'):
          '<small>成员档案第 '+esc(t.snapshotId)+' 版　'+esc(t.seen)+'</small>'),sources)}
        <div class="r32-prices">
          <span>当时收盘　<b>${price(t.close,t.version)}</b></span>
          <span>最新收盘　<b>${price(t.latestClose,t.latestVersion)}</b></span>
          ${flags.map(k=>tag(filters[k],k==='late'?'wait':'')).join('')}
        </div>
        ${joint().exitSummary(r,t)}
        <div class="r32-text">${(t.details||reason).split('\n').map(proofLine).join('')}</div>
      </div>
    </details>`;
  }
  function signals(s){
    const a=s.sample,q=s.query;
    const code=`<select id="r32Code" aria-label="筛选股票">${option('','全部股票',q.code)}${a.codes.map(x=>option(x,x,q.code)).join('')}</select>`;
    const day=`<select id="r32Day" aria-label="筛选交易日">${option('','全部日期',q.day)}${s.report.days.map(d=>option(d.day,d.day,q.day)).join('')}</select>`;
    const filter=`<select id="r32Filter" aria-label="筛选差异">${Object.entries(filters).map(([k,t])=>option(k,t,q.filter)).join('')}</select>`;
    return `<div class="r32-row r32-pad">
      ${filter}${code}${day}${button('clear','清除筛选','link','',q.filter==='all'&&!q.code&&!q.day)}
      <div class="grow"></div><small>${count(a.total)} 条　·　展开查看当时依据</small>
    </div>
    ${a.rows.length?`<div class="r32-grid r32-head"><span>股票</span><span>信号日</span><span>当时 → 当前</span>
        <span>历史池·当时版</span><span>历史池·最新版</span><span>当前池·最新版</span><span>差异与原因</span></div>
      ${a.rows.map((t,i)=>evidence(s.report,t,i)).join('')}${pager('more',a.page,a.pages,a.total)}`:
      `<div class="empty">当前筛选没有记录。${button('clear','查看全部')+button('panel','核对逐日覆盖','link','days')}</div>`}`;
  }
  function notes(r,d){
    const m=r.run.metrics,c=r.summary;
    const warnings=[...c.warnings,...r.run.warnings];
    return `<div class="r32-pad r32-notes">
      ${parameters(d,r.params)}
      <small>计算规模 · ${r.params.scale==='batch'?'大池分批':r.params.scale==='wide'?'扩展':'普通'}　证券沿革 · ${esc(factModes[r.params.facts]||'沿用原回测')}</small>
      <small>公司行动 · ${esc(RadarUI.rightsDisplay.modes[r.params.rights]||'原始口径')}</small>
      <div>佣金 ${fmt(m.commission)} 元　印花税 ${fmt(m.stamp)} 元　过户费 ${fmt(m.transfer)} 元　滑点成本 ${fmt(m.slippage)} 元<br>
        已实现盈亏 ${fmt(m.realizedPnl)} 元　浮动盈亏 ${fmt(m.unrealizedPnl)} 元　成交 ${count(m.filled)} 笔</div>
      ${heading('clock','历史时点与对照范围')}
      <p>本次资料截至 ${esc(c.asOf)}。历史信号按北京时间当天 23:59:59 截止，最多使用运行时已知的资料。资金与财务均须已公开且已采集。滑点已计入成交价。</p>
      <p>成员覆盖率 = 可判断的历史成员样本数 ÷ 合格成员样本数。成员变化按两侧的可选资格比较，涵盖进出股票池、黑名单与板块开关的影响。</p>
      <p>“当前”和“最新”均指运行时。三组结果中同时出现买入与未买入才记为信号变化。不可选按未买入处理，缺档或缺项保留为未知。日线修订与迟到也可能发生在技术指标回看期。</p>
      <p>报告与证据均按保存时内容展示。跳转查档会读取本库现有档案，之后的更新可能使资料发生变化。</p>
      ${warnings.map(w=>`<p class="gold">${esc(w)}</p>`).join('')}
    </div>`;
  }
  function report(s){
    const r=s.report,c=r.summary;
    const body=s.panel==='signals'?signals(s):s.panel==='days'?days(s):s.panel==='deals'?joint().deals(s):notes(r,s.data);
    const note=(c.missingDays?`缺档 ${count(c.missingDays)} 日，未计入成员覆盖率。`:'')+
      (c.missing?`合格成员中有 ${count(c.missing)} 个样本缺项。`:'');
    const gaps=note?`<div class="notice r32-warn">${row(note,c.total?
      button('filter','查看缺口 '+icon('right',13),'link','missing'):button('panel','核对逐日覆盖','link','days'))}</div>`:'';
    const facts=c.facts?`<div class="notice">${esc(c.facts.mode)}　关键状态齐全 ${count(c.facts.complete)} / ${count(c.total)}　已知限制 ${count(c.facts.blocked)}　开盘限制 ${count(c.facts.openings)} 个股票交易日</div>`:'';
    return summary(r)+gaps+facts+RadarUI.rightsDisplay.report(r)+`<div class="r32-pair r32-result">${chart(r)}${comparison(c)}</div>
      <section class="panel" id="r32Detail">
        ${row(tabs('panel',panels,s.panel),`<small>报告 #${esc(r.id)}　·　${esc(r.created)}</small>`)}
        ${body}
      </section>
      <small>未留档的历史仍可能带来幸存者偏差。历史表现不代表未来收益。${button('panel','查看口径与限制','link','params')}</small>`;
  }
  function progress(s){
    const parts=s.progress.match(/(\d+)\s*\/\s*(\d+)/);
    return `<div id="r32Progress" role="status">
      <progress ${parts&&Number(parts[2])?`max="${parts[2]}" value="${parts[1]}"`:''}></progress>
      ${esc(s.progress||'正在核对历史股票池和日线…')}
    </div>`;
  }
  function markup(s){
    const alert=s.error?`<div class="notice r32-warn" role="alert">${row(esc(s.error),s.data?button('dismiss','关闭'):button('retry','重新读取'))}</div>`:'';
    if(!s.data)return alert||'<div class="empty">正在读取历史覆盖和报告…</div>';
    if(s.running)return alert+`<section class="panel r32-card">
      ${row(heading('replay32','正在按日回测'),button('stop',s.stopping?'正在停止…':'停止回测','btn','',s.stopping))}
      ${progress(s)}<small>切换页面后仍会继续计算。停止后不会保存未完成的报告。</small>
    </section>`;
    return alert+`<div class="stack r32-body" ${s.loading?'inert':''}>${toolbar(s)}
      ${s.view==='setup'?setup(s):s.view==='history'?history(s):report(s)}</div>`;
  }
  function draw(s,where){
    if(s!==state||!root())return;
    root().toggleAttribute('aria-busy',s.running||s.loading);
    root().innerHTML=markup(s);
    if(where==='top')$('main').scrollTop=0;
    if(where==='detail')$('r32Detail')?.scrollIntoView({block:'start'});
  }
  function fail(s,e){
    s.error=e.message||String(e);
    draw(s,'top');
  }
  // Reject reads started before a later navigation or a library switch.
  async function read(s,fn,where='top'){
    const id=++s.request;
    s.loading=true;s.error='';
    root()?.setAttribute('aria-busy','true');
    root()?.querySelector('.r32-body')?.setAttribute('inert','');
    try{
      const done=await fn();
      if(s!==state||s.request!==id)return;
      done();s.loading=false;draw(s,where);
    }catch(e){
      if(s!==state||s.request!==id)return;
      s.loading=false;fail(s,e);
    }
  }
  async function loadReport(s,id){
    const report=await ui().call('reportReplay32',{id});
    if(s!==state)return;
    report.days.sort((a,b)=>b.day.localeCompare(a.day));
    const c=report.summary,filter=c.signalChanged?'signalChanged':c.matched?'matched':c.missing||c.missingDays?'missing':'all';
    const query={id,filter,day:'',code:'',page:1};
    const sample=await ui().call('pageReplay32',query);
    return ()=>Object.assign(s,{report,query,sample,view:'report',panel:'signals',dayPage:1,deal:'fills',page:1});
  }
  function query(s,params){
    const q={...s.query,page:1,...params};
    return read(s,async()=>{
      const sample=await ui().call('pageReplay32',q);
      return ()=>Object.assign(s,{sample,query:q,panel:'signals'});
    },'detail');
  }
  const pageHtml=()=>`<div id="replay32View" class="stack" ${state.loading||state.running?'aria-busy="true"':''}>${markup(state)}</div>`;
  const openPage=(params={})=>{
    const s=state;
    if(s.running){
      if(Object.keys(params).length)s.pending=params;
      return;
    }
    return read(s,async()=>{
      const data=await ui().call('replay32',Object.hasOwn(pools,params.pool)?{pool:params.pool}:{});
      if(s!==state)return;
      const open=params.id&&!data.busy?await loadReport(s,params.id):null;
      return ()=>{
        s.data=data;s.running=data.busy;s.progress=data.progress||'';
        if(!s.draft||(!s.draft.start&&!s.draft.end&&data.last))s.draft=structuredClone(data.defaults);
        if(open)open();
        else if(params.draft||Object.hasOwn(pools,params.pool)){
          s.draft=structuredClone(params.draft||{...data.defaults,pool:params.pool});
          s.view='setup';
        }
        if(params.message)s.error=params.message;
      };
    });
  };
  const onMessage=msg=>{
    const s=state;
    if(msg.replayProgress32&&s.running){
      s.progress=msg.replayProgress32;
      if($('r32Progress'))$('r32Progress').outerHTML=progress(s);
    }
    if(msg.replayReady32&&s.running){
      s.running=false;s.stopping=false;
      const params=s.pending||{id:msg.replayId32};
      s.pending=null;
      return openPage({...params,message:msg.replayError32||(!msg.replayId32&&msg.message)});
    }
    if(msg.state&&root()&&!s.data&&!s.loading)openPage();
  };
  async function run(s){
    for(const el of document.querySelectorAll('#interval62 input'))if(!el.reportValidity())return;
    if(s.draft.start>=s.draft.end){$('interval62').querySelector('[name=end]').focus();return;}
    s.running=true;s.stopping=false;s.progress='';draw(s,'top');
    try{await ui().call('runReplay32',structuredClone(s.draft));}
    catch(e){if(s===state&&s.running){s.running=false;fail(s,e);}}
  }
  RadarUI.events.onPage('replay32', 'pointermove',e=>{
    const svg=e.target.closest('#r32Chart');
    if(!svg)return;
    const rect=svg.getBoundingClientRect();
    cursor((e.clientX-rect.left)/rect.width*(state.report.run.curve.length-1));
  });
  function inspectDay(svg){
    if(state.loading)return;
    const i=Number(svg.getAttribute('aria-valuenow'));
    return query(state,{filter:'all',code:'',day:state.report.run.curve[i].date});
  }
  RadarUI.events.onPage('replay32', 'keydown',e=>{
    if(e.target.id!=='r32Chart')return;
    if(e.key==='Enter'){e.preventDefault();return inspectDay(e.target);}
    const n=Number(e.target.getAttribute('aria-valuenow'));
    const keys={ArrowLeft:n-1,ArrowRight:n+1,Home:0,End:state.report.run.curve.length-1};
    if(Object.hasOwn(keys,e.key)){e.preventDefault();cursor(keys[e.key]);}
  });
  RadarUI.events.onPage('replay32', 'input',e=>{
    if(!e.target.matches('#interval62 input'))return;
    state.draft[e.target.name]=e.target.value;
    const note=$('range62');
    note.textContent=rangeWarning(state);
    note.hidden=!note.textContent;
  });
  RadarUI.events.onPage('replay32', 'change',e=>{
    if(e.target.matches('#replay32View select:is([name=rights],[name=facts],[name=scale])')){
      state.draft[e.target.name]=e.target.value;draw(state);return;
    }
    const fields={r32Code:'code',r32Day:'day',r32Filter:'filter'};
    if(!state.loading&&Object.hasOwn(fields,e.target.id))return query(state,{[fields[e.target.id]]:e.target.value});
  });
  RadarUI.events.onPage('replay32', 'submit',e=>{
    const key=e.target.dataset.r32Page;
    if(!key)return;
    e.preventDefault();
    if(state.loading)return;
    const page=e.target.querySelector('input').valueAsNumber;
    if(key==='more')return query(state,{page});
    state.dayPage=page;draw(state,'detail');
  });
  RadarUI.events.onPage('replay32', 'click',async e=>{
    const svg=e.target.closest('#r32Chart');
    if(svg)return inspectDay(svg);
    const b=e.target.closest('#replay32View :is([data-r32],[data-j30])'),s=state;
    if(!b||b.disabled||s.loading)return;
    const k=b.dataset.r32||b.dataset.j30,v=b.dataset.val;
    if(k==='stop'&&s.running&&!s.stopping){
      s.stopping=true;draw(s);
      try{await ui().call('stopReplay32');}
      catch(err){if(s===state&&s.running){s.stopping=false;fail(s,err);}}
      return;
    }
    if(s.running)return;
    s.error='';
    const pool=s.view==='report'?s.report.params.pool:s.draft?.pool;
    switch(k){
      case 'retry':case 'refresh':return openPage();
      case 'dismiss':return draw(s);
      case 'view':s.view=v;return draw(s,'top');
      case 'pick':s.draft.pool=v;return draw(s);
      case 'center':return ui().navigate('center17');
      case 'facts':return ui().navigate('facts41');
      case 'rights':return ui().navigate('rights33');
      case 'pool':{
        const [date,code,version]=v.split('|');
        return ui().navigate('ledger32',{tab:'pool',pool,date,code,version:version?Number(version):undefined});
      }
      case 'bars':{
        const [code,date,version]=v.split('|');
        return ui().navigate('ledger32',{tab:'bars',pool,date,code,version:version?Number(version):undefined});
      }
      case 'funds':{
        const [code,day]=v.split('|');
        return ui().navigate('history30',{code,day});
      }
      case 'edit':return ui().navigate('joint30',{draft:structuredClone(s.draft)});
      case 'reset':s.draft=structuredClone(s.data.defaults);return draw(s,'top');
      case 'run':return run(s);
      case 'open':return read(s,()=>loadReport(s,Number(v)));
      case 'reuse':return openPage({draft:{...s.report.params,codes:[]}});
      case 'filter':return query(s,{filter:v,code:'',day:''});
      case 'clear':return query(s,{filter:'all',code:'',day:''});
      case 'day':return query(s,{filter:'all',code:'',day:v});
      case 'more':return query(s,{page:Number(v)});
      case 'trace':{
        const [code,day]=v.split('|');
        return query(s,{filter:'all',code,day});
      }
      case 'panel':s.panel=v;break;
      case 'dayPage':s.dayPage=Number(v);break;
      case 'deal':s.deal=v;s.page=1;break;
      case 'jump':s.page=Number(v);break;
      default:return;
    }
    draw(s,'detail');
  });

  RadarUI.Studio.register('replay32', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
