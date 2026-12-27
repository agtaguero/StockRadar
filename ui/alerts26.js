/* Subscribers keep the exact rule used to create them, even when its template is edited. */
(() => {
  'use strict';
  const ui=()=>RadarUI,root=()=>document.getElementById('alerts26View');
  const e=x=>ui().esc(x??''),side=x=>x==='sell'?'卖出条件':'买入条件';
  const btn=(key,text,id='',cls='link')=>`<button type="button" data-n26="${key}" data-id="${id}" class="${cls}">${text}</button>`;
  const option=(v,k,on)=>`<option value="${e(v)}" ${on?'selected':''}>${e(k)}</option>`;
  let s;
  const resetPage=()=>{s={panel:null,code:'',draft:null,index:0,side:'buy',tab:'rules',busy:false,error:'',serial:0};};
  resetPage();
  function choices(){
    const a=[];
    if(s.draft)a.push(['工坊草稿',s.draft]);
    for(const r of s.panel.rules)a.push(['已保存',r]);
    for(const r of s.panel.templates)a.push(['模板',r]);
    return a;
  }
  const rule=()=>choices()[s.index]?.[1]||choices()[0][1];
  const split=x=>x.blocked?'黑名单暂停':!x.enabled?'已暂停':x.note||(!x.last?'等待首次核验':x.matched?'已满足':'未满足');
  function entries(p){
    if(!p.rows.length)return '<div class="empty">尚未订阅。选择策略、股票和条件，添加第一条提醒。</div>';
    return p.rows.map(r=>`<article class="n26-rule">
      <div><b>${e(r.name)}</b><small>${r.code}</small></div>
      <div><b>${e(r.rule.name)}</b><small>${side(r.side)}</small></div>
      <div><span class="${r.matched&&!r.blocked&&r.enabled&&!r.note?'up':''}">${e(split(r))}</span><small>${r.last?'上次核验 '+r.last:'尚无基线'}</small></div>
      <div class="d25-row">${btn('open','查看策略',r.id)}${btn('toggle',r.enabled?'暂停':'启用',r.id,'btn')}${btn('remove','移除',r.id)}</div></article>`).join('');
  }
  function events(p){
    if(!p.events.length)return '<div class="empty">暂无触发记录。首次核验仅记录状态，之后从未满足变为满足时才触发。</div>';
    return p.events.map(x=>`<details class="n26-history"><summary>${e(x.stamp)}　${e(x.code)} · ${e(x.rule.name)}　${side(x.side)}　收盘 ${ui().fmt(x.detail.close,2)} 元</summary>
      ${x.detail.checks.map(t=>`<p>${e(t.path)} · ${e(t.label)} ${e(t.op)} ${e(t.value)}${e(t.unit)}　实际 ${t.actual==null?'—':ui().fmt(t.actual,3)}　${t.passed?'满足':t.passed===null?'缺数':'未满足'}</p>`).join('')}
      ${btn('review','查看触发策略',x.id)}</details>`).join('');
  }
  function body(){
    const p=s.panel;
    if(!p)return `<div class="empty">${e(s.error||'读取订阅…')} ${btn('reload','刷新')}</div>`;
    const first=ui().state().quotes.find(q=>RadarUI.StockInput.marketCode(q.code));
    if(s.code==null&&first)s.code=first.code;
    if(!rule().sell)s.side='buy';
    const enabled=p.rows.filter(x=>x.enabled&&!x.blocked).length;
    return `<div class="d25-row">${btn('back','返回策略工坊','','btn')}${ui().btn('nav','监测雷达','link','','radar')}<div class="grow"></div>
    <span class="dim">启用 ${enabled} 条　已用 ${p.rows.length} / ${p.limit}</span>${btn('reload','刷新','','btn')}</div>
    <section class="panel d25-pad"><div class="d25-row"><h2>收盘条件提醒</h2><span class="tag">${ui().live()?'联网行情':'演示 · 不发送通知'}</span></div>
    <form id="n26Form" class="d25-row">
      <label>策略快照<select id="n26Rule">${choices().map(([k,x],i)=>option(i,k+' · '+x.name,i===s.index)).join('')}</select></label>
      <label>已载入股票${RadarUI.StockInput.field(s.code,'已载入股票','alerts')}</label>
      <label>提醒方向<select id="n26Side">${(rule().sell?['buy','sell']:['buy']).map(k=>option(k,side(k),k===s.side)).join('')}</select></label>
      <button class="primary" ${s.busy||!first||p.rows.length>=p.limit?'disabled':''}>添加提醒</button>
    </form>
    ${!first?'<p>当前没有可用沪深 A 股，请先加载股票行情。</p>':''}
    <div class="d25-note">订阅时保存策略副本，后续编辑不会改变现有订阅。仅核验买卖条件，止盈止损由回测按持仓成本计算。<br>
    保持软件运行，交易日收盘后更新行情与日线。首次核验和重新启用只建立基线。仅从未满足变为满足时通知一次，休市补录不追发。</div>
    </section>
    <section class="panel"><div class="d25-pad d25-row"><div class="seg">${btn('rules','订阅列表 · '+p.rows.length,'',s.tab==='rules'?'on':'')}${btn('events','最近触发 · '+p.events.length,'',s.tab==='events'?'on':'')}</div>
    <div class="grow"></div><span class="dim">本地提醒 · 不会自动下单</span></div>
    ${s.tab==='rules'?entries(p):events(p)}</section>`;
  }
  function paint(){if(root())root().innerHTML=body();}
  async function load(op='alerts26',x={}){
    const mem=s,n=++s.serial;
    s.busy=true;
    try{
      const p=await ui().call(op,x);
      if(mem!==s||n!==s.serial)return;
      if(op==='alerts26'&&root()?.querySelector('#n26Form')?.contains(document.activeElement)){
        s.busy=false;
        return;
      }
      s.panel=p;s.error='';
      if(op==='addAlert26')s.tab='rules';
    }catch(err){if(mem!==s||n!==s.serial)return;s.error=err.message;ui().toast(s.error);}
    s.busy=false;paint();
  }
  const pageHtml=()=>`<div id="alerts26View">${body()}</div>`;
  const openPage=(params={})=>{
    resetPage();
    s.draft=params?.strategy||null;s.code=params?.code||null;s.side=params?.side==='sell'?'sell':'buy';
    load();
  };
  const onMessage=msg=>{if(root()&&!s.busy&&msg.state&&!root().contains(document.activeElement))load();};
  RadarUI.events.onPage('alerts26', 'input',ev=>{
    if(ev.target.id==='n26Code')s.code=ev.target.value;
  });
  RadarUI.events.onPage('alerts26', 'change',ev=>{
    if(!ev.target.closest('#n26Form'))return;
    const {id,value}=ev.target;
    if(id==='n26Rule'){s.index=Number(value);paint();}
    if(id==='n26Side')s.side=value;
  });
  RadarUI.events.onPage('alerts26', 'submit',ev=>{
    if(ev.target.id!=='n26Form')return;
    ev.preventDefault();
    if(!s.busy)load('addAlert26',{code:ev.target.querySelector('#n26Code').value,rule:rule(),side:s.side});
  });
  RadarUI.events.onPage('alerts26', 'click',ev=>{
    const el=ev.target.closest('#alerts26View [data-n26]');if(!el||s.busy)return;
    const k=el.dataset.n26,id=Number(el.dataset.id);
    if(k==='reload')return load();
    if(k==='rules'||k==='events'){s.tab=k;paint();return;}
    if(k==='back')return ui().navigate('formula26',{strategy:rule(),side:s.side,code:ui().state().quotes.find(q=>q.code===s.code)?.code||''});
    const row=(k==='review'?s.panel.events:s.panel.rows).find(x=>x.id===id);
    if(!row)return;
    if(k==='open'||k==='review')ui().navigate('formula26',{strategy:row.rule,side:row.side,code:row.code});
    if(k==='toggle')load('toggleAlert26',{id,enabled:!row.enabled});
    if(k==='remove'&&window.confirm('移除这条提醒？历史触发记录将保留。'))load('removeAlert26',{id});
  });

  RadarUI.Studio.register('alerts26', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
