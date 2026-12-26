/* One map from every page to one of eight entries. Pages keep their own code and names. */
(() => {
  'use strict';
  const api=()=>window.RadarUI, e=v=>api().esc(v);
  // tabs are always visible. more holds [heading, pages] groups in one menu.
  const list=[
    {id:'today',title:'今日',icon:'home',tabs:['home'],within:['cockpit35']},
    {id:'market',title:'行情',icon:'market50',tabs:['market50','sector','mood','minute18'],
      more:[['更多行情',['market','assets25']],['市场分析',['cycle27','funds28']]]},
    {id:'watch',title:'自选与提醒',icon:'star',tabs:['star','radar','focus34','alerts26']},
    {id:'holdings',title:'持仓',icon:'wallet',tabs:['wallet','account37','plan19','calendar38'],
      more:[['风险与习惯',['stress24','profile40','habits59']]]},
    {id:'review',title:'复盘与推荐',icon:'review50',tabs:['review50','ideas50','diary20','forward36'],
      more:[['旧版名单与诊断',['review20','record','archive']]]},
    {id:'pick',title:'选股',icon:'search',tabs:['factor53','rules21','strategy54'],
      more:[['进阶研究',['learn57']],['经典功能',['select']]]},
    {id:'lab',title:'模拟与回测',icon:'replay23',tabs:['lab16','cloud50','paper16'],
      more:[['经典功能',['study','study22','quant47']]]},
    {id:'setup',title:'设置与数据',icon:'settings',bottom:true,tabs:['quality30','schedule31','settings','vault41'],
      more:[['历史与导入',['coverage52','ledger32','data25']]]},
    // Reached from any stock name or the assistant, so neither takes an entry of its own.
    {id:'stock',title:'个股资料',hidden:true,tabs:['profile50','finance28','events29','rights33','history30','facts41']},
    {id:'assistant',title:'AI 助手',hidden:true,tabs:['ai29','model29']},
    {id:'help',title:'用户手册',hidden:true,tabs:['manual41']}
  ];
  const inner={validation20:'lab16',compare16:'lab16',report16:'lab16',multiArchive:'multi',history15:'multi'};
  // A task has one entry point. Its modes keep their old routes, help pages and drafts.
  const modes={
    factor53:['内置策略',{factor53:'多因子',multi:'短线与波段',sweep:'盘后扫描'}],
    rules21:['按条件选',{rules21:'表单',language29:'一句话'}],
    strategy54:['我的策略',{strategy54:'组合策略',formula26:'技术规则'}],
    lab16:['回测',{lab16:'内置策略',tester26:'技术规则',joint30:'联合',replay32:'历史池',lab39:'分钟'}],
    cloud50:['AI 模拟',{cloud50:'实时五日',lab55:'历史操盘',arena56:'同场对照'}],
    paper16:['自己练习',{paper16:'模拟交易',replay23:'盲盘训练',challenge59:'对照练习'}],
    quality30:['数据状态',{quality30:'本地检查',center17:'行情源与日线',calendar31:'覆盖日历'}],
    schedule31:['自动更新',{schedule31:'更新设置',collector41:'后台记录'}],
    settings:['偏好设置',{settings:'日常与系统'}],
    vault41:['安全与备份',{vault41:'安全与加密',tools:'备份与恢复',runtime60:'运行与换机'}]
  };
  const members=k=>modes[k]?Object.keys(modes[k][1]):[k];
  const groups=new Map(Object.keys(modes).flatMap(k=>members(k).map(child=>[child,k])));
  const task=k=>groups.get(parent(k))||parent(k);
  const keys=s=>[...s.tabs.flatMap(members),...(s.more||[]).flatMap(([,k])=>k),...(s.within||[])];
  const owner=new Map(list.flatMap(s=>keys(s).map(k=>[k,s])));
  const parent=k=>inner[k]||k;
  const of=k=>owner.get(parent(k));
  const place=k=>[of(k)?.title,modes[task(k)]?.[0]].filter(Boolean).join(' → ');
  const title=k=>api().pages()[k]||k;
  const button=(k,active)=>api().btn('nav',e(modes[k]?.[0]||title(k)),active?'on':'','',k);
  function strip(page){
    const s=of(page),here=task(page);
    if(!s||keys(s).length-(s.within?.length||0)<2)return '';
    // The opened page is always visible, including when it lives in the menu.
    const extra=s.tabs.includes(here)?'':button(here,true);
    const more=s.more?`<button type="button" data-a="sectionMore" data-v="${s.id}" aria-haspopup="true">更多${api().icon('down',13)}</button>`:'';
    const options=modes[here]?.[1];
    const choices=options&&Object.keys(options).length>1?Object.entries(options).map(([k,name],i)=>
      `<button type="button" data-a="nav" data-mode62 data-v="${k}" class="mode62${i?'':' first62'}" title="${e(title(k))}" ${parent(page)===k?'aria-current="page"':''}>${e(name)}</button>`).join(''):'';
    return s.tabs.map(k=>button(k,k===here)).join('')+extra+more+choices;
  }
  function menu(id,page){
    const s=list.find(x=>x.id===id),here=parent(page);
    return (s?.more||[]).map(([head,ks])=>`<section><div class="m61-head">${e(head)}</div>`+ks.map(k=>
      `<button type="button" data-a="nav" data-v="${k}" class="m61-item ${k===here?'on':''}"><b>${e(title(k))}</b><small>${e(window.Workspace51.hints[k]||'')}</small></button>`).join('')+'</section>').join('');
  }
  window.Menu61={list,of,place,parent,task,keys,strip,menu};
})();
