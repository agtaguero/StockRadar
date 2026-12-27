/* A signal study measures close-to-close returns, never simulated fills. */
(() => {
  'use strict';
  const ui=()=>RadarUI, root=()=>document.getElementById('study22View');
  const esc=v=>ui().esc(v), icon=k=>ui().icon(k,17), num=(x,n=2)=>ui().fmt(x,n);
  const val=(x,suffix='%',n=2)=>x==null?'—':num(x,n)+suffix;
  const tone=x=>x>0?'up':x<0?'dn':'dim';
  const delta=(x,suffix='%')=>`<span class="${tone(x)} num">${x>0?'+':''}${val(x,suffix)}</span>`;
  const action=(k,label,style='btn',v='',extra='')=>
    `<button type="button" class="${style}" data-s22="${k}" data-val="${esc(v)}" ${extra}>${label}</button>`;
  const heading=(symbol,title)=>`<h2>${icon(symbol)}${title}</h2>`;
  const option=(value,title,on)=>`<option value="${esc(value)}" ${on?'selected':''}>${esc(title)}</option>`;
  const poolNames={local:'本地股票',watch:'我的自选',positions:'手动持仓',custom:'指定代码'};
  const titleOf=r=>r.logic==='all'?'全部满足':'任一满足';
  const ruleKey=r=>JSON.stringify([r.name,r.logic,r.conditions.map(c=>[c.metric,c.days,c.op,c.value])]);
  const size=15;
  let state;
  const resetPage=()=>{
    state={data:null,draft:null,report:null,view:'setup',busy:false,starting:false,stopping:false,
      progress:'',error:'',period:2,page:0,query:'',month:'',order:'new',version:0};
  };
  resetPage();
  function criterion(c,metrics){
    const m=metrics.find(i=>i.key===c.metric)||{};
    return [esc((m.label||c.metric)+(c.days?' · '+c.days+' 日':'')),esc(({'>=':'≥','<=':'≤'})[c.op]||c.op)+' '+esc(c.value)+esc(m.unit||'')];
  }
  function ruleInfo(rule,metrics){
    return rule.conditions.map((c,i)=>{
      const [label,bound]=criterion(c,metrics);
      return `<div class="s22-criterion"><i>${i+1}</i>${label}<b>${bound}</b></div>`;
    }).join('');
  }
  function menu(s){
    const choices=[...s.data.templates,...s.data.rules];
    if(!choices.some(c=>ruleKey(c)===ruleKey(s.draft.rule)))choices.unshift(s.draft.rule);
    return choices;
  }
  function toolbar(s){
    const tabs=[['setup',s.busy?'检验中':'检验设置'],['history','历史报告']];
    if(s.report)tabs.push(['report','报告 #'+s.report.id]);
    const controls=s.view==='report'?action('repeat',icon('undo')+' 沿用参数')+action('export',icon('save')+' 导出 CSV'):
      s.view==='setup'&&!s.busy?action('reset','恢复默认','link')+
      `<button type="submit" form="study22Form" class="primary" ${!s.data.last||s.starting?'disabled':''}>${icon('activity')}开始检验</button>`:'';
    return `<div class="s22-row"><div class="line">
      <div class="seg">${tabs.map(([k,t])=>action('tab',t,s.view===k?'on':'',k)).join('')}</div>
      ${ui().tag(ui().live()?'联网库':'示例数据',ui().live()?'good':'wait')}</div>
      <div class="line">${controls}</div></div>`;
  }
  function setup(s){
    const {data:d,draft:x}=s;
    if(s.busy)return `<div class="panel s22-row s22-run">${heading('clock','正在检验历史信号')}
      <span id="study22Progress">${esc(s.progress)}</span>${action('stop',s.stopping?'正在取消…':'取消检验','btn','',s.stopping?'disabled':'')}</div>`;
    const pick=menu(s), selected=pick.findIndex(r=>ruleKey(r)===ruleKey(x.rule));
    const range=(key,label)=>`<label>${label}<input name="${key}" type="date" required min="${esc(d.first)}" max="${esc(d.last)}" value="${esc(x[key])}"></label>`;
    return `<form id="study22Form" class="s22-columns s22-form">
      <section class="panel s22-pad s22-stack">
        <div class="s22-row">${heading('rules21','选择规则')}${action('edit','编辑条件 '+icon('right'),'link')}</div>
        <select name="rule" aria-label="规则">${pick.map((r,i)=>option(i,r.name+(r.id?' · 已保存':''),i===selected)).join('')}</select>
        <div><small>${x.rule.conditions.length} 项条件 · ${titleOf(x.rule)}</small>${ruleInfo(x.rule,d.metrics)}</div>
        <small>每个信号日只使用截至当日收盘时已知的价格和成交量。检验使用当前股票池，退市及成分变化会影响结果。</small>
      </section>
      <section class="panel s22-pad s22-stack">
        ${heading('database','信号区间与股票池')}
        <div class="s22-fields">${range('start','信号开始日')}${range('end','信号结束日')}</div>
        <label class="s22-field">检验范围<select name="pool">${Object.entries(poolNames).map(([k,t])=>option(k,t+(k==='custom'?'':' · '+d.poolCounts[k]+' 只'),k===x.pool)).join('')}</select></label>
        ${x.pool==='custom'?`<input name="codes" aria-label="指定代码" value="${esc(x.codes)}" required maxlength="1800" placeholder="输入六位股票代码，用逗号或空格分隔">`:''}
        <label class="s22-check"><input type="checkbox" name="dedupe" ${x.dedupe?'checked':''}>剔除同股后续 20 个交易日的重复信号</label>
        <small>${d.last?'可用收盘区间 '+esc(d.first)+' 至 '+esc(d.last)+'。最多 200 只股票、50,000 个股票交易日。':ui().btn('nav','还没有已收盘日线，前往数据中心','link','database','center17')}</small>
      </section></form>
      <section class="panel s22-pad s22-stack">${heading('study22','信号出现后，股价如何变化？')}
        <div class="s22-notes">以信号日收盘价为起点，核对 1、3、5、10、20 个交易日后的收盘价，按相同日期与沪深 300 对比。结束日只限制信号日期，后续表现会用到本地最新已收盘日线。未到期和缺失样本分开标记，均不参与涨跌统计。</div>
        <div class="s22-row"><small>按不复权价格计算，不包含税费、滑点或成交限制。</small>${ui().btn('nav','模拟成交请用策略回测','link','lab16','lab16')}</div>
      </section>`;
  }
  function history(s){
    return `<section class="panel"><div class="panelTop">${heading('archive','最近的检验')}<div class="grow"></div><small>按保存时间倒序 · 最多 25 份</small></div>
      ${s.data.runs.map(r=>`<div class="s22-history"><div><b>${esc(r.title)}</b><br><small>#${r.id}　${esc(r.created)}</small></div>
      <span>${esc(r.start)} 至 ${esc(r.end)}</span><span>${esc(r.poolName)}</span>
      <span>${r.signalCount} 条信号<br><small>${r.dedupe?'剔除重叠':'保留重叠'}</small></span>${action('open','打开报告','btn',r.id)}</div>`).join('')||
      '<div class="empty">完成一次检验后，报告会保存在当前行情库。</div>'}</section>`;
  }
  function histogram(item){
    const labels=['低于 −5%','−5% 至 0','持平','0 至 5%','高于 5%'];
    const high=Math.max(1,...item.bins);
    return `<section class="panel s22-pad s22-stack">
      <div class="s22-row">${heading('study22',item.days+' 日涨跌分布')}<small>有效 ${item.available} 条</small></div>
      <div class="s22-histogram">${item.bins.map((count,i)=>`<div class="${tone(i-2)}"><b>${count}</b><i style="height:${count/high*105}px"></i><small>${labels[i]}</small></div>`).join('')}</div>
      <div class="s22-row s22-range"><small>最低 ${delta(item.min)}</small><small>中位数 ${delta(item.median)}</small><small>最高 ${delta(item.max)}</small></div>
      </section>`;
  }
  function months(s){
    const r=s.report,selected=r.summary[s.period];
    return `<section class="panel s22-pad s22-stack">
      <div class="s22-row">${heading('clock','按信号月份')}${action('month','全部月份','link')}</div>
      <div class="s22-months"><table><thead><tr><th>月份</th><th>有效 / 信号</th><th>上涨占比</th><th>${selected.days} 日均值</th></tr></thead>
      <tbody>${r.months.map(m=>{
        const v=m.summary[s.period];
        return `<tr class="${m.month===s.month?'s22-active':''}"><td>${action('month',esc(m.month),'link',m.month)}</td><td>${v.available} / ${m.count}</td><td>${val(v.winRate,'%',1)}</td><td>${delta(v.mean)}</td></tr>`;
      }).join('')}</tbody></table></div><small>点击月份可筛选下方的信号明细。</small>
    </section>`;
  }
  function filtered(s) {
    const key=s.query.trim().toLowerCase();
    const rows=s.report.rows.map((r,i)=>({r,i,v:r.forward[s.period]}))
      .filter(({r})=>(!s.month||r.date.startsWith(s.month))&&(!key||r.code.includes(key)||r.name.toLowerCase().includes(key)));
    if(s.order!=='new'){
      const sign=s.order==='high'?-1:1;
      rows.sort((a,b)=>a.v.change==null?Number(b.v.change!=null):b.v.change==null?-1:sign*(a.v.change-b.v.change));
    }
    return rows;
  }
  const movement=v=>v.status==='ok'?delta(v.change):`<small>${v.status==='pending'?'未到期':'缺数据'}</small>`;
  function entries(s){
    const rows=filtered(s), n=s.report.summary[s.period].days, pages=Math.max(1,Math.ceil(rows.length/size));
    s.page=Math.min(s.page,pages-1);
    return `<div class="s22-table"><table><thead><tr>
        <th>股票</th><th>信号日</th><th>收盘价</th><th>第 ${n} 日</th><th>涨跌幅</th><th>沪深 300</th><th>超额（百分点）</th><th>条件</th>
      </tr></thead><tbody>${rows.slice(s.page*size,(s.page+1)*size).map(({r,i,v})=>`<tr>
        <td><b>${esc(r.name)}</b> <small>${esc(r.code)}</small></td><td>${esc(r.date)}</td><td>${num(r.close)}</td>
        <td>${esc(v.date)}</td><td>${movement(v)}</td><td>${delta(v.benchmark)}</td><td>${delta(v.excess,'')}</td>
        <td>${action('detail','展开','link',i,'aria-expanded="false"')}</td></tr>`).join('')}</tbody></table></div>
      ${!rows.length?'<div class="empty">本次筛选没有匹配的信号。</div>':''}
      <div class="s22-row s22-bottom"><small>共 ${rows.length} 条 · 第 ${s.page+1} / ${pages} 页</small><div class="line">
        ${action('page','上一页','btn',s.page-1,s.page?'':'disabled')}${action('page','下一页','btn',s.page+1,s.page+1<pages?'':'disabled')}
      </div></div>`;
  }
  function details(s,button,i){
    const tr=button.closest('tr'), open=button.getAttribute('aria-expanded')==='true';
    button.setAttribute('aria-expanded',String(!open));button.textContent=open?'展开':'收起';
    if(open){tr.nextElementSibling.remove();return;}
    const row=s.report.rows[i];
    tr.insertAdjacentHTML('afterend',`<tr class="s22-detail"><td colspan="8">${esc(row.reason)}
      <div class="line">${row.forward.map(v=>`<div title="${esc(v.date)} · 收盘 ${num(v.close)}">${v.days} 日　${movement(v)}</div>`).join('')}
        <div class="grow"></div>${action('day','核对当天选股','link',i)}
      </div></td></tr>`);
  }
  function output(s){
    const r=s.report,a=r.summary[s.period],d=r.info,p=r.params;
    const stats=[
      ['入选信号',d.signalCount+' 条',d.signalDays+' 个信号日'],
      ['第 '+a.days+' 日有效',a.available+' 条','未到期 '+a.pending+' · 缺失 '+a.missing],
      ['上涨占比',val(a.winRate,'%',1),'收盘高于信号日'],
      ['平均涨跌',delta(a.mean),'中位数 '+val(a.median)],
      ['平均超额（百分点）',delta(a.excess,''),'沪深 300 · '+a.paired+' 组']
    ];
    return `<section class="panel s22-intro"><div class="s22-row">
        <span class="s22-caption">${esc(r.title)}　${ui().tag(titleOf(p.rule))}</span>
        <small>${esc(p.start)} 至 ${esc(p.end)}　·　${esc(p.poolName)} ${d.symbolCount} 只　·　${p.dedupe?'已剔除重叠':'未剔除重叠'}</small></div>
      <div class="s22-metrics">${stats.map(([k,v,t])=>`<div><small>${k}</small><strong>${v}</strong><small>${t}</small></div>`).join('')}</div>
      <div class="s22-horizons">${r.summary.map((v,i)=>action('period',`<small>${v.days} 日均值</small><b>${delta(v.mean)}</b>`,s.period===i?'on':'',i,`aria-pressed="${s.period===i}"`)).join('')}</div>
      <div class="s22-row"><small>${d.rawCount} 次触发 · 剔除 ${d.skipped} 次 · 无法判断 ${d.missing} 个股票交易日</small>
        <small>${a.available<20?ui().tag('有效样本不足 20 条','wait'):''}　截至 ${esc(d.asOf)}　·　收盘涨跌，未模拟成交</small></div>
    </section>
    <div class="s22-columns">${histogram(a)}${months(s)}</div>
    <section class="panel" id="s22-signals">
      <div class="s22-row s22-pad">${heading('market','信号明细')}
        <div class="s22-filter">${s.month?action('month',esc(s.month)+' ×','link'):''}
          <input type="search" value="${esc(s.query)}" id="s22-query" placeholder="查找代码或名称" aria-label="查找信号">
          <select id="s22-order" aria-label="排序方式">${[['new','最新在前'],['high','涨幅优先'],['low','跌幅优先']].map(([k,t])=>option(k,t,k===s.order)).join('')}</select>
        </div></div>
      <div id="s22-rows">${entries(s)}</div>
    </section>
    <details class="panel s22-pad s22-notes"><summary>检验口径与规则快照 · ${d.dayCount} 个交易日 · ${esc(r.created)}</summary>
      ${ruleInfo(p.rule,r.metrics||s.data.metrics)}${d.warnings.map(w=>`<p>${esc(w)}</p>`).join('')}
      <p>平均超额是每条有效信号与同期沪深 300 涨跌幅之差的算术平均。报告导出包含全部信号，页面明细的筛选和排序不改变统计结果。</p>
    </details>`;
  }
  function markup(){
    const s=state;
    const warning=s.error?`<div class="notice s22-error" role="alert">${esc(s.error)}</div>`:'';
    if(!s.data)return warning||'<div class="empty">正在读取本地规则…</div>';
    return toolbar(s)+warning+(s.view==='history'?history(s):s.view==='report'?output(s):setup(s));
  }
  function draw(top=false){
    const view=root();if(!view)return;
    view.innerHTML=markup();
    if(top)document.getElementById('main').scrollTop=0;
  }
  function problem(s,e){
    if(state!==s)return;
    s.error=e.message||String(e);draw(true);
  }
  const draft=p=>({start:p.start,end:p.end,rule:p.rule,pool:p.pool,dedupe:p.dedupe,
    codes:p.pool==='custom'?(Array.isArray(p.codes)?p.codes.join(', '):p.codes||''):''});
  async function open(s,id){
    const ticket=++s.version;
    const report=await ui().call('reportStudy22',{id});
    if(s!==state||ticket!==s.version)return;
    Object.assign(s,{report,view:'report',period:2,page:0,month:'',query:'',order:'new',error:''});
    draw(true);
  }
  async function load(s,params={}){
    const ticket=++s.version;
    const data=await ui().call('study22');
    if(s!==state||ticket!==s.version)return;
    s.data=data;s.busy=data.busy;s.progress=data.progress;
    if(!s.draft)s.draft=draft(data.defaults);
    if(params.rule){
      s.draft=draft({...data.defaults,...params});
      if(s.draft.start>s.draft.end)s.draft.start=s.draft.end;
      s.view='setup';s.error='';
    }
    if(params.id)return open(s,params.id);
    draw();
  }
  const pageHtml=()=>`<div id="study22View">${markup()}</div>`;
  const openPage=(params={})=>{
    const s=state;
    load(s,params).catch(e=>problem(s,e));
  };
  const onMessage=msg=>{
    const s=state;
    if(msg.studyProgress22){
      s.progress=msg.studyProgress22;
      const el=document.getElementById('study22Progress');
      if(el)el.textContent=s.progress;
    }
    if(msg.studyReady22){
      s.busy=s.starting=s.stopping=false;s.progress='';
      s.error=msg.studyError22||'';
      load(s,msg.studyId22?{id:msg.studyId22}:{}).catch(e=>problem(s,e));
    }
  };
  RadarUI.events.onPage('study22', 'input',e=>{
    const s=state,t=e.target;
    if(t.id==='s22-query'){
      s.page=0;s.query=t.value;
      document.getElementById('s22-rows').innerHTML=entries(s);
    }else if(t.closest('#study22Form')&&['start','end','codes'].includes(t.name))s.draft[t.name]=t.value;
  });
  RadarUI.events.onPage('study22', 'change',e=>{
    const t=e.target,s=state;
    if(t.id==='s22-order'){
      s.page=0;s.order=t.value;document.getElementById('s22-rows').innerHTML=entries(s);
    }else if(t.closest('#study22Form')){
      if(t.name==='rule')s.draft.rule=menu(s)[Number(t.value)];
      else if(t.name==='dedupe')s.draft.dedupe=t.checked;
      else s.draft[t.name]=t.value;
      if(['pool','rule'].includes(t.name))draw();
    }
  });
  RadarUI.events.onPage('study22', 'submit',async e=>{
    if(e.target.id!=='study22Form')return;
    e.preventDefault();
    const s=state;
    if(s.busy||s.starting)return;
    s.error='';s.starting=true;s.busy=true;draw();
    try{await ui().call('runStudy22',draft(s.draft));}
    catch(err){s.busy=false;problem(s,err);}
    finally{s.starting=false;}
  });
  RadarUI.events.onPage('study22', 'click',async e=>{
    const b=e.target.closest('#study22View [data-s22]');if(!b)return;
    const s=state,{s22:k,val:v}=b.dataset;
    s.error='';
    try{
      switch(k){
        case 'reset':s.draft=draft(s.data.defaults);return draw();
        case 'tab':s.view=v;return draw(true);
        case 'edit':return ui().navigate('rules21',s.draft);
        case 'day':{
          const {rows,params}=s.report;
          return ui().navigate('rules21',{rule:params.rule,pool:'custom',codes:params.codes,end:rows[Number(v)].date});
        }
        case 'open':return await open(s,Number(v));
        case 'repeat':s.draft=draft(s.report.params);s.view='setup';return draw(true);
        case 'export':return await ui().call('exportStudy22',{id:s.report.id});
        case 'stop':s.stopping=true;draw();return await ui().call('stopStudy22');
        case 'period':s.period=Number(v);s.page=0;return draw();
        case 'month':s.month=v;s.page=0;draw();return document.getElementById('s22-signals').scrollIntoView({block:'start'});
        case 'detail':return details(s,b,Number(v));
        case 'page':s.page=Number(v);document.getElementById('s22-rows').innerHTML=entries(s);
          return document.getElementById('s22-signals').scrollIntoView({block:'start'});
      }
    }catch(err){problem(s,err);}
  });

  RadarUI.Studio.register('study22', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
