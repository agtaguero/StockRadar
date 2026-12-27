/* Daily CNY flows and disclosures. Data access is explicit and limited to the current tab. */
(() => {
  'use strict';
  const ui=()=>RadarUI, root=()=>document.getElementById('funds28View');
  const $=id=>root()?.querySelector('#'+id);
  const esc=x=>ui().esc(x), fmt=(v,n=2)=>ui().fmt(v,n);
  const tabs={stock:'个股资金',amount:'成交额异动',sector:'板块迁移',dragon:'龙虎榜',margin:'融资融券',etf:'ETF 交易',shares:'ETF 申赎'};
  const flow=['main','big','super','streak','net5'];
  const cols={stock:flow,amount:['amount','mean','ratio','signal'],sector:['main','change','net5','streak'],
    dragon:['net','buy','sell','reason'],margin:['finance','df','short','ds'],etf:flow,shares:['estimate','delta','shares','nav']};
  const names={main:'主力净流入',big:'大单净流入',super:'超大单净流入',net5:'近 5 日净额',streak:'连续流入',
    change:'较前日增减',amount:'成交额',mean:'前 5 日均额',ratio:'成交额倍数',signal:'异动',
    net:'榜单净买入',buy:'榜单买入',sell:'榜单卖出',reason:'上榜原因',
    finance:'融资余额',short:'融券余额',df:'融资余额变化',ds:'融券余额变化',
    estimate:'估算净申购',delta:'份额变化',shares:'总份额',nav:'单位净值'};
  const hints={
    stock:'主力为数据源按订单规模估算的净额，无法识别实际交易者。只统计连续交易日的正净额，缺日中断，≥ 表示起点前无记录。',
    amount:'当日成交额 ÷ 前 5 个连续交易日均额。达到 1.5 倍标为放量，降至 0.5 倍及以下标为缩量。成交额不代表资金方向。',
    sector:'按相邻交易日主力净额增减排序。正值可表示流出收窄，无法追踪同一笔钱的去向。刷新查询所选板块与 6 个固定样本。',
    dragon:'按上榜日期和原因分别展示买入、卖出及净买入。多日榜可能相互重叠，同日多条不累加。无记录不能据此认定未上榜。',
    margin:'余额和变化均按人民币元计算。变化为当日余额减前一交易日余额，融券余额会随价格波动。',
    etf:'ETF 二级市场大单与超大单交易净额，按订单规模估算。查看份额变化请切换至「ETF 申赎」。',
    shares:'估算净申购 = 相邻交易日份额增减 × 当日单位净值。份额折算会影响估值，实际申赎金额以基金公告为准。沪市可查 5 日，深市可导入。'
  };
  const group=k=>k==='sector'?'sector':['etf','shares'].includes(k)?'etf':'stock';
  const signed=k=>['main','big','super','net5','change','net','df','ds','estimate','delta'].includes(k);
  const tone=(k,v)=>signed(k)?v>0?'up':v<0?'dn':'dim':k==='signal'&&v!=='常规'?'gold':'';
  const btn=(act,label,v='',cls='btn',disabled=false)=>
    `<button type="button" data-funds="${act}" data-fv="${esc(v)}" class="${cls}" ${disabled?'disabled':''}>${label}</button>`;
  const brief=v=>Math.abs(v)>=1e8?fmt(v/1e8)+'亿':Math.abs(v)>=1e4?fmt(v/1e4)+'万':fmt(v,Number.isInteger(v)?0:2);
  function value(r,k){
    const v=r[k]; if(v==null)return '—';
    if(k==='reason'||k==='signal')return esc(v);
    if(k==='streak')return (r.floor?'≥ ':'')+v+' 日';
    if(k==='ratio')return fmt(v)+' 倍';
    if(k==='nav')return fmt(v,4)+' 元';
    return (v>0&&signed(k)?'+':'')+brief(v)+(['delta','shares'].includes(k)?'份':'元');
  }
  let state;
  const resetPage=()=>{state={kind:'stock',stock:'600519',etf:'510300',sector:'BK0420',day:'',data:null,
      period:20,field:'',busy:false,note:'',error:'',seq:0,importing:false,text:''};};
  resetPage();
  function params(s){return {kind:s.kind,code:s[group(s.kind)],day:s.day};}
  function tools(s,d){
    const keys=Object.keys(tabs),type=group(s.kind),label=type==='sector'?'板块代码':type==='etf'?'ETF 代码':'股票代码';
    const live=d&&!d.demo;
    return `<div class="f28-line"><div class="seg">${keys.map(k=>btn('tab',tabs[k],k,s.kind===k?'on':'',s.busy)).join('')}</div>
      ${d?ui().tag(d.demo?'本地合成示例 · 仅供演示':'本地缓存 · 手动联网',d.demo?'wait':'good'):''}</div>
      <form id="f28-form" class="f28-line">
        <div class="flex wrap"><label>${label}<input id="f28-code" maxlength="10" autocomplete="off" required value="${esc(s[type])}"></label>
        <label>截至<input type="date" id="f28-day" value="${esc(s.day||d?.latest||'')}" max="${esc(d?.latest||'')}"></label>
        <button class="btn" ${s.busy?'disabled':''}>${ui().icon('search',15)}查询</button>
        ${s.day?btn('latest','最新','','link',s.busy):''}</div>
        <div class="flex wrap">
        ${d?btn('history','历史档案'):''}
        ${type==='stock'&&d?btn('ai','AI 分析','','btn',s.busy):''}
        ${d?btn('csv',s.importing?'收起模板':live?'导入 CSV':'CSV 模板','','btn',s.busy):''}
        ${live?(s.busy?btn('stop','停止刷新'):btn('refresh',ui().icon('refresh',15)+'刷新本项','','primary',s.kind==='shares'&&d.code.startsWith('1'))):''}
        </div></form>
        ${s.busy||s.note||s.error?`<div role="status" id="f28-status" class="${s.error?'gold':'blue'}">${esc(s.error||s.note||'正在连接公开数据源…')}</div>`:''}`;
  }
  function importer(s,d){
    return `<section class="panel f28-import"><div class="line"><b>${tabs[d.kind]} · CSV 模板</b>
      ${d.demo?'<small>切换到联网行情后可离线导入</small>':btn('save','校验并保存','','primary')}</div>
      <textarea id="f28-text" spellcheck="false" aria-label="CSV 内容" maxlength="500000" ${d.demo?'readonly':''}>${esc(s.text)}</textarea>
      <small>日期用 YYYY-MM-DD，金额用元，保留代码前导零。请按首行表头粘贴，英文逗号分列，最多 2,000 行。可在来源后追加「披露时间」列，按 YYYY-MM-DD HH:MM:SS 填写。同一条目优先保留导入值，修订见历史档案。</small>
    </section>`;
  }
  function graph(s,d,key){
    const points=d.rows.slice(0,s.period).reverse(),n=points.length;
    const values=points.map(r=>r[key]).filter(v=>v!=null);
    if(!values.length)return '<div class="empty">缺少连续交易日数据</div>';
    const top=Math.max(0,...values),bottom=Math.min(0,...values),width=876/n,bar=Math.min(width*.68,35);
    const y=v=>12+(top-v)*137/((top-bottom)||1),x=i=>12+(i+.5)*width;
    const grid=[...new Set([top,0,bottom])].filter(v=>!v||Math.abs(y(v)-y(0))>16).map(v=>
      `<path d="M12 ${y(v)} H890" stroke="${v?'#2a3b54':'#506480'}" stroke-dasharray="${v?'3 4':'none'}"/>
       <text x="994" y="${y(v)+4}" text-anchor="end">${brief(v)}</text>`).join('');
    const bars=points.map((r,i)=>{
      const v=r[key],color=v==null?'#465871':!signed(key)?'#619ff9':v>0?'#ff6572':v<0?'#26c39b':'#94acc9';
      return `<g><title>${esc(r.day)} · ${names[key]} ${value(r,key)}</title><rect x="${x(i)-bar/2}" y="${Math.min(y(v||0),y(0))}" width="${bar}" height="${Math.max(1.6,Math.abs(y(v||0)-y(0)))}" rx="1.5" fill="${color}"/></g>`;
    }).join('');
    const dates=[...new Set([0,Math.floor((n-1)*.25),Math.floor((n-1)*.5),Math.floor((n-1)*.75),n-1])].map(i=>
      `<text x="${i===0?12:i===n-1?888:x(i)}" y="173" text-anchor="${i===0?'start':i===n-1?'end':'middle'}">${esc(points[i].day)}</text>`).join('');
    return `<svg id="f28-chart" role="img" tabindex="0" aria-label="${names[key]}，使用左右键查看各期" viewBox="0 0 1000 184" preserveAspectRatio="none">
      ${grid}${bars}${dates}<path id="f28-focus" stroke="#a5bcde" stroke-dasharray="3 3"/></svg>`;
  }
  function table(d){
    const fields=cols[d.kind];
    return `<section class="panel"><div class="f28-line f28-pad"><b>${d.kind==='dragon'?'上榜记录':'历史明细'} · ${d.rows.length} 条</b>
      <small>按日期倒序 · 悬停查看原值和缓存时间</small></div>
      <div class="f28-scroll"><table><thead><tr><th>日期</th>${fields.map(k=>`<th>${names[k]}</th>`).join('')}<th>来源</th></tr></thead>
      <tbody>${d.rows.map(r=>`<tr><td>${esc(r.day)}</td>${fields.map(k=>
       `<td title="${esc(r[k]??'')}" class="${tone(k,r[k])} ${k==='reason'?'f28-reason':''}">${value(r,k)}</td>`).join('')}
       <td class="f28-source" title="${esc(r.source+' '+(r.stamp||''))}">${esc(r.source)}</td></tr>`).join('')}</tbody></table></div>
    </section>`;
  }
  function ranking(d){
    if(!d.boards.length)return '';
    const max=Math.max(1,...d.boards.map(b=>Math.abs(b.change||0)));
    return `<section class="panel"><div class="f28-line f28-pad"><b>板块资金迁移 · ${d.boards.length} 个样本</b><small>按净额变化排序 · 点击板块查看走势</small></div>
    <div class="f28-scroll"><table><thead><tr><th>板块</th><th>上日主力净额</th><th>当日主力净额</th><th>增减</th><th class="center">净额变化</th></tr></thead>
    <tbody>${d.boards.map(r=>`<tr><td>${btn('board',esc(r.name)+' · '+esc(r.code),r.code,'link')}</td>
     <td>${r.prior==null?'—':value({main:r.prior},'main')}</td><td class="${tone('main',r.main)}">${value(r,'main')}</td>
     <td class="${tone('change',r.change)}">${value(r,'change')}</td>
     <td><div class="f28-gauge"><i style="width:${Math.abs(r.change||0)*50/max}%;${r.change>0?'left:50%;background:var(--red)':'right:50%;background:var(--green)'}"></i></div></td></tr>`).join('')}</tbody></table></div></section>`;
  }
  function markup(){
    const s=state,d=s.data;
    const head=tools(s,d)+(d&&s.importing?importer(s,d):'');
    if(!d)return head+(s.error?'':'<div class="empty">正在读取资金记录…</div>');
    const r=d.rows[0],k=d.kind;
    const help=`<small class="f28-caption">${hints[k]}${d.verified?'':' 此年度交易日按历史数据或工作日推算。'}</small>`;
    if(!r)return head+ranking(d)+`<section class="panel empty"><b>${esc(d.code)} · 截至 ${esc(d.day)} 暂无${tabs[k]}记录</b>
      ${d.demo?'样例代码有 600519、510300、BK0420。请检查代码和截止日期。':'可手动刷新本项或导入 CSV。公开源可能延时、限制访问或缺少历史记录。'}</section>`+help;
    const metrics=cols[k].filter(c=>c!=='reason'),key=s.field||metrics[0];
    return head+`<section class="panel f28-hero">
      <div class="f28-line"><div class="flex wrap"><h2>${esc(r.name)}</h2><span class="dim">${esc(d.code)}</span>
        ${ui().tag(r.day+(d.day!==r.day?' · 历史记录':''),d.day===r.day?'':'wait')}</div>
        <small>${esc(r.source)}${r.stamp?' · 缓存于 '+esc(r.stamp):''}</small></div>
      <div class="f28-stats">${metrics.map(c=>btn('field',`<small>${names[c]}</small><b class="${tone(c,r[c])}">${value(r,c)}</b>`,c,c===key?'active':'',['streak','signal'].includes(c))).join('')}</div>
      <div class="f28-line"><div class="flex wrap"><b>${names[key]}走势</b><small id="f28-point">${esc(r.day)}　${value(r,key)}</small></div>
        <div class="seg">${[20,60,120].map(p=>btn('period',p+' 条',p,p===s.period?'on':'')).join('')}</div></div>
        ${graph(s,d,key)}${help}</section>`+ranking(d)+table(d);
  }
  function draw(){
    if(!root())return;
    root().innerHTML=markup();
    const chart=$('f28-chart');if(!chart)return;
    const s=state,rows=s.data.rows.slice(0,s.period).reverse(),key=s.field||cols[s.kind][0];
    let i=rows.length-1;
    function select(index,hide=false){
      i=Math.max(0,Math.min(rows.length-1,index));
      $('f28-point').innerHTML=esc(rows[i].day)+'　'+value(rows[i],key);
      $('f28-focus').setAttribute('d',hide?'':`M${12+(i+.5)*876/rows.length} 9V151`);
    }
    chart.onpointermove=e=>{const box=chart.getBoundingClientRect();select(Math.floor(((e.clientX-box.left)*1000/box.width-12)*rows.length/876));};
    chart.onpointerleave=()=>select(rows.length-1,true);
    chart.onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();select(i+(e.key==='ArrowRight'?1:-1));}};
  }
  async function load(s,query=params(s)){
    const version=++s.seq;
    try{
      const d=await ui().call('funds28',query);
      if(state!==s||s.seq!==version)return;
      Object.assign(s,{data:d,kind:d.kind,[group(d.kind)]:d.code,day:query.day||'',busy:d.busy,error:''});
      if(d.busy)s.note=d.progress;
      draw();
    }catch(e){if(state===s&&version===s.seq){s.error=e.message;draw();}}
  }
  const pageHtml=()=>`<div id="funds28View">${markup()}</div>`;
  const openPage=(p={})=>{
    const s=state;
    if(p.code){const k=Object.hasOwn(tabs,p.kind)?p.kind:/^(5|15)/.test(p.code)?'etf':'stock';Object.assign(s,{kind:k,[group(k)]:p.code,day:p.day||'',field:'',note:'',data:null,importing:false});}
    load(s);
  };
  const onMessage=m=>{
    if(m.fundsProgress28){
      state.note=m.fundsProgress28;
      const status=$('f28-status');
      if(status)status.textContent=state.note;
    }
    if(m.fundsNote28){Object.assign(state,{busy:false,note:m.fundsNote28});if(root())load(state);}
  };
  const form=()=>({kind:state.kind,code:$('f28-code').value,day:$('f28-day').value});
  RadarUI.events.onPage('funds28', 'submit',e=>{
    if(e.target.id!=='f28-form')return;e.preventDefault();
    if(!state.busy){state.note='';load(state,form());}
  });
  RadarUI.events.onPage('funds28', 'input',e=>{if(e.target.id==='f28-text')state.text=e.target.value;});
  RadarUI.events.onPage('funds28', 'click',async e=>{
    const button=e.target.closest('#funds28View [data-funds]');if(!button)return;
    const {funds:act,fv:v}=button.dataset,s=state;
    s.error='';
    try{
      switch(act){
        case 'tab':s.importing=false;s.note=s.field='';return load(s,{kind:v,code:s[group(v)],day:s.day});
        case 'latest':return load(s,{...form(),day:''});
        case 'board':return load(s,{...params(s),code:v});
        case 'field':s.field=v;return draw();
        case 'period':s.period=Number(v);return draw();
        case 'history':return ui().navigate('history30',{code:s.data.code,kind:s.data.kind,day:s.data.day});
        case 'ai':return ui().navigate('ai29',{code:s.data.code,kind:'stock'});
        case 'csv':s.importing=!s.importing;s.text=s.data.header+'\n';return draw();
        case 'save':{
          const r=await ui().call('importFunds28',{...params(s),text:s.text});
          if(s!==state)return;s.importing=false;s.note='';return load(s,{...params(s),code:r.code,day:''});
        }
        case 'stop':return await ui().call('stopFunds28');
        case 'refresh':{
          const x=form();
          await load(s,x);
          if(s!==state||s.error||s.busy)return;
          s.busy=true;s.note='正在连接公开数据源…';draw();
          await ui().call('refreshFunds28',x);return;
        }
      }
    }catch(err){if(s===state){s.error=err.message;s.busy=false;draw();}}
  });

  RadarUI.Studio.register('funds28', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
