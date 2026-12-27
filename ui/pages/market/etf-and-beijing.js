/* Dedicated ETF and Beijing Stock Exchange browser. Keep 0.001 fund ticks visible. */
(() => {
  'use strict';
  const ui=()=>RadarUI, $=id=>document.getElementById(id), root=()=>$('assets25View');
  const esc=x=>ui().esc(x), ico=(k,n=16)=>ui().icon(k,n), num=(v,n=2)=>ui().fmt(v,n);
  const tone=x=>x>0?'up':x<0?'dn':'dim', digits=r=>r.market==='bj'?2:3;
  const exchange={sh:'沪',sz:'深',bj:'北'}, labels={etf:'沪深 ETF',bj:'北交所',watch:'独立自选'};
  const sign=(v,n)=>v==null?'—':(v>0?'+':'')+num(v,n);
  const brief=n=>n==null?'—':n>=1e8?num(n/1e8)+'亿':n>=1e4?num(n/1e4)+'万':num(n,0);
  const action=(key,title,value='',cls='btn',disabled=false)=>
    `<button type="button" data-as25="${key}" data-val="${esc(value)}" class="${cls}" ${disabled?'disabled':''}>${title}</button>`;
  let state;
  const resetPage=()=>{
    clearTimeout(state?.timer);
    state={tab:'etf',code:'',page:0,query:'',data:null,period:60,busy:false,stopping:false,
      version:0,note:'',error:'',progress:'',timer:null};
  };
  resetPage();

  function controls(s,d){
    const tabs=Object.entries(labels).map(([k,v])=>action('tab',v+' · '+d.counts[k],k,d.tab===k?'on':'')).join('');
    const liveButtons=s.busy?action('stop',s.stopping?'停止中…':'停止刷新','','btn',s.stopping):
      (d.tab==='watch'?'':action('catalog',ico('database')+'更新名录'))+
      action('refresh',ico('refresh')+'刷新本页','','primary',!d.rows.length);
    return `<div class="a25-line a25-tools"><div class="seg">${tabs}</div>
        <div class="a25-line">${ui().tag(d.demo?'示例数据 · 本地合成':'联网行情 · 手动刷新',d.demo?'wait':'good')}
        ${d.demo?'':liveButtons}</div></div>
        ${s.error||s.busy||s.note?`<div id="a25-info" class="${s.error?'gold':'blue'}" role="status">${esc(s.error||(s.busy?s.progress:s.note))}</div>`:''}`;
  }
  function listing(s,d){
    const empty=d.tab==='watch'&&!s.query?'还没有独立自选。选择 ETF 或北交所股票后，点击「加入自选」。':
      d.demo?'未找到本地样例。试试 510300、159915 或 920185。':'没有匹配项。请切换名录或输入完整的六位代码。';
    const list=d.rows.map(r=>{
      const q=r.quote;
      return `<button type="button" data-as25="select" data-val="${r.code}" class="a25-row" aria-pressed="${r.code===d.focus}"
          title="${esc(r.name+' · '+(q?q.time+' '+RadarUI.sourceLabel(q.source)+' '+q.quality:'未加载报价'))}">
        <span><b>${esc(r.name)}</b><small>${exchange[r.market]} ${r.code} ${r.watched?ico('star',12):''}
          ${q?.quality==='已过期'?'<em>历史</em>':''}</small></span>
        <strong class="${tone(q?.pct)}">${num(q?.price,digits(r))}</strong>
        <span class="${tone(q?.pct)}">${ui().pct(q?.pct)}</span><span>${brief(q?.amount)}</span></button>`;
    }).join('');
    return `<section class="panel a25-list">
      <form id="a25-search" role="search">${ico('search')}
        <input id="a25-query" type="search" placeholder="证券名称、六位代码或北交所旧代码" aria-label="搜索 ETF 与北交所股票" autocomplete="off" maxlength="40" value="${esc(s.query)}">
        ${s.query?action('clear','清空','','link'):''}
      </form>
      <div class="a25-row a25-head"><span>证券 / 代码</span><span>最新价</span><span>涨跌幅</span><span>成交额</span></div>
      <div id="a25-scroll">${list||`<div class="a25-none">${empty}</div>`}</div>
      <div class="a25-line a25-foot"><small>共 ${d.total} 只${d.demo?' · 模拟样例':d.tab==='watch'?' · 独立自选':d.listed?' · 名录 '+esc(d.listed.slice(0,10)):' · 本地名录'}</small>
        ${d.pages>1?`<div class="a25-line">${action('page','上一页',d.page-1,'link',d.page===0)}
          <small>${d.page+1} / ${d.pages}</small>${action('page','下一页',d.page+1,'link',d.page+1===d.pages)}</div>`:''}
      </div></section>`;
  }

  // Coordinates are calculated from raw prices, including the third ETF decimal.
  function chart(s,d,r){
    const bars=d.bars.slice(-s.period), n=bars.length;
    if(!n)return `<div class="a25-none">${ico('market',28)}
      <b>暂无已收盘日线</b>${r.unlisted?'请刷新核验代码。行情源返回有效报价后即可加入自选。':
         '刷新本页会更新列表报价，并加载所选证券的日线。'}仅展示已确认收盘的数据。</div>`;
    const price=v=>num(v,digits(r)), lo=Math.min(...bars.map(b=>b.low)),hi=Math.max(...bars.map(b=>b.high));
    const margin=Math.max((hi-lo)*.08,hi*.0008), top=hi+margin, spread=hi-lo+2*margin;
    const y=p=>12+(top-p)*206/spread, step=538/n, x=i=>14+(i+.5)*step;
    const w=Math.min(15,step*.64), maxVol=Math.max(1,...bars.map(b=>b.volume));
    const grid=Array.from({length:5},(_,i)=>{
      const p=top-i*spread/4;
      return `<path class="a25-grid" d="M14 ${y(p)}H552"/><text x="616" y="${y(p)+4}" text-anchor="end">${price(p)}</text>`;
    }).join('');
    const candles=bars.map((b,i)=>{
      const px=x(i), c=b.close>b.open?'#ff6775':b.close<b.open?'#21c79b':'#96aac7';
      const h=54*b.volume/maxVol;
      return `<g fill="${c}"><path d="M${px} ${y(b.high)}V${y(b.low)}" stroke="${c}"/>
        <rect x="${px-w/2}" y="${y(Math.max(b.open,b.close))}" width="${w}" height="${Math.max(1.2,Math.abs(y(b.open)-y(b.close)))}"/>
        <rect x="${px-w/2}" y="${287-h}" width="${w}" height="${h}" opacity=".68"/></g>`;
    }).join('');
    const ma=(k,color)=>{
      const points=bars.map((_,i)=>{
        const e=d.bars.length-n+i+1;
        if(e<k)return '';
        const p=d.bars.slice(e-k,e).reduce((a,b)=>a+b.close,0)/k;
        return `${x(i)},${y(p)}`;
      }).join(' ');
      return `<polyline clip-path="url(#a25-clip)" points="${points}" fill="none" stroke="${color}" stroke-width="1.6"/>`;
    };
    const axis=[...new Set([0,Math.floor((n-1)/2),n-1])].map(i=>
      `<text x="${i===0?14:i===n-1?552:x(i)}" y="308" text-anchor="${i===0?'start':i===n-1?'end':'middle'}">${esc(bars[i].date)}</text>`).join('');
    return `<div class="a25-line a25-chart-head"><div class="a25-line">
        <b>日 K</b><small>不复权</small>${d.bars.length>=5?'<small class="gold">MA5</small>':''}
        ${d.bars.length>=20?'<small class="blue">MA20</small>':''}</div>
        <div class="seg">${[20,60,120].map(p=>action('period',p+' 日',p,p===s.period?'on':'')).join('')}</div></div>
      <div id="a25-values">${values(bars[n-1],r)}</div>
      <svg id="a25-candles" viewBox="0 0 624 316" preserveAspectRatio="none" role="img" aria-label="日线与成交量，左右方向键查看每日数据" tabindex="0">
        <defs><clipPath id="a25-clip"><rect x="14" y="12" width="538" height="206"/></clipPath></defs>
        ${grid}<path class="a25-grid" d="M14 287H552"/><text x="616" y="250" text-anchor="end">成交量</text>
        ${candles}${ma(5,'#edbb65')}${ma(20,'#659fff')}${axis}
        <path id="a25-cursor" d="" stroke="#9aacc5" stroke-dasharray="3 3"/>
      </svg>
      <small class="a25-caption">已收盘 ${n} 根 · ${esc([...new Set(bars.map(b=>RadarUI.sourceLabel(b.source)))].join(' / '))} · ${d.bars.length===1?'点击「刷新此项」加载历史日线':'移动鼠标查看每日数据'}</small>`;
  }
  function values(b,r){
    return `<b>${esc(b.date)}</b> ${[['开',b.open],['高',b.high],['低',b.low],['收',b.close]].map(([k,v])=>
      `<span>${k} ${num(v,digits(r))}</span>`).join('')} <span>量 ${brief(b.volume)}${r.market==='bj'?'股':'份'}</span>`;
  }
  function details(s,d){
    const r=d.rows.find(row=>row.code===d.focus);
    if(!r)return `<section class="panel a25-none">${ico('market',32)}<b>请选择证券</b>在左侧切换名录或搜索代码</section>`;
    const q=r.quote, n=digits(r), fund=r.market!=='bj';
    const fields=[['今开',num(q?.open,n)],['最高',num(q?.high,n)],['最低',num(q?.low,n)],['昨收',num(q?.prev,n)],
                  ['成交额',brief(q?.amount)+(q?'元':'')],['成交量',brief(q?.volume)+(q?(fund?'份':'股'):'')]];
    const tag=q?.quality==='已过期'?'历史收盘':q?.quality;
    return `<section class="panel a25-detail">
      <div class="a25-intro">
        <div class="a25-line"><div class="a25-name"><h2>${esc(r.name)}</h2>
          <small>${fund?exchange[r.market]+'市 ETF':'北交所股票'} · ${r.code}${r.old?' · 原 '+r.old:''}</small></div>
          <div class="a25-line">${d.demo?'':action('single',ico('refresh')+'刷新此项',r.code,'link',s.busy)}
          ${action(r.watched?'remove':'add',ico('star')+(r.watched?'移出自选':'加入自选'),r.code,r.watched?'btn gold':'btn',!!r.unlisted)}</div></div>
        <div class="a25-price ${tone(q?.pct)}"><strong>${num(q?.price,n)}</strong>
          <b>${q?sign(q.price-q.prev,n):'—'}</b><b>${ui().pct(q?.pct)}</b>
          ${ui().tag(tag||'待刷新',q&&q.quality!=='已过期'&&!d.demo?'good':'wait')}</div>
        <small class="a25-source">${q?esc(RadarUI.sourceLabel(q.source))+' · '+esc(q.time)+' 北京时间'+(d.demo?' · 仅供演示':' · 本地缓存'):'尚无有效报价，请刷新行情。'}</small>
        <div class="a25-stats">${fields.map(([k,v])=>`<div><small>${k}</small><b>${v}</b></div>`).join('')}</div>
      </div>
      ${chart(s,d,r)}
    </section>`;
  }
  function markup(){
    const s=state,d=s.data;
    if(!d)return `<div class="empty">${esc(s.error||'正在读取行情缓存…')}</div>`;
    return controls(s,d)+`<div class="a25-columns">${listing(s,d)}${details(s,d)}</div>
      <small class="a25-guidance">${d.demo?'本地合成样例仅供演示，切换到联网行情后可更新名录和报价。':
      esc(d.session)+' · 行情可能延迟。刷新本页仅加载所选证券的日线。'} 独立自选不参与沪深 A 股选股或交易。</small>`;
  }
  function draw(reset=false){
    const el=root();if(!el)return;
    const search=$('a25-query'), focus=search&&document.activeElement===search;
    const start=search?.selectionStart,end=search?.selectionEnd,scroll=$('a25-scroll')?.scrollTop||0;
    el.innerHTML=markup();
    if(!reset&&$('a25-scroll'))$('a25-scroll').scrollTop=scroll;
    if(focus&&$('a25-query')){$('a25-query').focus();$('a25-query').setSelectionRange(start,end);}
    const svg=$('a25-candles');if(!svg)return;
    const d=state.data,r=d.rows.find(row=>row.code===d.focus),bars=d.bars.slice(-state.period);
    let i=bars.length-1;
    function cursor(k,hide=false){
      i=Math.max(0,Math.min(k,bars.length-1));
      $('a25-values').innerHTML=values(bars[i],r);
      $('a25-cursor').setAttribute('d',hide?'':`M${14+(i+.5)*538/bars.length} 12V287`);
    }
    svg.onpointermove=e=>{
      const box=svg.getBoundingClientRect();
      cursor(Math.floor(((e.clientX-box.left)*624/box.width-14)*bars.length/538));
    };
    svg.onpointerleave=()=>cursor(bars.length-1,true);
    svg.onkeydown=e=>{
      if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();cursor(i+(e.key==='ArrowLeft'?-1:1));}
    };
  }
  async function load(s,reset=false){
    if(s!==state||!root())return;
    if(document.hidden){s.deferred={reset};return;}
    s.deferred=null;
    const version=s.loading=++s.version;
    try{
      const d=await ui().call('assets25',{tab:s.tab,code:s.code,query:s.query,page:s.page});
      if(s!==state||version!==s.version)return;
      Object.assign(s,{data:d,code:d.focus,tab:d.tab,page:d.page,busy:d.busy,progress:d.progress});
      draw(reset);
    }catch(e){if(s===state&&version===s.version){s.error=e.message;draw();}}
    finally{if(s.loading===version)s.loading=null;}
  }
  const pageHtml=()=>`<div id="assets25View">${markup()}</div>`;
  const openPage=(params={})=>{
    const s=state;
    if(params.tab||params.code)Object.assign(s,{tab:params.tab||'etf',query:params.code||'',code:'',page:0,error:'',note:''});
    load(s,true);
  };
  const onMessage=msg=>{
    const s=state;
    if(msg.assetProgress25){s.progress=msg.assetProgress25;if($('a25-info'))$('a25-info').textContent=s.progress;}
    if(msg.assetDone25){
      Object.assign(s,{busy:false,stopping:false,progress:'',note:msg.assetNote25||'',error:msg.assetError25||''});
      if(root())load(s);
    }
  };
  function cancelSearch(){
    clearTimeout(state.timer);state.timer=null;
  }
  function search(input){
    const s=state;cancelSearch();
    Object.assign(s,{query:input.value,page:0,code:'',error:'',note:''});
    s.version++;
    s.timer=setTimeout(()=>{s.timer=null;load(s,true);},120);
  }
  RadarUI.events.onPage('assets25', 'input',e=>{if(e.target.id==='a25-query'&&!e.isComposing)search(e.target);});
  RadarUI.events.onPage('assets25', 'compositionend',e=>{if(e.target.id==='a25-query')search(e.target);});
  RadarUI.events.onPage('assets25', 'submit',e=>{
    if(e.target.id==='a25-search'){e.preventDefault();cancelSearch();load(state,true);}
  });
  RadarUI.events.onPage('assets25', 'click',async e=>{
    const btn=e.target.closest('#assets25View [data-as25]');if(!btn)return;
    const s=state,{as25:key,val:v}=btn.dataset;
    cancelSearch();s.error=s.note='';
    try{
      switch(key){
        case 'tab':case 'clear':
          Object.assign(s,{tab:v||s.tab,query:'',code:'',page:0});return load(s,true);
        case 'page':s.code='';s.page=Number(v);return load(s,true);
        case 'select':s.code=v;return load(s);
        case 'period':s.period=Number(v);return draw();
        case 'add':case 'remove':
          await ui().call(key==='add'?'assetAdd25':'assetRemove25',{code:v});
          return load(s);
        case 'stop':s.stopping=true;draw();return await ui().call('assetStop25');
        case 'catalog':case 'refresh':case 'single':
          if(s.busy)return;
          s.version++;s.busy=true;s.progress='正在连接行情源…';draw();
          await ui().call(key==='catalog'?'assetCatalog25':'assetRefresh25',{
            tab:s.tab,code:s.data.focus,codes:key==='single'?[v]:s.data.rows.map(r=>r.code)});
      }
    }catch(e){if(s===state){s.busy=s.stopping=false;s.error=e.message;draw();}}
  });
  RadarUI.Studio.register('assets25', {
    page: pageHtml, enter: openPage, leave: cancelSearch, receive: onMessage, reset: resetPage,
    onMinute(){
      const s=state;
      if(s.deferred)load(s,s.deferred.reset);
      else if(s.data&&!s.data.demo&&!s.busy&&!s.loading&&!s.timer&&document.activeElement!==$('a25-query'))load(s);
    }
  });
})();
