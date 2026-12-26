"""Eight entries reach every page, old names stay searchable and the first question appears once."""

from desktop_kit import offline_libraries, run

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
fits('welcome');await shot('welcome');
await click('[data-a=dismissGuide41]');await until(()=>!q('.welcome41'));
check(RadarUI.state().preferences35.guide41===true&&shown(q('[data-slot=mine]')),'example home');
check(buttons()<=25,'home buttons '+buttons());
check(!shown(q('[data-slot=cloud]'))&&!shown(q('[data-slot=links]')),'quiet default');
await shot('home');

// The map is complete, without duplicates
const pages=Object.keys(RadarUI.pages()),mapped=Menu61.list.flatMap(Menu61.keys);
check(new Set(mapped).size===mapped.length,'duplicate page');
check(pages.every(k=>mapped.includes(k))&&mapped.every(k=>pages.includes(k)),'unmapped '+pages.filter(k=>!mapped.includes(k)));
const entries=Menu61.list.filter(s=>!s.hidden);
check(entries.length===8&&all('aside [data-section]').length===8,'eight entries');
check(Menu61.list.every(s=>s.tabs.length<=6),'short tab rows');

// Every page is reachable from the sidebar with at most three clicks
for(const s of entries){
  for(const k of Menu61.keys(s)){
    await click('aside [data-section='+s.id+']');
    check(RadarUI.here()===s.tabs[0]&&active()===s.id,'entry '+s.id);
    if(k!==s.tabs[0]){
      if(!s.tabs.includes(k))await click('#subnav [data-a=sectionMore]');
      await click((s.tabs.includes(k)?'#subnav':'#popup')+' [data-v="'+k+'"]');
    }
    await until(()=>RadarUI.here()===k&&q('#title').textContent===RadarUI.pages()[k],'open '+k);
    check(q('#subnav .on')?.dataset.v===k&&active()===s.id,'highlight '+k);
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
check(all('#results35 [data-find35]').length===pages.length&&all('#results35 h3').length===Menu61.list.length,'full directory');
await shot('finder');RadarUI.closeModal();
for(const k of pages){
  await find(RadarUI.pages()[k]);
  check(q('#results35 [data-find35]')?.dataset.find35===k,'old name '+RadarUI.pages()[k]);
  RadarUI.closeModal();
}
for(const [phrase,goal] of [['股价到 18 元提醒我','radar'],['交割单账本','account37'],['盲盘训练','replay23'],['多因子选股','factor53']]){
  await find(phrase);check(q('#results35 [data-find35]').dataset.find35===goal,'phrase '+phrase);RadarUI.closeModal();
}
await find('盲盘训练');check(q('#results35').innerText.includes('模拟与回测'),'location');
key(q('#find35'),'Enter');await until(()=>RadarUI.here()==='replay23');

// A page the user pinned stays within reach, untouched defaults do not add a list
check(!q('.s51-favs'),'no default favorites');
await find('联合回测');await click('[data-pin35=joint30]');await until(()=>RadarUI.state().preferences35.pins.includes('joint30'));
RadarUI.closeModal();check(q('.s51-favs')?.innerText.includes('联合回测'),'own favorite');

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
