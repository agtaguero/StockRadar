/* Strategy simulations and held-out parameter comparisons use independent books. */
(() => {
  'use strict';
  const ui=()=>RadarUI, $=id=>document.getElementById(id), root=()=>$('tester26View');
  const esc=v=>ui().esc(v), icon=n=>ui().icon(n,17), fmt=(v,n=2)=>ui().fmt(v,n);
  const pct=v=>v==null?'—':fmt(v)+'%';
  const delta=(v,suffix='%')=>v==null?'—':`<span class="${v>0?'up':v<0?'dn':'dim'}">${v>0?'+':''}${fmt(v)}${suffix}</span>`;
  const button=(key,label,cls='link',value='',disabled=false)=>
    `<button type="button" data-t26="${key}" data-val="${esc(value)}" class="${cls}" ${disabled?'disabled':''}>${label}</button>`;
  const tabs=(key,items,current)=>`<div class="seg">${Object.entries(items).map(([v,t])=>button(key,t,v===current?'on':'',v)).join('')}</div>`;
  const option=(k,t,current)=>`<option value="${esc(k)}" ${k===current?'selected':''}>${esc(t)}</option>`;
  const heading=(symbol,title)=>`<h2>${icon(symbol)}${title}</h2>`;
  const row=(a,b='')=>`<div class="t26-row">${a}${b}</div>`;
  const table=(headers,items)=>`<div class="tablewrap"><table><thead><tr>${headers.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${items.map(cells=>`<tr>${cells.map(c=>`<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  const poolNames={local:'本地股票',watch:'我的自选',positions:'手动持仓',custom:'指定代码'};
  const objectives={risk:'收益率 − 最大回撤',return:'总收益率'};
  const periods={D:'日',W:'周',M:'月'};
  const costs={commissionBps:'佣金',minCommission:'最低佣金（元）',stampBps:'卖出印花税',transferBps:'过户费',slippageBps:'单边滑点'};
  const sides={buy:'买入',sell:'卖出'};
  const perPage=12;
  let state;
  const resetPage=()=>{
    state={data:null,draft:null,report:null,view:'setup',busy:false,stopping:false,progress:'',
      version:0,error:'',segment:'run',detail:'trades',page:0,axis:0,gridMode:false};
  };
  resetPage();

  function draft(p) {
    const x=structuredClone(p);
    return {start:x.start,end:x.end,pool:x.pool,codes:Array.isArray(x.codes)?x.codes.join(', '):x.codes,
      strategy:x.strategy,capital:x.capital,maxPositions:x.maxPositions,costs:x.costs,trainPct:x.trainPct,
      objective:x.objective,grid:x.grid.map(a=>({key:a.key,text:a.values.join(', ')}))};
  }
  function choices(s){
    const all=[...s.data.templates,...s.data.strategies];
    if(!all.some(r=>JSON.stringify(r)===JSON.stringify(s.draft.strategy)))all.unshift(s.draft.strategy);
    return all;
  }
  function describe(rule,metrics){
    const describeNode=c=>{
      if(c.conditions){
        const nested=c.conditions.map(describeNode);
        return nested.length===1?nested[0]:'（'+nested.join(c.logic==='all'?' 且 ':' 或 ')+'）';
      }
      const m=metrics.find(x=>x.key===c.metric);
      return esc(`${periods[c.period]}线 ${m.label}${c.days?'('+c.days+')':''} ${c.op} ${c.value}${m.unit}${c.streak>1?' 连续 '+c.streak+periods[c.period]:''}`);
    };
    return Object.entries(sides).map(([k,t])=>`<div class="t26-rule"><b>${t}</b><div>${rule[k]?describeNode(rule[k]):'未设卖出条件'}</div></div>`).join('');
  }
  function fields(rule,metrics){
    const out=[{key:'takeProfit',label:'止盈（%）',v:rule.takeProfit},{key:'stopLoss',label:'止损（%）',v:rule.stopLoss}];
    function visit(group,path,title){
      group.conditions.forEach((node,i)=>{
        const key=path+'.'+i,caption=title+'.'+(i+1);
        if(node.conditions)return visit(node,key,caption);
        const m=metrics.find(x=>x.key===node.metric);
        const label=caption+' '+periods[node.period]+'线 '+m.label;
        out.push({key:key+'.value',label:label+' 阈值'+(m.unit?'（'+m.unit+'）':''),v:node.value});
        if(node.days)out.push({key:key+'.days',label:label+' 参数 N',v:node.days});
        out.push({key:key+'.streak',label:label+' 连续期数',v:node.streak});
      });
    }
    for(const [k,t] of Object.entries(sides))if(rule[k])visit(rule[k],k,t);
    return out;
  }
  function addAxis(s){
    const x=s.draft;
    const a=fields(x.strategy,s.data.metrics).find(f=>!x.grid.some(g=>g.key===f.key));
    const text=a.key==='takeProfit'?'5, 10, 15':a.key==='stopLoss'?'3, 5, 8':String(a.v);
    x.grid.push({key:a.key,text});
  }
  const splitValues=str=>str.trim().split(/[\s,，、;；]+/).filter(Boolean);
  function gridCount(x){
    const counts=x.grid.map(a=>splitValues(a.text).length);
    const n=counts.reduce((total,count)=>total*count,1);
    if(counts.some(c=>c<2||c>10))return '每个参数需要 2 至 10 个候选值';
    return n>64?'共 '+n+' 组，超过 64 组上限':'训练 '+n+' 组，验证 1 组';
  }
  const submit=s=>`<button type="submit" class="primary" form="tester26Form" ${s.data.last?'':'disabled'}>${icon('activity')}${s.gridMode?'开始优化与验证':'开始回测'}</button>`;
  function grid(s){
    const x=s.draft, params=fields(x.strategy,s.data.metrics);
    return `<section class="panel t26-card">
      ${row(heading('validation20','参数网格与样本外验证'),button('add',icon('add')+'添加参数','btn','',x.grid.length>=3))}
      ${x.grid.map((a,i)=>`<div class="t26-axis">
        <select name="axis" data-i="${i}" aria-label="第 ${i+1} 个参数">${params.map(f=>option(f.key,f.label+' · 原值 '+f.v,a.key)).join('')}</select>
        <input name="values" data-i="${i}" aria-label="第 ${i+1} 组候选值" value="${esc(a.text)}" placeholder="候选值用逗号分隔" maxlength="180" required>
        ${button('remove','移除','link',i,x.grid.length===1)}</div>`).join('')}
      <div class="t26-fields"><label>训练段占比（%）<input type="number" name="trainPct" value="${esc(x.trainPct)}" min="50" max="90" required></label>
      <label>训练段排名依据<select name="objective">${Object.entries(objectives).map(([k,t])=>option(k,t,x.objective)).join('')}</select></label></div>
      <small>每项填 2 至 10 个不同数值，逗号分隔，合计最多 64 组。仅用前段交易日排名，第一名在剩余日期空仓起步验证。反复查看后段再调参会引入过拟合。</small>
      ${row(`<span id="t26GridCount" class="t26-picked">${gridCount(x)}</span>`,submit(s))}
    </section>`;
  }
  function toolbar(s){
    const list={setup:s.busy?'运行中':'回测设置',history:'历史报告'};
    if(s.report)list.report='报告 #'+s.report.id;
    const tag=ui().tag(ui().live()?'联网库':'示例数据',ui().live()?'good':'wait');
    const controls=s.view==='setup'&&!s.busy?button('reset','恢复默认'):
      s.view==='report'?button('repeat',icon('undo')+'沿用参数','btn')+button('apply','带入策略工坊 '+icon('right'),'btn'):'';
    return row(`<div class="line">${tabs('view',list,s.view)}${tag}</div>` ,`<div class="line">${controls}</div>`);
  }
  function setup(s){
    if(s.busy)return `<section class="panel t26-card">${row(heading('clock','回测进行中'),button('stop',s.stopping?'正在取消…':'取消任务','btn','',s.stopping))}<span id="t26Progress">${esc(s.progress)}</span></section>`;
    const x=s.draft,d=s.data,menu=choices(s),r=x.strategy;
    s.menu=menu;
    const date=(k,t)=>`<label>${t}<input type="date" name="${k}" value="${esc(x[k])}" min="${esc(d.first)}" max="${esc(d.last)}" required></label>`;
    const input=(k,t,v,min,max,step='any')=>`<label>${t}<input type="number" name="${k}" value="${esc(v)}" min="${min}" max="${max}" step="${step}" required></label>`;
    const selected=menu.findIndex(c=>JSON.stringify(c)===JSON.stringify(r));
    return `<form id="tester26Form">
      <div class="t26-cols">
        <section class="panel t26-card">
          ${row(RadarUI.Forms62.heading(1),button('edit','编辑买卖条件 '+icon('right')))}
          <select name="strategy" aria-label="策略">${menu.map((c,i)=>option(i,c.name+(c.id?' · 已保存':''),selected)).join('')}</select>
          ${describe(r,d.metrics)}
          ${RadarUI.Forms62.fold('exit26','调整止盈止损',`<div class="t26-fields">${input('takeProfit','止盈（%）',r.takeProfit,0,1000)}${input('stopLoss','止损（%）',r.stopLoss,0,100)}</div>
          <small>按买入成交价计算，填 0 关闭。仅收盘确认，次日开盘尝试卖出。未触发卖出的持仓按期末市值计入收益。</small>`,RadarUI.Forms62.exits(r))}
        </section>
        <section class="panel t26-card">
          ${RadarUI.Forms62.heading(2)}
          <div class="t26-fields">${date('start','开始日期')}${date('end','结束日期')}</div>
          <label>股票池<select name="pool">${Object.entries(poolNames).map(([key,t])=>option(key,t+(key==='custom'?'':' · '+d.poolCounts[key]+' 只'),x.pool)).join('')}</select></label>
          ${x.pool==='custom'?`<input name="codes" value="${esc(x.codes)}" required maxlength="1800" aria-label="指定代码" placeholder="六位代码，逗号或空格分隔">`:''}
          <div class="t26-fields">${input('capital','初始资金（元）',x.capital,1,1e9,'.01')}${input('maxPositions','最多持仓（只）',x.maxPositions,1,50,1)}</div>
          <small>${d.last?'可用日线 '+esc(d.first)+' 至 '+esc(d.last)+'。最多 200 只、650 个交易日。按持仓上限等额分配，同日信号按代码升序买入。':button('data','还没有已确认日线，前往数据中心')}</small>
        </section>
      </div>
      <section class="panel t26-card">
        ${RadarUI.Forms62.fold('fees26','高级 · 费用与滑点',`<div class="t26-costs">${Object.entries(costs).map(([k,t])=>input(k,t,x.costs[k],0,k==='minCommission'?1e6:10000)).join('')}</div>
        <small>费率及滑点按基点填写，1 基点 = 0.01%。收盘产生信号，下个交易日开盘按 T+1 撮合，涨停不买、跌停不卖。未成交的卖单逐日重试。</small>`,RadarUI.Forms62.fees(x.costs))}
        ${row(RadarUI.Forms62.heading(3),tabs('mode',{single:'单次回测',grid:'参数优化'},s.gridMode?'grid':'single')+(s.gridMode?'':submit(s)))}
      </section>${s.gridMode?grid(s):''}</form>`;
  }
  function history(s){
    const items=s.data.runs.map(r=>[`<b>${esc(r.title)}</b><br><small>#${r.id} · ${esc(r.created)}</small>`,esc(r.start)+' 至 '+esc(r.end),esc(r.poolName),r.count>1?r.count+' 组 · 样本外':'单次回测',delta(r.totalReturn),button('open','查看报告','btn',r.id)]);
    return `<section class="panel"><div class="panelTop">${heading('archive','历史回测')}<small>当前行情库最近 25 份</small></div>${items.length?table(['策略','日期范围','股票池','口径','收益率',''],items):'<div class="empty">完成一次回测后，报告将保存在当前行情库。</div>'}</section>`;
  }
  function readout(pt){
    return `<b>${esc(pt.date)}</b>　<span>策略 ${delta(pt.returnPct)}</span>　沪深 300 ${delta(pt.benchmarkPct)}　回撤 ${pct(pt.drawdown)}　资产 ${fmt(pt.equity)} 元　持仓 ${pt.positions} 只`;
  }
  function chart(run){
    const points=run.curve;
    const values=points.flatMap(p=>[p.returnPct,p.benchmarkPct]).filter(v=>v!=null);
    const hi=Math.max(.1,...values),lo=Math.min(-.1,...values);
    const x=i=>i*1000/(points.length-1), y=v=>8+172*(hi-v)/(hi-lo);
    const path=key=>points.map((p,i)=>p[key]==null?'':((!i||points[i-1][key]==null?'M':'L')+x(i).toFixed(2)+' '+y(p[key]).toFixed(2))).join(' ');
    const line=(key,color,width)=>`<path d="${path(key)}" fill="none" stroke="${color}" stroke-width="${width}" vector-effect="non-scaling-stroke"/>`;
    const labels=[hi,(hi+lo)/2,lo];
    return `<section class="panel t26-card">
      ${row(heading('activity','累计收益曲线'),'<small><i class="t26-blue"></i>策略　<i class="t26-gold"></i>沪深 300</small>')}
      <div class="t26-chart">
        <div>${labels.map(v=>`<small>${pct(v)}</small>`).join('')}</div>
        <svg id="t26Chart" role="img" aria-label="策略与沪深 300 累计收益曲线" viewBox="0 0 1000 188" preserveAspectRatio="none">
          <defs><linearGradient id="t26Shade" x2="0" y2="1"><stop stop-color="#428cff" stop-opacity=".27"/><stop offset="1" stop-color="#428cff" stop-opacity="0"/></linearGradient></defs>
          ${labels.map(v=>`<path d="M0 ${y(v)}H1000" stroke="#283951"/>`).join('')}
          <path d="M0 ${y(0)}H1000" stroke="#526782" stroke-dasharray="4 5"/>
          <path d="${path('returnPct')} L1000 188 H0 Z" fill="url(#t26Shade)"/>
          ${line('benchmarkPct','#e8b767',1.5)}${line('returnPct','#5b9eff',2)}
          <path id="t26Cursor" stroke="#a1b9d0" stroke-dasharray="3 3" fill="none"/>
        </svg>
        <div class="t26-row"><small>${esc(run.start)}</small><small>${points.length} 个交易日</small><small>${esc(run.end)}</small></div>
      </div>
      <div id="t26Readout">${readout(points.at(-1))}</div>
    </section>`;
  }
  function details(s,run){
    const options={trades:'平仓 '+run.trades.length,positions:'期末持仓 '+run.positions.length,orders:'委托 '+run.orders.length,rejected:'拒单 '+run.metrics.rejected};
    const items=s.detail==='rejected'?run.orders.filter(o=>!o.ok):run[s.detail];
    const pages=Math.max(1,Math.ceil(items.length/perPage));
    const headers={
      trades:['股票','买入日','卖出日','股数','买价 / 卖价','卖出原因','费用','净盈亏','收益率'],
      positions:['股票','买入日','股数','买入价','估值日','收盘价','待卖原因','浮动盈亏'],
      orders:['股票','信号日','委托日','方向','成交价','股数','费用','滑点成本','原因']
    };
    const rows=items.slice().reverse().slice(s.page*perPage,(s.page+1)*perPage).map(t=>{
      const name=`<b>${esc(t.name)}</b><br><small>${esc(t.code)}</small>`;
      if(s.detail==='trades')return [name,esc(t.entryDate),esc(t.exitDate),t.qty,fmt(t.entryPrice)+' / '+fmt(t.exitPrice),esc(t.reason),fmt(t.fees),delta(t.pnl,''),delta(t.returnPct)];
      if(s.detail==='positions')return [name,esc(t.entryDate),t.qty,fmt(t.entryPrice),esc(t.priceDate),fmt(t.price),esc(t.pendingReason)||'—',delta(t.pnl,'')];
      return [name,esc(t.signalDate),esc(t.date),t.side==='buy'?'买入':'卖出',t.ok?fmt(t.price):'—',t.qty,fmt(t.fees),fmt(t.slippage),esc(t.reason)];
    });
    return `<section class="panel" id="t26Details"><div class="t26-pad">${row(heading('market','交易明细'),tabs('detail',options,s.detail))}</div>
      ${rows.length?table(headers[s.detail]||headers.orders,rows):'<div class="empty">此项没有记录。</div>'}
      ${pages>1?`<div class="t26-pad">${row(`<small>第 ${s.page+1} / ${pages} 页 · 最近在前</small>`,`<div class="line">${button('page','上一页','btn',s.page-1,!s.page)}${button('page','下一页','btn',s.page+1,s.page+1===pages)}</div>`)}</div>`:''}
    </section>`;
  }
  function gridSummary(s){
    const r=s.report,p=r.params,params=fields(p.strategy,r.metrics);
    const labels=p.grid.map(a=>params.find(f=>f.key===a.key).label);
    const a=r.sensitivity[s.axis],max=Math.max(.01,...a.series.map(v=>Math.abs(v.meanReturn)));
    const ranked=r.rows.map((v,i)=>[i===0?ui().tag('入选','good'):v.filled?i+1:'未成交',...v.values.map(esc),delta(v.totalReturn),pct(v.maxDrawdown),v.trades,pct(v.winRate),fmt(v.score)]);
    return `<section class="panel t26-card" id="t26Sensitivity">
      ${row(heading('study22','参数敏感性'),`<select aria-label="敏感性参数" id="t26Axis">${labels.map((l,i)=>option(i,l,s.axis)).join('')}</select>`)}
      <small>训练段各档平均收益相差 ${fmt(a.spread)} 个百分点。每档平均其余参数的所有组合，包含未成交组。差异较大时，结果可能依赖特定取值。</small>
      ${table(['候选值','平均收益','相对幅度','平均回撤','平均得分','成交组 / 总组'],a.series.map(v=>[esc(v.value),delta(v.meanReturn),`<div class="t26-bar"><i class="${v.meanReturn>0?'up':'dn'}" style="width:${Math.abs(v.meanReturn)/max*100}%"></i></div>`,pct(v.meanDrawdown),fmt(v.meanScore),v.active+' / '+v.count]))}
    </section>
    <section class="panel t26-card" id="t26Ranking">
      ${row(heading('grid','训练段组合排名'),`<small>${p.count} 组 · 得分 = ${objectives[p.objective]}</small>`)}
      <small>只从有成交的组中选择，得分相同沿用输入顺序。仅第一名进入样本外验证。</small>
      ${table(['排名',...labels.map(esc),'收益率','最大回撤','平仓','胜率','得分'],ranked)}
    </section>`;
  }
  function summary(s,run){
    const r=s.report,p=r.params,m=run.metrics;
    const stats=[['总收益率',delta(m.totalReturn),'期末资产 '+fmt(m.final)],['最大回撤',pct(m.maxDrawdown),'夏普 '+fmt(m.sharpe)],
      ['沪深 300',delta(m.benchmarkReturn),'超额 '+delta(m.excessReturn,' 点')],['平仓胜率',pct(m.winRate),m.trades+' 笔 · '+m.wins+' 盈 '+m.losses+' 亏'],
      ['交易费用（元）',fmt(m.fees),'滑点成本 '+fmt(m.slippage)]];
    const selected=s.segment==='training'?'训练段':r.training?'样本外':'全区间';
    const segment=(k,t)=>button('segment',`<small>${t} · ${esc(r[k].start)} 至 ${esc(r[k].end)}</small><strong>${delta(r[k].metrics.totalReturn)}</strong>`,k===s.segment?'on':'',k);
    const args=fields(p.strategy,r.metrics);
    const picked=p.grid.map((a,i)=>esc(args.find(f=>f.key===a.key).label)+' '+esc(r.rows[0].values[i])).join('　');
    return `<section class="panel t26-card t26-summary">
      ${row(heading('lab16',esc(r.title)),`<small>${esc(p.poolName)} ${p.codes.length} 只　·　初始 ${fmt(p.capital)} 元　·　最多 ${p.maxPositions} 只</small>`)}
      ${r.training?`<div class="t26-periods">${segment('training','训练段')+segment('run','样本外验证')}</div>
        ${row(`<span class="t26-picked">入选参数　${picked}</span>`,button('grid','查看排名与敏感性 '+icon('down')))}`:''}
      <div class="t26-stats">${stats.map(([t,v,l])=>`<div><small>${t}</small><strong>${v}</strong><small>${l}</small></div>`).join('')}</div>
      <small>${selected} · ${esc(run.start)} 至 ${esc(run.end)}　买入信号 ${run.signals} 次 · 成交 ${m.filled} 笔 · 拒单 ${m.rejected} 笔 · 跳过 ${m.skipped} 次</small>
      ${r.training?'<small class="t26-warning">两段均从空仓开始，时长可能不同。仅用训练段选参，反复据验证结果调参会导致过拟合。</small>':''}
      ${!m.filled?'<small class="t26-warning">此段没有成交。请核对日线覆盖、信号、预算与拒单原因。</small>':m.trades<20?'<small class="t26-warning">此段平仓不足 20 笔，胜率可能不稳定。</small>':''}
    </section>`;
  }
  function report(s){
    const r=s.report,run=r[s.segment],p=r.params;
    return summary(s,run)+chart(run)+details(s,run)+(r.training?gridSummary(s):'')+
      `<section class="panel t26-card t26-notes">${heading('archive','回测口径与策略快照')}
        ${describe(r.selected,r.metrics)}
        <div>止盈 ${r.selected.takeProfit}%　止损 ${r.selected.stopLoss}%　·　${Object.entries(costs).map(([k,t])=>t+' '+p.costs[k]+(k==='minCommission'?'':' 基点')).join('　')}</div>
        <div>已实现盈亏 ${delta(run.metrics.realizedPnl,' 元')}　浮动盈亏 ${delta(run.metrics.unrealizedPnl,' 元')}　佣金 ${fmt(run.metrics.commission)} 元　印花税 ${fmt(run.metrics.stamp)} 元　过户费 ${fmt(run.metrics.transfer)} 元</div>
        <div>股票池快照　${esc(p.codes.join('、'))}</div>
        <div>${Object.entries(run.skipped).map(([k,v])=>esc(k)+' '+v+' 次').join('　')}</div>
        ${[...r.info.warnings,...run.warnings].map(w=>`<div>${esc(w)}</div>`).join('')}
        <small>${esc(r.created)} 保存。次日开盘撮合，滑点已计入成交价。期末未强制平仓，收益含浮动盈亏。</small>
      </section>`;
  }
  function markup(){
    const s=state,error=s.error?`<div role="alert" class="notice t26-warning">${esc(s.error)}</div>`:'';
    if(!s.data)return error||'<div class="empty">正在读取策略…</div>';
    return toolbar(s)+error+(s.view==='history'?history(s):s.view==='report'?report(s):setup(s));
  }
  function draw(top=false){
    if(!root())return;
    root().innerHTML=markup();
    if(top)$('main').scrollTop=0;
  }
  function problem(s,e){
    if(s!==state)return;
    s.error=e.message||String(e);draw(true);
  }
  function selectDraft(s,p){
    s.draft=draft(p);s.view='setup';s.gridMode=!!p.grid.length;s.error='';
  }
  async function open(s,id){
    const ticket=++s.version;
    const result=await ui().call('reportTester26',{id});
    if(s!==state||s.version!==ticket)return;
    Object.assign(s,{report:result,view:'report',segment:'run',page:0,detail:'trades',axis:0,error:''});
    draw(true);
  }
  async function load(s,params={}){
    const ticket=++s.version;
    const data=await ui().call('tester26');
    if(s!==state||s.version!==ticket)return;
    s.data=data;s.busy=data.busy;s.progress=data.progress;
    if(!s.draft)selectDraft(s,data.defaults);
    const strategy=params.strategy||params.rule;
    if(strategy){
      const codes=params.codes||(params.code?[params.code]:null);
      const p={...data.defaults,...s.draft,grid:[],strategy};
      if(codes?.length){p.pool='custom';p.codes=codes;}
      selectDraft(s,p);
    }
    if(params.id)return open(s,params.id);
    draw();
  }
  const pageHtml=()=>`<div id="tester26View">${markup()}</div>`;
  const openPage=(params={})=>{
    const s=state;
    load(s,params).catch(e=>problem(s,e));
  };
  const onMessage=msg=>{
    const s=state;
    if(msg.testerProgress26){
      s.progress=msg.testerProgress26;
      if($('t26Progress'))$('t26Progress').textContent=s.progress;
    }
    if(msg.testerReady26){
      s.busy=s.stopping=false;s.progress='';s.error=msg.testerError26||'';
      load(s,msg.testerId26?{id:msg.testerId26}:{}).catch(e=>problem(s,e));
    }
  };
  RadarUI.events.onPage('tester26', 'pointermove',e=>{
    if(e.target.closest('svg')?.id!=='t26Chart')return;
    const box=$('t26Chart').getBoundingClientRect(),pts=state.report[state.segment].curve;
    const i=Math.max(0,Math.min(pts.length-1,Math.round((e.clientX-box.left)/box.width*(pts.length-1))));
    $('t26Cursor').setAttribute('d','M'+1000*i/(pts.length-1)+' 0V188');
    $('t26Readout').innerHTML=readout(pts[i]);
  });
  RadarUI.events.onPage('tester26', 'input',e=>{
    const t=e.target;
    if(!t.closest('#tester26Form')||t.tagName!=='INPUT')return;
    const x=state.draft,k=t.name,v=t.type==='number'&&t.value!==''?Number(t.value):t.value;
    if(k==='values'){
      x.grid[Number(t.dataset.i)].text=v;
      $('t26GridCount').textContent=gridCount(x);
    }
    else if(k in costs){x.costs[k]=v;RadarUI.Forms62.describe('fees26',RadarUI.Forms62.fees(x.costs));}
    else if(k==='takeProfit'||k==='stopLoss'){x.strategy[k]=v;RadarUI.Forms62.describe('exit26',RadarUI.Forms62.exits(x.strategy));}
    else x[k]=v;
  });
  RadarUI.events.onPage('tester26', 'change',e=>{
    const t=e.target,s=state,x=s.draft;
    if(t.id==='t26Axis'){s.axis=Number(t.value);return draw();}
    if(!t.closest('#tester26Form')||t.tagName!=='SELECT')return;
    if(t.name==='strategy'){
      x.strategy=structuredClone(s.menu[Number(t.value)]);
      x.grid=[];if(s.gridMode)addAxis(s);
    }else if(t.name==='axis'){
      const param=fields(x.strategy,s.data.metrics).find(f=>f.key===t.value);
      x.grid[Number(t.dataset.i)]={key:param.key,text:String(param.v)};
    }else x[t.name]=t.value;
    draw();
  });
  RadarUI.events.onPage('tester26', 'submit',async e=>{
    if(e.target.id!=='tester26Form')return;
    e.preventDefault();
    const s=state;
    if(s.busy)return;
    const x=structuredClone(s.draft);
    x.grid=s.gridMode?x.grid.map(a=>({key:a.key,values:splitValues(a.text).map(Number)})):[];
    s.error='';s.busy=true;s.progress='正在准备行情…';draw(true);
    try{await ui().call('runTester26',x);}
    catch(err){s.busy=false;problem(s,err);}
  });
  RadarUI.events.onPage('tester26', 'click',async e=>{
    const b=e.target.closest('#tester26View [data-t26]');if(!b)return;
    const {t26:k,val:v}=b.dataset,s=state;
    s.error='';
    try{
      switch(k){
        case 'reset':selectDraft(s,s.data.defaults);return draw(true);
        case 'view':s.view=v;return draw(true);
        case 'edit':return ui().navigate('formula26',{strategy:structuredClone(s.draft.strategy)});
        case 'apply':{
          const strategy=structuredClone(s.report.selected);
          delete strategy.id;
          return ui().navigate('formula26',{strategy});
        }
        case 'data':return ui().navigate('center17');
        case 'mode':s.gridMode=v==='grid';if(s.gridMode&&!s.draft.grid.length)addAxis(s);
          draw();if(s.gridMode)root().querySelector('.t26-axis')?.parentElement.scrollIntoView({block:'nearest'});return;
        case 'add':addAxis(s);draw();return $('t26GridCount').parentElement.scrollIntoView({block:'nearest'});
        case 'remove':s.draft.grid.splice(Number(v),1);return draw();
        case 'open':return await open(s,Number(v));
        case 'repeat':selectDraft(s,{...s.report.params,pool:'custom'});return draw(true);
        case 'stop':s.stopping=true;draw();return await ui().call('stopTester26');
        case 'segment':s.segment=v;s.page=0;return draw();
        case 'grid':return $('t26Sensitivity').scrollIntoView({block:'start'});
        case 'detail':case 'page':
          if(k==='detail'){s.detail=v;s.page=0;}else s.page=Number(v);
          $('t26Details').outerHTML=details(s,s.report[s.segment]);
          return $('t26Details').scrollIntoView({block:'start'});
      }
    }catch(err){s.stopping=false;problem(s,err);}
  });

  RadarUI.Studio.register('tester26', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
