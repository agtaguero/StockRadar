/* First publications are immutable. A refreshed version and its later observations stay distinct. */
(() => {
  'use strict';
  const {api,e,n,delta,note,warn,status,btn,go,line,tabs,block,empty,select,stats,table,pageTable,register}=RadarUI.Studio;
  const {head,direct,watch,name,fmt,jobs,apply,progress,preserve}=RadarUI.Work50;
  const options={short:'短线',swing:'波段',long:'长线'};
  const money=v=>api().hideBalance()?'••••':n(v);
  const pnl=v=>api().hideBalance()?'••••':delta(v,' 元');
  const helper=(topic)=>go('manual41','使用说明','link',{topic});
  const boards=c=>'沪深主板'+(c.growth?'、创业板':'')+(c.tech?'、科创板':'');
  const changeScope=()=>api().btn('dailySettings50','调整选股范围','link','','scope');
  function currentScope(r){
    const now=boards(api().state().config),past=boards(r.coverage);
    return line(note('本版范围 · '+past+(now===past?'':'　下次复盘 · '+now+'。重新生成最近收盘可应用新范围。')),changeScope());
  }
  function expansion(b){
    const r=b.expansion||{},cfg=b.config;
    const option=api().btn('dailySettings50',cfg.expand?'更改设置':'设置每晚补资料','link','','extra');
    if(!cfg.network&&!r.day)return '';
    const title=cfg.network?line(note(cfg.expand?'每晚补资料已开启 · 先发布标准复盘，再补行业估值、财报和日线。':'标准复盘只补部分日线和财报。可开启每晚补资料，逐日扩展样本。'),option):'';
    if(!r.day||r.status==='running')return title;
    const label={done:'已完成',partial:'部分完成',failed:'未完成',stopped:'已停止',interrupted:'已中断'}[r.status]||'';
    const stats=[['value','估值'],['report','财报'],['bars','日线']].map(([key,name])=>{
      const count=r.saved?.[key]||0,total=r.needed?.[key];
      return name+' '+fmt(count)+(total!=null?' / '+fmt(total):'')+' 只';
    }).join('　');
    return title+note(`${r.day} 补资料${label} · 已写入 / 本次计划　${stats}`)+
      (r.issues?.length?note(r.issues.join(' · ')):'');
  }
  function config(s){
    const {config:cfg,plan={}}=s.data.badge;
    if(!api().live())return line(note('示例库使用固定的合成行情、财报和账户，联网后将单独保存真实收盘资料。'),s.data.report?.market.n?'':api().btn('switchDesk50','切换联网','btn','database'));
    const mode=cfg.enabled?(cfg.network?'full':'local'):'off';
    const desc={local:'应用开启或驻留托盘时，每个交易日 15:05 先按本地数据复盘。重新打开会检查最近收盘。',
      full:'15:05 先用本地记录复盘，随后下载沪深清单、报价，并补充部分财报与日线。完全退出期间无法更新。',
      off:'自动复盘已关闭。可手动用本地数据生成，或选择联网更新收盘。'};
    const next=cfg.enabled?(plan.upcoming?'下次本地复盘 '+plan.upcoming.slice(0,16):'下一交易日待核验，请到数据中心查看日历'):'';
    const state=cfg.enabled?line(note([next,plan.message].filter(Boolean).join(' · ')),plan.retry?btn('noRetry','取消本次补查','btn'):''):'';
    return `<div class="w50-plan">${line('<b>自动复盘</b>',tabs('schedule',{local:'本地',full:'本地与全市场',off:'关闭'},mode))}
       ${note(desc[mode])}${state}${expansion(s.data.badge)}${s.confirm?warn('启用后，交易日收盘会访问公开行情、日线、估值、财报和候选资金接口。首次可能耗时数分钟。如覆盖不足，最多再补查两次，分别间隔 5 分钟和 20 分钟。可以取消，不调用模型。')+
         line(btn('accept','开启全市场收盘','primary')+btn('cancel','取消')):''}</div>`;
  }
  const disputed=r=>[...new Set([...(r.coverage?.disputes||[]),...(r.coverage?.conflictCodes||[])])];
  function conflictNote(r){
    if(!r)return '';
    const then=disputed(r);
    const codes=Array.from(new Set([...then,...(r.disputesNow||[])]));
    if(!codes.length)return '';
    const picked=new Set(Object.values(r.groups||{}).flatMap(g=>g.picks.map(p=>p.code)));
    const affected=codes.filter(c=>picked.has(c));
    const text=then.length===codes.length?'本版已排除这些报价。':'保留当时的金额和名单。';
    const names=affected.length?'受影响的候选 '+affected.join('、')+'。':'';
    return '<div class="w50-conflicts">'+warn('收盘记录冲突 · '+codes.length+' 个代码。'+text+names+
      '跟踪回报不采用有冲突的价格。')+
      (codes.length>8?'<details><summary>查看全部冲突代码</summary>'+note(codes.join(' · '))+'</details>':
        (names&&affected.length===codes.length?'':note('冲突代码 · '+codes.join('、'))))+'</div>';
  }
  function picker(s){
    const d=s.data,r=d.report,b=d.badge,ws=b.progress||{};
    const disabled=!!(ws.close50||ws.wide50||ws.reports50||ws.studyBars50||ws.expand50);
    const filters=r?select('day50','收盘日',Object.fromEntries(d.days.map(x=>[x.day,x.day])),r.day)+
      select('version50','数据版本',Object.fromEntries(d.versions.map(x=>[x.revision,r.demo?`第 ${x.revision} 版 · 演示`:`第 ${x.revision} 版 · ${x.created.slice(5,16)}`])),r.revision):'';
    const actions=btn('recalc','本地复盘','btn','',disabled,'refresh')+
      (api().live()?btn('online','更新全市场收盘','primary','',disabled||!['收盘快照','上次收盘'].includes(api().state().phase),'market50'):(s.ideas||r?.market.n)?api().btn('switchDesk50','切换联网','btn','database'):'');
    const nav=s.ideas?go('review50','查看复盘','link',r?{day:r.day,revision:r.revision}:{}):go('ideas50','查看推荐','link',r?{day:r.day,revision:r.revision}:{});
    if(r?.market.n)return `<div class="panel toolbar65">
        ${filters}<span class="grow"></span>${s.ideas?btn('history','历次表现','link'):helper('收盘复盘')}${nav}${actions}</div>`+
      conflictNote(r)+jobs()+(s.actionNote?note(s.actionNote):'')+(s.supplementNote?note(s.supplementNote):'')+
      (api().live()&&!['收盘快照','上次收盘'].includes(api().state().phase)?note('盘中可查最近收盘记录。新一轮全市场收盘更新将在收市后可用。'):'');
    return block('',head(s.ideas?'ideas50':'review50',s.ideas?'三个持有周期':'每日收盘复盘',
        r?`${r.demo?'示例数据 · 行情截至 '+r.day+' 收盘':'收盘资料 · 生成于 '+r.created} · ${fmt(r.market.n)} 只有效报价`:'首次生成后可按收盘日回看',(s.ideas?(r?btn('history','历次表现','btn'):'')+btn('open64','检验表现','btn','short'):'')+nav+helper(s.ideas?'每日推荐':'收盘复盘'))+
        `<div class="w50-filters">${filters}<span class="grow"></span>${actions}</div>`+
        conflictNote(r)+jobs()+(!s.ideas?config(s):'')+
        (s.actionNote?note(s.actionNote):'')+(s.supplementNote?note(s.supplementNote):'')+
        (api().live()&&!['收盘快照','上次收盘'].includes(api().state().phase)?note('盘中可查最近收盘记录。新一轮全市场收盘更新将在收市后可用。'):''),
      '','w50');
  }
  function funds(r){
    const c=r.coverage;
    if(!c.candidateCount)return '';
    const k=c.flowGap||'',missing=c.candidateCount-c.candidateFlows;
    const observed=note(`候选资金覆盖 ${fmt(c.candidateFlows)} / ${fmt(c.candidateCount)} 只（按股票去重）。主力净额按成交单大小估算，仅供对照，不参与评分。`);
    if(!(missing>0)||r.demo)return observed;
    const reason=/^http[45]\d\d$/.test(k)
      ?`东方财富资金接口返回 HTTP ${k.slice(4)}，可稍后再试`
      :({network:'未能连接东方财富资金接口',format:'东方财富返回的资金格式无法识别',
         unconfirmed:'未能核实全部同日资金记录',day:'收盘日期已变化，未使用跨日资金'})[k]||
        (r.online?'本版没有记录具体原因':'本次仅使用本地资料');
    return observed+line(note(`其中 ${fmt(missing)} 只缺少同日资金，不能按零计算。${reason}。`),
      api().live()?go('funds28','核对资金流向'):'');
  }
  function scope(s){
    const r=s.data.report,c=r.coverage,issues=Object.entries(c.excluded);
    const statsRow=stats([['报价样本',fmt(r.market.n),c.listed?`清单 ${fmt(c.listed)} 只`:c.source],
      ['基础条件通过',fmt(c.eligible),'短线量价范围'],['连续 21 日日线',fmt(c.series),'波段可核对'],
      ['近期财报',fmt(c.reports),c.target+' 或更新'],['当日资金',fmt(c.flows),'仅补充说明']]);
    const p=s.data.badge.progress||{},busy=!!(p.close50||p.wide50||p.reports50||p.cache50||p.studyBars50||p.expand50);
    const controls=(s.ideas?'':changeScope())+go('sweep','盘后全市场扫描')+go('quality30','数据状态')+
       (api().live()?btn('bars','补充日线','btn','',busy)+btn('deep','财报与估值','btn','',busy):'');
    return block('数据范围',statsRow+
      note(boards(c)+` · 同秒价格冲突排除 ${c.conflicts} 只 · ${e(r.expanded?'每晚补资料后复盘':r.online?'联网补充':'本地复盘')}`)+
      (issues.length?`<div class="w50-chips">${issues.map(([k,v])=>status(k+' '+fmt(v))).join('')}</div>`:'')+
      funds(r)+
      (c.valuationPairs!=null?note(`基础样本中 ${fmt(c.valuationPairs)} / ${fmt(c.eligible)} 只同时有 PE 和 PB。${fmt(c.valuations)} 只取得同日估值表，估值表不全时采用当日报价中的估值参考。`):
        c.valuations!=null?note(`基础样本中 ${fmt(c.valuations)} 只有同日估值表。缺项时按可用的行情估值参考并标明来源。`):'')+
      (c.eligible&&c.valuationPairs===0?warn('当日缺少成对的 PE 和 PB，长线暂时无法筛选。可在「财报与估值」里补齐行业估值和近期财报。'):'')+
      (r.expanded?note(`本版已计入 ${r.expanded.end} 前核实的补充资料。全市场写入估值 ${fmt(r.expanded.saved.value)} 只、财报 ${fmt(r.expanded.saved.report)} 只、日线 ${fmt(r.expanded.saved.bars)} 只。上方只统计参与推荐的范围。`):'')+
      (r.online?note('全市场联网复盘若 PE 和 PB 齐全的样本不足 40 只，额外核对最多 40 只的同日估值。按成交活跃度与估值优先补充最多 80 只财报，按流动性和涨跌幅补充最多 18 只日线。另查最多 15 只候选的收盘资金，并为长线候选补查往年同期财报。内部评分只在各自样本内比较。'):'')+
      (s.bars?warn('按最近收盘核对，向公开行情源逐只查询股票代码，每只最多 200 根日线。仅补充缺少的记录，不覆盖已确认日线。可随时停止，下次跳过已齐全的股票。')+
         note('自选与持仓优先补足 80 个交易日，其他基础样本至少 21 日。全量需要较长时间和磁盘空间，首次建议先试 100 只。')+
         line(btn('supply','仅自选与持仓','btn','personal')+btn('supply','接下来 100 只','primary','next')+btn('supply','全部基础样本','btn','all')+btn('cancel','取消')):'')+
      (s.deep?warn('按最新沪深清单补充东方财富公开资料。按最近收盘日读取行业估值，按披露期每批最多查 40 只财报。首次可能需要数分钟，可停止，重试时跳过已保存项目。')+
         line(btn('collect','只补行业估值','btn','values')+btn('collect','只补近期财报','btn','reports')+
           btn('collect','两项一起补','primary','all')+btn('cancel','取消')):''),
       controls,'w50');
  }
  const rows=(list,blank)=>table(['股票','收盘','涨跌幅','成交 / 亿'],list.map(r=>[name(r),n(r.price),delta(r.change),n(r.amountYi)]),blank);
  function groups(s,r){
    const d=r.segments;
    if(!d||!d.boards.length)return '';
    const by=s.segment||'boards',industry=by==='sectors';
    const text=industry?(d.matched?`${d.day} · ${d.source} · 匹配 ${fmt(d.matched)} / ${fmt(r.market.n)} 只。按交易所行业大类合并，类内公司差异较大。`:
      '这一版缺少同日交易所行业资料。仍可按上市板块查看。'):'按交易板块分别统计全部有效收盘。每只股票权重相同，按涨跌中位数排序。';
    const body=pageTable(s,'groups-'+by,[industry?'交易所行业':'上市板块','样本','涨跌中位数','上涨 / 平 / 下跌','上涨占比','成交 / 亿'],d[by],
      a=>[e(a.name),fmt(a.n),delta(a.median),`<span class="up">${fmt(a.up)}</span> / ${fmt(a.flat)} / <span class="dn">${fmt(a.down)}</span>`,
          `<div class="w50-ratio"><span><i style="width:${a.ratio}%"></i></span>${n(a.ratio,1)}%</div>`,fmt(a.amountYi)],'缺少可核对的行业资料',6);
    return block('涨跌分布',body+note(text),tabs('segment',{boards:'上市板块',sectors:'行业门类'},by),'w50');
  }
  const localCode=c=>go('profile50',c,'link',{code:c});
  function activity(s,r){
    const a=r?.personal?.activity;
    if(!a||!(a.trades||a.edits.count||a.other))return '';
    const hide=api().hideBalance();
    let body='';
    if(a.trades){
      body=stats([['成交记录',fmt(a.trades)+' 笔'],['买入金额',money(a.buy)],['卖出金额',money(a.sell)],
        ['已知费用',a.trades===a.unknown?'—':money(a.fees),a.unknown?fmt(a.unknown)+' 笔缺费用':'按已录入费用']]);
      if(!hide){
        body+=pageTable(s,'trades',['股票','方向','笔数','股数','成交均价','成交金额','相对收盘差额'],a.rows,
          o=>[localCode(o.code),o.side==='buy'?'买入':'卖出',fmt(o.count),fmt(o.qty),n(o.avg,3),n(o.gross),o.issue?e(o.issue):pnl(o.diff)],'',6);
        if(a.groups>a.rows.length)body+=note('按成交额列前 '+fmt(a.rows.length)+' 组，全部记录见交割单账本。');
      }
      body+=note('仅计本版生成时账本中已确认的当日买卖。差额按买入低于收盘或卖出高于收盘记正，未扣费，不代表可实现盈亏。');
    }
    if(a.other)body+=note('另有 '+fmt(a.other)+' 笔其他账本业务，未计入买卖。');
    const ed=a.edits;
    if(ed.count){
      body+=note(`持仓手工修改 ${ed.count} 次，涉及 ${ed.codes} 只。只核对修改前后的股数，不当作成交。`);
      if(!hide)body+=pageTable(s,'edits',['股票','原股数','修改后','修改次数','最后修改'],ed.rows,
        o=>[localCode(o.code),fmt(o.old),fmt(o.qty),fmt(o.count),e(o.time)],'',6)+(ed.codes>ed.rows.length?note('仅列最近修改的 50 只。'):'');
    }
    return block('当日操作',body,go('account37','查看交割单')+go('cloud50','另看 AI 模拟'),'w50');
  }
  function brief(r){
    const {market:m,personal:p,coverage:c}=r,missing=p.watchN-p.watchPriced;
    const scope=r.demo?'示例数据':c.complete&&m.n>=.8*c.listed?'沪深清单':'局部样本';
    const market=`${scope} ${fmt(m.n)} 只，${fmt(m.up)} 只上涨，${fmt(m.down)} 只下跌，涨跌中位数 ${delta(m.median)}。`;
    const move=p.moves[0];
    const watch=p.watchN?(p.watchPriced?`${fmt(p.watchPriced)} 只有收盘价，${fmt(p.unusual)} 只涨跌达到 3%`+
      (move&&p.unusual?`，其中 ${e(move.name)} ${delta(move.change)}`:'')+
      (missing?`，另有 ${fmt(missing)} 只缺价`:'')+'。':'没有可核对的收盘价。'):'这份复盘没有记录自选股。';
    const complete=p.dayCount===p.count;
    const held=p.count?(complete?`${fmt(p.count)} 只均有可比收盘`:`${fmt(p.count)} 只中有 ${fmt(p.dayCount)} 只可比`)+
      (api().hideBalance()?'，金额已隐藏':p.dayPnl==null?'，暂无可计算的当日盈亏':`，${complete?'':'可比部分'}当日参考盈亏 ${pnl(p.dayPnl)}`)+
      (p.changed?`，${fmt(p.changed)} 只持仓有变动`:'')+'。':'这份复盘没有记录持仓。';
    const leader=r.groups.short.picks[0],first=p.holdings[0];
    const attention=disputed(r).length||r.disputesNow?.length?'先核对有冲突的价格，再查看后续表现。':
      p.missingN||p.dayCount<p.count||p.changed?'核对持仓变动与交割单，缺价部分暂不计入参考盈亏。':
      missing?'先补齐自选股的收盘价，再核对提醒。':
      !api().hideBalance()&&first?.weight>=35?`${e(first.name)} 占已定价持仓 ${n(first.weight,1)}%，请核对集中度和仓位计划。`:
      p.alerts?`复查当天触发的 ${fmt(p.alerts)} 条提醒，记录哪些情况还需要跟踪。`:
      leader?`${e(leader.name)} · ${e(leader.watch)}。`:'核对复盘资料覆盖范围，补足缺少的日线和财报。';
    const rows=[['市场',market],['自选',watch],['持仓',held],['下个交易日',attention]];
    const source=r.demo?'示例收盘 · 仅供练习':'按 '+r.created+' 保存的记录';
    return `<section class="panel brief65">${line('<h2>'+e(m.trend)+'</h2>'+note(source),
      go('cockpit35','记录明日计划','btn',{tab:'after'}))}
      <dl>${rows.map(([title,text])=>'<dt>'+title+'</dt><dd>'+text+'</dd>').join('')}</dl></section>`;
  }
  function summary(s){

    const r=s.data.report,m=r.market,p=r.personal;
    const body=()=>stats([['上涨',`<span class="up">${fmt(m.up)}</span>`,'占比 '+n(m.ratio,1)+'%'],['平盘',fmt(m.flat)],['下跌',`<span class="dn">${fmt(m.down)}</span>`],
        ['中位涨跌',delta(m.median)],['样本成交额',fmt(m.totalYi)+' 亿']])+
      `<div class="w50-breadth" role="img" aria-label="涨跌分布"><i style="width:${100*m.up/m.n}%"></i><i style="width:${100*m.flat/m.n}%"></i><i style="width:${100*m.down/m.n}%"></i></div>`+
      `<div class="w50-indices">${m.indexes.map(r=>`<div><small>${e(r.name)}</small><b>${n(r.price)}</b>${delta(r.change)}</div>`).join('')}</div>`+
      note(Object.entries(m.sources).map(([src,count])=>api().sourceLabel(src)+' '+fmt(count)+' 只').join('　'));
    const lessons=api().hideBalance()?r.notes.filter(t=>!t.includes('占已定价持仓')):r.notes;
    const list=`<ul class="w50-list">${lessons.map(item=>`<li>${e(item)}</li>`).join('')}</ul>`;
    const mine=()=>stats([['持仓市值',money(p.subtotal),`已核价 ${p.count-p.missingN} / ${p.count} 只`],
      ['当日参考盈亏',pnl(p.dayPnl),`可比 ${p.dayCount} 只`],['持仓浮盈亏',pnl(p.floating),'相对手工成本'],
      ['自选异动',p.unusual+' 只',`涨跌幅绝对值 ≥ 3%`],['触发监测',p.alerts+' 条']])+
      (p.missingN?warn(`${p.missingN} 只股票缺收盘或持仓已变，未纳入估值。${p.missing.join('、')}`):'')+
      (p.holdings.length?pageTable(s,'holds',['股票','收盘','日涨跌','持仓市值','权重','当日参考','浮盈亏','说明'],p.holdings,
          h=>[name(h),n(h.price),delta(h.change),money(h.value),api().hideBalance()?'•••':n(h.weight,1)+'%',pnl(h.dayPnl),pnl(h.floating),e(h.status||'—')],'',8):'')+
      note('按生成时的持仓与成本估算，剔除当日有变动的参考盈亏。这里不包含成交费用或实际买卖记录。');
    const select=s.mov||'liquid';
    const cfg=s.data.badge.config,plan=s.data.badge.plan||{},a=p.activity;
    const schedule=r.demo?'示例库不联网':cfg.enabled?cfg.network?'本地与全市场':'仅用本地资料':'已关闭';
    const account=a?.trades||a?.edits?.count||a?.other;
    return brief(r)+
      fold(s,'notes','复盘要点'+note('入选依据、组合风险和观察事项'),()=>block('收盘时的观察',list,go('habits59','交易行为复盘'),'w50'))+
      fold(s,'portfolio','自选与持仓'+note(`${fmt(p.watchN)} 只自选 · ${fmt(p.count)} 只持仓 · ${fmt(p.alerts)} 条提醒`),()=>
        block('我的组合',mine(),go('wallet','持仓管理')+go('account37','交割单账本'),'w50')+
        block('自选异动',rows(p.moves,'暂无自选收盘记录'),go('star','我的自选'),'w50'))+
      fold(s,'activity','当日操作与完整记录'+note(account?`交割单 ${fmt(a.trades)} 笔 · 持仓手工修改 ${fmt(a.edits.count)} 次`:'全部自选、持仓和交割单'),()=>
        activity(s,r)+RadarUI.Study59.close(s,r))+
      fold(s,'market','市场表现与异动'+note(`${fmt(m.totalYi)} 亿成交 · 查看指数与涨跌榜`),()=>
        block(m.trend,body(),status(r.demo?'示例数据':r.coverage.complete?'沪深清单':'局部样本','wait'),'w50')+
        block('市场异动',rows(m[select],'暂无对应样本'),tabs('moves',{liquid:'成交额',leaders:'领涨',laggards:'领跌'},select),'w50'))+
      (r.segments?.boards.length?fold(s,'breadth','涨跌分布'+note('上市板块与行业门类'),()=>groups(s,r)):'')+
      fold(s,'data','数据范围与补充资料'+note('报价、日线、资金、财报与估值'),()=>scope(s))+
      fold(s,'plan','自动复盘'+note(schedule+(plan.retry?' · 等待补查':'')),()=>config(s));
  }
  function scoring(r){
    if(!r.breakdown?.length)return '';
    const parts=r.breakdown.map(x=>`<div class="w50-score-item"><b>${e(x.label)}</b>
      <span class="w50-score-line"><i style="width:${Math.min(100,Math.max(0,x.earned/x.weight*100))}%"></i></span>
      <span>${n(x.earned,1)} / ${n(x.weight,0)}</span><small>${e(x.basis)}</small></div>`).join('');
    return `<details class="w50-evidence" data-reading50="grade"><summary>逐项评分　${n(r.grade,1)} / 100</summary>
      <div class="w50-v">${parts}${note('每项按比例乘满分，最低 0 分。先合计再保留一位小数，分项尾差按余数大小分配。')}</div></details>`;
  }
  function yearly(d){
    if(!d?.rows?.length)return '';
    const metrics=[['roe','加权 ROE'],['revenueGrowth','营收同比'],['profitGrowth','归母利润同比'],
      ['cashflow','经营现金流 / 亿'],['margin','毛利率'],['debt','资产负债率']];
    const pct=(k,v)=>v==null?'—':k==='cashflow'?n(v/1e8):n(v)+'%';
    const values=metrics.map(([k,label])=>[label,...d.rows.map(r=>pct(k,r[k]))]);
    const extra=RadarUI.Work50.reportValues(d.rows);
    values.push(...extra,['披露日',...d.rows.map(r=>e(r.notice||'—'))],['来源',...d.rows.map(r=>e(RadarUI.sourceLabel(r.source)||'—'))]);
    const terms={roe:'加权 ROE',margin:'毛利率',debt:'资产负债率'};
    const diff=Object.entries(d.delta).map(([k,v])=>terms[k]+' '+(v>0?'+':'')+n(v)+' 个百分点').join('　');
    const label=(x,t)=>x.n?t+' '+x.positive+' / '+x.n+' 期':t+' · 缺资料';
    return `<details class="w50-evidence w50-annual" data-reading50="annual"><summary>三年同期财报　${d.n} / 3 期
      <small>${e(label(d.profit,'归母利润增长'))}　${e(label(d.cash,'经营现金流为正'))}</small></summary>
      <div class="w50-v">${table([extra.length?'报告期':'累计口径',...d.rows.map(r=>r.period)],values)}
      ${extra.length?RadarUI.Work50.profitContext(d.rows[0])+note('金额为人民币。每股净资产取期末值。收入、利润、每股收益和现金流为年初起累计。悬停查看原数。'):''}
      ${diff?note('较上年同期　'+diff):''}
      ${note('只比较相同报告期，不计入评分。增长次数按各期披露的同比统计，分母只计有值的期数。缺项用横线表示。')}</div></details>`;
  }
  // The small copy is derived from the original publication, never from today's quote.
  function briefRisk(text="请核对原文"){
    for(const [key,label] of [
      ['跳空','冲高或回落'],['缩量','低开或缩量'],['均线有滞后','均线滞后'],
      ['同比增幅','留意低基数'],['负债率较高','负债率偏高'],['估值受行业周期','增速或难续']
    ])if(text.includes(key))return label;
    return text.split(/[，。]/)[0];
  }
  function picks(s,k){
    const r=s.data.report,g=r.groups[k],items=g.picks,active=s.inspect65&&s.horizon===k;
    const title=options[k]+' · '+items.length+' 只';
    const head=`<button type="button" id="ideaHeading-${k}" class="group65 ${active?'on':''}" data-do="horizon" data-value="${k}"
      aria-expanded="${!!active}" title="查看${options[k]}的筛选条件、落选原因与次日跟踪">
      <strong>${title}</strong><span>筛选与跟踪 ${api().icon('right',14)}</span></button>`;
    const emptyText={short:'请检查收盘价、昨收和成交额。',swing:'需要连续 21 根有效日线。',long:'需要近期财报和同日估值。'};
    const list=items.map((p,i)=>{
      const code=e(p.code),chosen=active&&s.selected65===p.code;
      const title=e(`${p.name} ${p.code} · ${r.day} 收盘 ${n(p.price)} · ${p.points.join('，')} · ${p.risk}`);
      const why=p.points[0]?.replace('加权 ROE','ROE')||'查看评分依据';
      return `<button type="button" class="w50-pick" data-do="ideaJump" data-value="${code}" id="ideaJump-${k}-${code}"
          aria-expanded="${!!chosen}" ${chosen?'aria-controls="ideaCard-'+code+'"':''} title="${title}">
        <span><i>${i+1}</i><b>${e(p.name)}</b><small class="code65">${code}</small><span class="price65">${n(p.price)}</span><strong>${n(p.grade,1)} 分</strong></span>
        <span><span class="why65">${e(why)}</span><span class="risk65">${e(briefRisk(p.risk))}</span></span>
      </button>`;
    }).join('');
    return `<section class="panel basket65" data-kind="${k}" aria-label="${options[k]}名单">
      ${head}${RadarUI.Assessment64.badge(s,k)}
      <div class="w50-picks">${list||empty('暂无符合条件的'+options[k]+'标的。'+emptyText[k])}</div></section>`;
  }
  function locate(s,id,position='start'){
    const root=document.getElementById('ideas50View'),seq=s.seq;
    requestAnimationFrame(()=>{
      // A user may already have tabbed into the new card or opened another
      // panel before this paint. Only place focus on an untouched result.
      if(!root?.isConnected||s.seq!==seq||
        document.activeElement!==document.body||document.querySelector('#overlay > *'))return;
      const el=typeof id==='function'?id(root):document.getElementById(id);
      if(!el||!root.contains(el))return;
      el.focus({preventScroll:true});
      el.scrollIntoView({block:position,inline:'nearest'});
    });
  }
  function fold(s,id,label,render){
    s.readers65[id]=render;
    const open=!!s.open65[id];
    return `<details data-more65="${id}" class="panel fold65" data-reading50="section-${id}" ${open?'open':''}>
      <summary>${label}</summary><div class="stack">${open?render():''}</div></details>`;
  }
  function candidate(r,i,day,horizon,report){
    const c=e(r.code),f=r.follow;
    const source=r.reportDay?`财报期 ${r.reportDay} · ${r.notice} 披露 · ${r.reportSource} · ${RadarUI.sourceLabel(r.valuationSource)}`:
      r.seriesDay?`日线截至 ${r.seriesDay} · 连续 ${r.depth} 根 · 未复权`:'按当日收盘快照计算';
    const observed=f?line(note(f.day+(f.source?' · '+RadarUI.sourceLabel(f.source)+' · 后续收盘 '+n(f.price):'')),f.issue?status(f.issue,'wait'):
      `<span>相对入选收盘 ${delta(f.change)}　相对沪深 300 ${delta(f.excess,' 个百分点')}</span>`):'';
    return `<section class="panel w50 w50-candidate" id="ideaCard-${c}" tabindex="-1" aria-label="${e(r.name)}入选依据" data-reading50="idea-${e(day)}-${e(horizon)}-${c}">
      <div class="w50-entry"><span class="w50-rank">${String(i+1).padStart(2,'0')}</span>${name(r)}
        <div class="w50-tagged">${status(r.board)}${r.industry?status(r.industry):''}</div>
        <div class="grow"></div><strong>${n(r.price)}</strong>${delta(r.change)}<b class="w50-grade">${n(r.grade,1)} 分</b></div>
      <div class="w50-chips">${r.points.map(t=>status(t)).join('')}${r.flowWan!=null?status('主力净额 '+n(r.flowWan)+' 万元'):''}</div>
      <div class="w50-thesis"><div><small>下一步观察</small>${e(r.watch)}</div><div><small>主要风险</small>${e(r.risk)}</div></div>
      ${r.flowWan!=null?note([r.flowDay||r.time.slice(0,10),r.flowSource||'',r.bigWan!=null?'大单净额 '+n(r.bigWan)+' 万元':'',r.superWan!=null?'超大单净额 '+n(r.superWan)+' 万元':''].filter(Boolean).join(' · ')):note('当日主力净额待补充')}
      ${note(source)}${scoring(r)}${RadarUI.Evidence58.evidence(r)}${yearly(r.annual)}${observed}${RadarUI.Evidence58.follow(r,report,horizon)}
      ${line(note(r.time+' · '+RadarUI.sourceLabel(r.source)),btn('ideaBack','回到名单','link',c)+watch(c)+btn('ideaPrice','设提醒','link',c,false,'bell')+direct('detail',c,'K 线')+go('profile50','个股资料','btn',{code:c}))}
    </section>`;
  }
  function outcomes(s,g){
    const r=s.data.report,t=r.tracking;
    if(r.demo||!g.picks.length||!t)return '';
    const ready=t.targets.filter(x=>x.day&&x.day<=t.through);
    const period=s.period||String(ready.at(-1)?.n||1), range=t.targets.find(x=>x.n===Number(period));
    const controls=tabs('period',Object.fromEntries(t.targets.map(x=>[x.n,x.n+' 日'])),period);
    let body;
    if(!range.day)body=note('该观察期跨入尚未核验的交易日历。补齐交易所休市安排后再核对日期。');
    else if(range.day>t.through)body=note(`从 ${r.day} 的收盘价开始，等待 ${range.day} 收盘。最新复盘为 ${t.through}。`);
    else{
      let complete=0,win=0,total=0,excess=0,above=0;
      const rows=g.picks.map(p=>{
        const hit=(p.windows||[]).find(a=>a.n===range.n)||{};
        if(hit.change!=null){complete++;total+=hit.change;if(hit.change>0)win++;}
        if(hit.excess!=null){above++;excess+=hit.excess;}
        return [name(p),n(p.price),n(hit.price),delta(hit.change),delta(hit.benchmark),
          delta(hit.excess,' 点'),e(hit.issue||(hit.benchmarkIssue?'基准'+hit.benchmarkIssue:RadarUI.sourceLabel(hit.source))||'尚无记录')];
      });
      const all=g.picks.length;
      body=line(note(`${r.day} → ${range.day} · 按实际交易日核对`),status(`可比 ${complete} / ${all} 只`))+
        stats([['等权涨跌',complete===all?delta(total/all):'—'],['跑赢沪深 300',above===all?delta(excess/all,' 点'):'—','百分点'],
          ['上涨股票',complete?win+' / '+complete:'—','只计可比样本']])+
        table(['股票','入选价','到期价','涨跌','沪深 300','超额','来源或缺项'],rows);
    }
    return block('候选跟踪',body+note('以本版入选名单为准。全组齐全时才给出等权平均，空缺不补零。除权、缺收盘或次日开盘后生成的信号不计表现。'),controls,'w50');
  }
  function inspect(s){
    const d=s.data,r=d.report,k=s.horizon,g=r.groups[k],m=d.methods[k];
    const i=g.picks.findIndex(p=>p.code===s.selected65);
    const compare=g.picks.length>=2&&g.picks.length<=5?
      go('profile50','对比最新资料','btn',{codes:g.picks.map(p=>p.code)}):'';
    const title=`<h2>${options[k]} · 筛选与跟踪</h2>`+status('观察期 '+m.horizon);
    const criteria=block('',line(title,compare+btn('close65','收起','link'))+
      RadarUI.Evidence58.market(s)+
      note(`${fmt(g.total)} 只达标，入选 ${g.picks.length} 只。评分版本 ${r.method||1} · 满 55 分后取前 5 只。分数用于排序，不代表获利概率。`)+
      currentScope(r)+`<details class="w50-evidence w50-rules" data-reading50="rules-${e(k)}" ${g.picks.length?'':'open'}>
        <summary>筛选条件 · ${e(m.idea)}</summary>${note(m.needs)}${note(m.logic)}</details>`,'','w50');
    return (i>=0?candidate(g.picks[i],i,r.day,k,r):'')+
      `<div id="ideaGroup-${k}" class="stack" tabindex="-1">${criteria}${RadarUI.Evidence58.auditView(s)}
      ${g.picks.length?RadarUI.IdeaTape50.content(s):go('market50','查看行情','btn')}
      ${outcomes(s,g)}${note('参考变化采用入选收盘价和后续归档收盘价，未计费用、分红和实际成交限制。各次生成的结果均按当时资料保留，补算记录请核对生成日期。')}</div>`;
  }
  function ideas(s){
    const r=s.data.report,c=r.coverage;
    const source=r.demo?'示例数据固定在 '+r.day+' 收盘':'收盘资料 · 生成于 '+r.created;
    const alert=s.newer58?line(note('刚刚生成了收盘复盘。以下保留正在核对的版本。'),btn('new58','查看最新版本')):'';
    const missing=(c.candidateCount||0)-(c.candidateFlows||0);
    const summary='数据范围与补充资料'+note(`${fmt(r.market.n)} 只有效报价 · ${fmt(c.series)} 只日线完整 · ${fmt(c.reports)} 只有近期财报`+
      (missing>0&&!r.demo?` · ${missing} 只缺当日资金`:''));
    return alert+`<div class="ideas65">${Object.keys(options).map(k=>picks(s,k)).join('')}</div>`+
      note(source+' · 点股票看评分、风险和提醒，点周期标题查入选与落选。分数仅供排序。')+
      (s.inspect65?inspect(s):'')+fold(s,'data',summary,()=>scope(s)+helper('每日推荐'));
  }
  function historical(s){
    if(s.data.report?.demo)return block('',head('ideas50','历次推荐表现','示例库只有一个合成收盘日，无法计算后续收益。',btn('today','返回名单')+helper('每日推荐'))+
      '<p>在联网行情中，先保存收盘复盘。之后每个交易日继续更新，程序会把入选当日的名单和后续收盘价逐一对照。</p>'+
      note('支持观察 1、3、5、10、20、60、120、250 个交易日。每份名单等权比较，列出跑赢沪深 300 的幅度、可比股票数和缺项。')+
      line(note('每天只采用次日 09:30 前已保存的最后一版。'),api().btn('switchDesk50','切换联网','btn','database')),'','w50');
    const d=s.study.result,k=s.horizon,period=s.study.n;
    const headBar=block('',head('ideas50','历次推荐表现',
      d?'全部本机归档 · 截至 '+d.through+' · 最近 '+d.window+' 个已到期入选日':'按本机归档的每日推荐核对',
      btn('today','返回名单')+helper('每日推荐'))+
      line(tabs('horizon',options,k),tabs('duration',Object.fromEntries([1,3,5,10,20,60,120,250].map(n=>[n,n+' 日'])),String(period)))+
      note('每个交易日只取次日 09:30 前已保存的最后一版。每份名单等权计算，按日期平均。')+jobs(['track50']),'','w50');
    if(!d)return headBar+(api().state().workBadge50?.progress?.track50?'':block('',empty('暂时没有结果',btn('history','重新统计'))));
    const g=d.groups[k],p=d.pending;
    const ratio=(a,b)=>b?fmt(a)+' / '+fmt(b):'—';
    const next=p.n?`还有 ${fmt(p.n)} 个收盘日的观察期尚未结束。`+
      (p.end?`${p.start} 的观察期将在 ${p.end} 收盘后届满。`:'后续交易日历待核验，暂不推算到期日。'):'';
    const tiles=stats([['整组可比 / 有候选',ratio(g.complete,g.days)],['平均涨跌',delta(g.average),'按完整名单'],
      ['上涨日期',ratio(g.positive,g.complete)],['平均超额',delta(g.excess,' 点'),'相对沪深 300 · 百分点'],['跑赢日期',ratio(g.above,g.paired),'仅基准齐全']]);
    const total=block(options[k]+' · 观察 '+period+' 个交易日',
      tiles+(k==='long'&&d.methods?.length>1?warn('跨越多个长线评分版本（'+d.methods.join('、')+'）。各日按当时公布的名单统计，混合结果不能代表某一版本表现。'):'')+
      (d.rows.length?note(`${d.rows.length} 个到期日中，未正常发布 ${d.unavailable} 日，正常发布但无候选 ${g.blank} 日。缺完整价格 ${g.days-g.complete} 日，另缺基准 ${g.complete-g.paired} 日。`):'')+
      (g.complete?line(status('中位涨跌 '+n(g.median)+'%')+status('最低 '+n(g.worst)+'%')+status('最高 '+n(g.best)+'%')):'')+
      (next?note(next):'')+
      (g.appearances?note(`${g.appearances} 次入选涉及 ${g.codes} 只股票。个股可能重复，观察期可能重叠。未扣费、未模拟成交，不能把各日涨跌相加作为账户收益。`):
        line(note('保持每天收盘后更新复盘，才能连续核对价格。统计未扣费，也未模拟成交。'),go('review50','检查自动复盘'))),
      d.rows.length?status(d.rows.at(-1).day+' 至 '+d.rows[0].day):status('积累中'),'w50');
    const dates=pageTable(s,'history',['入选日','观察到期','可比股票','等权涨跌','沪深 300','超额 / 点','版本与缺项'],d.rows,r=>{
      const item=r.groups[k],reason=r.status||item?.issue||(r.benchmarkIssue?'基准'+r.benchmarkIssue:'');
      return [e(r.day),e(r.end),item?.codes.length?ratio(item.valid,item.codes.length):'—',delta(item?.change),delta(r.benchmark),
        delta(item?.excess,''),`<div class="w50-study-note">${r.revision?btn('edition','第 '+r.revision+' 版','link',r.day+'|'+r.revision):''}${r.method?note('评分版本 '+r.method):''}${reason?note(reason):''}</div>`];
    },'还没有走完这个观察期的归档。后续复盘会按交易日补充结果。',9);
    return headBar+total+block('逐日核对',dates+note('点版本可查看当时的名单。缺一只也不折算整组表现。较晚补录或更正的收盘资料可能影响价格对照，原版名单保持不变。'),'','w50');
  }
  function route(key,isIdeas){
    let page;
    const current=s=>s===page.state()&&page.root();
    const fetchReport=async(s,x={},preload=false)=>{
      const r=await api().call('review50',x);
      if(!current(s))return;
      if(s.data?.report?.day!==r.report?.day||s.data?.report?.revision!==r.report?.revision)s.selected65='';
      s.data=r;
      if(!RadarUI.Evidence58.matches(s))s.audit58=null;
      s.newer58=false;
      apply(r.badge);
      s.pages={};
      if(isIdeas)await RadarUI.IdeaTape50.select(s,preload);
    };
    page=register(key,{
      // A normal visit can select another date. Only a return from a stock restores the old view.
      willEnter(s,params,resume){
        return {...s,error:'',busy:false,data:resume?s.data:null,pages:{...s.pages},readers65:{}};
      },
      leave(s){clearTimeout(s.refresh);if(isIdeas)RadarUI.IdeaTape50.detach();},
      initial:()=>({ideas:isIdeas,open65:{},readers65:{},selected65:'',inspect65:false,horizon:'short',mov:'liquid',confirm:false,deep:false,actionNote:''}),
      async load(s,x){
        s.inspect65=!!(x.horizon&&options[x.horizon]);
        if(s.inspect65)s.horizon=x.horizon;
        s.selected65='';s.recalc65=false;
        s.study=null;s.confirm=s.deep=s.bars=false;s.actionNote=s.supplementNote='';
        if(isIdeas){
          await RadarUI.Assessment64.load(s);
          if(!current(s))return;
        }else{
          const remembered=api().state().preferences35?.reviewSections65;
          if(Array.isArray(remembered))s.open65=Object.fromEntries(remembered.map(k=>[k,true]));
        }
        await fetchReport(s,x);
      },
      async resume(s){
        const r=s.data.report;
        const pages=s.pages;
        s.confirm=s.deep=s.bars=false;
        if(s.panel64){s.test64=await api().call('audit64');return;}
        if(s.study?.result)return;
        s.study=null;
        await fetchReport(s,r?{day:r.day,revision:r.revision}:{},true);
        s.pages=pages;
      },
      view(s){
        const r=s.data.report;
        if(isIdeas&&s.panel64)return RadarUI.Assessment64.view(s);
        if(s.study)return historical(s);
        return picker(s)+(!r||!r.market.n?block('收盘资料',empty('暂无对应交易日的有效收盘。可先同步行情，也可查看已有日期。',go('market50','查看沪深行情','btn')))+(!s.ideas?activity(s,r):''):
          s.ideas?ideas(s):summary(s));
      },
      async action(s,a,v,el){
        if(isIdeas&&a.endsWith('64'))return RadarUI.Assessment64.action(s,a,v,locate);
        if(!isIdeas&&a==='detail59')return RadarUI.Study59.read(s,v);
        if(isIdeas&&['audit58','move58','query58','hide58'].includes(a))return RadarUI.Evidence58.action(s,a,v);
        if(a==='new58'){s.audit58=null;s.selected65='';return fetchReport(s);}
        if(a==='ideaJump'||(a==='horizon'&&!s.study)){
          const k=a==='horizon'?v:el.closest('[data-kind]').dataset.kind;
          const same=k===s.horizon&&s.inspect65;
          if(!same){s.audit58=null;s.period='';s.pages.history=0;}
          s.horizon=k;s.inspect65=true;s.selected65=a==='ideaJump'?v:'';
          if(!same)await RadarUI.IdeaTape50.select(s,true);
          locate(s,s.selected65?'ideaCard-'+v:'ideaGroup-'+k);
          return;
        }
        if(a==='ideaBack'||a==='close65'){
          s.selected65='';
          if(a==='close65'){
            s.inspect65=false;s.audit58=null;
            RadarUI.IdeaTape50.detach();
            locate(s,'ideaHeading-'+s.horizon,'center');
          }else locate(s,`ideaJump-${s.horizon}-${v}`,'center');
          return;
        }
        s.actionNote='';
        if(a==='ideaPrice'){
          const {day,revision}=s.data.report;
          await api().security50('rule',v,{day,revision,kind:s.horizon});
          return false;
        }
        if(a==='history'||a==='duration'){
          if(isIdeas)RadarUI.IdeaTape50.detach();
          const n=a==='duration'?Number(v):s.study?.n||({short:1,swing:20,long:120})[s.horizon];
          const study=s.study={n,result:null};s.pages.history=0;
          if(s.data.report?.demo)return;
          try{
            const reply=await api().call('track50',{n});
            if(current(s)&&!study.settled){study.result=reply.ready;apply(reply.badge);}
          }catch(err){s.study=null;if(isIdeas&&current(s))RadarUI.IdeaTape50.select(s);throw err;}
          return;
        }
        if(a==='edition'){
          const [day,version]=v.split('|');
          await fetchReport(s,{day,revision:Number(version)});
          if(!current(s))return;
          s.study=null;if(isIdeas)RadarUI.IdeaTape50.select(s);document.getElementById('main').scrollTop=0;return;
        }
        if(a==='today'){s.study=null;if(isIdeas)RadarUI.IdeaTape50.select(s);document.getElementById('main').scrollTop=0;return;}
        if(a==='horizon'){s.horizon=v;s.pages.history=0;s.audit58=null;if(isIdeas)RadarUI.IdeaTape50.select(s);return;}
        if(a==='period'){s.period=v;return;}
        if(a==='moves'){s.mov=v;return;}
        if(a==='segment'){s.segment=v;return;}
        if(a==='cancel'){s.deep=s.confirm=s.bars=false;return;}
        if(a==='deep'||a==='bars'){s.bars=a==='bars';s.deep=a==='deep';return;}
        if(a==='schedule'&&v==='full'){s.confirm=true;return;}
        let b;
        if(a==='accept'||a==='schedule'){
          b=await api().call('schedule50',{enabled:a==='accept'||v!=='off',network:a==='accept'});
          s.confirm=false;
          s.actionNote='已保存自动复盘设置';
        }else if(a==='noRetry'){
          b=await api().call('cancelRetry50',{});
          s.actionNote='本次不再自动补查，下个交易日仍按设置复盘';
        }else if(a==='supply'){s.bars=false;s.supplementNote='';b=await api().call('deepenBars50',{confirm:true,scope:v});}
        else if(a==='collect'){s.deep=false;s.supplementNote='';b=await api().call('deepen50',{confirm:true,scope:v});}
        else if(a==='stop50')b=await api().call('stopWork50',{name:v});
        else{
          b=await api().call('refreshClose50',{online:a==='online'});
          if(isIdeas)s.recalc65=true;
        }
        if(!current(s))return;
        apply(b);s.data.badge=b;
        if(a==='supply'||a==='collect')document.getElementById('main').scrollTop=0;
      },
      receive(s,msg,draw,work,root){
        if(!root()||!s.data)return;
        if(isIdeas&&(msg.progress64||msg.audit64)){RadarUI.Assessment64.receive(s,msg,root,draw);return;}
        if(s.panel64)return;
        progress(root,msg);
        if(isIdeas&&(msg.viewportChanged50||msg.workChanged50==='viewport50'||msg.state))RadarUI.IdeaTape50.update(s);
        if(msg.workChanged50==='track50'){
          if(s.study&&(!msg.past50||s.study.n===msg.past50.n)){
            s.study.result=msg.past50||null;s.study.settled=true;
            if(!s.busy)preserve(root,draw);
          }
          return;
        }
        if(msg.workChanged50==='close50'&&s.study){
          s.study=null;s.actionNote='复盘刚刚更新，可以重新查看历次表现。';
        }
        if(!msg.workBadge50||!['wide50','cache50','close50','reports50','studyBars50','expand50',undefined].includes(msg.workChanged50))return;
        if(msg.reportNote50)s.supplementNote=msg.reportNote50;
        if(isIdeas&&(RadarUI.Evidence58.matches(s)||s.selected65&&msg.workChanged50==='close50'&&!s.recalc65)){
          if(msg.workChanged50==='close50'){
            s.newer58=true;
            const host=root().querySelector('.e58-audit')||root().querySelector('.w50-candidate');
            if(host&&!root().querySelector('[data-do=new58]'))host.insertAdjacentHTML('beforebegin',
              line(note('收盘复盘已更新，保留正在核对的版本。'),btn('new58','查看最新版本')));
          }
          return;
        }
        clearTimeout(s.refresh);
        const refresh=async()=>{
          if(!root()||s!==page.state()||s.panel64)return;
          if(s.busy){s.refresh=setTimeout(refresh,100);return;}
          const seq=s.seq;
          try{
            const d=await api().call('review50',msg.workChanged50==='close50'?{}:{day:s.data.report?.day,revision:s.data.report?.revision});
            if(s.seq!==seq||s.busy||!root()||s!==page.state())return;
            if(msg.workChanged50==='close50'){s.recalc65=false;s.newer58=false;}
            s.data=d;s.actionNote=msg.reviewNote50||s.actionNote;
            if(isIdeas)RadarUI.IdeaTape50.select(s);
            preserve(root,draw);
          }catch(err){if(current(s)&&s.seq===seq)api().toast(err.message);}
        };
        s.refresh=setTimeout(refresh,95);
      }
    });
    RadarUI.events.onPage(key, 'toggle',ev=>{
      const el=ev.target,id=el.dataset?.more65;
      if(isIdeas&&el.matches?.('.options64,.costs64')&&page.root()?.contains(el)){
        const p=page.state()?.panel64;
        if(p)p[el.matches('.options64')?'openOptions':'openFees']=el.open;
        return;
      }
      if(!id||!page.root()?.contains(el))return;
      const s=page.state(),target=el.querySelector(':scope > div');
      const changed=!!s.open65[id]!==el.open;
      s.open65[id]=el.open;
      if(el.open&&!target.childElementCount)target.innerHTML=s.readers65[id]();
      if(!isIdeas&&changed){
        const visible=Object.keys(s.open65).filter(k=>s.open65[k]);
        const ticket=s.save65=(s.save65||0)+1;
        const mode=api().state().mode;
        api().call('pref35',{reviewSections65:visible}).then(prefs=>{
          if(s===page.state()&&s.save65===ticket&&api().state().mode===mode)
            api().state().preferences35.reviewSections65=prefs.reviewSections65;
        }).catch(err=>{
          if(s===page.state()&&s.save65===ticket&&api().state().mode===mode)api().toast('展开偏好未保存 · '+err.message);
        });
      }
    },true);
    if(isIdeas)RadarUI.events.onPage(key, 'input',ev=>{
      const el=ev.target,p=page.state()?.panel64;
      if(p&&page.root()?.contains(el)&&el.form?.dataset.submit==='start64'&&Object.hasOwn(p.draft,el.name)){
        p.draft[el.name]=el.value;
        p.openFees=el.form.querySelector('.costs64').open;
      }
    });
    RadarUI.events.onWindow('reviewPreferences50',()=>{
      const s=page.state();
      if(!page.root()||!s.data||s.busy)return;
      s.data.badge=api().state().workBadge50;
      preserve(page.root,page.draw);
    });
    RadarUI.events.onPage(key, 'change',ev=>{
      const t=ev.target;
      if(!page.root()?.contains(t)||!['day50','version50'].includes(t.name))return;
      const s=page.state();
      const x={day:t.name==='day50'?t.value:s.data.report.day};
      if(t.name==='version50')x.revision=Number(t.value);
      // Keep the controls paired with the visible edition until its replacement is ready.
      t.value=t.name==='day50'?s.data.report.day:String(s.data.report.revision);
      if(s.busy)return;
      s.actionNote='';
      page.work(owner=>fetchReport(owner,x));
    });
    return page;
  }
  route('review50',false);
  route('ideas50',true);
})();
