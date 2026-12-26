/* One local reading position, valid only for the originating library and this visit. */
(() => {
  'use strict';
  const allowed=new Set(['home','market50','star','wallet','ideas50','review50','cloud50']);
  const $=id=>document.getElementById(id), api=()=>window.RadarUI;
  // Only index structural redraws. A changed row order must not transfer an open proof
  // or a horizontal scroll position to a different security.
  function indexed(root){
    const keys=new Map(),nodes=new Map();
    for(const el of root.querySelectorAll('[data-reading50],details,.tablewrap,.sr-table')){
      const parent=el.parentElement?.closest('[data-reading50],details');
      const kind=el.tagName==='DETAILS'?'details':el.matches('.tablewrap,.sr-table')?'table':'item';
      const label=el.dataset.reading50||el.id||(kind==='details'?
        el.querySelector(':scope > summary')?.textContent:el.querySelector('thead')?.textContent);
      if(!label)continue;
      const key=JSON.stringify([keys.get(parent),kind,label]);
      keys.set(el,key);
      // Ambiguous titles stay at their default rather than opening someone else's detail.
      nodes.set(key,nodes.has(key)?null:el);
    }
    return nodes;
  }
  function reading(root){
    const main=$('main'),top=main.scrollTop,sections=new Map(),tables=new Map();
    const active=document.activeElement,bounds=main.getBoundingClientRect();
    let anchor=null,focus=null;
    for(const [key,el] of indexed(root)){
      if(!el)continue;
      const isDetail=el.tagName==='DETAILS';
      if(isDetail)sections.set(key,el.open);
      else if(el.matches('.tablewrap,.sr-table'))tables.set(key,[el.scrollTop,el.scrollLeft]);
      const card=el.classList.contains('w50-candidate');
      if(!isDetail&&!card)continue;
      const target=isDetail?el.querySelector(':scope > summary'):el.querySelector('.w50-name');
      if(target&&target===active)focus=key;
      if((!top||anchor)&&focus!==key)continue;
      if(focus!==key&&!card&&(!el.open||!el.dataset.reading50))continue;
      const rect=(focus===key?target:el).getBoundingClientRect();
      if(rect.bottom>bounds.top&&rect.top<bounds.bottom)anchor={key,y:rect.top,control:focus===key};
    }
    return {top,sections,tables,focus,anchor};
  }
  function restore(root,p){
    if(!root||!p)return;
    const main=$('main'),nodes=indexed(root);
    for(const [key,open] of p.sections){
      const el=nodes.get(key);
      if(el)el.open=open;
    }
    for(const [key,[y,x]] of p.tables){
      const el=nodes.get(key);
      if(el){el.scrollTop=y;el.scrollLeft=x;}
    }
    const control=el=>el?.querySelector(el.tagName==='DETAILS'?':scope > summary':'.w50-name');
    if(p.focus&&document.activeElement===document.body)control(nodes.get(p.focus))?.focus({preventScroll:true});
    const a=p.anchor,el=a&&nodes.get(a.key),ref=a?.control?control(el):el;
    main.scrollTop=ref?.getClientRects().length?main.scrollTop+ref.getBoundingClientRect().top-a.y:p.top;
  }
  let point=null,seq=0;
  const clear=()=>{point=null;++seq;};
  function capture(from,mode){
    if(!allowed.has(from))return null;
    const book=$('personal50');
    return {from,mode,view:reading($('main')),tasks65:from==='home'&&!!$('cockpit35View'),
      draft:$('jump50')?.querySelector('input')?.value,
      personal:book&&{at:book.at,term:$('termPersonal50').value,sort:$('sortPersonal50').value}};
  }
  function visit(from,to,mode,mark){
    ++seq;
    if(to==='profile50'){
      if(from!=='profile50')point=capture(from,mode);
      return;
    }
    const resuming=mark&&mark===point&&mark.from===to&&mark.mode===mode;
    point=null;
    if(resuming)return {...mark,seq};
  }
  function button(){
    if(!point)return '';
    const title=api().pages()[point.from];
    return `<button type="button" class="link w50-back" data-a="backList50" title="回到${title}（Alt + ←）">${api().icon('right',16)}返回${title}</button>`;
  }
  function go(){
    if(!point||api().here()!=='profile50'||api().state().mode!==point.mode)return;
    api().navigate(point.from,{},point);
  }
  async function finish(p,loaded,portfolio){
    await loaded;
    if(p.seq!==seq||api().here()!==p.from||api().state().mode!==p.mode||$('main').querySelector('.sr-alert:not(:empty)'))return;
    if(p.personal&&$('personal50')){
      $('termPersonal50').value=p.personal.term;
      $('sortPersonal50').value=p.personal.sort;
      $('personal50').at=p.personal.at;
      portfolio.paint(p.from);
    }
    const to=$('jump50')?.querySelector('input');
    if(to&&p.draft!==undefined)to.value=p.draft;
    restore($('main'),p.view);
  }
  window.DeskReturn50={clear,visit,button,go,finish,reading,restore,from:key=>point?.from===key};
})();
