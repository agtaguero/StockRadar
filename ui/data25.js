/* Keep pool, focused security and chart selection local to the active database. */
(() => {
  'use strict';
  const ui=()=>RadarUI,root=()=>document.getElementById('data25View');
  const e=x=>ui().esc(x??''),fmt=(x,p=2)=>x==null?'—':ui().fmt(x,p);
  const btn=(key,text,css='btn',value='',off=false)=>`<button type="button" data-d25="${key}" data-v="${e(value)}" class="${css}" ${off?'disabled':''}>${text}</button>`;
  const nav=(page,label)=>ui().btn('nav',label,'link','',page);
  const opt=(key,text,v)=>`<option value="${e(key)}" ${key===v?'selected':''}>${e(text)}</option>`;
  const years=v=>[1,3,5,10].map(n=>opt(n,'近 '+n+' 年',v)).join('');
  const views={daily:'日线补缺',minutes:'分钟档案',health:'行情源检测',actions:'证券状态',auto:'日线维护'};
  const pools={watch:'自选与持仓',positions:'持仓',local:'本地沪深股票',custom:'指定代码'};
  const table=(headers,rows)=>`<div class="d25-list"><table><thead><tr>${headers.map(k=>`<th>${k}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>`;
  const empty=text=>`<div class="empty">${e(text)}</div>`;
  const stat=(title,value,sub)=>`<div><span>${title}</span><strong>${value}</strong><small>${sub}</small></div>`;
  const note=text=>`<div class="d25-note">${text}</div>`;
  let s;
  const resetPage=()=>{s={view:'daily',panel:null,query:{pool:'watch',page:1,codes:'',code:''},serial:0,period:5,minute:null,day:'',error:'',busy:false};};
  resetPage();
  const focus=()=>s.panel?.rows.find(x=>x.code===s.query.code);
  const task=(kind,label,one=false,css='btn')=>btn(one?'one':'task',label,css,kind,!ui().live()||s.busy||!focus());
  function report(p) {
    const r=p.report;
    if(s.busy)return `<div class="d25-row notice"><b id="d25Progress">${e(p.progress||'正在准备任务')}</b><div class="grow"></div>${btn('stop','停止')}</div>`;
    if(!r)return '';
    return `<details class="d25-log panel"><summary>${e(r.at)}　${e(r.kind)} · ${e(r.status)}　${r.codes} 只　日线 ${r.daily} 条　分钟 ${r.minutes} 条　公司资料 ${r.actions} 只 ${r.errorCount?`<span class="d25-gold">　${r.errorCount} 项待核对</span>`:''}</summary>
    ${note(`维护目标 ${e(r.day)} · 第 ${r.page} / ${r.pages} 页。保留已有有效收盘，缺失的日期不会用临近价格填充。`)}
    ${r.errors.map(x=>`<div>${e(x)}</div>`).join('')}</details>`;
  }
  function scope(p){
    if(s.view==='auto')return '';
    const q=s.query;
    return `<div class="d25-row"><select aria-label="股票范围" id="d25Pool">${Object.entries(pools).map(([k,v])=>opt(k,v,q.pool)).join('')}</select>
    ${q.pool==='custom'?`<input id="d25Codes" aria-label="指定代码" placeholder="六位代码，用空格分开" maxlength="1000" value="${e(q.codes)}">${btn('apply','载入')}`:''}
    ${s.view==='daily'?`<select id="d25Years" aria-label="补缺区间">${years(q.years)}</select>`:''}
    ${['actions','minutes'].includes(s.view)&&p.rows.length?`<select id="d25Focus" aria-label="选择股票">${p.rows.map(r=>opt(r.code,r.code+' '+r.name,q.code)).join('')}</select>`:''}
    <span class="dim">共 ${p.total} 只</span>
    ${p.pages>1?`${btn('page','上一页','btn',p.page-1,p.page<=1)}${p.page} / ${p.pages}${btn('page','下一页','btn',p.page+1,p.page>=p.pages)}`:''}
    <div class="grow"></div>${s.view==='daily'?task('all','综合更新本页')+task('daily','补齐本页日线',false,'primary'):s.view==='minutes'?task('minutes','归档近期分钟',true,'primary'):s.view==='actions'?task('actions','同步公司资料',true,'primary'):task('check','双源核价 · 本页',false,'primary')}</div>`;
  }
  function daily(p,r){
    const sum=k=>p.rows.reduce((n,x)=>n+x[k],0), total=sum('expected'),present=sum('present');
    return `<section class="d25-stats panel">${stat('目标收盘',e(p.last),e(p.first)+' 起')+stat('本页完整率',total?fmt(100*present/total,1)+'%':'—',present+' / '+total+' 条已确认')+stat('尚缺日线',sum('missing')+' 条',p.rows.filter(x=>x.missing).length+' 只待补')+stat('日线维护',p.settings.auto?'开启':'关闭',p.settings.auto?'收盘后 · 自选与持仓':'可在日线维护页开启')}</section>
    <div class="d25-grid"><section class="panel"><div class="d25-row d25-pad"><h2>日线覆盖</h2><div class="grow"></div><span class="dim">点选股票查看明细</span></div>
    ${table(['股票','最新收盘日','覆盖率','待补','状态'],p.rows.map(x=>`<tr data-d25="focus" data-v="${x.code}" class="${r.code===x.code?'d25-on':''}">
    <td>${btn('focus',e(x.name),'link',x.code)}<small>${x.code}</small></td><td>${e(x.latest||'—')}</td><td>${x.expected?fmt(100*x.present/x.expected,1)+'%':'—'}<div class="d25-meter"><i style="width:${x.expected?100*x.present/x.expected:0}%"></i></div></td>
    <td class="${x.missing?'d25-gold':'dim'}">${x.missing}</td><td>${e(x.state)}</td></tr>`).join(''))}</section>
    <section class="panel d25-pad"><div class="d25-row"><h2>${e(r.name)}</h2><span class="dim">${r.code}</span></div>
    <p>${r.present} / ${r.expected} 个有效交易日　已排除 ${r.excluded} 日</p>
    ${r.missing?`<strong class="d25-gold">缺少 ${r.missing} 个收盘日</strong><div class="d25-gaps">${r.gaps.map(d=>`<span>${d}</span>`).join('')}</div>`:note(r.expected?'所选区间的有效交易日均已有收盘数据。':'当前区间没有应补交易日，请核对上市及停复牌记录。')}
    <div class="d25-row">${task('daily','仅补此股',true)}${btn('view','证券状态','link','actions')}${btn('view','分钟档案','link','minutes')}</div>
    ${note('综合更新含双源核价、日线补缺、公司资料和分钟归档。仅处理本页，最多 '+p.cap+' 只。')}
    ${note('按交易日历与登记状态核算。'+(p.estimated?'日历未核验的年份按两市历史指数或工作日推算。':'')+(ui().live()?'资料不全时可能包含上市前日期。':'示例库只核算样本覆盖区间。'))}</section></div>`;
  }
  function candles(bars){
    const high=Math.max(...bars.map(r=>r.high)),low=Math.min(...bars.map(r=>r.low)),v=Math.max(1,...bars.map(r=>r.volume));
    const y=n=>18+134*(high-n)/(high-low||1), w=848/bars.length;
    return `<svg class="d25-chart" viewBox="0 0 920 234" role="img" aria-label="分钟价格和成交量">
    ${[0,.5,1].map(r=>`<line x1="57" x2="907" y1="${18+r*134}" y2="${18+r*134}" stroke="var(--line)"/><text x="0" y="${23+r*134}">${fmt(high-r*(high-low))}</text>`).join('')}
    ${bars.map((r,i)=>{const x=58+(i+.5)*w,width=Math.min(w*.66,23),col=!r.complete?'var(--gold)':r.close>=r.open?'var(--red)':'var(--green)';
      return `<g fill="${col}"><title>${r.time.slice(11,16)}　开 ${fmt(r.open)}　收 ${fmt(r.close)}　量 ${r.volume} 股</title><path d="M${x} ${y(r.high)}V${y(r.low)}" stroke="${col}"/>
      <rect x="${x-width/2}" y="${y(Math.max(r.open,r.close))}" width="${width}" height="${Math.max(1,Math.abs(y(r.close)-y(r.open)))}"/>
      <rect x="${x-width/2}" y="${206-r.volume*40/v}" width="${width}" height="${r.volume*40/v}" opacity=".65"/></g>`;}).join('')}
    <text x="0" y="190">成交量</text><text x="57" y="228">${bars[0].time.slice(11,16)}</text><text x="904" y="228" text-anchor="end">${bars.at(-1).time.slice(11,16)}</text></svg>`;
  }
  function minutes(r){
    const m=s.minute;
    if(!m||m.code!==r.code)return empty('读取分钟档案…');
    if(!m.rows.length)return empty('此股尚无分钟档案。联网后可归档近期数据，后续采集会按交易日累积。');
    return `<section class="panel"><div class="d25-pad"><div class="d25-row"><select id="d25Day" aria-label="归档交易日">${m.dates.map(x=>opt(x.day,x.day+' · '+x.n+' 条',m.day)).join('')}</select>
    <div class="seg">${[1,5,15,30,60].map(n=>btn('period',n+' 分',m.period===n?'on':'',n)).join('')}</div><div class="grow"></div><span class="dim">${e(m.sources.join(' / '))} · ${m.rows.length} 根</span></div>
    ${candles(m.rows)}${note('黄色为未完整覆盖的周期。按实际观测顺序绘制，缺失分钟不插值。免费源能回溯的天数有限。')}</div>
    ${table(['时间','开盘','最高','最低','收盘','成交量（股）','周期'],m.rows.slice().reverse().map(x=>`<tr><td>${x.time.slice(11,16)}</td>${['open','high','low','close'].map(k=>`<td>${fmt(x[k])}</td>`).join('')}<td>${fmt(x.volume,0)}</td><td>${x.complete?'完整':'部分'}</td></tr>`).join(''))}</section>`;
  }
  function health(p){
    const h=p.sources,c=p.pairs;
    if(!h)return empty('切换至联网行情后可查看实测延迟、稳定性、自动切换顺序及双源核价。');
    const quote=x=>x?`${fmt(x.price)}<small>${e(x.time)}</small>`:'—';
    return `<section class="panel"><div class="d25-pad"><h2>报价优先顺序　${e(h.order.join(' → ')||'暂不可用')}</h2>${note('按近期请求结果动态调整。评分以 100 分为上限，未采样时留空。核价结果仅供对照，不会覆盖本地行情。')}</div>
    ${table(['服务商','最近状态','平均耗时','成功 / 失败','重试','速度','稳定性','综合分'],h.rows.map(x=>`<tr><td>${e(x.source)}<small>${e(x.kind)}</small></td><td title="${e(x.error)}">${x.enabled?e(x.state):'未启用'}<small>${e(x.checked)}</small></td><td>${x.avg_ms==null?'—':fmt(x.avg_ms,0)+' ms'}</td><td>${x.successes} / ${x.failures}</td><td>${x.retries}</td><td>${fmt(x.speed,0)}</td><td>${fmt(x.stability,0)}</td><td><b>${fmt(x.score,0)}</b></td></tr>`).join(''))}
    ${h.rows.filter(x=>x.error).map(x=>note(e(x.source+' · '+x.error))).join('')}</section>
    <section class="panel"><div class="d25-pad"><h2>最近一次核价结果</h2>${note(c?`${e(c.checked)}　比较 ${c.total} 只 · 一致 ${c.matched} · 冲突 ${c.conflicts} · 缺失 ${c.missing} · 时间异常 ${c.delayed}${c.preopen?' · 盘前参考 '+e(c.preopen):''}`:'点击「双源核价」同时对照腾讯与新浪。')}</div>
    ${c?table(['核价对象','腾讯证券','新浪财经','结论','依据'],c.rows.map(x=>`<tr><td>${e(x.name||x.code)}<small>${e(x.code)}</small></td><td>${RadarUI.opening461.comparison(x,'tencent')||quote(x.tencent)}</td><td>${RadarUI.opening461.comparison(x,'sina')||quote(x.sina)}</td><td class="${x.status==='一致'?'dn':'d25-gold'}">${e(x.status)}</td><td>${e(x.reason)}</td></tr>`).join('')):''}</section>`;
  }
  function actions(p,r){
    return `<section class="panel d25-pad"><h2>${e(r.name)} · ${e(r.state)}</h2>${note('按事件生效日期登记，上市前、停牌至复牌前和退市后从补缺范围中排除。已有日线保留。请以交易所公告为准。')}
    <form class="d25-row" id="d25Event"><select name="kind" aria-label="证券事件"><option>停牌</option><option>复牌</option><option>上市</option><option>退市</option></select>
    <input type="date" name="day" required aria-label="生效日期" value="${p.last}"><input maxlength="100" required name="source" placeholder="来源，如公告名称" aria-label="信息来源">
    <button class="primary" ${s.busy?'disabled':''}>登记事件</button></form></section>
    <div class="d25-grid"><section class="panel"><div class="d25-pad"><h2>状态时间线</h2></div>${r.events.length?table(['生效日期','状态','记录来源',''],r.events.map(v=>`<tr><td>${v.day}</td><td>${e(v.kind)}</td><td class="d25-source">${e(v.source)}</td><td>${v.id?btn('remove','移除','link',v.id,s.busy):'—'}</td></tr>`).join('')):empty('尚无登记记录')}</section>
    <section class="panel"><div class="d25-pad"><h2>除权除息 · 每 10 股</h2>${note('资料更新　'+e(r.actionAt||'尚未同步'))}</div>
    ${r.bonuses.length?table(['日期','派息（元）','送股','转增'],r.bonuses.map(v=>`<tr><td>${e(v.date)}</td><td>${fmt(v.cash,3)}</td><td>${fmt(v.bonus)}</td><td>${fmt(v.transfer)}</td></tr>`).join('')):empty('暂无分红送转记录')}</section></div>`;
  }
  function auto(p){
    const a=p.settings;
    const check=(k,name,desc)=>`<label><input type="checkbox" name="${k}" ${a[k]?'checked':''}><div><strong>${name}</strong>${note(desc)}</div></label>`;
    return `<div class="d25-grid"><form class="panel d25-pad" id="d25Auto"><h2>收盘后维护自选和持仓</h2>
    ${check('auto','启用日线维护','北京时间 16:00 后空闲时执行，休市日补上次收盘。排除黑名单。')}
    <div class="d25-row">日线回溯区间 <select name="years">${years(a.years)}</select></div>
    ${check('actions','同步除权除息与上市资料','按来源更新分红送转与复权因子，失败时保留已有记录。')}
    ${check('minutes','保留近期分钟行情','随采集日期累积。启用后网络流量和本地占用会增加。')}
    <button class="primary" ${ui().live()&&!s.busy?'':'disabled'}>保存维护设置</button></form>
    <section class="panel d25-pad"><h2>运行条件</h2>${note('软件需保持运行并切到联网行情。每页 40 只，完成后继续下一页。失败时分别等待 5、10 分钟再试，单次启动同一收盘日最多三轮。')}
    ${note('中途停止将保留已写入的记录，并暂停本次运行当日的自动任务。重新保存设置可恢复。')}
    ${note('免费接口可能限流或截断历史。保留未返回日期，绝不生成虚构收盘价。证券状态可在核对公告后登记。')}</section></div>`;
  }
  function body(){
    const p=s.panel,r=focus();
    const top=`<div class="d25-row"><div class="seg">${Object.entries(views).map(([k,t])=>btn('view',t,s.view===k?'on':'',k)).join('')}</div><div class="grow"></div>${nav('center17','数据中心')}${nav('assets25','ETF 与北交所')}${btn('reload',ui().icon('refresh',15)+' 刷新')}</div>
    ${s.error?`<div class="notice d25-gold">${e(s.error)}</div>`:''}`;
    if(!p)return top+(s.error?'':empty('正在读取本地档案…'));
    const inner=s.view==='auto'?auto(p):s.view==='health'?health(p):!r?empty('当前范围暂无股票。可选择「本地沪深股票」或输入指定代码。'):s.view==='minutes'?minutes(r):s.view==='actions'?actions(p,r):daily(p,r);
    return top+scope(p)+(!ui().live()?note('示例库 · 仅供熟悉操作，切换至联网行情即可下载和维护实盘数据。'):'')+report(p)+inner;
  }
  function paint(){
    if(!root())return;
    const y=root().querySelector('.d25-list')?.scrollTop;
    root().innerHTML=body();
    if(y&&s.view==='daily'&&root().querySelector('.d25-list'))root().querySelector('.d25-list').scrollTop=y;
  }
  async function load(){
    const mem=s,n=++s.serial;
    try{
      const p=await ui().call('data25',s.query);
      if(mem!==s||n!==s.serial)return;
      s.panel=p;s.busy=p.busy;s.error='';
      if(p.code!==s.query.code)s.day='';
      Object.assign(s.query,{page:p.page,code:p.code,years:s.query.years||p.settings.years});
      s.lastQuery={...s.query};
      if(s.view==='minutes'&&p.code){
        const m=await ui().call('minuteHistory25',{code:p.code,day:s.day,period:s.period});
        if(mem!==s||n!==s.serial)return;
        s.minute=m;
      }
    }catch(err){
      if(mem!==s||n!==s.serial)return;
      s.error=err.message;
      if(s.panel && s.lastQuery)s.query={...s.lastQuery};
      else if(s.query.pool==='custom'){s.query={pool:'watch',page:1,codes:'',code:''};}
    }
    paint();
  }
  const pageHtml=()=>`<div id="data25View">${body()}</div>`;
  const openPage=(params={})=>{
    if(params?.code)Object.assign(s.query,{code:params.code,codes:params.code,pool:'custom',page:1});
    if(params?.view in views)s.view=params.view;
    load();
  };
  const onMessage=msg=>{
    if(!root())return;
    if(msg.progress25){
      if(!s.busy&&s.panel){s.busy=true;s.panel.progress=msg.progress25;paint();}
      const elem=document.getElementById('d25Progress');if(elem)elem.textContent=msg.progress25;
    }
    if(msg.ready25)load();
  };
  async function run(op,args={}){
    const mem=s;
    try{await ui().call(op,args);if(mem===s)await load();}
    catch(err){if(mem===s)ui().toast(err.message);}
  }
  RadarUI.events.onPage('data25', 'click',ev=>{
    const el=ev.target.closest('#data25View [data-d25]');if(!el)return;
    const {d25:k,v}=el.dataset,q=s.query;
    if(k==='view'){s.view=v;s.day='';}
    if(k==='apply'){q.codes=document.getElementById('d25Codes').value.trim();q.page=1;}
    if(k==='focus'){q.code=v;s.day='';}
    if(k==='period')s.period=Number(v);
    if(k==='page')q.page=Number(v);
    if(k==='stop')return run('stopData25');
    if(k==='remove'){if(window.confirm('移除这条手动记录并重新核算待补日期？'))run('state25',{code:q.code,remove:Number(v)});return;}
    if(k==='one'||k==='task'){
      const input=document.getElementById('d25Codes');
      if(input&&input.value.trim()!==q.codes)return ui().toast('代码已修改，请先载入范围');
      return run('startData25',k==='one'?{pool:'custom',years:q.years,codes:q.code,kind:v}:{...q,kind:v});
    }
    load();
  });
  RadarUI.events.onPage('data25', 'change',ev=>{
    if(!ev.target.closest('#data25View'))return;
    const {id,value}=ev.target,q=s.query;
    if(id==='d25Pool'){q.pool=value;q.page=1;if(value==='custom')q.codes=q.codes||q.code||'600519';}
    else if(id==='d25Years')q.years=Number(value);
    else if(id==='d25Focus'){q.code=value;s.day='';}
    else if(id==='d25Day')s.day=value;
    else return;
    load();
  });
  RadarUI.events.onPage('data25', 'keydown',ev=>{
    if(ev.target.id==='d25Codes'&&ev.key==='Enter')root().querySelector('[data-d25=apply]').click();
  });
  RadarUI.events.onPage('data25', 'submit',ev=>{
    const id=ev.target.id;
    if(!['d25Auto','d25Event'].includes(id))return;
    ev.preventDefault();
    const x=new FormData(ev.target);
    if(id==='d25Auto')run('settings25',{settings:{auto:x.has('auto'),actions:x.has('actions'),minutes:x.has('minutes'),years:Number(x.get('years'))}});
    else run('state25',{code:s.query.code,...Object.fromEntries(x)});
  });

  RadarUI.Studio.register('data25', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
