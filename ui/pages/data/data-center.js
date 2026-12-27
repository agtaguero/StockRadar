(() => {
  'use strict';
  let data, serial=0, scope='watch', limit=150;
  const at=()=>RadarUI.here()==='center17';
  const resetPage=()=>{serial++;data=null;scope='watch';limit=150;};
  const openPage=async()=>{
    const {call,toast,render,state}=RadarUI;
    const id=++serial;
    try {
      const result=await call('center17');
      if (id!==serial||!at()) return;
      data=result;
      state().jobs=result.jobs;
      render();
    } catch (e) { toast(e.message); }
  };
  const onMessage=msg=>{
    if (!at()) return;
    if ('centerProgress' in msg) {
      const target=document.getElementById('c17progress');
      if(target) target.textContent=msg.centerProgress;
    } else if(msg.centerReady || msg.state || (msg.jobs && msg.jobs.join()!==data?.jobs?.join())) {
      // Calendar confirmation refreshes the centre before dismissing the form.
      if(msg.centerReady&&msg.state&&document.querySelector('#dates66[aria-busy]'))return;
      openPage();
    }
  };
  const pageHtml=()=>{
    const {esc,fmt,btn,icon,tag,live,state}=RadarUI;
    if(!data)return '<section class="panel empty">正在统计本地日线…</section>';
    const d=data, online=live(), busy=k=>state().jobs.includes(k);
    const button=(id,t,style='btn',pic='',disabled=false)=>`<button class="${style}" data-c17="${id}" ${disabled?'disabled':''}>${pic?icon(pic,16):''}${t}</button>`;
    const options=(list,value)=>list.map(([k,t])=>`<option value="${k}" ${value===k?'selected':''}>${t}</option>`).join('');
    const pc=d.total?Math.round(d.ready*100/d.total):0;
    const east=d.sources[2].enabled;
    const units=d.quantityFix||{};
    return `<div class="stack" id="center17View">
      <div class="line c17head"><div><strong>${online?'联网库':'示例库'}　·　${esc(d.latest||'暂无收盘日')}</strong>
      <small>按已确认的不复权日线统计，覆盖率以本地股票为准</small></div>
      ${btn('nav','历史数据体检','btn','calendar31','coverage52')}
      <div class="btns">${btn('nav','行情增强','link','data25','data25')}${button('reload','刷新统计','btn','refresh')}${btn('check17','检查数据','btn','check')}${btn('nav','备份与修复','btn','database','tools')}</div></div>
      <div class="c17cards">
      ${[['最新收盘覆盖',pc+'%',fmt(d.ready,0)+' / '+fmt(d.total,0)+' 只'],['可用日线',fmt(d.candles,0),'剔除未收盘数据'],['至少 150 根',fmt(d.deep,0)+' 只','已确认的历史日线'],['数据库占用',fmt(d.size/1048576,2)+' MB',d.cached+' 项内存缓存']].map(([t,v,s],i)=>`<div class="panel"><small>${t}</small><b>${v}</b><small>${s}</small>${i===0?`<div class="c17meter"><i style="width:${pc}%"></i></div>`:''}</div>`).join('')}
      </div>
      <section class="panel"><div class="panelTop"><h2>${icon('save',18)}日线更新</h2><div class="grow"></div>
      ${online?button('auto17',d.auto?'16:00 全市场增量已开启':'开启 16:00 全市场增量','link'):btn('switch','切换到联网行情','link','right','live')}</div>
      <div class="c17body"><div class="c17bar">
      <select id="c17scope" aria-label="更新范围" ${busy('history17')?'disabled':''}>${options([['watch','自选与持仓'],['local','本地全部股票'],['all','沪深全市场']],scope)}</select>
      <select id="c17limit" aria-label="目标日线数" ${busy('history17')?'disabled':''}>${options([[150,'近期 150 根'],[320,'近期 320 根'],[640,'近期 640 根']],limit)}</select>
      ${busy('history17')?button('stop17','暂停下载'):button('history17','一键更新','primary','save',!online)}
      <div class="grow"></div>${btn('nav','盘后扫描','link','right','sweep')}</div>
      <div id="c17progress">${esc(d.progress||d.report||(online?'选择范围后开始补充，已确认日线不会被覆盖。':'示例库仅供试用，联网后可批量下载真实历史数据。'))}</div>
      <small>自选与持仓为空时使用内置样本。跳过黑名单，暂停后可按原范围继续。全市场更新可能需要数十分钟。</small></div></section>
      <section class="panel"><div class="panelTop"><h2>${icon('activity',18)}行情源状态</h2><div class="grow"></div>${button('quality44','20 日质量','link')}
      ${online?button('east17',east?'停用东方财富':'启用东方财富','link')+button('diagnose17',busy('diagnose17')?'正在检测…':'检测三源','btn','activity',busy('diagnose17')):tag('联网后可检测')}</div>
      <div class="c17feeds">${d.sources.map((r,i)=>`<div><div class="line"><strong>${esc(r.source)}</strong>${tag(!r.enabled?'备用关闭':r.state,r.error?'bad':r.successes?'good':'')}</div>
      <div class="line"><span>${r.latency_ms==null?'—':fmt(r.latency_ms,0)+' ms'}</span><small>成功 ${r.successes}　失败 ${r.failures}</small></div>
      <small>${esc(r.checked?r.kind+' · '+r.checked:i===2?'可选备用 · 检测时临时访问':'本次运行尚未请求')}</small>${r.error?`<small class="c17err">${esc(r.error)}</small>`:''}</div>`).join('')}</div>
      ${d.diagnosis?`<div class="c17diag textselect">${esc(d.diagnosis)}</div>`:''}</section>
      <section class="panel c17rows">
      <div class="line"><div>交易日历　${esc(d.calendar.coverage)}<small>${esc(d.calendar.label)} · 下一交易日 ${esc(d.calendar.next)}${d.calendar.nextManual?'（手动）':d.calendar.nextVerified?'':'（推算）'}</small></div>${button('calendar17',busy('calendar17')?'核验中…':'核验后续年度','btn','refresh',!online||busy('calendar17'))}</div>
      ${online && d.calendar.notice?'<p class="help notice66">'+esc(d.calendar.notice)+'</p>':''}
      ${online?RadarUI.Calendar66.summary(d.manualCalendar,busy('calendar17')||busy('calendarAuto')):''}
      ${online&&(units.quotes||units.bars||units.provisional||units.skipped)?`<details class="pad" id="quantityFix50">
         <summary>科创板成交量核对 · ${esc(units.time)}</summary>
         <p>升级时已按股修正腾讯证券的 ${fmt(units.quotes,0)} 条行情、${fmt(units.bars,0)} 条确认日线和 ${fmt(units.provisional,0)} 条未收盘日线。</p>
         <p class="help">旧版把部分成交股数当成手数再乘了 100。价格、个人持仓和过往报告保持不变。确认日线保留修订前的版本。</p>
         ${units.skipped?`<p>另有 ${fmt(units.skipped,0)} 条腾讯记录未换算，请核对来源、时间和单位。示例　${esc(units.examples.join('，'))}</p>`:''}</details>`:''}
      ${d.conflicts?.length?`<details class="pad"><summary>同刻报价差异 · 最近 ${d.conflicts.length} 条</summary><p class="help">同一时刻的两个有效价格不一致。保留先到的有效报价，请与交易所收盘及日线核对。</p>${d.conflicts.map(x=>`<p>${esc(x.code)}　${esc(x.stamp)}<small>保留 ${esc(x.origin)} ${fmt(x.kept,2)}　另报 ${esc(x.alternative)} ${fmt(x.proposed,2)}</small></p>`).join('')}</details>`:''}
      ${d.adjusted?.length?`<details class="pad"><summary>峰值权益调整 · 最近 ${d.adjusted.length} 条</summary>${d.adjusted.map(x=>`<p>${esc(x.code)}　${esc(x.day)}　${x.owner.startsWith('rule:')?'回撤规则':'手工持仓'}<small>${esc(x.note)}　${fmt(x.before,2)} → ${x.adjusted==null?'待核':fmt(x.adjusted,2)}</small></p>`).join('')}</details>`:''}
      <div class="line"><div>本地维护<small>清理内存不删除日线。整理数据库前会自动备份。</small></div><div class="btns">${button('clearCache17','清理缓存')}${button('compact17',busy('compact17')?'整理中…':'整理数据库','btn','database',busy('compact17'))}</div></div>
      </section></div>`;
  };
  RadarUI.events.onPage('center17', 'change',e=>{
    if(e.target.id==='c17scope')scope=e.target.value;
    if(e.target.id==='c17limit')limit=Number(e.target.value);
  });
  RadarUI.events.onPage('center17', 'click',async e=>{
    const year=e.target.closest('[data-year66]')?.dataset.year66;
    if(year&&data&&at())return RadarUI.Calendar66.open(data.manualCalendar?.choices.find(r=>r.year===Number(year)));
    const target=e.target.closest('[data-c17]');
    if(!target||!data||!at())return;
    const key=target.dataset.c17;
    if(key==='quality44')return RadarUI.navigate('focus34',{tab:'quality'});
    const {call,toast,modal,closeModal}=RadarUI;
    let op=key,arg={};
    if(key==='reload')return openPage();
    if(key==='auto17'||key==='east17'){
      op='toggle17';arg={key,enabled:key==='auto17'?!data.auto:!data.sources[2].enabled};
    }
    if(key==='compact17' || (key==='auto17'&&arg.enabled)){
      const helper=key==='compact17'?'开始前会创建本地备份。整理期间将暂停更新，请保持应用运行并预留足够的磁盘空间。':'应用保持运行时，每个交易日 16:00 后空闲时补充沪深股票最近 150 根日线。首次运行可能耗时较长，数据源可能限流。';
      return modal(key==='compact17'?'整理数据库':'启用自动更新',`<div class="stack"><p>${helper}</p><div class="line"><button class="btn" data-a="close">取消</button><button class="primary" data-c17="yes-${key}">确认</button></div></div>`);
    }
    if(key.startsWith('yes-')){
      closeModal();
      if(key==='yes-compact17')op='compact17';
      else {op='toggle17';arg={key:'auto17',enabled:true};}
    }
    if(key==='history17')arg={scope,limit};
    target.disabled=true;
    try {await call(op,arg);await openPage();}
    catch(err){toast(err.message);} finally {target.disabled=false;}
  });

  RadarUI.Studio.register('center17', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
