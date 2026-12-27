/* Durable desktop-independent collector. The only editor now lives in schedule31. */
(()=>{
  'use strict';
  const {api,e,n,note,warn,status,btn,go,tabs,line,block,select,stats,pageTable,register}=RadarUI.Studio;
  const choices={all:'自选与手工持仓',watch:'只看自选',positions:'只看手工持仓'};
  const states={pending:'待获取',ok:'完成',missing:'缺项',failed:'失败'};
  function journal(s){
    const d=s.data,rows=d.items.filter(r=>s.filter==='issues'?['missing','failed'].includes(r.state):s.filter==='all'||s.filter===r.state);
    const ok=d.items.filter(r=>r.state==='ok').length,wait=d.items.filter(r=>r.state==='pending').length;
    return block('积累记录',stats([['成功项目',ok+' / '+n(d.items.length,0)],['待获取',n(wait,0)],['缺项或失败',n(d.items.length-ok-wait,0)]])+
      line(tabs('filter',{all:'全部',issues:'缺项与失败',pending:'待获取',ok:'已完成'},s.filter),select('target','',Object.fromEntries(d.dates.map(day=>[day,day])),d.day))+
      pageTable(s,'rows',['证券','项目','状态','次数','最近处理','说明'],rows,r=>[
        e(r.code),e(d.kinds[r.kind]),status(states[r.state],r.state==='ok'?'good':'wait'),r.tries,
        e(r.stamp||'—')+(r.due?note('计划重试 '+r.due):''),note(r.note||'等待队列')
      ],d.items.length?'没有符合条件的记录':'此日还没有积累记录。启用后可补最近收盘，按日保存已完成的项目。')+
      note('显示最近 90 个有记录的日期。变更范围后，离开的证券和已关闭的分钟线项目会留在原记录中，后续跳过。重试仅在当天任务有效时执行。'),go('quality30','数据状态','link'));
  }
  async function refresh(s,day){
    const d=await api().call('collector41',day?{day}:{});
    s.data=d;
  }
  const editor=register('collector41',{
    initial:()=>({filter:'all'}),
    async load(s){await refresh(s);s.pages={};},
    view(s){
      const d=s.data;
      return line(status(d.demo?'示例库 · 不联网':'联网库 · 独立进程',d.demo?'wait':'good'),
        btn('retry','刷新状态')+go('schedule31','自动更新设置',d.cfg.enabled?'btn':'primary'))+
        (d.demo?note('仅在联网行情库支持启用，默认关闭。'):d.other?
          note('当前由观潮在运行期间更新。可在自动更新设置中切换运行方式。'):
          d.manualNotice?warn(d.manualNotice):!d.verified?warn('交易日历未经核验，后台积累暂停。请到数据中心核验。'):'')+
        block(d.demo?'仅查看功能说明':d.status,
          line(status(choices[d.cfg.scope]+(d.cfg.ledger?' + 账本':'')+' · '+d.count+' 只')+status('交易日 '+d.cfg.time)+status(d.cfg.minutes?'含分钟线':'日线及财务'),note('最近心跳 '+(d.beat||'—')))+
          (d.cfg.enabled?line(btn('retryday','补最近收盘 '+d.latest,'primary','',!d.workerAllowed)+btn('pause','暂停积累'),go('calendar31','覆盖日历'))+
            note('补最近收盘会向来源重试上次缺项，不倒填旧日的股票池成员。'):
            note('启用后按股票和项目保存进度。已有的后台记录会保留。'))+
          note(d.protected?'资料已加密，锁定或退出时暂停。':'退出软件后可以继续。切换到示例库时暂停，注销或关机后需重新打开观潮。'),'','sr-tint')+
        journal(s);
    },
    async action(s,key,v){
      if(key==='filter'){s.filter=v;s.pages.rows=0;}
      if(key==='pause'||key==='retryday'){
        s.data=await api().call(key==='pause'?'pauseCollector41':'retryCollector41',{});
        s.pages={};s.filter='all';
      }
    },
    receive(s,msg,draw,work,root){
      if(root()&&msg.collectorTick41&&!s.busy&&s.data)work(owner=>refresh(owner,s.data.day));
    }
  });
  RadarUI.events.onPage('collector41', 'change',ev=>{
    if(ev.target.matches('#collector41View select[name=target]'))editor.work(async s=>{s.pages.rows=0;await refresh(s,ev.target.value);});
  });
})();
