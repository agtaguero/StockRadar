'use strict';
// Long-running tools use their own result state. A normal price tick must not reset a filter.
window.makeDesk = function makeDesk({state, here, render, shell, call, update, modal, closeModal,
    navigate, toast, btn, panel, top, stats, warn, empty, row, table, tag, esc, fixed, live}) {
  let flowProgress, sample, tools, quality, check, archive, flowError, failure, snapshotProgress, section, batch, mode;
  let sequence=0;
  const busy=k=>state().jobs.includes(k);
  const clear=()=>{
    sample=tools=quality=check=archive=null;
    failure=flowError=flowProgress=snapshotProgress='';
    section='backups'; batch=0;
    mode=state().mode;
    sequence++;
  };
  async function loadArchive(filters={}) {
    const ticket=++sequence;
    try {
      const result=await call('archive',filters);
      if (ticket===sequence && here()==='archive') {
        archive=result;
        render();
      }
    } catch(e) {toast(e.message)}
  }
  async function start(op,params={}) {
    const res=await call(op,params);
    if (res.jobs) state().jobs=res.jobs;
    if (op==='panorama') {
      snapshotProgress=params.wide?'准备分批获取沪深股票报价':'正在汇总本地行情';
      failure='';
    }
    if (op==='quality') {
      quality={stage:params.repair?'正在准备修复':'正在检查本地日线',status:'running',done:0,total:0};
      batch=0;
    }
    if (op==='flows') {flowError='';flowProgress=params.all?'正在核对样本代码…':'正在查询资金与分类…';}
    render();
  }
  async function enter(k) {
    if (mode!==state().mode) clear();
    try {
      if (k==='archive') await loadArchive();
      if (k==='tools') {
        const res=await call('tools');
        if (k===here()) {tools=res;render()}
      }
      if (['mood','sector'].includes(k) && !busy('panorama') && !busy('flows') &&
          (!sample || (!sample.meta.wide && !sample.sector?.flows))) await start('panorama');
    }catch(e){toast(e.message)}
  }
  function receive(msg) {
    if (msg.tools) {tools=msg.tools; state().faults=tools.faults;}
    if (msg.toolProgress) {
      const {name,data}=msg.toolProgress;
      if(name==='panorama'){
        snapshotProgress=data;
        const node=document.querySelector('#srSnapshotProgress');
        if(node) node.textContent=data;
      }
      if(name==='flows'){
        flowProgress=data;
        const node=document.getElementById('flowProgress');
        if(node) node.textContent=data;
      }
      if(name==='quality') {
        quality=data;
        const node=document.querySelector('#srQuality');
        if(node) node.innerHTML=healthBody();
      }
    }
    if(!msg.tool || msg.tool.mode!==state().mode) return;
    const {name,data}=msg.tool;
    if(name==='panorama'){
      failure=data.error||(data.cancelled?'已停止获取，原快照保持不变':'');
      if(data.meta) {
        sample=data;
        flowError='';
      }
      snapshotProgress='';
    }
    if(name==='flows'){
      flowProgress='';flowError=data.error||(data.cancelled?'已取消本次查询，保留更新前的数据。':'');
      if(data.market && sample && data.market.day===sample.meta.day)
        sample.sector={...data.sector,flows:data.market};
    }
    if(name==='quality') { quality=data; batch=0; }
    if(name==='crosscheck') check=data;
    if((['mood','sector'].includes(here()) && ['panorama','flows'].includes(name))
      || (here()==='tools' && ['quality','crosscheck','backupLocal'].includes(name))) render();
  }
  function analysis(k) {
    const meta=sample?.meta, loading=busy('panorama');
    const actions=loading?btn('cancelTool','停止','btn','close','panorama'):
       btn('localAnalysis',meta?.wide?'回到本地样本':'更新本地统计','btn','refresh')+
       (live()?btn('wideAnalysis','获取沪深快照','primary','market'):'');
    const title=!meta?'行情样本':!live()?'模拟样本':meta.wide?'沪深分批快照':'本地样本';
    let head=`<div class="toolbar srBar"><h2>${title}</h2>${meta?.day?tag(meta.day):''}
        ${meta?`<span class="dim">有效 ${meta.count} / ${meta.total} 只</span>`:''}
        <div class="grow"></div>${actions}</div>`;
    if(loading) head+=`<div class="notice" id="srSnapshotProgress">${esc(snapshotProgress||'正在计算')}</div>`;
    if(failure) head+=warn(esc(failure));
    if(!meta?.count) return head+panel(empty(loading?'正在读取同一行情日的有效样本…':
        failure?'本次未获得新的统计结果':'暂无符合时效的报价。可刷新行情或手动获取沪深快照。',
        live()&&!loading?btn('refresh','刷新关注行情','btn','refresh'):''));
    if(live()) head+=`<div class="srHint">报价时间 ${esc(meta.first.slice(11))}–${esc(meta.last.slice(11))}　·　生成于 ${esc(meta.generated)}
       ${meta.wide?'　分批采集，可能有停牌或缺报。'+(meta.failed?meta.failed+' 批请求失败。':''):'　只统计已载入的同日有效个股。'}
       缺少历史日线会影响连板和轮动统计。${btn('nav','补充日线','link','','sweep')}</div>`;
    return head+(k==='mood'?window.moodPage(sample.mood):
       window.sectorPage({...sample.sector,mode:state().mode,flowBusy:busy('flows'),flowProgress,flowError}));
  }
  function calendar(c){
    return panel(top('沪深交易日历',tag(c.label,c.session?'good':'wait'),'clock')+
      `<div class="pad stack"><div class="line"><span>北京时间</span><strong>${esc(c.date)}</strong></div>
       <div class="line"><span>上一交易日</span><span>${c.previous} ${c.previousVerified?'':'推算'}</span></div>
       <div class="line"><span>下一交易日</span><span>${c.next} ${c.nextVerified?'':'推算'}</span></div>
       <small>已核对 ${esc(c.coverage)} 年休市安排。2016–2023 年参考沪深指数记录，其余年份按工作日估算。</small></div>`);
  }
  function healthBody() {
    const q=quality;
    if(!q) return empty('检查日线缺口、异常价格、收盘确认与样本长度。'+
      (live()?'检查仅使用本地数据库。':'在示例库内离线执行，不影响联网数据。'));
    if(q.error) return warn(esc(q.error));
    if(q.status==='running') return `<div class="pad stack"><div class="line"><strong>${esc(q.stage)}</strong>
      <span>${q.done} / ${q.total||'…'}</span></div><progress max="${q.total||1}" value="${q.done}"></progress></div>`;
    const rows=q.rows||[];
    return `<div class="pad stack"><div class="line"><strong>${esc(q.stage||'已停止')} · ${q.done||0} / ${q.total||0} 只</strong><small>核对至 ${esc(q.date||'—')}</small></div>`+
      stats([['有问题的股票',q.issues??'—'],['疑似缺失（根）',q.missing??'—'],['异常 / 未确认',`${q.invalid??'—'} / ${q.unconfirmed??'—'}`],['已修复（根）',q.repaired??'—']])+
      `<small>${esc(q.message)}　不足 60 根的股票 ${q.short||0} 只　·　修复失败 ${q.failed||0} 只。停牌和新股可能出现自然缺口，程序不会填造价格。</small></div>`+
      (rows.length?table(['股票','末日','日线','疑似缺失','异常','未确认','修复','~核查说明'],rows.slice(batch,batch+30).map(r=>
       row('',[esc(r.name||r.code)+`<small class="stockcode"> ${esc(r.code)}</small>`,esc(r.last||'—'),r.count,r.missing,r.invalid,r.unconfirmed,r.repaired,
        '~<span class="srReason">'+esc([r.reason,r.error].filter(Boolean).join(' · ')||'已处理')+'</span>']))):'')+
      (rows.length>30?`<div class="pad line">${batch?btn('qualityBack','上一页'):''}<small>${batch+1} – ${Math.min(batch+30,rows.length)} / ${rows.length}</small>${batch+30<rows.length?btn('qualityNext','下一页'):''}</div>`:'');
  }
  function health() {
    const c=state().calendar;
    const running=busy('quality');
    return `<div class="split">${calendar(c)}
      ${panel(top('桌面与后台',btn('testNotify','测试通知','link','bell'),'settings')+
        `<div class="pad stack"><div class="line"><span>登录 ${state().platform==='Windows'?'Windows':'Linux'} 时启动</span>${btn('startLogin',tools.autostart?'已开启 · 关闭':'开启自启','btn','',tools.autostart?'off':'on')}</div>
        <div class="line"><span>系统托盘</span>${tag(state().hasTray?'可用':'当前桌面不支持',state().hasTray?'good':'wait')}</div>
        <small>${live()&&state().config.auto?'交易时段唤醒后会刷新关注行情。':'联网模式开启自动刷新后，交易时段唤醒会重新取数。'}${tools.wake?'最近恢复于 '+esc(tools.wake):''} 自启仅对当前系统用户生效。</small></div>`)}
      </div>`+
      panel(top('日线完整性',`<div class="btns">${running?btn('cancelTool','停止','btn','close','quality'):
        btn('runQuality','检查数据','primary','check')+(quality?.issues?btn('confirmRepair','修复日线','btn','refresh'):'')}</div>`,'database')+
      `<div id="srQuality">${healthBody()}</div>`);
  }
  function backups() {
    const files=tools.backups||[];
    return panel(top('本地备份',busy('backupLocal')?tag('正在保存'):btn('localBackup','立即备份','primary','save'),'database')+
      `<div class="pad stack"><div class="line"><span>${live()?'联网库':'示例库'} · 每日自动备份</span>
       ${btn('dailyBackup',state().config.dailyBackup?'已开启 · 关闭':'开启自动备份','btn')}</div>
       <small>每天首次运行当前库时自动保存，保留最近 7 份。手动备份和恢复前副本将持续保留。恢复会替换当前库并重置扫描进度。</small>
       <div class="textselect srHint">${esc(state().path)}</div></div>`+
       (files.length?table(['备份时间','类型','大小','操作'],files.map(f=>row('',[esc(f.time),tag(({manual:'手动备份',daily:'每日备份',safety:'恢复前副本'})[f.kind]||'本地'),
       fixed(f.size/1048576)+' MiB',btn('askRestore','恢复','link','undo',f.name)]))):empty('尚未保存备份')))+
       panel(top('换一台电脑','','save')+`<div class="pad stack">
         <div class="line">整个资料库，包含历史记录${btn('transfer63','加密备份与迁移','btn','','vault41')}</div>
         <div class="line">只带走自选、持仓或策略${btn('transfer63','选择性同步','btn','','runtime60')}</div>
         <small>完整恢复会替换当前库。选择性同步可逐项预览，不传递模型密钥。</small></div>`);
  }
  function sources() {
    const faults=state().faults||[], c=check;
    const quote=x=>x?`${fixed(x.price)}<div class="stockcode">${esc(x.time)}</div>`:'—';
    const info=!live()?empty('切换到联网行情后，可独立核对腾讯和新浪的带日期报价。',btn('switch','切换到联网行情','btn','','live')):
       busy('crosscheck')?empty('正在查询两个独立报价源…'):!c?empty('优先核对指数和关注标的，再补充本地样本，最多 80 个。核验不会修改行情或触发提醒。'):
       c.error?warn(esc(c.error)):`<div class="pad stack">${stats([['报价一致',c.matched],['存在冲突',c.conflicts],['时间差或过期',c.delayed],['缺少数据',c.missing]])}
       <small>核对于 ${esc(c.checked)}　·　${c.total} 个标的。${c.preopen?esc(c.preopen)+' 项仅有盘前参考。':''}结果仅供核实，重要报价请向券商确认。</small>${(c.errors||[]).map(e=>warn(esc(e))).join('')}</div>`+
       table(['标的','腾讯证券','新浪财经','核验结果','~原因'],c.rows.map(r=>row('',[esc(r.name||r.code)+`<div class="stockcode">${esc(r.code)}</div>`,
          window.opening461.comparison(r,'tencent')||quote(r.tencent),window.opening461.comparison(r,'sina')||quote(r.sina),tag(r.status,r.status==='一致'?'good':'wait'),'~<span class="srReason">'+esc(r.reason)+'</span>'])));
    return panel(top('报价交叉核验',live()&&!busy('crosscheck')?btn('crosscheck','开始核验','primary','refresh'):'','market')+info)
        +panel(top('本次运行的异常记录',tag(faults.length+' 条'),'activity')+
        (faults.length?`<div class="pad stack">${faults.map(f=>`<div><small>${esc(f.time)}　</small>${esc(f.detail)}</div>`).join('')}</div>`:empty('暂无异常记录')));
  }
  function toolPage(){
    if (!tools) return panel(empty('正在读取本机状态…'));
    return `<div class="toolbar"><div class="seg">${Object.entries({backups:'备份与恢复',health:'日历与检查',sources:'数据源'}).map(([k,v])=>btn('toolSection',v,section===k?'on':'','',k)).join('')}</div>
        <div class="grow"></div>${tag(live()?'联网库':'示例库',live()?'':'wait')}</div>`+({health,sources,backups})[section]();
  }
  function view(k){
    if(k==='tools') return toolPage();
    if(k==='archive') return archive?window.archivePage(archive):panel(empty('正在读取信号档案…'));
    return analysis(k);
  }
  async function action(a,v) {
    switch(a){
      case 'localAnalysis':return start('panorama');
      case 'wideAnalysis':return start('panorama',{wide:true});
      case 'flowAll':return start('flows',{all:true});
      case 'flowRefresh':return start('flows');
      case 'toolSection':section=v;render();return;
      case 'qualityNext':batch+=30;render();return;
      case 'qualityBack':batch=Math.max(0,batch-30);render();return;
      case 'crosscheck':return start('crosscheck');
      case 'runQuality':return start('quality');
      case 'cancelTool':return call('cancelTool',{name:v});
      case 'testNotify':return call('testNotify');
      case 'startLogin':
        tools=await call(a,{enabled:v==='on'});
        render();toast(tools.autostart?'已开启登录启动':'已关闭登录启动');return;
      case 'dailyBackup':
        return update(await call('settings',{dailyBackup:!state().config.dailyBackup}),'已更新自动备份设置');
      case 'localBackup':return start('backupLocal');
      case 'confirmRepair':
        return modal('修复日线',`<div class="stack"><p>${live()?'将向公开行情源查询有问题的股票，并写入核实后的日线。首次批量补取可能耗时较长，可随时停止。':'将从示例库的固定样本恢复可核实的日线。'}修复会影响后续统计，已归档的信号保持不变。建议先保存一份备份。</p>
        <div class="line">${btn('close','取消')}${btn('doRepair','开始修复','primary')}</div></div>`);
      case 'doRepair':closeModal();return start('quality',{repair:true});
      case 'askRestore':{
        const file=tools.backups.find(f=>f.name===v);
        if(!file) return;
        return modal('恢复'+(live()?'联网库':'示例库'),`<div class="stack"><p>将恢复到 <strong>${esc(file.time)}</strong>。当前自选、持仓、提醒、日线、信号档案、回测和模拟账户会被替换，扫描进度将重置。</p>
          ${warn('恢复前会先创建安全副本，可用它撤销本次恢复。另一行情库不受影响。')}
          <div class="line">${btn('close','取消')}${btn('restoreBackup','确认恢复','danger','',v)}</div></div>`);
      }
      case 'restoreBackup':{
        const res=await call('restoreBackup',{name:v,mode:state().mode});
        closeModal();clear();window.RadarUI.resetLab();window.RadarUI.resetTools();section='backups';
        tools=await call('tools'); update(res,'已恢复，恢复前的副本可在下方查看');return;
      }
    }
  }
  function toolsTab(tab){
    if(mode!==state().mode)clear();
    section=['health','sources'].includes(tab)?tab:'backups';
  }
  return {view,enter,receive,action,loadArchive,clear,toolsTab};
};

