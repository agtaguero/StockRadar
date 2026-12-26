/* Disclosure is presentational. Keep the actual form controls and validation in one place. */
(() => {
  'use strict';
  const openKeys=new Set();
  const esc=text=>window.RadarUI.esc(text);
  const step=(n,title)=>`<span class="step62" aria-label="第 ${n} 步">${n}</span>${esc(title)}`;
  const heading=(n,label=['选策略','选股票和时间','看结果'][n-1])=>`<h2 class="result62">${step(n,label)}</h2>`;
  const exits=r=>`止盈 ${r.takeProfit?r.takeProfit+'%':'关闭'} · 止损 ${r.stopLoss?r.stopLoss+'%':'关闭'}`;
  const fees=c=>`佣金 ${c.commissionBps} 基点 · 最低 ${c.minCommission} 元 · 单边滑点 ${c.slippageBps} 基点`;
  function fold(key,title,body,summary=''){
    return `<details data-fold62="${esc(key)}" class="fold62" ${openKeys.has(key)?'open':''}>
      <summary>${esc(title)}<small data-summary62>${esc(summary)}</small></summary>
      <div class="editor62">${body}</div></details>`;
  }
  function describe(key,text){
    const output=document.querySelector(`[data-fold62="${key}"] [data-summary62]`);
    if(output)output.textContent=text;
  }
  function reveal(node){
    for(let el=node?.closest('details');el;el=el.parentElement?.closest('details')){
      el.open=true;
      if(el.dataset.fold62)openKeys.add(el.dataset.fold62);
    }
  }
  document.addEventListener('toggle',e=>{
    const el=e.target;
    if(!el.isConnected||!el.dataset?.fold62)return;
    if(el.open)openKeys.add(el.dataset.fold62);
    else openKeys.delete(el.dataset.fold62);
  },true);
  // Native validation must be able to show the offending field even in a collapsed section.
  document.addEventListener('invalid',e=>{
    if(e.target.closest('main details,dialog .fold62'))reveal(e.target);
  },true);
  window.Forms62={fold,step,heading,exits,fees,describe,reveal,reset:()=>openKeys.clear()};
})();
