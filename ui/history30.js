/* Point-in-time ledger. Reading an archive or changing the cut-off never sends a request. */
(() => {
  'use strict';
  const ui=()=>window.RadarUI, $=id=>document.getElementById(id), root=()=>$('history30View');
  const esc=t=>ui().esc(t??''), icon=(key,size=15)=>ui().icon(key,size);
  const filters={all:'全部版本',active:'当时可读',inactive:'当时不可用'};
  const groups=[
    ['个股与板块',['stock','amount','margin','dragon','sector']],
    ['财务与估值',['report','value','holders','institution','forecast']],
    ['基金',['etf','shares']]
  ];
  const family=k=>k==='sector'?'sector':k==='etf'||k==='shares'?'etf':'stock';
  const kinds=new Set(groups.flatMap(x=>x[1]));
  const finance=k=>groups[1][1].includes(k);
  const limit=15;
  let s;
  window.resetHistory30=()=>{
    s={kind:'stock',codes:{stock:'600519',etf:'510300',sector:'BK0420'},day:'',filter:'all',data:null,
       pending:false,error:'',picked:0,serial:0,dirty:false};
  };
  window.resetHistory30();
  const status=r=>r.active?'当时可读':r.status;
  const act=(op,text,value='',cls='btn',disabled=false)=>
    `<button type="button" data-h30="${op}" data-value="${esc(value)}" class="${cls}" ${disabled?'disabled':''}>${text}</button>`;
  function tools(){
    const f=family(s.kind), d=s.data, code=s.codes[f];
    const label={stock:'股票代码',sector:'板块代码',etf:'ETF 代码'}[f];
    const qs=ui().state().quotes.filter(q=>/^\d{6}$/.test(q.code));
    const name=f==='stock'?qs.find(x=>x.code===code)?.name:'';
    return `<form class="h30-line" id="h30Form">
      <label>${label}<input id="h30Code" required autocomplete="off" maxlength="7" value="${esc(code)}" ${f==='stock'?'list="h30Names"':''}></label>
      <datalist id="h30Names">${qs.map(q=>`<option value="${esc(q.code)}">${esc(q.name)}</option>`).join('')}</datalist>
      ${name?`<b id="h30Name">${esc(name)}</b>`:''}
      <label>回看日期<input type="date" id="h30Day" max="${esc(d?.today||'')}" value="${esc(s.day)}"></label>
      <button type="submit" class="primary" ${s.pending?'disabled':''}>${icon('search')} 查询</button>
      ${s.day&&s.day!==d?.latest?act('latest','最近收盘','','link'):''}
      <div class="grow"></div>${act('quality',icon('quality30')+' 数据质量')}
      ${f==='stock'?act('ledger',icon('ledger32')+' 日线版本')+act('joint',icon('joint30')+' 联合回测'):''}
    </form>`;
  }
  function catalogue(d){
    const labels=d.kinds;
    return `<nav class="panel h30-types" aria-label="资料类别">${groups.map(([title,keys])=>`
      <div class="h30-group"><h3>${title}</h3>${keys.map(k=>{
        const count=family(k)===family(d.kind)?d.counts?.[k]?.total:undefined;
        const active=k===d.kind;
        return `<button type="button" class="h30-kind ${active?'selected':''}" data-h30="kind" data-value="${k}" aria-pressed="${active}">
          <span>${esc(labels[k]||k)}</span><small>${count??'›'}</small></button>`;
      }).join('')}</div>`).join('')}</nav>`;
  }
  function overview(d){
    const span=d.first?d.first===d.last?d.first:d.first+' 至 '+d.last:'暂无存档';
    return `<div class="panel h30-metrics"><div><div class="h30-line"><h2>${icon('history30',18)} ${esc(d.kinds[d.kind])} · ${esc(d.code)}</h2>
      ${ui().tag(d.demo?'合成演示':'本地档案',d.demo?'wait':'good')}</div><small>${esc(d.day)} 回看　·　资料期 ${esc(span)}</small></div>
      <div><small>全部版本</small><strong>${d.total}</strong></div>
      <div><small>当时可读</small><strong class="h30-blue">${d.usable}</strong></div>
      <div><small>当时不可用</small><strong>${d.total-d.usable}</strong></div></div>`;
  }
  const stamp=(t,empty='未提供')=>t?esc(t):empty;
  function evidence(r,d){
    const canUse=['stock','value','report'].includes(d.kind);
    let note=r.signal?'此版本可供当天的联合回测读取，仍需满足策略条件并有有效日线。':
      !canUse?'此类资料仅供核对，不作为联合回测条件。':
      !r.active?'此版本不会进入所选日期的回测。请核对披露、采集和修订时间。':
      d.kind==='report'?'当时可查阅此版财报。信号只使用当时已知的最新报告期。':
      '当时可查阅此版记录。资金与估值条件只使用信号当日的数据。';
    const dates=[['资料所属期',r.period],['公开披露',r.noticeAt||r.notice],['本机首次采集',r.seen],['最早可读',r.available]];
    return `<article class="h30-evidence">
      <div class="h30-line"><b>${esc(r.period)}　·　第 ${r.version} 版</b>${ui().tag(esc(status(r)),r.active?'good':'wait')}
      ${r.signal?ui().tag('信号候选','good'):''}<div class="grow"></div><small>${esc(r.origin)}　·　${esc(r.source)}</small></div>
      <p class="h30-detail">${esc(r.detail)}</p>
      <div class="h30-rail">${dates.map(([label,t],i)=>`<div class="${t?'':'none'}"><small>${label}</small>
        <b>${stamp(t,i===3?'尚不能确认':i===1&&(!finance(d.kind)||d.kind==='value')?'按资料日期':'未提供')}</b></div>`).join('')}</div>
      <small class="h30-caption">${note}</small>
    </article>`;
  }
  function body(d){
    const n=d.rows.length, end=d.offset+n;
    const rows=d.rows.map((r,i)=>`<button type="button" class="h30-tr ${s.picked===i?'picked':''}" data-h30="pick" data-value="${i}" aria-pressed="${s.picked===i}">
      <span>${esc(r.period)} <small>v${r.version}</small></span><span class="h30-short">${esc(r.detail)}</span>
      <span>${stamp(r.seen?.slice(0,10))}</span><span class="${r.active?'h30-blue':'h30-muted'}">${esc(status(r))}</span>
    </button>`).join('');
    return `<div class="h30-layout">${catalogue(d)}<section class="panel h30-ledger">
      <div class="h30-top h30-line"><div class="seg">${Object.entries(filters).map(([k,t])=>act('filter',t,k,k===s.filter?'on':'')).join('')}</div>
        <div class="grow"></div>${family(d.kind)==='stock'?act('calendar','覆盖日历','','link'):''}
        ${act('source',finance(d.kind)?'查看基本面':'查看资金流向','','link')}</div>
      ${n?`${evidence(d.rows[s.picked],d)}
        <div class="h30-tr h30-head"><span>所属期 / 版本</span><span>指标摘要　·　点选核对依据</span><span>采集日期</span><span>当日状态</span></div>
        ${rows}<div class="h30-pager h30-line"><small>第 ${d.offset+1}–${end} 条，共 ${d.matched} 条</small><div class="grow"></div>
        ${act('page','上一页',d.offset-limit,'btn',!d.offset)}${act('page','下一页',end,'btn',end>=d.matched)}</div>`:
        `<div class="h30-empty"><h3>${d.total?'没有符合筛选的记录':'此类别还没有存档'}</h3>
        <p>${d.total?'切换筛选，或更改日期查看其他版本。':d.demo?'切换到 600519 的个股资金或财报体验回看。':'在资料页更新或导入数据后，首次采集时间会随版本保留。'}</p>
        ${d.total?act('filter','查看全部','all'):d.demo?act('demo','查看演示'):act('source','打开资料页')}</div>`}
      <details class="h30-help"><summary>如何判断当时是否可用</summary>
        <p>回看时间为北京时间当日结束。只有披露日的财报，最早次日可用。实际可读时间还要考虑本机首次采集和后续修订。补录的旧数据不会追溯生效。</p>
        <p>“当时可读”指该期在所选日期可查阅的版本。“信号候选”还需满足交易日及资料期要求。历史版本用于核对，过期与尚未采集的记录不参与当天信号。</p>
      </details>
    </section></div>`;
  }
  function markup(){
    const d=s.data;
    return tools()+(s.error?`<div role="alert" class="panel h30-msg">${esc(s.error)}　${act('restore','重置查询')}</div>`:
      !d||s.pending?'<div class="panel empty">正在核对存档…</div>':s.dirty?'<div class="panel empty">条件已修改，点击查询查看对应档案。</div>':
      `<div id="h30Results">${overview(d)}${body(d)}</div>`);
  }
  function draw(){
    const el=root();if(!el)return;
    el.innerHTML=markup();el.toggleAttribute('aria-busy',s.pending);
    if(s.pending)$('h30Form').inert=true;
  }
  async function load(offset=0){
    const mem=s, serial=++s.serial;
    s.pending=true;s.error='';s.picked=0;s.dirty=false;draw();
    try{
      const data=await ui().call('history30',{kind:s.kind,code:s.codes[family(s.kind)],day:s.day,offset,limit,filter:s.filter});
      if(mem!==s||s.serial!==serial)return;
      s.data=data;s.codes[family(data.kind)]=data.code;s.day=data.day;
    }catch(e){
      if(mem!==s||s.serial!==serial)return;
      s.error=e.message;
    }finally{
      if(mem===s&&s.serial===serial){s.pending=false;draw();}
    }
  }
  window.history30Page=()=>`<div id="history30View">${markup()}</div>`;
  window.enterHistory30=(params={})=>{
    if(params.code||params.kind||params.day){
      s.kind=kinds.has(params.kind)?params.kind:'stock';
      if(params.code)s.codes[family(s.kind)]=params.code;
      s.day=params.day||'';s.filter='all';
    }
    if(!s.data&&!params.code&&ui().live()&&!s.error){
      const item=ui().state().watch.find(w=>w.group!=='黑名单'&&/^\d{6}$/.test(w.code));
      if(item)s.codes.stock=item.code;
    }
    load();
  };
  window.receiveHistory30=msg=>{
    if(!root())return;
    if(msg.state&&!s.data&&!s.pending&&!s.error)return window.enterHistory30();
    if(!s.dirty&&(msg.refreshDone30||msg.financeDone28||msg.fundsNote28))load();
  };
  document.addEventListener('input',e=>{
    if(!['h30Day','h30Code'].includes(e.target.id)||s.pending)return;
    s.dirty=true;s.error='';
    s.codes[family(s.kind)]=$('h30Code').value.trim().toUpperCase();
    s.day=$('h30Day').value;
    $('h30Name')?.remove();
    const out=$('h30Results');
    if(out)out.innerHTML='<div class="panel empty">条件已修改，点击查询查看对应档案。</div>';
  });
  document.addEventListener('submit',e=>{
    if(e.target.id!=='h30Form'||s.pending)return;
    e.preventDefault();
    s.codes[family(s.kind)]=$('h30Code').value.trim().toUpperCase();
    s.day=$('h30Day').value;
    load();
  });
  document.addEventListener('click',e=>{
    const target=e.target.closest('#history30View [data-h30]');
    if(!target||target.disabled||s.pending)return;
    const {h30:k,value:v}=target.dataset,d=s.data;
    switch(k){
      case 'quality':return ui().navigate('quality30',{scope:'all'});
      case 'calendar':return ui().navigate('calendar31',{code:d.code,day:d.day});
      case 'joint':return ui().navigate('joint30',{code:s.codes.stock});
      case 'ledger':return ui().navigate('ledger32',{tab:'bars',code:s.codes.stock,date:s.day});
      case 'latest':s.day='';return load();
      case 'source':return ui().navigate(finance(s.kind)?'finance28':'funds28',{code:d.code,kind:s.kind});
      case 'filter':s.filter=v;return load();
      case 'restore':case 'demo':s.kind='stock';s.codes.stock='600519';s.filter='all';s.day='';return load();
      case 'kind':s.kind=v;s.filter='all';return load();
      case 'page':load(Number(v));$('main').scrollTop=0;return;
      case 'pick':
        s.picked=Number(v);draw();
        root().querySelector('.h30-evidence')?.scrollIntoView({block:'nearest'});
    }
  });
})();
