/* Shared desktop page helpers. Keep input and job state within the active market library. */
(() => {
  'use strict';
  const api=()=>RadarUI;
  const e=value=>api().esc(value);
  const n=(value,digits=2)=>api().fmt(value,digits);
  const pct=value=>api().pct(value);
  const status=(value,kind='')=>api().tag(value,kind);
  const money=(value,digits=2)=>value==null?'—':(value>0?'+':'')+n(value,digits);
  const delta=(value,unit='%')=>value==null?'—':`<span class="${value>0?'up':value<0?'dn':'dim'}">${money(value)}${e(unit)}</span>`;
  const note=text=>`<small class="sr-hint">${e(text)}</small>`;
  const warn=text=>text?`<div class="notice sr-warning">${e(text)}</div>`:'';
  const btn=(act,text,cls='btn',value='',disabled=false,ico='')=>`<button type="button" class="${cls}" data-do="${e(act)}" data-value="${e(value)}" ${disabled?'disabled':''}>${ico?api().icon(ico,16):''}${e(text)}</button>`;
  const go=(page,text,cls='link',params={})=>btn('go',text,cls,JSON.stringify([page,params]));
  const tabs=(name,labels,val)=>`<div class="seg sr-tabs">${Object.entries(labels).map(([v,t])=>btn(name,t,v===val?'on':'',v)).join('')}</div>`;
  const line=(a,b='')=>`<div class="sr-line">${a}${b?'<div class="grow"></div>'+b:''}</div>`;
  const block=(title,body,right='',cls='')=>`<section class="panel sr-block ${cls}">${title?line(`<h2>${e(title)}</h2>`,right):''}${body}</section>`;
  const empty=(text,action='')=>`<div class="sr-empty">${e(text)}${action}</div>`;
  const field=(name,label,value='',type='text',attrs='')=>`<label class="sr-field"><span>${e(label)}</span><input name="${e(name)}" type="${type}" value="${e(value)}" ${attrs}></label>`;
  const select=(name,label,choices,value)=>`<label class="sr-field">${label?'<span>'+e(label)+'</span>':''}<select name="${e(name)}" aria-label="${e(label||name)}">${Object.entries(choices).map(([k,t])=>`<option value="${e(k)}" ${String(value)===k?'selected':''}>${e(t)}</option>`).join('')}</select></label>`;
  const toggle=(name,label,on=false,disabled=false)=>`<label class="sr-check"><input type="checkbox" name="${e(name)}" ${on?'checked':''} ${disabled?'disabled':''}>${e(label)}</label>`;
  const submit=(text,disabled=false,cls='primary')=>`<button type="submit" class="${cls}" ${disabled?'disabled':''}>${e(text)}</button>`;
  const form=(name,body,cls='sr-inline')=>`<form class="${cls}" autocomplete="off" data-submit="${e(name)}">${body}</form>`;
  const stats=(values,cls='')=>`<div class="sr-stats ${cls}">${values.map(([title,v,hint])=>`<div><small>${e(title)}</small><strong>${v}</strong>${hint?note(hint):''}</div>`).join('')}</div>`;
  const table=(heads,rows,blank='暂无记录')=>rows.length?`<div class="tablewrap sr-table"><table><thead><tr>${heads.map(h=>'<th>'+e(h)+'</th>').join('')}</tr></thead><tbody>${rows.map(r=>'<tr>'+r.map(v=>`<td>${v??'—'}</td>`).join('')+'</tr>').join('')}</tbody></table></div>`:empty(blank);
  function pageTable(s,key,heads,rows,render,blank,size=20){
    const count=Math.max(1,Math.ceil(rows.length/size)),index=Math.max(0,Math.min(s.pages[key]||0,count-1));
    const jump=(label,to)=>btn('paginate',label,'btn',key+'|'+to,to<0||to>=count);
    return table(heads,rows.slice(index*size,(index+1)*size).map((r,i)=>render(r,index*size+i)),blank)+
      (count===1?'':line(note(`共 ${n(rows.length,0)} 条 · 第 ${index+1} / ${count} 页`),jump('首页',index===0?-1:0)+jump('上一页',index-1)+jump('下一页',index+1)+jump('末页',index===count-1?count:count-1)));
  }
  function chart(data,key,unit='%',title='累计收益'){
    const a=data.filter(r=>Number.isFinite(r[key]));
    if(!a.length)return empty('没有可绘制的有效样本');
    const vals=a.map(r=>r[key]),hi=Math.max(0,...vals),lo=Math.min(0,...vals),span=hi-lo||1;
    const x=i=>20+i*760/Math.max(1,data.length-1),y=v=>12+136*(hi-v)/span;
    let path='',draw=false;
    for(const [i,r] of data.entries()){
      if(!Number.isFinite(r[key])){draw=false;continue;}
      path+=(draw?'L':'M')+x(i).toFixed(2)+' '+y(r[key]).toFixed(2)+' ';draw=true;
    }
    return `<div class="sr-chart" role="img" aria-label="${e(title)}"><div>${e(title)}　${n(hi)}${e(unit)}</div>
      <svg viewBox="0 0 800 160" preserveAspectRatio="none" aria-hidden="true"><path class="sr-axis" d="M20 ${y(0)}H780"/><path d="${path}"/></svg>
      <div>${n(lo)}${e(unit)}</div>${line(e(data[0].date||data[0].day||''),e(data.at(-1).date||data.at(-1).day||''))}</div>`;
  }
  function values(form){
    const out=Object.fromEntries(new FormData(form));
    form.querySelectorAll('[type=checkbox][name]').forEach(t=>out[t.name]=t.checked);
    return out;
  }
  const controls = new WeakMap();
  function manage(key, spec){
    let s;
    const root=()=>document.getElementById(key+'View');
    const reset=()=>{s={pages:{},error:'',seq:0,busy:false,params:{},...spec.initial?.()};};
    reset();
    const markup=()=>s.data?spec.view(s):empty(s.error?'请检查输入后重试':'正在读取本地资料…');
    const alertHtml=()=>s.error?line(warn(s.error),btn(s.data?'dismiss':'retry',s.data?'关闭':'重试','btn')):'';
    // Quote and watchlist changes can redraw the shell while a request is pending or failed.
    const page=()=>`<div id="${key}View" class="studio stack" data-studio="${key}"${s.busy?' aria-busy="true"':''}>
      <div class="sr-alert" role="alert">${alertHtml()}</div>
      <div class="sr-body stack"${s.busy?' inert':''}>${markup()}</div></div>`;
    function update(){
      const el=root();if(!el)return;
      if(s.busy)el.setAttribute('aria-busy','true');else el.removeAttribute('aria-busy');
      el.querySelector('.sr-body').toggleAttribute('inert',s.busy);
      el.querySelector('.sr-alert').innerHTML=alertHtml();
    }
    function draw(){
      if(!root())return;
      root().querySelector('.sr-body').innerHTML=markup();update();
    }
    async function work(fn,redraw=true){
      const owner=s,seq=++s.seq;
      s.error='';s.busy=true;update();
      try{
        const value=await fn(owner);
        if(s!==owner||seq!==s.seq)return;
        s.busy=false;
        if(value!==false&&redraw)draw();else update();
      }catch(err){
        if(s!==owner||seq!==s.seq)return;
        s.busy=false;s.error=err.message||'读取失败';update();
        root()?.querySelector('.sr-alert').scrollIntoView({block:'nearest'});
      }
    }
    const load=(owner,params)=>spec.load?spec.load(owner,params):api().call(key,params).then(data=>{owner.data=data;});
    const enter=(params={},resume=false)=>work(async owner=>{
      owner.params=params;
      if(resume&&spec.resume&&owner.data)await spec.resume(owner);
      else await load(owner,params);
    });
    const handle=async (act,v,el)=>{
      if(s.busy)return;
      if(act==='go'){api().navigate(...JSON.parse(v));return;}
      if(act==='retry')return enter(s.params);
      if(act==='dismiss'){s.error='';return update();}
      if(act==='paginate'){
        const [id,to]=v.split('|');s.pages[id]=Number(to);
        const y=el.closest('section')?.getBoundingClientRect().top,at=el.closest('section')&&[...root().querySelectorAll('section')].indexOf(el.closest('section'));
        draw();if(at!=null&&Number.isFinite(y)){
          const next=root().querySelectorAll('section')[at]; if(next)next.scrollIntoView({block:'start'});
        }return;
      }
      await work(owner=>spec.action(owner,act,v,el));
    };
    const entry = {
      title:spec.title, inner:spec.inner, page, enter, reset,
      // A page may invalidate a selection or return a new request owner before the first render.
      willEnter:spec.willEnter && ((params,resume)=>{s=spec.willEnter(s,params,resume)??s;}),
      leave:spec.leave && (next=>spec.leave(s,next)),
      receive:spec.receive && (msg=>spec.receive(s,msg,draw,work,root))
    };
    controls.set(entry, {host: spec.host || key, root, handle});
    return {entry, controller: {page, enter, draw, work, root, state: () => s}};
  }
  // A single pair of delegates also handles nested pages such as today's tasks.
  function controller(element) {
    const root = element?.closest('[data-studio]');
    if (!root) return;
    const control = controls.get(RadarUI.Studio.pages[root.dataset.studio]);
    if (control?.host === api().here() && control.root() === root) return control;
  }
  RadarUI.events.on('click', event => {
    const button = event.target.closest('[data-do]');
    if (!button || button.disabled) return;
    controller(button)?.handle(button.dataset.do, button.dataset.value, button);
  });
  RadarUI.events.on('submit', event => {
    const form = event.target;
    if (!form.dataset.submit) return;
    const entry = controller(form);
    if (!entry) return;
    event.preventDefault();
    entry.handle(form.dataset.submit, values(form), form);
  });

  Object.assign(RadarUI.Studio, {
    api,e,n,pct,status,money,delta,note,warn,btn,go,tabs,line,block,empty,field,select,toggle,
    submit,form,stats,table,pageTable,chart,values,manage
  });
})();
