"""Eight entries reach every page, old names stay searchable and the first question appears once."""

from tests.support.desktop_kit import offline_libraries, run

run(
    "menu61",
    r"""
const errors=[];
window.addEventListener('error',e=>errors.push(e.message));
window.addEventListener('unhandledrejection',e=>errors.push(String(e.reason)));
const key=(el,k,o={})=>el.dispatchEvent(new KeyboardEvent('keydown',{key:k,bubbles:true,cancelable:true,...o}));
const active=()=>q('aside .on')?.dataset.section||'';
const shown=el=>el.getClientRects().length>0;
const buttons=()=>all('main button').filter(shown).length;
const fits=what=>{for(const el of all('#subnav,#nav,#local,#shell>header,main'))
  check(el.scrollWidth<=el.clientWidth+2,what+' overflow '+el.id+' '+el.scrollWidth+'/'+el.clientWidth);};

// First visit
await until(()=>q('.welcome41'));
check(all('.m61-choice').length===2&&buttons()===3,'only one question');
check(!shown(q('[data-slot=mine]')),'other cards wait');
check(!q('#s51indices button.card,#homeHeat471 tr,#homePicks471 tr'),'pre-rendered hidden cards');
fits('welcome');await shot('welcome');
await click('[data-a=dismissGuide41]');await until(()=>!q('.welcome41'));
check(RadarUI.state().preferences35.guide41===true&&shown(q('[data-slot=mine]')),'example home');
check(all('#s51indices button.card[data-code]').length===4&&q('#homeHeat471 tr'),'missing cards after choice');
check(buttons()<=25,'home buttons '+buttons());
check(!shown(q('[data-slot=cloud]'))&&!shown(q('[data-slot=links]')),'quiet default');
await shot('home');

// The map is complete, without duplicates
const pages=Object.keys(RadarUI.pages()),mapped=RadarUI.Menu61.list.flatMap(RadarUI.Menu61.keys);
check(new Set(mapped).size===mapped.length,'duplicate page');
check(pages.every(k=>mapped.includes(k))&&mapped.every(k=>pages.includes(k)),'unmapped '+pages.filter(k=>!mapped.includes(k)));
const entries=RadarUI.Menu61.list.filter(s=>!s.hidden);
check(entries.length===8&&all('aside [data-section]').length===8,'eight entries');
check(RadarUI.Menu61.list.every(s=>s.tabs.length<=6),'short tab rows');

// Every page is reachable from the sidebar with at most three clicks
for(const s of entries){
  for(const k of RadarUI.Menu61.keys(s)){
    await click('aside [data-section='+s.id+']');
    check(RadarUI.here()===s.tabs[0]&&active()===s.id,'entry '+s.id);
    if(s.id==='today'){
      check(q('#subnav').hidden,'Today has no duplicate cockpit tab');
      if(k==='cockpit35'){
        await click('#s51today [data-v=cockpit35]');await ready('cockpit35');
        check(q('#home471 #cockpit35View')&&RadarUI.here()==='home'&&active()==='today','tasks inside Today');
        fits(k);
        await act('collapse65');
        check(!q('#cockpit35View')&&buttons()<=25,'close tasks');
      }else check(k==='home'&&q('#title').textContent===RadarUI.pages().home,'home heading');
      continue;
    }
    const task=RadarUI.Menu61.task(k);
    if(task!==s.tabs[0]){
      if(!s.tabs.includes(task))await click('#subnav [data-a=sectionMore]');
      await click((s.tabs.includes(task)?'#subnav':'#popup')+' [data-v="'+task+'"]');
    }
    if(task!==k)await click('#subnav [data-mode62][data-v="'+k+'"]');
    await until(()=>RadarUI.here()===k&&q('#title').textContent===RadarUI.pages()[k],'open '+k);
    check(q('#subnav .on')?.dataset.v===task&&active()===s.id,'highlight '+k);
    if(['quality30','schedule31','settings','vault41'].includes(k)){
      check(q('#subnav .on').innerText.trim()===q('#title').innerText.trim(),'title agrees with tab '+k);
    }
    if(q('[data-mode62]'))check(q('[data-mode62][aria-current]')?.dataset.v===k,'selected mode '+k);
    check(!q('#popup').innerHTML,'menu closed '+k);
    fits(k);
  }
}
for(const [k,want] of [['profile50',6],['ai29',2]]){
  RadarUI.navigate(k);await delay(120);
  check(active()===''&&all('#subnav [data-a=nav]').length===want,'outside the entries '+k);
}
RadarUI.navigate('manual41');await delay(120);check(q('#subnav').hidden,'no empty row');

// Keyboard and the menu
RadarUI.navigate('cloud50');await delay(150);
const first=q('#subnav button');first.focus();key(first,'ArrowRight');
check(document.activeElement===q('#subnav').children[1],'arrow right');
key(document.activeElement,'ArrowLeft');check(document.activeElement===first,'arrow left');
await click('#subnav [data-a=sectionMore]');
check(q('#popup').innerText.includes('经典功能')&&q('#popup').innerText.includes('信号检验'),'classic pages named');
const box=q('.popover').getBoundingClientRect();
check(box.right<=innerWidth&&box.bottom<=innerHeight,'menu inside window');await shot('more');
q('#popup button').focus();key(document.activeElement,'Escape');
check(!q('#popup').innerHTML&&document.activeElement===q('#subnav [data-a=sectionMore]'),'escape returns focus');

// Search by old names and everyday phrases
const find=async text=>{key(document.body,'k',{ctrlKey:true});await until(()=>q('#find35'));field('#find35',text);};
await find('');
check(all('#results35 [data-find35]').length===pages.length&&all('#results35 h3').length===RadarUI.Menu61.list.length,'full directory');
await shot('finder');RadarUI.closeModal();
// Freeze the last full directory, including the page which became this dialog.
const legacy={
  home:'市场总览',market50:'沪深行情',profile50:'个股资料',star:'我的自选',wallet:'持仓管理',
  review50:'收盘复盘',ideas50:'每日推荐',cloud50:'云端 AI 操盘',replay23:'盲盘训练',cockpit35:'交易驾驶舱',
  quality30:'数据质量',ai29:'AI 投研助手',review20:'复盘助手',market:'行情中心',assets25:'ETF 与北交所',
  mood:'市场情绪',cycle27:'情绪周期',sector:'板块与资金',funds28:'资金流向',finance28:'基本面分析',
  history30:'历史档案',facts41:'证券沿革',events29:'公告与新闻',calendar38:'风险日历',multi:'多策略选股',
  rules21:'条件选股',language29:'自然语言选股',formula26:'策略工坊',select:'经典选股',sweep:'盘后扫描',
  minute18:'盘中异动',radar:'监测雷达',focus34:'重点监测',plan19:'计划与风控',account37:'交割单账本',
  profile40:'交易画像',stress24:'压力测试',paper16:'模拟交易',quant47:'AI 自动交易',diary20:'交易日志',
  lab16:'策略回测',lab39:'分钟回测',joint30:'联合回测',replay32:'历史池回测',rights33:'分红与送转',
  study22:'信号检验',forward36:'推荐跟踪',record:'推荐复盘',study:'策略研究',archive:'信号档案',
  center17:'数据中心',schedule31:'自动维护',collector41:'后台积累',calendar31:'覆盖日历',ledger32:'股票池与日线',
  data25:'行情增强',tools:'数据管理',vault41:'安全与偏好',manual41:'用户手册',settings:'系统设置',
  model29:'模型设置',tester26:'策略优化与回测',alerts26:'自定义策略提醒',tools51:'找工具',coverage52:'历史数据体检',
  factor53:'多因子策略库',strategy54:'我的策略',lab55:'AI 历史操盘',arena56:'同场对照',learn57:'机器学习与组合',
  challenge59:'实验对照练习',habits59:'交易行为复盘',runtime60:'运行与换机',
};
check(Object.keys(legacy).length===73,'frozen old names');
for(const [k,label] of Object.entries({quality30:'数据状态',schedule31:'自动更新',settings:'偏好设置',vault41:'安全与备份',factor53:'多因子策略库'})){
  check(RadarUI.pages()[k]===label,'page name '+label);
  await find(label);check(q('#results35 [data-find35]')?.dataset.find35===k,'new name '+label);RadarUI.closeModal();
}
for(const [k,name] of Object.entries(legacy)){
  await find(name);
  check(q('#results35 [data-find35]')?.dataset.find35===k,'old name '+name);
  RadarUI.closeModal();
}
await find('找工具');key(q('#find35'),'Enter');
check(!q('#find35').value&&all('#results35 [data-find35]').length===pages.length,'finder moved to directory');
RadarUI.closeModal();
for(const [phrase,goal] of [['股价到 18 元提醒我','radar'],['交割单账本','account37'],['盲盘训练','replay23'],['多因子选股','factor53'],
    ['一键修复','quality30'],['退出后继续','schedule31'],['日常设置','settings'],['备份与恢复','tools'],['后台记录','collector41']]){
  await find(phrase);check(q('#results35 [data-find35]').dataset.find35===goal,'phrase '+phrase);RadarUI.closeModal();
}
await find('盲盘训练');check(q('#results35').innerText.includes('模拟与回测'),'location');
key(q('#find35'),'Enter');await until(()=>RadarUI.here()==='replay23');

// A page the user pinned stays within reach, untouched defaults do not add a list
check(!q('.s51-favs'),'no default favorites');
await find('联合回测');await click('[data-pin35=joint30]');await until(()=>RadarUI.state().preferences35.pins.includes('joint30'));
RadarUI.closeModal();check(q('.s51-favs')?.innerText.includes('联合回测'),'own favorite');

// A persisted shortcut and pin keep working even when the target became a dialog.
const prefs=RadarUI.state().preferences35;
RadarUI.state().preferences35=await RadarUI.call('pref35',{pins:['tools51'],quick:['tools51',...prefs.quick.slice(1)]});
RadarUI.shell();
await click('[data-w51=favorite][data-id=tools51]');await until(()=>q('#find35'));
field('#find35','联合回测');await click('[data-pin35=joint30]');
await until(()=>RadarUI.state().preferences35.pins.includes('joint30'));
check(RadarUI.state().preferences35.pins.includes('tools51'),'pin survives unrelated edit');
RadarUI.closeModal();key(document.body,'1',{code:'Digit1',altKey:true});
await until(()=>q('#find35'),'Alt+1 opens old pin');RadarUI.closeModal();

// The live library keeps its own answer and the same entries
await click('[data-a=mode]');
check(q('#popup').innerText.includes('示例数据')&&!q('#popup').innerText.includes('模拟行情'),'plain names');
await click('[data-a=switch][data-v=live]');await until(()=>RadarUI.live()&&!q('#shell').inert);
check(!q('.welcome41')&&all('aside [data-section]').length===8,'live entries');fits('live');await shot('live');
await click('[data-a=mode]');await click('[data-a=switch][data-v=demo]');
await until(()=>!RadarUI.live()&&!q('#shell').inert);check(!q('.welcome41'),'asked once');
check(!errors.length,errors.join(' | '));
""",
    prepare=offline_libraries,
    welcome=True,
)
