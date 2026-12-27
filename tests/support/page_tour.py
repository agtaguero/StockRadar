"""Exercise public routes and nested views in source and frozen desktops."""

TOUR = r"""
let route='';
const errors=[], nested=new Set();
window.addEventListener('error',e=>errors.push(route+' '+e.message));
window.addEventListener('unhandledrejection',e=>errors.push(route+' '+String(e.reason)));
const topics=(await RadarUI.call('manual41')).chapters;
const titles=RadarUI.pages(), routes=Object.entries(titles);
check(routes.length>=72,'navigation list');

async function inspect(title, helpPage=title){
  await until(()=>visible().trim().length>0,route);
  check(q('#title').textContent===title,route+' title');
  check(!q('main .sr-alert')?.innerText,route+' alert '+q('main .sr-alert')?.innerText);
  check(!/undefined|NaN|\[object Object\]/.test(visible()),route+' invalid value');
  for(const el of all('main,#main>.stack,.studio,.sr-body,.sr-block,.sr-line,#shell>header,aside,#local,#nav')){
    if(el.clientWidth)check(el.scrollWidth<=el.clientWidth+2,route+' overflow '+el.tagName+'.'+el.className+' '+el.scrollWidth+' / '+el.clientWidth);
  }
  check(!q('path[d="undefined"]'),route+' icon');
  check(!q('#overlay>*'),route+' unsolicited dialog');
  document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'F1',bubbles:true,cancelable:true}));
  await until(()=>q('.help41 article h2'),route+' context');
  const ch=topics.find(c=>c.title===q('.help41 article h2').textContent);
  check(ch&&ch.pages.includes(helpPage),route+' wrong topic '+ch?.title);
  check(q('.help41').clientWidth>=q('.help41').scrollWidth-2,route+' help overflow');
  RadarUI.closeModal();
  check(!errors.length,errors.join(' / '));
}

async function inside(key, selector, helpPage){
  route=key+' / demo';
  const entry=RadarUI.Studio.pages[key];
  check(entry?.inner,route+' must be nested');
  await until(()=>RadarUI.here()===key&&q(selector)?.getClientRects().length,route);
  await inspect(entry.title,helpPage);
  nested.add(key);
}

async function openReports(){
  // Each nested view depends on the selection or report created by its parent.
  RadarUI.navigate('multi');
  await click('main [data-v=multiArchive]');
  await inside('multiArchive','#journal15View',titles.forward36);
  RadarUI.navigate('multi');
  await click('main [data-p15=evidence]');
  await click('[data-a=research15]');
  await inside('history15','#history15View',titles.forward36);

  RadarUI.navigate('lab16');
  await click('main [data-v=validation20]');
  await inside('validation20','#validation20Form',titles.lab16);
  RadarUI.navigate('lab16');
  await click('#run16');
  await inside('compare16','#compare16Table tbody tr',titles.lab16);
  await click('#compare16Table [data-a=show16]');
  await inside('report16','#r16Chart',titles.lab16);
  for(const [key,entry] of Object.entries(RadarUI.Studio.pages)){
    if(entry.inner)check(nested.has(key),'untested nested view '+key);
  }
}

for(const mode of ['demo','live']){
  if(mode==='live'){
    await click('[data-a=mode]');await click('[data-a=switch][data-v=live]');
    await until(()=>RadarUI.state().mode==='live');
  }
  check(RadarUI.state().mode===mode,'library '+mode);
  for(const [k,title] of routes){
    route=k+' / '+mode;
    RadarUI.navigate(k);await delay(140);
    if(q('main .studio'))await ready(k);
    if(k==='cockpit35'){
      check(RadarUI.here()==='home'&&q('#tasks65 #cockpit35View')?.getClientRects().length,
        route+' tasks are visible in today');
    }
    await inspect(k==='cockpit35'?titles.home:title,title);
  }
  await shot(mode);
  if(mode==='demo')await openReports();
}
"""
