/* One map from every page to one of eight entries. Pages keep their own code and names. */
(() => {
  'use strict';
  const api=()=>window.RadarUI, e=v=>api().esc(v);
  // tabs are always visible. more holds [heading, pages] groups in one menu.
  const list=[
    {id:'today',title:'今日',icon:'home',tabs:['home','cockpit35']},
    {id:'market',title:'行情',icon:'market50',tabs:['market50','sector','mood','minute18'],
      more:[['更多行情',['market','assets25']],['市场分析',['cycle27','funds28']]]},
    {id:'watch',title:'自选与提醒',icon:'star',tabs:['star','radar','focus34','alerts26']},
    {id:'holdings',title:'持仓',icon:'wallet',tabs:['wallet','account37','plan19','calendar38'],
      more:[['风险与习惯',['stress24','profile40','habits59']]]},
    {id:'review',title:'复盘与推荐',icon:'review50',tabs:['review50','ideas50','diary20','forward36'],
      more:[['旧版名单与诊断',['review20','record','archive']]]},
    {id:'pick',title:'选股',icon:'search',tabs:['factor53','rules21','language29','strategy54'],
      more:[['技术策略',['multi','formula26','sweep']],['研究',['learn57']],['经典功能',['select']]]},
    {id:'lab',title:'模拟与回测',icon:'replay23',tabs:['cloud50','lab16','paper16','replay23'],
      more:[['回测',['joint30','replay32','lab39','tester26']],['AI 模拟',['lab55','arena56']],['自己练习',['challenge59']],
        ['经典功能',['study','study22','quant47']]]},
    {id:'setup',title:'设置与数据',icon:'settings',bottom:true,tabs:['settings','center17','quality30','schedule31','vault41'],
      more:[['资料',['coverage52','calendar31','ledger32','data25']],['运行与备份',['collector41','runtime60','tools']]]},
    // Reached from any stock name or the assistant, so neither takes an entry of its own.
    {id:'stock',title:'个股资料',hidden:true,tabs:['profile50','finance28','events29','rights33','history30','facts41']},
    {id:'assistant',title:'AI 助手',hidden:true,tabs:['ai29','model29']},
    {id:'help',title:'用户手册',hidden:true,tabs:['manual41']}
  ];
  const inner={validation20:'lab16',compare16:'lab16',report16:'lab16',multiArchive:'multi',history15:'multi'};
  const keys=s=>[...s.tabs,...(s.more||[]).flatMap(([,k])=>k)];
  const owner=new Map(list.flatMap(s=>keys(s).map(k=>[k,s])));
  const parent=k=>inner[k]||k;
  const of=k=>owner.get(parent(k));
  const place=k=>{const s=of(k);return s?s.title:'';};
  const title=k=>api().pages()[k]||k;
  const button=(k,active)=>api().btn('nav',e(title(k)),active?'on':'','',k);
  function strip(page){
    const s=of(page),here=parent(page);
    if(!s||keys(s).length<2)return '';
    // The opened page is always visible, including when it lives in the menu.
    const extra=s.tabs.includes(here)?'':button(here,true);
    const more=s.more?`<button type="button" data-a="sectionMore" data-v="${s.id}" aria-haspopup="true">更多${api().icon('down',13)}</button>`:'';
    return s.tabs.map(k=>button(k,k===here)).join('')+extra+more;
  }
  function menu(id,page){
    const s=list.find(x=>x.id===id),here=parent(page);
    return (s?.more||[]).map(([head,ks])=>`<section><div class="m61-head">${e(head)}</div>`+ks.map(k=>
      `<button type="button" data-a="nav" data-v="${k}" class="m61-item ${k===here?'on':''}"><b>${e(title(k))}</b><small>${e(window.Workspace51.hints[k]||'')}</small></button>`).join('')+'</section>').join('');
  }
  window.Menu61={list,of,place,parent,keys,strip,menu};
})();
