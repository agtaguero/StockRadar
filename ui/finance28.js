/* Disclosed fundamentals. Navigation and code changes read cache only. */
(() => {
  'use strict';
  const ui=()=>RadarUI, root=()=>document.getElementById('finance28View');
  const $=id=>root()?.querySelector('#'+id);
  const esc=v=>ui().esc(v), fmt=(v,n=2)=>ui().fmt(v,n);
  const show=(v,u='',n=2)=>v==null?'—':fmt(v,n)+u;
  const change=(v,u='%')=>v==null?'—':(v>0?'+':'')+show(v,u);
  const action=(k,t,cls='btn',v='',disabled=false)=>
    `<button type="button" class="${cls}" data-f28="${k}" data-val="${esc(v)}" ${disabled?'disabled':''}>${t}</button>`;
  const labels={report:'财报指标',holders:'股东人数',institution:'机构持仓',forecast:'业绩预告'};
  let state;
  const resetPage=()=>{
    state={code:'600519',d:null,stamp:0,busy:false,note:'',error:'',progress:'',stopping:false,
      tab:'report',importing:false,kind:'report',draft:{},saving:false};
  };
  resetPage();

  function tools(s){
    const d=s.d;
    return `<div class="f28-row f28-tools">
      <form id="f28-query" class="f28-row">
        <label>${ui().icon('search',16)}<input id="f28-code" aria-label="沪深股票代码" maxlength="6" placeholder="六位代码" value="${esc(s.code)}" autocomplete="off"></label>
        <button class="btn" type="submit">查看</button>
      </form>
      <div class="f28-row">
        ${d?ui().tag(d.demo?'本地合成 · 仅供演示':'联网库 · 手动更新',d.demo?'wait':'good'):''}
        ${!d||d.demo?'':action('import',s.importing?'收起导入':'导入 CSV','btn','',s.busy||s.saving)+
          (s.busy?action('stop',s.stopping?'停止中…':'停止更新','btn','',s.stopping):
          action('refresh',ui().icon('refresh',16)+'更新 '+d.code,'primary','',s.saving))}
        ${d?action('history','历史档案','btn'):''}
        ${d?action('ai','AI 解读',d.demo?'primary':'btn'):''}
      </div></div>
      <div id="f28-status" class="${s.error?'gold':'blue'}" role="status">${esc(s.error||(s.busy?s.progress:s.note))}</div>`;
  }
  function editor(s){
    const d=s.d,k=s.kind;
    if(!d||d.demo||!s.importing)return '';
    return `<section class="panel f28-editor">
      <div class="f28-row"><h2>粘贴 CSV</h2><div class="seg">${Object.entries(d.templates).map(([key,t])=>
        action('kind',esc(t.name),k===key?'on':'',key,s.saving)).join('')}</div></div>
      <textarea id="f28-csv" aria-label="CSV 数据" maxlength="512000" rows="4" spellcheck="false">${esc(s.draft[k]??(d.templates[k].header+'\n'))}</textarea>
      <small>保留表头，日期按 YYYY-MM-DD 填写。百分比写数字，缺项留空。${k==='value'?'':'公告日可附 HH:MM:SS。未知时请留空，这类记录不能用于历史信号。'}
        当前页显示该期最新版本，修订记录见历史档案。来源请填写实际出处。</small>
      <div class="f28-row">${action('save',s.saving?'校验中…':'校验并写入','primary','',s.saving||s.busy)}
        ${action('header','选中表头','link')}</div>
    </section>`;
  }
  function dateLine(r,title='报告期'){
    if(!r?.period)return '暂无记录';
    return `${title} ${esc(r.period)}${r.kind==='value'?'':' · 公告 '+esc(r.noticeAt||r.notice||'未提供')} · ${esc(r.source)}`;
  }
  function stamp(r){
    return r?.observed?`<small title="北京时间">采集 / 导入 ${esc(r.observed)}</small>`:'';
  }
  function overview(d){
    const m=d.metrics,a=d.latest;
    const facts=[['市盈率 PE · TTM',show(m.pe,'倍')],['市净率 PB · MRQ',show(m.pb,'倍')],
      ['加权 ROE',show(m.roe,'%')],['营业总收入同比',change(m.revenueGrowth)],['归母净利润同比',change(m.profitGrowth)],
      ['资产负债率',show(m.debt,'%')],['经营现金流净额',m.cashflow==null?'—':show(m.cashflow/1e8,'亿元')],
      ['毛利率',show(m.margin,'%')],['毛利率同比变化',change(m.marginChange,' 个百分点')]];
    return `<section class="panel f28-overview">
      <div class="f28-row f28-between"><div class="f28-row">
        <h2>${esc(d.name||'沪深 A 股')}</h2><b class="blue">${esc(d.code)}</b>${m.industry?ui().tag(m.industry):''}
        </div><small>${dateLine(a.report)}</small></div>
      <div class="f28-kpis">${facts.map(([name,value])=>`<div><small>${name}</small><strong>${value}</strong></div>`).join('')}</div>
      <div class="f28-alert"><b class="${d.alerts.length?'gold':''}">财务风险预警</b>
        <small>已核验 ${d.checked}/6 项</small>${d.alerts.map(t=>ui().tag(t,'wait')).join('')||
          `<small>${d.checked?'已核验项未触发阈值':'资料不足，暂无法核验'}</small>`}</div>
      <details><summary>查看规则及口径</summary><small>年初至报告期末累计，ROE 未年化。毛利率变化对比上年同期。预警检查加权 ROE 或经营净现金流为负、营收同比 ≤ −10%、归母净利润同比 ≤ −20%、负债率 ≥ 70%、毛利率同比下降 ≥ 3 个百分点。不同业态的正常范围有差异，金融企业尤其需要单独判断。缺失项不参与判断。</small></details>
    </section>`;
  }
  function valuation(d){
    const m=d.metrics,p=d.peers,v=d.latest.value;
    const compare=(k,label)=>{
      const own=m[k],{median,n}=p[k],scale=Math.max(own||0,median||0,1e-6);
      const line=(c,t,x)=>`<div class="f28-bar"><small>${t}</small><div><i class="${c}" style="width:${Math.max(0,(x||0)/scale*100)}%"></i></div><b>${show(x,'倍')}</b></div>`;
      return `<div class="f28-series"><div class="f28-row f28-between"><b>${label}</b>
        <small>${n} 家可比${median&&own>0?' · 相对中位数 '+change(100*(own/median-1)):''}</small></div>
        ${line('self',d.code,own)}${line('peer','同行中位',median)}</div>`;
    };
    return `<section class="panel"><h2>行业估值对比</h2><small>${dateLine(v,'估值日')}</small>
      ${compare('pe','市盈率 PE')+compare('pb','市净率 PB')}
      <small>同日、同源、同行业沪深样本，剔除自身与非正倍数。${!p.count?'可导入同源同行估值。':''}</small>
      ${p.count?`<div class="f28-row f28-peers">${p.examples.map(r=>action('peer',esc(r.name),'link',r.code)).join('')}</div>`:''}
      ${stamp(v)}</section>`;
  }
  function ownership(d){
    const one=(k,title,unit,n)=>{
      const rows=d.groups[k],r=rows[0],old=rows[1];
      const pct=k==='holders',diff=pct?d.metrics.holderChange:d.metrics.institutionChange;
      const vals=rows.map(x=>x[k]).reverse();
      const hi=Math.max(...vals),lo=Math.min(...vals);
      const path=vals.map((x,i)=>`${i*144/(vals.length-1)},${hi===lo?19:33-28*(x-lo)/(hi-lo)}`).join(' ');
      return `<div class="f28-owner">
        <div class="f28-row f28-between"><b>${title}</b>${action('jump','明细 ↘','link',k)}</div>
        <div class="f28-row"><strong>${show(r?.[k],unit,n)}</strong>
          <span>较上期 ${change(diff,pct?'%':' 个百分点')}</span>
          ${vals.length>=2?`<svg viewBox="0 0 144 38" aria-label="${title} · 最近 ${vals.length} 期" role="img"><polyline points="${path}" stroke="${pct?'#66a6ff':'#45cabf'}" stroke-width="2.2" stroke-linejoin="round" fill="none"/></svg>`:''}
        </div><small>${dateLine(r,pct?'统计日':'报告期')}</small>
        ${old?`<small>上期 ${esc(old.period)} · ${show(old[k],unit,n)}</small>`:''}
      </div>`;
    };
    return `<section class="panel"><h2>股东与机构</h2>
      ${one('holders','股东人数',' 户',0)+one('institution','机构合计持仓 / 流通股','%',2)}
      <small>按相邻披露期比较。机构汇总可能随披露进度修订。</small></section>`;
  }
  function history(d,s){
    const k=s.tab,rows=d.groups[k];
    const headings={report:['加权 ROE','营收同比','归母同比','负债率','经营净现金流 / 亿','毛利率'],
      holders:['股东人数 / 户'],institution:['占流通股'],forecast:['预告内容']};
    const cells=r=>({report:[show(r.roe,'%'),change(r.revenueGrowth),change(r.profitGrowth),show(r.debt,'%'),r.cashflow==null?'—':fmt(r.cashflow/1e8),show(r.margin,'%')],
      holders:[fmt(r.holders,0)],institution:[show(r.institution,'%')],forecast:[esc(r.forecast)]})[k];
    const head=[k==='holders'?'统计日':'报告期','公告日',...headings[k],'来源','采集 / 导入时间'];
    return `<section class="panel" id="f28-history">
      <div class="f28-row"><h2>披露记录</h2><div class="seg">${Object.entries(labels).map(([v,t])=>action('tab',t,v===k?'on':'',v)).join('')}</div></div>
      ${!rows.length?'<small>暂无已缓存的披露。</small>':`<div class="f28-table"><table>
        <thead><tr>${head.map(t=>`<th>${t}</th>`).join('')}</tr></thead>
        <tbody>${rows.map(r=>`<tr>${[esc(r.period),esc(r.notice||'—'),...cells(r),esc(r.source),esc(r.observed)].map(c=>`<td>${c}</td>`).join('')}</tr>`).join('')}</tbody>
      </table></div>`}</section>`;
  }
  function markup(){
    const s=state,d=s.d;
    const controls=tools(s)+editor(s);
    if(!d)return controls+`<div class="empty">${s.error?'请检查输入的代码。':'正在读取本地财务数据…'}</div>`;
    if(!Object.values(d.groups).some(a=>a.length))return controls+`<section class="panel f28-empty">
      <h2>${esc(d.name)} ${esc(d.code)} 暂无财务记录</h2>
      <span>${d.demo?'试试 600519、300750 或 000001 的示例数据。':'点击上方更新按钮向东方财富查询此代码及同行估值，也可粘贴 CSV 补充。'}</span>
      <small>支持财报指标、同行估值、股东人数、机构持仓和业绩预告。未披露或缺失的数值显示为 —。</small></section>`;
    const f=d.latest.forecast;
    return controls+overview(d)+`<div class="f28-pair">${valuation(d)}${ownership(d)}</div>
      <section class="panel"><div class="f28-row"><h2>业绩预告</h2>
        ${d.historical?ui().tag('历史预告 · 已有同期或更新财报','wait'):''}<small>${dateLine(f)}</small></div>
        <p>${esc(f.forecast||'暂无已缓存的业绩预告。')}</p>${stamp(f)}</section>
      ${history(d,s)}
      <small>时间均为北京时间。仅展示已缓存记录，各项时点可能不同。缺失显示为 —，预告与实际业绩可能有差异。</small>`;
  }
  function draw(){if(root())root().innerHTML=markup();}
  async function load(s,code=s.code){
    const stamp=++s.stamp;
    try{
      const d=await ui().call('finance28',{code});
      if(stamp!==s.stamp||s!==state)return;
      Object.assign(s,{d,code:d.code,busy:d.busy,progress:d.progress});draw();
    }catch(e){
      if(stamp===s.stamp&&s===state){s.error=e.message;draw();}
    }
  }
  const pageHtml=()=>`<div id="finance28View">${markup()}</div>`;
  const openPage=(params={})=>{
    const s=state;
    if(params.code&&params.code!==s.code)Object.assign(s,{d:null,code:params.code,error:'',note:''});
    load(s);
  };
  const onMessage=msg=>{
    const s=state;
    if(msg.financeProgress28){
      s.progress=msg.financeProgress28;
      const status=$('f28-status');
      if(status)status.textContent=s.progress;
    }
    if(msg.financeDone28){
      Object.assign(s,{busy:false,stopping:false,note:msg.financeNote28||'',error:msg.financeError28||''});
      if(root())load(s);
    }
  };
  RadarUI.events.onPage('finance28', 'submit',e=>{
    if(e.target.id!=='f28-query')return;
    e.preventDefault();state.note=state.error='';load(state,$('f28-code').value.trim());
  });
  RadarUI.events.onPage('finance28', 'input',e=>{
    if(e.target.id==='f28-csv')state.draft[state.kind]=e.target.value;
  });
  RadarUI.events.onPage('finance28', 'click',async e=>{
    const b=e.target.closest('#finance28View [data-f28]');if(!b)return;
    const s=state,{f28:k,val:v}=b.dataset;
    s.error=s.note='';
    try{
      switch(k){
        case 'peer':return load(s,v);
        case 'history':return ui().navigate('history30',{code:s.d.code,kind:'report'});
        case 'ai':return ui().navigate('ai29',{code:s.code,kind:'stock'});
        case 'import':s.importing=!s.importing;return draw();
        case 'kind':s.kind=v;return draw();
        case 'header':{
          const input=$('f28-csv');input.focus();input.setSelectionRange(0,input.value.split('\n')[0].length);return;
        }
        case 'jump':case 'tab':s.tab=v;draw();if(k==='jump')$('f28-history').scrollIntoView({block:'start'});return;
        case 'save':{
          if(s.busy||s.saving)return;
          const csv=$('f28-csv').value;s.saving=true;draw();
          const saved=await ui().call('financeImport28',{csv,kind:s.kind});
          if(s!==state)return;
          delete s.draft[s.kind];Object.assign(s,{saving:false,note:saved.message,importing:false});
          return load(s,saved.code);
        }
        case 'stop':s.stopping=true;draw();return await ui().call('financeStop28');
        case 'refresh':
          if(s.busy)return;
          s.stamp++;s.busy=true;s.progress='正在连接东方财富…';draw();
          await ui().call('financeRefresh28',{code:s.code});break;
      }
    }catch(err){
      if(s!==state)return;
      if(k==='refresh')s.busy=false;
      s.stopping=s.saving=false;s.error=err.message;draw();
    }
  });

  RadarUI.Studio.register('finance28', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
