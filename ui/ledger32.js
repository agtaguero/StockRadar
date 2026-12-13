/* Daily membership and confirmed bars have separate selection and availability rules. */
(() => {
  'use strict';
  const ui=()=>window.RadarUI, $=id=>document.getElementById(id), root=()=>$('ledger32View');
  const esc=t=>ui().esc(t), icon=(k,n=15)=>ui().icon(k,n), count=x=>ui().fmt(x,0);
  const action=(k,label,v='',cls='link',off=false)=>
    `<button type="button" data-l32="${k}" data-val="${esc(v)}" class="${cls}" ${off?'disabled':''}>${label}</button>`;
  const tabs=(k,choices,v)=>`<div class="seg">${Object.entries(choices).map(([key,label])=>
    action(k,label,key,key===v?'on':'')).join('')}</div>`;
  const option=(v,label,current)=>`<option value="${esc(v)}" ${v===current?'selected':''}>${esc(label)}</option>`;
  const metric=(label,value,cls='')=>`<div><small>${label}</small><strong class="${cls}">${value}</strong></div>`;
  const span=d=>d.first?esc(d.first===d.last?d.first:d.first+' 至 '+d.last):'暂无记录';
  const pools={local:'本地股票',watch:'我的自选',positions:'手动持仓'};
  const filters={all:'全部',changed:'仅资格变化',eligible:'当日可选',excluded:'当日排除'};
  const stock=code=>/^\d{6}$/.test(code);
  const poolQuery=(pool='local')=>({pool,day:'',code:'',filter:'all',page:1});
  const barsQuery=()=>({code:'',day:'',revisedOnly:false,page:1});
  let s;
  window.resetLedger32=()=>{
    s={tab:'pool',pool:poolQuery(),bars:barsQuery(),data:null,picked:0,busy:false,dirty:false,error:'',serial:0};
    root()?.replaceChildren();
  };
  window.resetLedger32();

  function toolbar(){
    const pool=s.tab==='pool',x=s[s.tab],d=s.data;
    const options=Object.entries(pools).map(([v,label])=>option(v,label,x.pool)).join('');
    const day=x.day||d?.day||'';
    const codeLabel=pool?'股票代码':'证券代码';
    const symbols=s.busy?[]:ui().state().quotes.filter(q=>stock(q.code)||(!pool&&/^(sh|sz)\d{6}$/.test(q.code)));
    const capture=`<span title="${esc(d?.captureHint)}">${action('capture',icon('save')+'今日留档','','btn',!d?.canCapture)}</span>`;
    return `<div class="l32-line l32-tools">
      ${tabs('tab',{pool:'股票池成员',bars:'日线版本'},s.tab)}
      ${ui().live()?ui().tag('本地记录','good'):ui().tag('合成演示','wait')}
      <div class="grow"></div>
      ${action('joint',icon('joint30')+'联合回测','','btn')}
      ${action('replay',icon('replay32')+'历史池回测','','btn')}
    </div>
    <form class="l32-line" id="l32Form">
      ${pool?`<select id="l32Pool" aria-label="股票池">${options}</select>`:''}
      <label>${codeLabel}<input id="l32Code" maxlength="${pool?6:8}" autocomplete="off" list="l32Names"
        placeholder="${pool?'选填':'代码'}" value="${esc(x.code)}"></label>
      <datalist id="l32Names">${symbols.map(q=>`<option value="${esc(q.code)}">${esc(q.name)}</option>`).join('')}</datalist>
      <label>${pool?'归档日期':'日线日期'}<input type="date" id="l32Day" value="${esc(day)}"></label>
      <button type="submit" class="primary">${icon('search')}查询</button>
      ${action('clear',pool?'重置查询':'全部日期')}
      <div class="grow"></div>
      ${pool?capture:tabs('revised',{all:'全部版本',multi:'仅多版日期'},x.revisedOnly?'multi':'all')}
    </form>`;
  }

  function pager(d){
    if(d.pages<=1)return '';
    return `<div class="l32-line l32-pager">
      ${action('page','上一页',d.page-1,'btn',d.page===1)}
      <small>第 ${count(d.page)} / ${count(d.pages)} 页</small>
      ${action('page','下一页',d.page+1,'btn',d.page===d.pages)}
    </div>`;
  }

  function poolOverview(d){
    const dates=d.days, day=d.day;
    const older=dates.find(t=>t<day), newer=dates.findLast(t=>t>day);
    const dateOptions=dates.map(t=>option(t,t,day)).join('');
    const v=d.versions.map(r=>option(r.version,'第 '+r.version+' 版 · '+r.seen.slice(11,19),d.version)).join('');
    const scope=d.missing?'未留档':`创业板${d.growth?'开启':'关闭'} · 科创板${d.tech?'开启':'关闭'}`;
    return `<section class="panel l32-overview">
      <div class="l32-metrics">
        <div><h2>${pools[d.pool]} · ${esc(d.day)}</h2><small>${scope}</small></div>
        ${metric('当日可选 / 成员',d.missing?'—':count(d.eligible)+' / '+count(d.members),'l32-blue')}
        ${metric('当前可选',count(d.current))}
        ${metric('仅历史可选',count(d.removed),'l32-amber')}
        ${metric('仅当前可选',count(d.added),'l32-mint')}
      </div>
      <div class="l32-line l32-band">
        <small>已归档 ${count(dates.length)} 天</small>
        ${action('day','前一档',older,'link',!older)}
        <select aria-label="已归档日期" id="l32Dates" ${dates.length?'':'disabled'}>
          ${d.missing?option('','选择归档日',''):''}${dateOptions}
        </select>${action('day','后一档',newer,'link',!newer)}
        ${dates.length?action('day','最近一档','','link',day===d.last&&!s.pool.version):''}
        <div class="grow"></div>
        ${d.missing?'':`<small>${esc(d.source)} · 北京时间</small>
          <select aria-label="同日归档版本" id="l32Version">${v}</select>`}
      </div>
    </section>`;
  }

  function eligibility(ok,reason){
    return ok?`<span class="l32-yes">${icon('check',14)}可选</span>`:`<span class="l32-muted">${esc(reason||'已排除')}</span>`;
  }
  function members(d){
    const title=`<div class="l32-line l32-band">
      <h2>成员对照</h2><small>共 ${count(d.total)} 只</small><div class="grow"></div>
      ${tabs('filter',filters,s.pool.filter)}</div>`;
    if(d.missing)return `<div class="empty"><h3>${esc(d.day)} 没有股票池记录</h3>
      <p>${esc(d.message||'当日未留档，无法判断当时有哪些成员。')}</p>
      ${d.last?action('day','查看最近一档 · '+esc(d.last)):'<p>应用在已核验的交易日收盘后记录本地成员。错过的日期不补写。</p>'}
      </div>`;
    if(!d.rows.length)return title+`<div class="empty">${s.pool.code?'此代码在当前查询中没有记录。':s.pool.filter!=='all'?
      '没有符合筛选条件的股票。':'当日和当前股票池均无成员。'}${s.pool.code||s.pool.filter!=='all'?action('all','查看全部成员'):''}</div>`;
    const rows=d.rows.map(r=>`<tr>
      <td><b>${esc(r.code)}</b> <small>${esc(r.name)}</small></td>
      <td>${eligibility(r.eligible,r.reason||(r.member?'当日排除':'当日未加入'))}</td>
      <td>${eligibility(r.current,r.currentReason)}</td>
      <td>${r.change?ui().tag(r.change,r.eligible?'wait':'good'):'<span class="l32-muted">无变化</span>'}</td>
      <td>${action('bars','查日线'+icon('right',13),r.code)}</td>
    </tr>`).join('');
    return title+`<table class="l32-pool"><thead><tr><th>代码 / 当前简称</th><th>当日资格</th><th>当前资格</th>
      <th>资格变化</th><th>当日记录</th></tr></thead><tbody>${rows}</tbody></table>${pager(d)}`;
  }
  function poolBody(d){
    const hint=d.captureHint||'仅在已核验的交易日收盘后保存今天的本地成员。';
    return poolOverview(d)+`<section class="panel">${members(d)}</section>
      <div class="l32-line l32-hint"><small>${icon('clock',14)} ${esc(hint)}</small><div class="grow"></div>
      <small>归档首末日　${span(d)}</small></div>
      <details class="panel l32-help"><summary>如何看成员变化和同日版本</summary>
        <p>上方数字统计整个股票池。表格按代码和资格筛选。可选表示通过该池的成员与过滤检查，买入还需满足策略、数据与交易条件。</p>
        <p>两列资格分别使用归档时和当前的成员、黑名单与板块开关。简称仅供查找。缺档保持未知，不用当前名单补齐。</p>
        <p>应用在收盘后保存今日成员，手动留档也只记录今天。切换同日版本可以核对变更。历史池回测按信号日实际可见的记录重放，联合回测使用当前股票池。</p>
      </details>`;
  }

  const columns={open:'开盘',high:'最高',low:'最低',close:'收盘',volume:'成交量（股）',amount:'成交额（元）'};
  const price=new Intl.NumberFormat('en-US',{minimumFractionDigits:2,maximumFractionDigits:8});
  const number=(v,key='close')=>v==null||key==='amount'&&v===0?'—':key==='volume'?count(v):price.format(v);
  const stamp=t=>esc(t?.replace(/\.0+$/,'')||'时间未知');

  function comparison(r){
    const prev=r.previousBar,bar=r.bar;
    const changed=k=>prev&&bar&&prev[k]!==bar[k];
    const keys=Object.keys(columns);
    const line=(version,b)=>`<tr><td>第 ${version} 版</td>${keys.map(k=>
      `<td class="${changed(k)?'l32-change':''}">${number(b?.[k],k)}</td>`).join('')}</tr>`;
    const late=r.available?.slice(0,10)>r.day;
    const note=!bar?(r.reason||'此版无可用行情')+'。生效后不再沿用上一版。':
      !r.available?'可见时间未知，无法证明当日已知。':
      late?'本机在日线所属日之后才见到此版，不计入当日信号。':
      r.version===1?'这是本机记录的首版。':!prev?'上一版没有可用的量价记录。':
      keys.some(changed)?'高亮数字表示相对上一版的变化。':'本版与上一版的量价相同。';
    return `<div class="l32-focus">
      <div class="l32-line"><h2>${esc(r.day)} · 第 ${r.version} 版</h2>
        ${ui().tag(r.label,!bar?'bad':late?'wait':'good')}
        <small>${esc(r.source||'来源未知')}</small><div class="grow"></div>
        ${stock(r.code)?action('locate','定位当日成员')+action('history','资金与财报'):''}
      </div>
      <div class="l32-line l32-time"><small>本机首次见到　${stamp(r.seen)}</small>
        ${r.previousSeen?`<small>上一版首见　${stamp(r.previousSeen)}</small>`:''}
        <small>北京时间</small>
      </div>
      <table class="l32-prices"><thead><tr><th>不复权</th>${Object.values(columns).map(t=>`<th>${t}</th>`).join('')}</tr></thead>
        <tbody>${r.version>1?line(r.version-1,prev):''}${line(r.version,bar)}</tbody></table>
      <div class="l32-line l32-note">
        <span class="${!bar||late||!r.available?'l32-amber':'l32-blue'}">${esc(note)}</span>
        <div class="grow"></div><small>${bar?'最早可见':'变更生效'}　${stamp(r.available)}</small>
      </div></div>`;
  }
  function barsBody(d){
    const label=d.name&&d.code!==d.name?d.code+'　'+d.name:d.code||'暂无日线记录';
    const top=`<section class="panel l32-overview l32-metrics l32-bar-metrics">
      <div><h2>${esc(label)}</h2><small>日线首末日　${span(d)}</small></div>
      ${metric('有记录的日期',count(d.days))}${metric('多版日期',count(d.changedDays),'l32-amber')}
      ${metric('查询结果（版）',count(d.total),'l32-blue')}
    </section>`;
    const help=`<details class="panel l32-help"><summary>修订、基线与缺失如何影响回测</summary>
      <p>日线日期是行情所属日。本机首次见到旧行情的时间可能晚得多。升级时建立的基线从升级时起有据可查，不能提前使用。</p>
      <p>同一日期的首版、修订、撤回、删除和恢复按版本排列。多版日期包含这些变动，价格可能未变。高亮表示相邻两版数值不同，缺失字段显示为「—」。</p>
      <p>历史池回测按每个信号截止时刻取当时可见的版本。无可用版本时保留缺口，联合回测则按当前行情重算。</p>
    </details>`;
    if(!d.rows.length){
      const msg=!d.code?'当前库还没有日线版本，可在数据中心更新已确认的日线。':
        !d.days?'该代码没有日线版本。请核对代码，或在数据中心更新已确认的日线。':
        s.bars.revisedOnly?'当前范围内没有多版日期。可查看全部版本核对单版或缺失记录。':
        '所选日期没有日线版本。请核对休市、停牌或尚未采集等情况，不能用邻近日期替代。';
      return top+`<div class="panel empty"><h3>未找到匹配的日线</h3><p>${esc(msg)}</p>
        ${!d.days?action('center','打开数据中心'):s.bars.revisedOnly?action('revised','查看全部版本','all'):action('clear','查看全部日期')}</div>`+help;
    }
    const rows=d.rows.map((r,i)=>`<button type="button" data-l32="pick" data-val="${i}" aria-pressed="${s.picked===i}" class="l32-row">
      <span>${esc(r.day)}　<small>v${r.version}</small></span>
      <span class="${!r.bar?'l32-amber':r.version>1?'l32-blue':''}">${esc(r.label)}</span>
      <span>${number(r.bar?.close)}</span><span>${number(r.previousBar?.close)}</span>
      <span>${stamp(r.seen)}</span><span>${esc(r.source||'来源未知')}</span>
    </button>`).join('');
    return top+`<section class="panel">${comparison(d.rows[s.picked])}
      <div class="l32-row l32-head"><span>日线日期 / 版本</span><span>记录类型</span>
        <span>收盘</span><span>上一版收盘</span><span>首次见到</span><span>来源 · 点行对照</span></div>
      ${rows}${pager(d)}</section>`+help;
  }

  function markup(){
    const status=s.error?`<div role="alert" class="panel empty l32-amber">${esc(s.error)}${action('reset','恢复默认查询')}</div>`:
      !s.data||s.busy?'<div class="panel empty" role="status">正在读取本地记录…</div>':
      s.tab==='pool'?poolBody(s.data):barsBody(s.data);
    return toolbar()+`<div id="l32Results">${status}</div>`;
  }
  function draw(){
    if(!root())return;
    root().innerHTML=markup();
    root().toggleAttribute('aria-busy',s.busy);
    $('l32Form').inert=s.busy;
  }
  async function load(changes={},capture=false){
    const mem=s, serial=++s.serial, pool=s.tab==='pool',x=s[s.tab];
    Object.assign(x,changes);
    s.error='';s.busy=true;s.dirty=false;s.picked=0;s.data=null;
    draw();
    try{
      const d=await ui().call(capture?'capturePool32':pool?'pool32':'bars32',capture?{pool:x.pool}:x);
      if(s!==mem||s.serial!==serial)return;
      if(pool?d.demo===ui().live():d.mode!==ui().state().mode)throw Error('已切换行情库，请重新查询。');
      if(capture)s.pool=poolQuery(d.pool);
      else if(!pool){
        x.code=d.code;
        if(x.version){
          const i=d.rows.findIndex(r=>r.version===x.version&&r.day===x.day);
          if(i<0)throw Error('该日期没有找到指定的日线版本，请重新查询。');
          s.picked=i;
        }
      }
      s.data=d;
      s[s.tab].page=d.page;
    }catch(e){
      if(s===mem&&s.serial===serial)s.error=e.message;
    }finally{
      if(s===mem&&s.serial===serial){s.busy=false;draw();}
    }
  }
  window.ledger32Page=()=>`<div id="ledger32View">${markup()}</div>`;
  window.enterLedger32=(p={})=>{
    if(Object.keys(p).length){
      s.tab=p.tab==='bars'?'bars':'pool';
      const pool=Object.hasOwn(pools,p.pool)?p.pool:s.pool.pool;
      if(pool!==s.pool.pool||s.tab==='pool')s.pool=poolQuery(pool);
      if(s.tab==='bars')s.bars=barsQuery();
      const x=s[s.tab];
      x.day=p.date||p.day||'';
      x.code=p.code||'';
      if(x.day&&Number(p.version)>0)x.version=Number(p.version);
    }
    load();
  };
  window.receiveLedger32=msg=>{
    if(!root()||s.dirty||s.busy||s.error)return;
    if((msg.state&&!s.data)||(msg.poolChanged32&&s.tab==='pool')||msg.refreshDone30)load();
  };

  function fields(){
    const code=$('l32Code').value.trim(),day=$('l32Day').value;
    const sameDay=s.data?.day===day;
    return {code,day:sameDay?s[s.tab].day:day,version:sameDay&&s.tab==='pool'?s.pool.version:undefined,page:1};
  }
  document.addEventListener('input',e=>{
    if(!['l32Code','l32Day'].includes(e.target.id)||s.busy)return;
    s.dirty=true;
    $('l32Results').innerHTML='<div class="panel empty">条件已修改，请点击查询。</div>';
  });
  document.addEventListener('submit',e=>{
    if(e.target.id!=='l32Form')return;
    e.preventDefault();
    if(!s.busy)load(fields());
  });
  document.addEventListener('change',e=>{
    if(s.busy)return;
    const v=e.target.value;
    if(e.target.id==='l32Pool')return load({...fields(),pool:v,filter:'all',version:undefined});
    if(e.target.id==='l32Dates'&&v)return load({day:v,version:undefined,page:1});
    if(e.target.id==='l32Version')return load({day:s.data.day,version:Number(v),page:1});
  });
  document.addEventListener('click',e=>{
    const button=e.target.closest('#ledger32View [data-l32]');
    if(!button||button.disabled||s.busy)return;
    const {l32:key,val:v}=button.dataset,d=s.data,pool=s.pool.pool;
    const r=s.tab==='bars'?d?.rows[s.picked]:null;
    switch(key){
      case 'tab':s.tab=v;return load();
      case 'clear':return load(s.tab==='pool'?{...poolQuery(pool),version:undefined}:{...fields(),day:'',version:undefined});
      case 'reset':s[s.tab]=s.tab==='pool'?poolQuery():barsQuery();return load();
      case 'capture':return load({},true);
      case 'day':return load({day:v,version:undefined,page:1});
      case 'filter':return load({filter:v,page:1});
      case 'all':return load({code:'',filter:'all',page:1});
      case 'revised':return load({...fields(),revisedOnly:v==='multi'});
      case 'bars':return ui().navigate('ledger32',{tab:'bars',pool,day:d.day,code:v});
      case 'locate':return ui().navigate('ledger32',{tab:'pool',pool,day:r.day,code:r.code,
        version:s.pool.day===r.day?s.pool.version:undefined});
      case 'history':return ui().navigate('history30',{kind:'stock',code:r.code,day:r.day});
      case 'center':return ui().navigate('center17');
      case 'joint':{
        const code=$('l32Code').value.trim();
        return ui().navigate('joint30',s.tab==='bars'&&stock(code)?{code}:{pool});
      }
      case 'replay':return ui().navigate('replay32',{pool});
      case 'page':
        $('main').scrollTop=0;
        return load({page:Number(v),version:s.tab==='pool'?s.pool.version:undefined});
      case 'pick':
        s.picked=Number(v);
        if(s.bars.day)s.bars.version=d.rows[s.picked].version;
        root().querySelector('[aria-pressed=true]').setAttribute('aria-pressed','false');
        button.setAttribute('aria-pressed','true');
        root().querySelector('.l32-focus').outerHTML=comparison(d.rows[s.picked]);
        root().querySelector('.l32-focus').scrollIntoView({block:'nearest'});
    }
  });
})();
