/* 收盘快照。图表、梯队和行业明细始终取自同一次本地计算。 */
(() => {
  'use strict';
  const ui=()=>RadarUI, $=id=>document.getElementById(id), root=()=>$('cycle27View');
  const esc=x=>ui().esc(x), val=x=>x??'—', fmt=(x,k=2)=>ui().fmt(x,k);
  const rate=x=>x==null?'—':fmt(x,1)+'%';
  const move=x=>`<span class="num ${x>0?'up':x<0?'dn':'dim'}">${ui().pct(x)}</span>`;
  const action=(k,t,v='',cls='link',extra='')=>`<button type="button" data-c27="${k}" data-val="${esc(v)}" class="${cls}" ${extra}>${t}</button>`;
  const heading=(ic,t,after='')=>`<div class="c27-line"><h2>${ui().icon(ic,17)}${t}</h2>${after}</div>`;
  const seg=(k,items,selected)=>`<div class="seg">${items.map(([id,t])=>action(k,t,id,id===selected?'on':'',`aria-pressed="${id===selected}"`)).join('')}</div>`;
  const board=(n,floor)=>n?(floor?'≥':'')+(n===1&&!floor?'首板':n+' 板'):'—';
  const phase=d=>d.phase?d.phase+'期':'待判断';
  const phases=['冰点','修复','启动','加速','高潮','分歧','退潮'];
  const colors=['#71b8ff','#61d5dd','#83aaff','#ffb65a','#ff7581','#d6a0ff','#67d7ac'];
  const tint=d=>colors[phases.indexOf(d.phase)]||'#90a2bb';
  const header=arr=>`<thead><tr>${arr.map(t=>`<th>${t}</th>`).join('')}</tr></thead>`;
  const table=(head,rows,empty)=>`<div class="tablewrap"><table>${header(head)}<tbody>${rows}</tbody></table></div>${rows?'':`<div class="empty">${empty}</div>`}`;
  const tabs=[['cycle','周期研判'],['ladder','涨停梯队'],['sector','板块龙头'],['history','历史明细']];
  let state;
  const resetPage=()=>{state={data:null,tab:'cycle',busy:false,error:'',progress:'',pool:'pool',tier:'',query:'',page:0,hot:false};};
  resetPage();
  function toolbar(d){
    return `<div class="c27-line">${seg('tab',tabs,state.tab)}
      <div class="c27-items">
        ${d?.available?`<label>收盘日 <input id="c27-date" type="date" aria-label="收盘日" value="${esc(d.date)}" max="${esc(d.cutoff)}" min="${esc(d.firstDate)}"></label>`:''}
        ${action('latest',ui().icon('refresh',14)+'最新收盘','','btn')}
        ${!ui().live()?action('example',d?.example?'返回示例库':'梯队教学样例','','btn'):''}
      </div></div>`;
  }
  function hero(d){
    const a=d.today;
    const meter=(t,n,detail,color)=>`<div><small>${t}</small><strong>${val(n)} <small>/ 100</small></strong>
      <div class="c27-track"><i style="width:${n||0}%;background:${color}"></i></div><small>${detail}</small></div>`;
    const sectors=d.sectors.filter(r=>r.streak).slice(0,3).map(r=>r.sector);
    return `<section class="panel c27-hero">
      <div class="c27-title"><div class="c27-items"><small>情绪周期</small>${ui().tag(d.market)}</div>
        <strong style="color:${tint(a)}">${phase(a)}</strong>
        <div class="c27-phases">${phases.map((p,i)=>`<span ${p===a.phase?`style="color:${colors[i]};border-color:currentColor"`:''}>${p}</span>`).join('')}</div>
      </div>
      ${meter('短线活跃度',a.short,`涨幅 ≥ 3%　${a.strong} 只`,'#72a9ff')}
      ${meter('波段趋势强度',a.swing,`连续 20 日　${a.trendCount} 只`,'#65cfcb')}
      <div><small>市场风险</small><strong class="${d.risk==='较高'?'up':d.risk==='中等'?'gold':''}">${esc(d.risk)}</strong><p>${esc(d.riskText)}</p></div>
      <div class="c27-line c27-wide"><div class="c27-items"><small>强势板块</small>
        ${sectors.length?action('tab',esc(sectors.join('　'))+ui().icon('right',13),'sector'):'暂无符合条件的行业'}</div>
        <small>上涨 <b class="up">${a.up}</b>　下跌 <b class="dn">${a.down}</b>　等权涨跌　${move(a.change)}</small></div>
    </section>`;
  }
  function pointText(d){
    return `${d.date}　<b style="color:${tint(d)}">${phase(d)}</b>　情绪 ${val(d.score)}　短线 ${val(d.short)}　波段 ${val(d.swing)}`;
  }
  function trend(d){
    const rows=d.history, x=i=>20+i*30, y=n=>114-n;
    const trace=(key,color,dash)=>`<path stroke="${color}" fill="none" stroke-width="${dash?1.5:2.35}" ${dash?'stroke-dasharray="5 4"':''} vector-effect="non-scaling-stroke" d="${rows.map((a,i)=>a[key]==null?'':(rows[i-1]?.[key]!=null?'L':'M')+x(i)+' '+y(a[key])).join(' ')}"/>`;
    const path=rows.map((a,i)=>a.score==null?'':`<circle cx="${x(i)}" cy="${y(a.score)}" r="4" stroke="#122037" stroke-width="1.3" fill="${tint(a)}"/>`).join('');
    return `<section class="panel c27-pad">
      ${heading('activity','近 20 日周期',`<small><i class="c27-key"></i> 情绪分　<i class="c27-key swing"></i> 波段强度</small>`)}
      <div id="c27-point">${pointText(d.today)}</div>
      <div class="c27-chart">
        <svg viewBox="0 0 610 126" preserveAspectRatio="none" aria-hidden="true">
          ${[0,25,50,75,100].map(n=>`<path d="M0 ${y(n)}H610" stroke="${n===50?'#415674':'#243450'}" stroke-dasharray="4 5"/>`).join('')}
          ${trace('swing','#56c5ba',true)}${trace('score','#7babff',false)}${path}
        </svg>
        ${[0,50,100].map(n=>`<small style="top:${y(n)/1.26}%">${n}</small>`).join('')}
        ${rows.map((a,i)=>action('day','',a.date,'c27-hit',`data-point="${i}" style="left:${(x(i)-15)/6.1}%" title="${a.date} · ${phase(a)} · 查看当日"`)).join('')}
      </div>
      <div class="c27-dates">${[0,4,9,14,19].map(i=>`<span>${rows[i].date.slice(5)}</span>`).join('')}</div>
      <div class="c27-line"><small>点击图中日期回看 · 缺失日留空</small>${action('tab','逐日明细 '+ui().icon('right',13),'history')}</div>
    </section>`;
  }
  function decision(d){
    const a=d.today,prev=d.previous;
    return `<section class="panel c27-pad c27-decision">
      ${heading('spark','判定依据',`<small>情绪分　${val(prev.score)} → <b>${val(a.score)}</b></small>`)}
      <p>${esc(a.reason)}</p>
      <div class="c27-parts">${a.parts.map(p=>`<div><small>${esc(p.name)}</small><b>${fmt(p.value,1)}</b></div>`).join('')}</div>
      <h3>当前适配度较高的策略</h3>
      ${d.strategies.map(s=>`<div class="c27-fit">${ui().tag(s.name)}<small>${esc(s.reason)}</small></div>`).join('')||'<small>当前没有匹配的策略，等待风险或样本条件改善。</small>'}
    </section>`;
  }
  function stats(d){
    const a=d.today,b=d.yesterday;
    const list=[
      ['涨停 / 跌停',val(a.limitUp)+' / '+val(a.limitDown),'样本内估算'],
      ['首板 / 连板',val(a.first)+' / '+val(a.consecutive),a.uncertain?'待辨首板 '+a.uncertain+' 只':a.limitUp?'已核对昨日':'连续收盘口径'],
      ['最高板',a.height==null?'—':(a.heightFloor?'≥':'')+a.height+' 板',a.heightFloor?'高度为下限':'连板高度'],
      ['炸板率',rate(a.breakRate),`${val(a.broken)} 炸板 / ${val(a.touched)} 触板`],
      ['晋级率',rate(b.promotionRate),`${b.promoted} 晋级 / ${b.paired} 可比`],
      ['断板率',rate(b.failureRate),`${b.failed} 断板 / ${b.paired} 可比`],
      ['昨板今均涨跌',move(b.average),`可比 ${b.paired} / 昨板 ${val(b.total)}`]];
    return `<section class="panel c27-pad">
      ${heading('flame','涨停表现',state.tab==='cycle'?action('tab','查看梯队 '+ui().icon('right',13),'ladder'):`<small>${b.paired?'昨日涨停股今日上涨占比 '+rate(b.upRate):'没有可比的昨日涨停股'}　·　未配对不计入断板</small>`)}
      <div class="c27-stats">${list.map(([k,v,t])=>`<div><small>${k}</small><strong>${v}</strong><small>${t}</small></div>`).join('')}</div></section>`;
  }
  function tiers(d){
    const max=Math.max(1,...d.ladder.map(t=>t.count));
    const lines=d.ladder.map(t=>{
      const key=t.height+'-'+Number(t.floor);
      const names=d.pool.filter(r=>r.streak===t.height&&r.floor===t.floor).slice(0,2).map(r=>r.name);
      return action('tier',`<b>${board(t.height,t.floor)}</b><div class="c27-track"><i style="width:${100*t.count/max}%"></i></div>
        <b>${t.count} 只</b><small>${esc(names.join('、'))}</small>`,key,'c27-tier'+(state.tier===key?' active':''));
    });
    const m=d.times;
    return `<div class="c27-split"><section class="panel c27-pad">
      ${heading('up','连板梯队',state.tier?action('tier','清除筛选'):'<small>点击筛选下方股票</small>')}
      <div class="c27-tiers">${lines.join('')||`<div class="empty">${d.today.count?'当日样本没有收盘涨停股。':'缺少有效日线，无法判断涨停。'}</div>`}</div>
      </section><section class="panel c27-pad">
      ${heading('clock','涨停时间分布',`<small>最早观测 ${m.observed} / ${m.total} 只</small>`)}
      <div class="c27-times">${['09:31–10:00','10:01–11:30','13:01–14:00','14:01–15:00'].map((t,i)=>`<div><b>${m.observed?m.bins[i]:'—'}</b><div class="c27-track"><i style="width:${m.observed?100*m.bins[i]/m.observed:0}%"></i></div><small>${t}</small></div>`).join('')}</div>
      <small>仅统计涨停池。完整分时 ${m.complete} 只，片段 ${m.observed-m.complete} 只，未观测 ${m.total-m.observed} 只。分钟截止时间可能晚于首次触板，缺失时不从日线推算。</small>
    </section></div>`;
  }
  function poolRows(d){
    const selected=state.pool==='yesterdayPool',q=state.query.trim().toLowerCase();
    const rows=d[state.pool].filter(r=>(!state.tier||state.tier===r.streak+'-'+Number(r.floor))&&(!q||[r.code,r.name,r.sector].some(v=>v.toLowerCase().includes(q))));
    const pages=Math.max(1,Math.ceil(rows.length/20));
    const body=rows.slice(state.page*20,state.page*20+20).map(r=>`<tr>
      <td><b>${esc(r.name)}</b> <small>${r.name===r.code?'':r.code}</small></td>
      <td>${esc(r.sector||'—')}</td><td>${fmt(r.close)}</td><td>${move(r.change)}</td>
      <td>${selected?board(r.priorHeight,r.priorFloor):fmt(r.upper)}</td>
      <td>${r.streak?board(r.streak,r.floor):r.broken?'炸板':'断板'}</td>
      <td>${selected?r.streak?'晋级':'断板':r.firstTouch?esc(r.firstTouch)+' <small>'+(r.complete?'完整':r.minutes+' 分钟片段')+'</small>':'<small>未观测</small>'}</td>
      <td>${r.locked?ui().tag('一字板','wait'):r.streak>=3?ui().tag('高位','wait'):r.broken?'冲高回落':r.down?'跌停':'—'}</td></tr>`).join('');
    return table(['股票','行业','收盘','涨跌幅',selected?'昨日高度':'涨停价','今日表现',selected?'结果':'最早观测','风险'],body,'本日没有符合当前范围的记录。')+
      `<div class="c27-line c27-foot"><small>${rows.length} 只　·　第 ${state.page+1} / ${pages} 页</small><div class="c27-items">${action('page','上一页',-1,'btn',state.page?'':'disabled')}${action('page','下一页',1,'btn',state.page+1<pages?'':'disabled')}</div></div>`;
  }
  function pools(d){
    const picks=[['pool','涨停池'],['brokenPool','炸板池'],['yesterdayPool','昨日涨停表现']];
    const steps=state.pool==='yesterdayPool'&&d.steps.length?table(
      ['昨日梯队','昨日涨停','今日可比','晋级','断板','晋级率'],
      d.steps.map(t=>`<tr><td>${board(t.height,t.floor)}</td><td>${t.total}</td><td>${t.paired}</td>
        <td>${t.promoted}</td><td>${t.failed}</td><td>${rate(t.rate)}</td></tr>`).join('')):'';
    return `<section class="panel" id="c27-pool">
      <div class="c27-line c27-pad"><div class="c27-items">${seg('pool',picks.map(([k,v])=>[k,v+' '+d[k].length]),state.pool)}
        ${state.tier?action('tier',board(+state.tier.split('-')[0],state.tier.endsWith('-1'))+' ×'):''}</div>
        <input type="search" aria-label="搜索涨停股" id="c27-search" value="${esc(state.query)}" placeholder="代码、名称或行业"></div>
      ${steps}<div id="c27-rows">${poolRows(d)}</div></section>`;
  }
  function member(r){
    if(!r)return '<span class="dim">—</span>';
    return `<b>${esc(r.name)}</b>　${move(r.change)}<br><small>${r.name===r.code?'':r.code+' · '}此前 5 日 ${ui().pct(r.prior5)}</small>`;
  }
  function sectors(d,compact=false){
    const items=compact?d.sectors.filter(g=>g.streak).slice(0,3):d.sectors.filter(g=>!state.hot||g.streak);
    const rows=items.map(g=>`<tr><td><b>${esc(g.sector)}</b><br><small>${g.count} 只 · 涨停 ${g.limitUp}</small></td>
      <td>${move(g.change)}</td>
      <td><div class="c27-days">${g.days.map((a,i)=>`<i title="${d.history[i+15].date} · ${a?ui().pct(a.change)+(a.hot?' 热点':''):'缺失'}" class="${!a?'missing':a.hot?'hot':''}"></i>`).join('')}</div><small>热点 ${g.hotDays} / ${g.available} 日</small></td>
      <td>${g.streak?ui().tag((g.streak===5?'≥ ':'')+g.streak+' 天','wait'):'—'}</td>
      <td>${member(g.leader)}</td><td>${member(g.catchUp)}</td></tr>`).join('');
    return `<section class="panel"><div class="c27-pad c27-line">${heading('grid',compact?'强势行业':'热点持续性')}
      ${compact?action('tab','全部行业 '+ui().icon('right',13),'sector'):`<div class="c27-items"><small>有效行业覆盖 ${d.sectorCount} / ${d.today.count} 只</small>${seg('hot',[['all','全部行业'],['hot','只看热点']],state.hot?'hot':'all')}</div>`}</div>
      ${table(['行业样本','等权涨跌','近 5 日热点','连续热度','板块龙头','补涨观察'],rows,'没有满足条件的行业，每个行业至少需要 2 只有效股票。')}
      <div class="c27-foot"><small>从左至右为近 5 个交易日，橙色表示热点，空框表示缺失。当天涨幅为等权平均。龙头按连板与涨幅排序，补涨要求此前 5 日涨幅落后、当日涨幅达到 2% 且不低于行业均值。均剔除一字涨停。</small></div></section>`;
  }
  function history(d){
    const rows=[...d.history].reverse().map(a=>`<tr><td>${action('day',a.date,a.date)}</td><td style="color:${tint(a)}">${phase(a)}</td>
      <td>${val(a.score)}</td><td>${val(a.short)}</td><td>${val(a.swing)}</td><td>${val(a.limitUp)} / ${val(a.limitDown)}</td>
      <td>${a.heightFloor?'≥':''}${val(a.height)}</td><td>${rate(a.breakRate)}</td><td>${move(a.yesterdayAverage)}</td><td>${a.count} / ${a.total}</td></tr>`).join('');
    return `<section class="panel"><div class="c27-pad">${heading('clock','20 个交易日', '<small>点击日期查看当日收盘快照</small>')}</div>
      ${table(['收盘日','周期','情绪分','短线','波段','涨停 / 跌停','高度','炸板率','昨板涨跌','覆盖'],rows)}</section>`;
  }
  function notes(d){
    return `<details class="panel c27-pad"><summary>统计口径与风险　·　当前黑名单 ${d.blocked} 只已排除</summary>
      <p>样本为本地沪深 A 股。收盘日及前一交易日须有连续有效未复权日线，剔除可识别的停牌、风险警示、新股、除权和价格异常。普通主板按 10%，创业板和科创板按 20% 估算，无法还原全部历史特殊规则和成分变化。</p>
      <p>情绪分按涨跌广度、涨幅强度、涨停在涨跌停中的占比、封板率和昨板强度加权，权重为 50、30、10、5、5，缺项按剩余权重计算。短线活跃度按情绪分、涨幅达 3% 的股票占比和涨停占比加权 60%、25%、15%，后两项占比达到 20%、5% 时各自满分。</p>
      <p>波段趋势强度取以下两个占比的平均值，即收盘站上 MA20 和 MA5 高于 MA20 的股票占比。样本不足 100 只时，风险最低标为中等。相邻两日每天至少 10 只有效样本且覆盖率达 60% 才判周期。行业至少 2 只，等权涨幅达 1% 且半数以上上涨，或均涨且出现涨停，记为热点。</p>
      <p>收盘涨停计入涨停池，触及后未封板计为炸板。晋级与断板的分母为今日可核对的昨日涨停股。连板高度与一字板均按日线估算，实际成交可能受限。策略适配仅供复盘，不代表交易建议或收益预测。</p>
    </details>`;
  }
  function render(){
    const s=state,d=s.data;
    if(s.busy)return `<div class="panel empty" id="c27-progress" role="status">${esc(s.progress||'正在核对本地收盘数据…')}</div>`;
    const err=s.error?`<div class="notice" role="alert">${esc(s.error)}</div>`:'';
    if(!d)return err?toolbar(null)+err:'<div class="empty">正在读取收盘快照…</div>';
    if(!d.available)return toolbar(d)+err+`<div class="panel empty">${esc(d.reason)}${ui().btn('nav','前往数据中心','link','database','center17')}</div>`;
    const a=d.today;
    const source=d.example?'独立教学样例 · 全部虚构':ui().live()?'联网库 · 本地快照':'示例库';
    const bar=`<div class="c27-line c27-source"><div class="c27-items">${ui().tag(source,d.example?'wait':'')}
      <small>${esc(d.date)}　收盘有效 ${a.count} / ${a.total} 只 · ${rate(a.coverage)}　仅反映本地样本</small></div>
      <small>价格限制为估算 · 仅供复盘</small></div>`;
    const alerts=d.warnings.length?`<div class="c27-warn">${d.warnings.map(esc).join(' ')}</div>`:'';
    const content=s.tab==='history'?history(d):s.tab==='sector'?sectors(d):
      s.tab==='ladder'?stats(d)+tiers(d)+pools(d):hero(d)+`<div class="c27-split">${trend(d)}${decision(d)}</div>`+stats(d)+sectors(d,true);
    return toolbar(d)+err+bar+alerts+content+notes(d);
  }
  function draw(top=false){
    if(!root())return;
    root().innerHTML=render();
    if(top)$('main').scrollTop=0;
  }
  const resetFilter=()=>Object.assign(state,{pool:'pool',tier:'',query:'',page:0});
  async function load(params={}){
    const s=state;
    if(s.busy)return;
    Object.assign(s,{busy:true,error:'',progress:''});
    draw(true);
    try{
      await ui().call('cycle27',{date:params.date||'',example:params.example===true});
    }catch(e){
      if(s!==state)return;
      s.error=e.message;s.busy=false;draw();
    }
  }
  const pageHtml=()=>`<div id="cycle27View">${render()}</div>`;
  const openPage=(params={})=>{
    state.tab=tabs.some(([k])=>k===params.tab)?params.tab:'cycle';
    load(params);
  };
  const onMessage=msg=>{
    if(msg.cycleProgress27){
      state.progress=msg.cycleProgress27;
      if($('c27-progress'))$('c27-progress').textContent=state.progress;
    }
    if(msg.cycleReady27||msg.cycleError27){
      state.busy=false;state.error=msg.cycleError27||'';
      if(msg.cycleReady27){state.data=msg.cycleReady27;resetFilter();state.hot=false;}
      draw(true);
    }
  };
  RadarUI.events.onPage('cycle27', 'change',e=>{
    if(e.target.id==='c27-date'&&e.target.value)load({date:e.target.value,example:state.data.example});
  });
  RadarUI.events.onPage('cycle27', 'input',e=>{
    if(e.target.id!=='c27-search')return;
    state.query=e.target.value;state.page=0;
    $('c27-rows').innerHTML=poolRows(state.data);
  });
  const inspect=e=>{
    if(e.target.classList?.contains('c27-hit'))$('c27-point').innerHTML=pointText(state.data.history[Number(e.target.dataset.point)]);
  };
  RadarUI.events.onPage('cycle27', 'mouseover',inspect);
  RadarUI.events.onPage('cycle27', 'focusin',inspect);
  RadarUI.events.onPage('cycle27', 'mouseout',e=>{
    if(e.target.classList?.contains('c27-hit')&&$('c27-point'))$('c27-point').innerHTML=pointText(state.data.today);
  });
  RadarUI.events.onPage('cycle27', 'click',e=>{
    const b=e.target.closest('#cycle27View [data-c27]');
    if(!b||state.busy)return;
    const {c27:k,val:v}=b.dataset,s=state;
    switch(k){
      case 'tab':s.tab=v;return draw(true);
      case 'example':s.tab=s.data?.example?'cycle':'ladder';return load({example:!s.data?.example});
      case 'latest':return load({example:s.data?.example});
      case 'day':s.tab='cycle';return load({date:v,example:s.data.example});
      case 'hot':s.hot=v==='hot';return draw();
      case 'pool':resetFilter();s.pool=v;return draw();
      case 'tier':{
        const key=v===s.tier?'':v;
        resetFilter();s.tier=key;draw();
        return $('c27-pool').scrollIntoView({block:'nearest'});
      }
      case 'page':s.page+=Number(v);draw();return $('c27-pool').scrollIntoView({block:'start'});
    }
  });

  RadarUI.Studio.register('cycle27', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
