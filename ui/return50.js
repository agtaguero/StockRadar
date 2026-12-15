/* One local reading position, valid only for the originating library and this visit. */
(() => {
  'use strict';
  const allowed=new Set(['home','market50','star','wallet','ideas50','review50','cloud50']);
  const $=id=>document.getElementById(id), api=()=>window.RadarUI;
  const tables=()=>[...$('main').querySelectorAll('.tablewrap,.sr-table')];
  const details=()=>[...$('main').querySelectorAll('details')];
  let point=null,seq=0;
  const clear=()=>{point=null;++seq;};
  function capture(from,mode){
    if(!allowed.has(from))return null;
    const book=$('personal50');
    return {from,mode,top:$('main').scrollTop,
      tables:tables().map(el=>[el.scrollTop,el.scrollLeft]),
      opened:details().map(el=>el.open),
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
    const sections=details();
    if(sections.length===p.opened.length)sections.forEach((el,i)=>{el.open=p.opened[i];});
    tables().forEach((el,i)=>{
      if(p.tables[i]){el.scrollTop=p.tables[i][0];el.scrollLeft=p.tables[i][1];}
    });
    $('main').scrollTop=p.top;
  }
  window.DeskReturn50={clear,visit,button,go,finish,from:key=>point?.from===key};
})();
