/* Durable desktop-independent collector. Status refresh never rewrites a settings draft. */
(()=>{
  'use strict';
  const {api,e,n,note,warn,status,btn,go,tabs,line,block,field,select,toggle,form,submit,stats,pageTable,register}=Studio;
  const choices={all:'自选与手工持仓',watch:'只看自选',positions:'只看手工持仓'};
  const states={pending:'待获取',ok:'完成',missing:'缺项',failed:'失败'};
  function settings(d){
    const x=d.cfg;
    return block('收盘后独立运行',form('save',
      select('scope','沪深范围',choices,x.scope)+field('time','北京时间',x.time,'time','required min="15:00" max="23:59"')+
      toggle('ledger','另含交割单未清仓股票',x.ledger,d.demo)+
      toggle('minutes','同时积累分钟线',x.minutes,d.demo)+toggle('retry','失败后重试',x.retry,d.demo)+
      toggle('enabled','启用后台积累',x.enabled,d.demo)+toggle('consent',d.protected?'允许解锁期间独立联网':'允许联网并在退出软件后继续',false,d.demo)+
      submit('保存设置',d.demo),'sr-inline')+
      note('只有明确启用后，独立进程才向公开来源查询范围内的证券代码。按设置选取自选、手工持仓，可另含交割单股票。仅请求去重后的代码，排除黑名单。每次上限 '+d.limit+' 只。'+(d.protected?'已启用加密，锁定或退出时暂停。':'退出软件后仍可运行。')+'切换到示例库时暂停。断电或注销后需要重新启动观潮。')+
      note('在已核验的交易日收盘后核对报价、原始日线、主力资金、估值、财报和可选的分钟线。失败和缺项可在 15、45 分钟后各重试一次。按证券和项目保存进度，成功项同一目标日不重复。'),
      go('schedule31','窗口内自动维护','link'));
  }
  function journal(s){
    const d=s.data,rows=d.items.filter(r=>s.filter==='issues'?['missing','failed'].includes(r.state):s.filter==='all'||s.filter===r.state);
    const ok=d.items.filter(r=>r.state==='ok').length,wait=d.items.filter(r=>r.state==='pending').length;
    return block('积累记录',stats([['成功项目',ok+' / '+n(d.items.length,0)],['待获取',n(wait,0)],['缺项或失败',n(d.items.length-ok-wait,0)]])+
      line(tabs('filter',{all:'全部',issues:'缺项与失败',pending:'待获取',ok:'已完成'},s.filter),select('target','',Object.fromEntries(d.dates.map(day=>[day,day])),d.day))+
      pageTable(s,'rows',['证券','项目','状态','次数','最近处理','说明'],rows,r=>[
        e(r.code),e(d.kinds[r.kind]),status(states[r.state],r.state==='ok'?'good':'wait'),r.tries,
        e(r.stamp||'—')+(r.due?note('计划重试 '+r.due):''),note(r.note||'等待队列')
      ],d.items.length?'没有符合条件的记录':'此日还没有积累记录。启用后可补最近收盘，按日保存已完成的项目。')+
      note('显示最近 90 个有记录的日期。变更范围后，离开的证券和已关闭的分钟线项目会留在原记录中，后续跳过。重试仅在当天任务有效时执行。'),go('quality30','数据质量','link'));
  }
  async function refresh(s,day){
    const d=await api().call('collector41',day?{day}:{});
    s.data=d;
  }
  const editor=register('collector41',{
    initial:()=>({filter:'all',tab:'status'}),
    async load(s,p={}){await refresh(s);s.tab=p.tab==='settings'?'settings':'status';s.pages={};},
    view(s){
      const d=s.data;
      return line(status(d.demo?'示例库 · 不联网':'联网库 · 独立进程',d.demo?'wait':'good')+tabs('tab',{status:'进度',settings:'设置'},s.tab),
        s.tab==='status'?btn('retry','刷新状态'):'')+
        (d.demo?note('本页仅在联网行情库支持启用，默认关闭。'):d.other?warn('窗口内的收盘后更新已开启。请先到自动维护中关闭再启用后台积累。'):!d.verified?warn('交易日历未经核验，后台积累暂停。请到数据中心核验。'):'')+
        block(d.demo?'仅查看功能说明':d.status,
          line(status(choices[d.cfg.scope]+(d.cfg.ledger?' + 账本':'')+' · '+d.count+' 只')+status('交易日 '+d.cfg.time)+status(d.cfg.minutes?'含分钟线':'日线及财务'),note('最近心跳 '+(d.beat||'—')))+
          (d.cfg.enabled?line(btn('retryday','补最近收盘 '+d.latest,'primary','',!d.verified)+btn('pause','暂停积累'),go('calendar31','覆盖日历'))+
            note('补最近收盘会向来源重试上次缺项，不倒填旧日的股票池成员。'):
            s.tab==='status'?line(btn('tab','查看设置','primary','settings'),note('与自动维护的定时更新只能启用其一。')):''),'','sr-tint')+
        (s.tab==='settings'?settings(d):journal(s));
    },
    async action(s,key,v){
      if(key==='tab'){s.tab=v;if(v==='status')await refresh(s);}
      if(key==='filter'){s.filter=v;s.pages.rows=0;}
      if(key==='save'||key==='pause'||key==='retryday'){
        s.data=await api().call(({save:'saveCollector41',pause:'pauseCollector41',retryday:'retryCollector41'})[key],key==='save'?v:{});
        s.tab='status';s.pages={};s.filter='all';
      }
    },
    receive(s,msg,draw,work,root){
      if(root()&&msg.collectorTick41&&s.tab==='status'&&!s.busy&&s.data)work(owner=>refresh(owner,s.data.day));
    }
  });
  document.addEventListener('change',ev=>{
    if(ev.target.matches('#collector41View select[name=target]'))editor.work(async s=>{s.pages.rows=0;await refresh(s,ev.target.value);});
  });
})();
