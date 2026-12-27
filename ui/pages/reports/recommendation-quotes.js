/* Display-only prices on the edition being read. Never refresh or rerank the underlying report. */
(() => {
  'use strict';
  const {api,e,n,delta,note,go,line,block,table,status}=RadarUI.Studio;
  const {name,speed}=RadarUI.Work50;
  const here=()=>api().here()==='ideas50';
  const host=()=>document.getElementById('ideaTape50');
  const ref=s=>({day:s.data.report.day,revision:s.data.report.revision,kind:s.horizon});
  const active=s=>here()&&s.inspect65&&!s.study&&!s.panel64&&!s.data?.report?.demo&&s.data?.report?.groups[s.horizon]?.picks.length>0;
  let timer,owner,serial=0,subscribed='';
  function detach(){
    clearTimeout(timer);owner=null;++serial;
    if(subscribed){subscribed='';RadarUI.Work50.leave();}
  }
  function markup(s){
    if(s.data?.report?.demo)return note('示例数据固定在 '+s.data.report.day+' 收盘。切换联网后，可跟踪入选股票的次日表现。');
    const d=s.tape;
    if(!d)return '';
    if(d.issue)return note(d.issue+'。保留原始入选依据，不计次日对照。');
    if(d.waiting)return note(`${d.first} 开盘后可对照本组报价。入选价格与下方评分固定在原版收盘。`);
    if(d.rows.length){
      const picks=s.data.report.groups[s.horizon].picks;
      const rows=d.rows.map((row,i)=>{
        const time=row.time?`${e(row.time.slice(11))}<small>${e(RadarUI.sourceLabel(row.source))}</small>`:'—';
        const summary=row.issue?`<span class="gold">${e(row.issue)}</span>`:delta(row.change);
        return [name(picks[i]),n(row.selected),n(row.price),summary,delta(row.gap),time];
      });
      const label=d.phase==='盘中'?'盘中对照':d.phase==='午间快照'?'午间对照':'次日收盘对照';
      return block('',line(`<b>${label} · ${e(d.first)}</b>`+status(`可比 ${d.count} / ${d.rows.length} 只`)+
          (d.average==null?'':`<span>等权 ${delta(d.average)}</span>`),d.watch?speed():'')+
        table(['股票','入选收盘','报价','相对入选','较当日均价','时点与来源'],rows)+
        note('仅核对下一个交易日。入选价和昨收须一致。下方评分、理由和排序仍按入选时点。'),'','w50 w50-next');
    }
    if(d.days>=5){
      const cue={...ref(s),codes:d.codes,first:d.first,days:Math.min(d.days,120)};
      return line(note(`原名单 ${d.codes.length} 只 · 从 ${d.first} 开盘开始练习，最多 ${cue.days} 个已收盘交易日。另需核对日线。`),
        go('replay23','用本组练习','btn',{cue}));
    }
    return d.days?note(`入选后已收盘 ${d.days} 个交易日，满 5 日可将原名单带入练习。`):'';
  }
  function patchView(s){
    if(!host())return;
    const x=host().querySelector('.tablewrap')?.scrollLeft||0;
    const content=markup(s);
    if(host()._markup===content)return;
    host().innerHTML=content;
    host()._markup=content;
    const table=host().querySelector('.tablewrap');
    if(table&&x)table.scrollLeft=x;
  }
  function later(ms){
    clearTimeout(timer);
    timer=setTimeout(()=>{if(owner)read(owner);},ms);
  }
  async function read(s,preload=false){
    if(!active(s)||owner!==s)return;
    if((s.busy&&!preload)||document.hidden){later(document.hidden?20000:150);return;}
    const id=++serial, key=ref(s);
    try{
      const d=await api().call('ideaTape50',key);
      if(id!==serial||s!==owner||!active(s))return;
      if((s.busy&&!preload)||JSON.stringify(key)!==JSON.stringify(ref(s))){later(150);return;}
      s.tape=d;
      const target=d.watch?d.codes.join(','):'';
      if(target!==subscribed){
        if(subscribed)RadarUI.Work50.leave();
        subscribed=target;
        if(target)RadarUI.Work50.follow(d.codes,false,'ideas50');
      }
      if(!preload)patchView(s);
      // Local rechecks expire a stale quote even when an HTTP request failed.
      if(api().live()&&d.days<5&&!d.issue)later(d.watch?10000:30000);
    }catch(err){
      if(id!==serial||owner!==s||!active(s))return;
      if(subscribed)RadarUI.Work50.leave();
      subscribed='';
      s.tape={issue:err.message||'当前对照未能读取'};
      if(!preload)patchView(s);
    }
  }
  function select(s,preload=false){
    detach();
    s.tape=null;
    if(!active(s))return;
    owner=s;
    // Resolve the local comparison before scrolling back to an expanded candidate.
    if(preload)return read(s,true);
    later(0);
  }
  const update=s=>{if(s===owner&&active(s))later(75);};
  RadarUI.events.onPage('ideas50', 'visibilitychange',()=>{if(owner&&!document.hidden)update(owner);});
  RadarUI.IdeaTape50={select,update,detach,content:s=>`<div id="ideaTape50">${markup(s)}</div>`};
})();
