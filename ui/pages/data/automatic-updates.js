/* Background notifications refresh the journal without overwriting unsaved settings. */
(() => {
  'use strict';
  const ui=()=>RadarUI, $=id=>document.getElementById('s31'+id);
  const root=()=>document.getElementById('schedule31View');
  const esc=value=>ui().esc(value), icon=name=>ui().icon(name,16), tag=(text,css)=>ui().tag(text,css);
  const scopes={all:'自选与持仓',watch:'仅自选',positions:'仅持仓'};
  const attempts={auto:'定时更新',retry:'自动重试',manual:'手动重试'};
  const states={running:'更新中',stopped:'已停止',failed:'已中断',done:'已完成'};
  const outcomes={ok:'成功',missing:'缺项',failed:'失败',skipped:'跳过'};
  const button=(key,label,css='btn',disabled=false,id='')=>
    `<button type="button" data-s31="${key}" data-id="${esc(id)}" class="${css}" ${disabled?'disabled':''}>${label}</button>`;
  const settings=d=>d.updates.selection||{enabled:false,scope:d.scope,time:d.time,autoRetry:false,background:false,ledger:false,minutes:false};
  const dirty=s=>s.draft&&Object.keys(s.draft).some(k=>s.draft[k]!==s.original[k]);
  const resetDraft=(s,d)=>{
    if(s.revision!==d.updates.revision)s.note='';
    s.original=settings(d);s.draft={...s.original};s.revision=d.updates.revision;
    s.consent=false;
  };
  const live=d=>ui().live()&&d.mode==='live';
  const active=d=>d.busy&&d.id!=null&&d.id===d.last?.id&&d.last.state==='running';
  const issues=r=>r.failed+r.missing+r.skipped;
  let state;
  const resetPage=()=>{
    state={data:null,draft:null,serial:0,pending:'',reload:false,stopping:false,error:'',note:''};
  };
  resetPage();

  function times(start,end){
    return Array.from({length:end-start+1},(_,i)=>`<option>${String(i+start).padStart(2,'0')}</option>`).join('');
  }
  function editor(){
    return `<section class="panel s31-editor" id="s31Editor">
      <div class="s31-row"><h2>${icon('clock')}收盘后自动更新</h2><div class="grow"></div>
        <label class="s31-switch">启用<input id="s31Enabled" type="checkbox" role="switch" aria-label="启用收盘后更新"></label>
      </div>
      <div>
        <div class="s31-row">更新范围<div class="grow"></div><b id="s31Total"></b></div>
        <div class="seg" role="group" aria-label="更新范围">
          ${Object.entries(scopes).map(([key,title])=>button('scope',title,'',false,key)).join('')}
        </div>
        <small id="s31Pool"></small>
      </div>
      <div class="s31-row s31-time"><div>运行时间<small>北京时间 · 交易日</small></div><div class="grow"></div>
        <select id="s31Hour" aria-label="运行小时">${times(15,23)}</select><b>:</b>
        <select id="s31Minute" aria-label="运行分钟">${times(0,59)}</select>
      </div>
      <label class="s31-retry"><input type="checkbox" id="s31Retry">
        <span>自动重试<small id="s31RetryRule"></small></span></label>
      <label class="s31-retry"><input type="checkbox" id="s31Background">
        <span><b id="s31Choice"></b><small id="s31Limit"></small></span></label>
      <div id="s31Extra" hidden>
        <details><summary id="s31Options"></summary>
          <label class="s31-retry"><input type="checkbox" id="s31Ledger" name="ledger">另含交割单未清仓股票</label>
          <label class="s31-retry"><input type="checkbox" id="s31Minutes">同时积累分钟线</label>
        </details>
        <label class="s31-retry" id="s31Approval"><input type="checkbox" id="s31Consent">
          <span id="s31Permit"></span></label>
      </div>
      <div class="s31-row s31-actions">${button('save','保存设置','primary')}${button('undo','撤销修改','link')}
        <div class="grow"></div><small id="s31Note" role="status"></small>
      </div>
    </section>`;
  }
  function syncEditor(s){
    const d=s.data,f=s.draft,changed=dirty(s),u=d.updates;
    const locked=!live(d)||!!u.error||(!!s.pending&&s.pending!=='schedule31');
    const stale=s.revision!==u.revision, independent=f.enabled&&f.background;
    if(stale)s.consent=false;
    const count=(independent&&f.ledger?u.withLedger?.[f.scope]:null)??d.counts[f.scope];
    const tooMany=independent&&count>u.limit;
    $('Enabled').checked=f.enabled;
    $('Retry').checked=f.autoRetry;
    $('RetryRule').textContent=independent?'未成功项可在 15、45 分钟后各重试一次。':'有未成功项时，30 分钟后重试一次，仅限当天。';
    $('Background').checked=independent;
    $('Choice').textContent=u.protected?'解锁期间独立运行':'退出软件后继续更新';
    $('Limit').textContent=u.protected?'资料已加密，锁定或退出时暂停。':independent?'使用独立进程。注销或关机后需重新打开观潮。':'未勾选时只在观潮运行期间更新，驻留托盘也可以。';
    $('Extra').hidden=!independent;
    $('Options').textContent='可选项目 · '+([f.ledger?'含交割单':'',f.minutes?'含分钟线':''].filter(Boolean).join('、')||'未添加');
    $('Ledger').checked=f.ledger;$('Minutes').checked=f.minutes;
    $('Approval').hidden=!changed;
    $('Consent').checked=!!s.consent;
    $('Permit').textContent='允许独立进程'+(u.protected?'在解锁期间':'在退出观潮后继续')+'联网查询上述范围的证券代码。';
    [$('Hour').value,$('Minute').value]=f.time.split(':');
    $('Editor').querySelectorAll('select,input,button').forEach(el=>el.disabled=locked);
    $('Retry').disabled=locked||!f.enabled;
    $('Background').disabled=locked||!f.enabled;
    $('Ledger').disabled=$('Minutes').disabled=locked||!independent;
    $('Consent').disabled=locked||!independent||!changed||stale;
    $('Editor').querySelectorAll('[data-s31=scope]').forEach(el=>{
      const selected=el.dataset.id===f.scope;
      el.classList.toggle('on',selected);
      el.setAttribute('aria-pressed',String(selected));
    });
    $('Total').textContent=count+' 只';
    if(tooMany)$('Pool').textContent='独立更新最多 '+u.limit+' 只，请缩小范围。';
    else if(count)$('Pool').textContent='沪深 A 股去重，排除黑名单。'+(independent?'独立更新上限 '+u.limit+' 只。':'只计自选和未清仓的手工持仓。');
    else $('Pool').innerHTML='暂无可更新的沪深 A 股。'+
      (f.scope!=='positions'?button('watch','添加自选','link'):'')+
      (f.scope!=='watch'?button('positions','录入持仓','link'):'');
    for(const key of ['save','undo']){
      $('Editor').querySelector('[data-s31='+key+']').disabled=locked||(!changed&&!stale)||
        key==='save'&&(stale||tooMany||independent&&!s.consent);
    }
    $('Note').textContent=!live(d)?'示例库只读':s.pending==='saveUpdates63'?'保存中…':
      stale?'设置已变化，请撤销后核对':changed?independent&&!s.consent?'请先确认联网权限':'尚未保存':s.note;
    $('Note').classList.toggle('gold',changed);
  }

  function progress(s){
    const d=s.data;
    return `<div class="s31-row s31-progress"><span class="grow" id="s31Progress" role="status">${esc(d.progress||'正在准备更新…')}</span>
      ${active(d)?button('stop',s.stopping?'正在停止…':'停止更新','danger',s.stopping||!!s.pending):
        button('quality','查看手动更新','link')}</div>`;
  }
  function latest(s){
    const d=s.data,r=d.last;
    if(!r)return `<div class="s31-none">
      ${ui().icon('history30',28)}<h3>暂无自动更新记录</h3>
      <small>首次运行后，可在这里核对每批的更新结果。</small>
      ${button('quality','检查本地数据'+icon('right'),'link')}
    </div>`;
    const warning=issues(r)>0||r.state!=='done';
    const title=r.state==='done'&&warning?'有未成功项':states[r.state];
    const head=`<div class="s31-last">
      <div class="s31-row"><h3>最近批次 #${esc(r.id)}</h3>${tag(title,r.state==='running'?'':warning?'wait':'good')}
        <div class="grow"></div>${button('log','查看明细'+icon('right'),'link',false,r.id)}</div>
      <small>${esc(r.started)} · ${attempts[r.attempt]} · ${scopes[r.scope]} · 共 ${r.total} 项</small>`;
    if(active(d))return head+progress(s)+`<small>${s.stopping?'等待当前请求结束，保留已完成项。':
      '任务在后台运行，可切换页面。手动停止后，本批不再自动重试。'}</small></div>`;
    return head+`
      <div class="s31-bar" aria-hidden="true">${Object.keys(outcomes).map(k=>
        `<i class="s31-${k}" style="width:${100*r[k]/(r.total||1)}%"></i>`).join('')}</div>
      <div class="s31-stats">${Object.entries(outcomes).map(([k,label])=>
        `<div class="s31-${k}"><span>${label}</span><strong>${r[k]}</strong></div>`).join('')}</div>
    </div>`;
  }
  function status(s){
    const d=s.data,u=d.updates,applied=settings(d);
    if(u.error)return `<div class="s31-status"><p>${esc(u.error)}</p>${button('collector','查看后台记录','btn')}${button('reload','重试','link')}</div>${latest(s)}`;
    if(applied.enabled&&applied.background){
      const count=(applied.ledger?u.withLedger[applied.scope]:null)??d.counts[applied.scope];
      return `<div class="s31-status"><div class="s31-row"><h2>${icon('activity')}独立运行</h2>${tag('已启用','good')}
        <div class="grow"></div>${button('reload',icon('refresh')+'刷新状态','link',!!s.pending)}</div>
        <p role="status">${ui().state().calendar?.verified===false?'日历待核验，任务暂停':u.running?'独立进程运行中':'等待独立进程启动'}</p>
        <div class="s31-row s31-applied"><span>交易日 ${esc(applied.time)}</span>
          <span>${scopes[applied.scope]}${applied.ledger?' + 交割单':''} · ${count} 只</span>
          <span>${applied.autoRetry?'可重试两次':'不自动重试'}</span></div></div>
        <div class="s31-none"><h3>${applied.minutes?'包含分钟线':'日线及财务'}</h3>
          <small>${u.protected?'锁定或退出后暂停。':'退出后继续，切换到示例库暂停。'}</small>
          ${button('collector','查看后台积累记录','btn')}</div>`;
    }
    return `<div class="s31-status">
      <div class="s31-row"><h2>${icon('activity')}${d.enabled?'当前生效 · 窗口内':'运行状态'}</h2>
        ${tag(d.enabled?'已启用':'未启用',d.enabled?'good':'s31-off')}
        <div class="grow"></div><small>${esc(d.today)} 北京时间</small>
        ${button('reload',icon('refresh')+'刷新状态','link',!!s.pending)}</div>
      <p role="status">${esc(d.status)}
        ${live(d)&&d.enabled&&ui().state().calendar?.verified===false?button('verify','打开数据中心'+icon('right'),'link'):''}</p>
      <div class="s31-row s31-applied"><span>${d.enabled?'每个交易日':'计划时间'} ${esc(d.time)}</span>
        <span>${scopes[d.scope]} · ${d.total} 只</span><span>${d.autoRetry?'自动重试一次':'不自动重试'}</span></div>
      ${d.busy&&!active(d)?progress(s):''}
    </div>${latest(s)}`;
  }
  function alerts(s){
    const d=s.data, rows=d.alerts;
    const count=d.alertCount??rows.length;
    const tips='只重试原范围内仍有效的未成功项。忽略提醒会取消该批自动重试，保留更新记录。';
    return `<div class="s31-row s31-heading"><h2>${icon('bell')}待处理提醒</h2>
      ${rows.length?tag(count+' 条','wait'):'<span class="s31-clear">暂无提醒</span>'}
      <div class="grow"></div><small>${count>rows.length?'仅显示最近 30 条。':''}${rows.length?tips:'自动更新有失败、缺项或跳过时，可在这里查看原因并重试。'}</small></div>
      ${rows.map(r=>`<div class="s31-row s31-alert">
        <div class="s31-when"><b>${esc(r.day)} · #${esc(r.id)}</b>
          <small>${attempts[r.attempt]} · ${scopes[r.scope]} · ${r.state==='done'?'已结束':states[r.state]}</small></div>
        <div class="s31-row grow s31-counts">${['failed','missing','skipped'].map(k=>
          `<span class="${r[k]?'s31-'+k:'dim'}">${outcomes[k]} ${r[k]}</span>`).join('')}</div>
        ${button('log','查看明细','link',false,r.id)}
        ${button('dismiss','忽略提醒','btn',!!s.pending||!live(d),r.id)}
        ${button('retry','重试 '+issues(r)+' 项','primary',!!s.pending||!live(d)||d.busy||!issues(r),r.id)}
      </div>`).join('')}`;
  }
  function body(d){
    return `<div class="s31-row s31-tools">${live(d)?tag('联网库','good'):tag('示例数据','wait')}
      <span>更新报价、日线、资金、估值和财报。</span>
      <div class="grow"></div>${button('quality',icon('quality30')+'数据状态')}${button('calendar',icon('calendar31')+'覆盖日历')}
    </div>
    <div id="s31Error" role="alert"></div>
    <div class="s31-columns">${editor()}<section class="panel" id="s31Runtime"></section></div>
    <section class="panel" id="s31Alerts"></section>
    <div class="s31-foot">
      <p>保存后按所选范围联网查询证券代码，持仓数量与成本留在本机。切换到示例库时暂停。</p>
      <p>关闭开关会取消后续更新。正在进行的窗口内任务可点停止，已写入的资料保留。每日复盘和盘中刷新独立设置。</p>
    </div>`;
  }
  function draw(){
    const s=state,el=root();
    if(!el)return;
    el.toggleAttribute('aria-busy',!!s.pending);
    if(!s.data){
      el.innerHTML=s.error?`<div class="empty">${esc(s.error)}${button('reload','重试')}</div>`:'<div class="empty">正在读取维护设置…</div>';
      return;
    }
    if(!$('Editor'))el.innerHTML=body(s.data);
    $('Error').textContent=s.error;
    syncEditor(s);
    $('Runtime').innerHTML=status(s);
    if(!$('Runtime').querySelector('[data-s31=collector]')){
      $('Runtime').insertAdjacentHTML('beforeend',button('collector','查看后台积累记录','link'));
    }
    $('Alerts').innerHTML=alerts(s);
  }
  async function request(op='schedule31',args={}){
    const s=state;
    const reading=op==='schedule31';
    if(s.pending&&(reading||s.pending!=='schedule31')){
      if(reading)s.reload=true;
      return;
    }
    if(!reading&&(!s.data||!live(s.data)))return;
    const serial=++s.serial;
    s.pending=op;s.error='';
    if(!reading)draw();
    else root()?.setAttribute('aria-busy','true');
    try{
      const result=await ui().call(op,args);
      if(s!==state||serial!==s.serial)return;
      if(op==='stopRefresh30'){
        s.stopping=args.id;s.reload=true;
      }else{
        if(result.mode!==ui().state().mode)throw Error('行情库已切换，请刷新状态。');
        if(!dirty(s)||op==='saveUpdates63')resetDraft(s,result);
        s.data=result;
        if(!active(result)||result.id!==s.stopping)s.stopping=false;
        if(op==='saveUpdates63')s.note='设置已保存';
      }
    }catch(err){
      if(s!==state||serial!==s.serial)return;
      s.error=err.message;
      if(root()&&!reading)ui().toast(s.error);
      if(op==='saveUpdates63')s.consent=false;
      if(op==='stopRefresh30')s.reload=true;
    }
    s.pending='';
    draw();
    // A short job may finish before its start acknowledgement reaches WebChannel.
    if(s.reload&&root()){s.reload=false;request();}
  }

  const pageHtml=()=>{
    queueMicrotask(()=>{if(root()&&!$('Editor'))draw();});
    return '<div id="schedule31View" aria-busy="true"></div>';
  };
  const openPage=()=>{state.consent=false;draw();request();};
  const onMessage=msg=>{
    if(!root()||!ui().live())return;
    const d=state.data;
    if(msg.refreshProgress30&&d?.busy&&!state.stopping){
      d.progress=msg.refreshProgress30;
      if($('Progress'))$('Progress').textContent=d.progress;
    }
    if(msg.scheduleChanged31||msg.collectorTick41||msg.refreshDone30||msg.refreshProgress30&&!d?.busy)request();
  };
  // Only read local state while this view is open, including across midnight.
  setInterval(()=>{if(root()&&ui().live()&&!state.pending)request();},60000);

  RadarUI.events.onPage('schedule31', 'change',event=>{
    const s=state,el=event.target;
    if(!el.closest('#s31Editor')||el.disabled||!s.draft||!live(s.data))return;
    s.consent=false;
    if(el===$('Enabled')){
      s.draft.enabled=el.checked;
      if(!el.checked){s.draft.autoRetry=false;s.draft.background=false;}
    }else if(el===$('Retry'))s.draft.autoRetry=el.checked;
    else if(el===$('Background'))s.draft.background=el.checked;
    else if(el===$('Ledger'))s.draft.ledger=el.checked;
    else if(el===$('Minutes'))s.draft.minutes=el.checked;
    else if(el===$('Consent'))s.consent=el.checked;
    else s.draft.time=$('Hour').value+':'+$('Minute').value;
    if(!s.draft.background){
      s.draft.ledger=s.original.ledger;s.draft.minutes=s.original.minutes;
    }
    s.note='';
    syncEditor(s);
  });
  RadarUI.events.onPage('schedule31', 'click',event=>{
    const el=event.target.closest('#schedule31View [data-s31]');
    if(!el||el.disabled)return;
    const s=state,d=s.data,{s31:key,id}=el.dataset;
    if(key==='reload')return request();
    if(key==='collector')return ui().navigate('collector41');
    if(!d)return;
    if(key==='log')return ui().navigate('quality30',{id:Number(id)});
    if(key==='quality')return ui().navigate('quality30',{scope:d.scope});
    if(key==='calendar')return ui().navigate('calendar31',{scope:d.scope});
    if(!live(d))return;
    if(key==='verify')return ui().navigate('center17');
    if(key==='watch'||key==='positions')return ui().navigate(key==='watch'?'star':'wallet');
    if(key==='scope'||key==='undo'){
      if(key==='undo')resetDraft(s,d);
      else {s.draft.scope=id;s.consent=false;}
      s.note='';
      return syncEditor(s);
    }
    if(key==='save'&&dirty(s))return request('saveUpdates63',{
      selection:{...s.draft},revision:s.revision,consent:s.consent===true
    });
    if(key==='stop'&&active(d)&&!s.stopping)return request('stopRefresh30',{id:d.id});
    const r=d.alerts.find(r=>r.id===Number(id));
    if(!r)return;
    if(key==='dismiss')return request('dismissSchedule31',{id:r.id});
    if(key==='retry'&&!d.busy&&issues(r))return request('retrySchedule31',{id:r.id});
  });

  RadarUI.Studio.register('schedule31', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
