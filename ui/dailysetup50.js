/* Each setting is committed separately, in the currently displayed library only. */
(() => {
  'use strict';
  const {api,note,status,e}=RadarUI.Studio;
  const item=(title,help,control)=>`<section><div><b>${e(title)}</b>${note(help)}</div>${control}</section>`;
  const choice=(key,value,options)=>`<div class="seg">${Object.entries(options).map(([k,title])=>
    `<button data-a="dailyChange50" data-v="${key}.${k}" type="button" aria-pressed="${value===k}" class="${value===k?'on':''}">${e(title)}</button>`).join('')}</div>`;
  const link=(page,title)=>api().btn('nav',title,'link','',page);
  const on=value=>value?'yes':'no';
  function body(d,confirm,saved,embedded=false){
    const live=d.mode==='live',prefs=d.preferences35||{},cfg=d.workBadge50?.config||{},plan=d.workBadge50?.plan||{};
    const current=cfg.enabled?(cfg.network?'full':'local'):'off';
    const head=`<div class="w50-context">${status(live?'联网行情':'示例数据',live?'good':'wait')}${note('只应用于当前行情库。点选后立即保存。')}<span role="status">${e(saved)}</span></div>`;
    const basic=item('盘中自动刷新',live?'按 '+d.config.interval+' 秒间隔刷新个人行情与当前页面，可能受源站延迟影响。':'切换至联网行情后，可更新沪深股票、跟踪自选与持仓。',
      live?choice('auto',on(d.config.auto),{yes:'开启',no:'关闭'}):api().btn('switchLive50','切换联网','primary','database','live'));
    const rate=live?item('当前页面刷新','需开启盘中自动刷新。沪深行情、个股、对比和推荐会更新当前报价。选约 5 或 10 秒还会加快自选和持仓当前页，向行情商查询最多 30 只已有报价的股票，跳过黑名单。请求量增加，遇限流会放慢。',
      choice('rate',String(d.workBadge50?.viewport?.seconds||0),{0:'跟随',5:'约 5 秒',10:'约 10 秒'})):'';
    const profile=live?item('打开个股时更新','仅更新当前股票正在查看的栏目。会向相应公开来源发送股票代码，收盘后也生效。与盘中自动刷新分开设置。',
      choice('profile',on(d.workBadge50?.autoProfile),{no:'手动',yes:'自动更新本栏'})):'';
    const ranking=live?item('全市场排行','开启盘中自动刷新且「沪深行情」在前台时，定期查询沪深 5,000 多只股票，更新行情排序与行业统计。会增加请求量，离页自动停止。',
      choice('ranking',String(d.workBadge50?.ranking?.minutes||0),{0:'手动',5:'5 分',10:'10 分',15:'15 分'})):'';
    const review=live?item('收盘复盘与每日推荐',!cfg.enabled?'自动复盘已关闭，仍可手动生成。':
        (plan.upcoming?'下次 '+plan.upcoming.slice(0,16)+'。':'日历待核验。')+
        (cfg.network?'先用本地资料，再取全市场行情。':'只使用本机已有资料。可选择全市场扩大覆盖。'),
       choice('review',current,{local:'本地',full:'本地与全市场',off:'关闭'})):'';
    const more=live&&cfg.network?item('每晚补资料',cfg.expand?'标准复盘完成后，再补行业估值、近期财报和日线。可在收盘复盘页随时停止。':'可在标准复盘后逐步扩大波段和长线推荐的资料范围。',
      choice('extra',on(cfg.expand),{yes:'开启',no:'关闭'})):'';
    const notice='每个收盘日再查一次行业估值、最多 200 只近期财报和 100 只日线。优先补自选与持仓的日线。行情服务商会收到所查股票代码，不发金额或备注。后台可能需数分钟或更久并消耗流量。次日开盘前停止，已核实的资料保留。';
    const consent=confirm==='extra'?`<div class="w50-accept"><div>${e(notice)}</div>
      <div class="btns">${api().btn('dailyChange50','确认每晚补资料','primary','','extra.accept')+api().btn('dailyChange50','取消','btn','','extra.cancel')}</div></div>`:confirm==='review'?`<div class="w50-accept"><div>收盘后先保存本地结果，再访问公开的沪深清单、行情、日线、财报和候选资金接口。覆盖不足时最多补查两次，间隔 5、20 分钟。可在收盘复盘页停止，不调用模型。应用需保持打开，完全退出期间无法执行。</div>
      <div class="btns">${api().btn('dailyChange50','开启全市场复盘','primary','','review.accept')+api().btn('dailyChange50','取消','btn','','review.cancel')}</div>
      <details><summary>同时开启每晚补资料</summary><div>${e(notice)}</div>
        ${api().btn('dailyChange50','开启全市场复盘并每晚补资料','btn','','extra.accept')}</details></div>`:'';
    const boards=d.config.growth?(d.config.tech?'all':'growth'):(d.config.tech?'tech':'main');
    const scope=item('每日推荐范围','始终包含沪深主板。与经典、多策略选股共用。保存后从下次复盘生效，云端操盘单独看沪深全市场。',
      choice('scope',boards,{main:'仅主板',growth:'加创业板',tech:'加科创板',all:'全部'}));
    const tray=item('关闭主窗口',d.hasTray?'驻留时继续运行。电脑休眠、应用退出或锁定时不能持续操盘。':'没有检测到系统托盘。关闭窗口会退出，请改用最小化，并保持电脑唤醒。',
      d.hasTray?choice('tray',on(d.config.tray),{yes:'驻留托盘',no:'退出应用'}):status('不支持托盘','wait'));
    const model=item('云端 AI 操盘',live?'独立的 10 万元虚拟账户，按五个交易日运行。模型请求可能计费，需要单独确认。':'示例库只展示流程。云端五日实验需在联网库配置模型并单独授权。',
      link('cloud50',live?(d.cloudBadge50?.id?'查看本轮':'前往实验'):'了解流程'));
    const choices=head+basic+rate+profile+ranking+review+more+consent+scope+tray;
    if(embedded)return choices;
    return choices+model+`<div class="w50-actions">${link('settings','偏好设置')+link('vault41','安全与备份')+link('manual41','用户手册')}<span class="grow"></span>${api().btn('close','完成','btn')}</div>`;
  }
  const inline=()=>`<div id="daily63" class="pad w50 w50-options">${body(api().state(),false,'',true)}</div>`;
  const show=(focus='')=>{
    api().modal('日常设置',`<div class="w50 w50-options">${body(api().state(),false,'')}</div>`,'w50-preferences');
    if(['scope','review','extra','rate','profile','ranking'].includes(focus)){
      const chosen=document.querySelector(`#overlay .w50-options [data-v^="${focus}."][aria-pressed="true"]`);
      chosen?.scrollIntoView({block:'center'});chosen?.focus({preventScroll:true});
    }
  };
  async function change(value,el,setData){
    const root=el.closest('.w50-options'),d=api().state(),mode=d.mode;
    if(!root||root.hasAttribute('aria-busy')||el.getAttribute('aria-pressed')==='true')return;
    const [k,v]=value.split('.');
    if(k==='review'&&(v==='full'||v==='cancel')||k==='extra'&&(v==='yes'||v==='cancel')){
      root.innerHTML=body(d,v==='cancel'?false:k,'',root.id==='daily63');
      const prompt=root.querySelector('.w50-accept');
      if(prompt){
        prompt.scrollIntoView({block:'nearest'});
        prompt.querySelector('[data-v$=".cancel"]')?.focus({preventScroll:true});
      }else root.querySelector('[data-v^="'+k+'."][aria-pressed="true"]')?.focus({preventScroll:true});
      return;
    }
    root.setAttribute('aria-busy','true');
    try{
      let result;
      if(k==='profile'&&['yes','no'].includes(v))result=await api().call('autoProfile50',{enabled:v==='yes'});
      else if(k==='ranking'&&['0','5','10','15'].includes(v))result=await api().call('rankingRate50',{minutes:Number(v)});
      else if(k==='rate'&&['0','5','10'].includes(v))result=await api().call('visibleRate50',{seconds:Number(v)});
      else if(k==='extra'&&['accept','no'].includes(v))result=await api().call('schedule50',{enabled:true,network:true,expand:v==='accept',confirmExpansion:v==='accept'});
      else if(k==='review')result=await api().call('schedule50',{enabled:v!=='off',network:v==='accept'});
      else if(k==='scope'&&['main','growth','tech','all'].includes(v))
        result=await api().call('settings',{growth:['growth','all'].includes(v),tech:['tech','all'].includes(v)});
      else if(k==='tray'||k==='auto')result=await api().call('settings',{[k]:v==='yes'});
      else return;
      if(api().state().mode!==mode)return;
      if(k==='review'||k==='extra'||k==='rate'||k==='profile'||k==='ranking')RadarUI.Work50.apply(result);
      else if(result.mode===mode)setData(result);
      api().shell();
      if(['star','wallet'].includes(api().here())&&['auto','rate'].includes(k))api().render();
      if(['rate','auto','ranking','profile'].includes(k))RadarUI.Work50.paintRate();
      if(k==='profile')RadarUI.Work50.scheduleColumn();
      if(['review50','ideas50'].includes(api().here()))window.dispatchEvent(new Event('reviewPreferences50'));
      if(root.isConnected){
        root.innerHTML=body(api().state(),false,'已保存',root.id==='daily63');
        root.querySelector('[data-v="'+k+'.'+(v==='accept'?(k==='extra'?'yes':'full'):v)+'"]')?.focus({preventScroll:true});
      }
    }finally{root.removeAttribute('aria-busy');}
  }
  function empty(){
    const {btn}=api();
    return `<section class="panel w50 w50-intro">
      <div><h2>先同步一份行情</h2>${note('输入六位代码可单查一只股票。演示账本、自选和持仓与这里分开保存。')}</div>
      <section><div><b>快速看盘</b>${note('指数、常用股票和你关注的证券。先看行情时间，再加入自选或录入持仓。')}</div>${btn('refresh','获取行情','primary','refresh')}</section>
      <section><div><b>浏览沪深市场</b>${note('分批获取沪深 A 股清单与报价。休市时会补收盘资料和推荐，可能需要几分钟。')}</div><div id="firstWide50">${btn('startMarket50','更新全市场','btn','market50')}</div></section>
      <div role="status" hidden id="firstState50"></div>
      <div class="btns">${btn('dailySettings50','设置每日复盘','link','','review')+link('center17','检查行情源')+btn('lastCloseHelp41','上次收盘帮助','link')+btn('import','导入日线 CSV','link')+btn('switch','返回示例','link','','demo')}</div>
    </section>`;
  }
  function paint(d){
    const status=document.getElementById('firstState50');
    if(!status)return;
    const {progress:p={},issues:err={}}=d.workBadge50||{},busy=d.jobs.some(k=>['tick','market','refresh','scan'].includes(k));
    const quick=document.querySelector('.w50-intro [data-a=refresh]'),wide=document.getElementById('firstWide50');
    quick.disabled=busy;
    const op=p.wide50?'stopMarket50':'startMarket50';
    if(wide.firstElementChild?.dataset.a!==op)wide.innerHTML=api().btn(op,p.wide50?'停止更新':'更新全市场','btn',p.wide50?'':'market50');
    wide.firstElementChild.disabled=!!(p.close50||p.reports50||p.studyBars50||p.expand50);
    const text=[p.wide50||err.wide50||p.close50,busy?'正在更新个人行情…':d.status].filter(Boolean).join('　·　');
    if(status.textContent!==text)status.textContent=text;
    status.hidden=!text;
  }
  async function wide(stop,namesOnly=false){
    if(!api().live())return;
    const current=api().state().mode;
    const b=await (stop?api().call('stopWork50',{name:'wide50'}):api().call('updateMarket50',namesOnly?{namesOnly:true}:{review:true}));
    if(current!==api().state().mode)return;
    RadarUI.Work50.apply(b);
    if(api().here()==='home')RadarUI.Work50.refreshHome(api().state());
  }
  RadarUI.DeskPrefs50={show,change,empty,paint,wide,inline};
})();
