/* Shared async research controls. Only change progress text while a draft is open. */
(() => {
  'use strict';
  const {api,e,n,status,note,warn,btn,go,line,block,empty,field,select,submit,form,stats,table,pageTable,register,values}=RadarUI.Studio;
  const count=v=>n(v,0), strict=m=>m.basis==='strict';
  const periods=(d,f,full=true)=>select('pool','范围',d.pools,f.pool)+
    (full?select('basis','资料版本',d.bases,f.basis):'')+
    field('start','开始日',f.start,'date',`max="${e(d.last)}" required`)+
    field('end','结束日',f.end,'date',`max="${e(d.last)}" required`);
  const advanced=f=>select('status','证券状态',{known:'排除当时已知限制',strict:'上市、交易和风险状态齐全'},f.status)+
    field('cutoff','按日截止时间（北京）',f.cutoff,'time','min="15:00" max="23:59" required');
  function banner(m){
    return line(status(m.mode==='demo'?'示例数据':'联网库 · 本机计算',m.mode==='demo'?'wait':'good')+
      status(m.vintage,strict(m)?'good':'wait')+note(m.scope+' · '+m.first+' 至 '+m.last+' · '+(strict(m)?'每天截至 '+m.cutoff+' 分末':'使用当前可用修订')+' · 本次读取 '+m.clock.slice(0,19)))+
      (!strict(m)?warn('使用现在的名单和修订，存在幸存者偏差与事后信息，只供资料研究。'):'')+
      (strict(m)&&!m.codes&&m.days>m.missing.length?warn('已有成员档案，所选范围在留档时没有股票。可先更新沪深清单，或添加股票后重新留档。'):'')+
      (m.missing.length?warn(m.missing.length+' 个交易日无成员档案，未借用其他日期补齐。'):'');
  }
  const progress=(s,task)=>{
    const d=s.data;
    return (d.active?line(`<span class="r52-run" role="status" data-progress52="${e(d.active)}">${e(d.progress)}</span>`,d.active===task?btn('cancel','停止'):''):'')+
      warn(d.errorText?d.errorText+(d.report?'。下方仍是上次完成的结果。':''):'');
  };
  function pager(t,options={all:'全部',eligible:'可用',rejected:'未通过'}){
    return line(form('search52',select('filter','筛选',options,t.filter)+field('term','股票',t.term,'search','placeholder="名称或代码" maxlength="40"')+submit('查找',false,'btn')),
      line(note(count(t.total)+' 条 · '+(t.page+1)+' / '+t.pages)+btn('page52','上一页','btn',t.page-1,!t.page)+btn('page52','下一页','btn',t.page+1,t.page+1>=t.pages)));
  }
  const source=r=>r?.version?`${e(r.source||'本机')} · 第 ${e(r.version)} 版<br>${note((r.period||r.day||'')+' · 可用 '+(r.available||r.seen||'').slice(0,19))}`:'—';
  function rows(s){
    const d=s.data,r=d.report,t=d.table,m=r.meta;
    const last=r.daily.at(-1);
    return block('哪些日期可以研究？',banner(m)+stats([
      ['有样本的日期',r.usable+' / '+m.days,r.usable?r.first+' 至 '+r.last:'可检查下方缺口'],
      ['区间成员并集',count(m.codes),'包含未通过的样本'],
      ['末日可用',count(last.ready)+' / '+count(last.members),'至少连续 '+r.warmup+' 根有效日线'],
      ['末日多项齐全',count(last.complete),'可用且含财报、估值和资金']
    ])+note('可用指满足所选日线和交易状态要求。证券状态按当时已知限制过滤，选择三项齐全可以排除未知状态。'+
        (Object.keys(r.reasons).length?'区间排除（股票交易日） · '+Object.entries(r.reasons).map(([key,v])=>key+' '+count(v)).join('，'):''))
      +pageTable(s,'history',['交易日','留档','成员','可用','财报','估值','资金','行业','齐全'],r.daily.slice().reverse(),v=>[
        e(v.day),v.snapshot==null?'缺档':v.snapshot?e(v.seen.slice(11,19)):'重建',...[v.members,v.ready,v.report,v.valuation,v.flow,v.industry,v.complete].map(count)],'没有可核对的交易日',8),
        go('replay32','历史池回测','btn',m.pool==='market'?{}:{pool:m.pool}))+
      block(r.code?'区间明细 · '+r.code:'末日逐股核对 · '+m.last,
        pager(t)+table(['日期','股票','收盘','可用连续日线','行业','结论','依据'],t.rows.map(a=>[
        e(a.day),e(a.name)+'<br>'+note(a.code),n(a.close),count(a.contiguous),e(a.industry||'未知'),
        a.reason?note(a.reason):status('资料可用','good'),btn('inspect','查版本','link',a.rowIndex)]),'没有匹配数据。未留档日期不会套用今天的股票。'));
  }
  function view(s){
    const d=s.data,f=s.edit||d.params||d.form;
    const supplementary=api().live()?line(btn('supplement','补日线','btn','next')+btn('supplement','补财报与估值','btn','all')+
      go('market50','更新沪深清单')+go('funds28','补资金')):note('示例库仅用虚构资料。进入联网库可批量补充日线、财报与估值。');
    return block('先检查当时能用的数据',
      note('想验证历史策略，请选「当时可见」。今天补采的数据从实际入库时起生效。查旧资料时可以切换到「当前资料重建」。')+
      form('check',line(periods(d,f))+line(advanced(f)+field('warmup','连续日线要求',f.warmup||1,'number','min="1" max="251" required')+
        field('code','单股明细（可选）',f.code||'','search','maxlength="6" placeholder="六位代码"'),submit('检查覆盖',!!d.active)),'stack r52-form')+
      progress(s,'coverage'),go('center17','数据中心','link'))+
      (d.report?rows(s):empty('选择日期后开始检查，计算在后台进行。'))+
      block('检查与补充资料',note('完整沪深名单和当天收盘快照同时到达后自动留档。手动持仓、自选和本地股票另按本机留档统计。历史日线只能补已确认的公开记录，不能补造过去的股票池。')+
        supplementary+`<div id="r52jobs" class="w50">${RadarUI.Work50.jobs()}</div>`+
        (s.confirm?warn(s.confirm==='next'?'将联网逐股检查并补充下一批缺口，至多 200 只。只发送公开证券代码，可以停止。':'将按当前沪深清单联网补齐近期财报和估值。只发送公开证券代码，可能需要较长时间。')+
          line(btn('fill','确认联网补充','primary',s.confirm)+btn('supplement','取消')):'')+
        go('schedule31','安排更新')+go('ledger32','核对成员与日线')+go('facts41','证券状态'));
  }
  function inspect(r){
    api().modal(r.name+' · '+r.code,line(note('截止 '+r.asof.slice(0,19)))+warn(r.reason)+note(r.status)+
      table(['证据','来源和可见日期'],[['不复权日线',source(r.price)],['财报',source(r.report)],['估值',source(r.value)],['资金',source(r.stock)]])+
      note('— 表示缺少该口径可验证的数据。没有用未来的值填补。'),'md');
  }
  const fetchTask=(task,params={})=>api().call('research52',{task,...params});
  async function run(s,task,params){
    s.edit=params;
    await api().call('runResearch52',{task,params});
    s.data=await fetchTask(task);
    s.pages={};
  }
  async function action(s,task,op,v){
    if(op==='cancel'){await api().call('stopResearch52',{task});s.data=await fetchTask(task);return;}
    if(op==='search52'||op==='page52'){
      const {filter,term}=s.data.table;
      s.data.table=await api().call('pageResearch52',{task,...(op==='page52'?{page:Number(v),filter,term}:v)});
    }
  }
  function receive(s,task,msg,draw,work,root,completed=null){
    const el=root();if(!el)return;
    if(msg.researchProgress52){
      const target=el.querySelector('[data-progress52="'+msg.researchTask52+'"]');
      if(target)target.textContent=msg.researchProgress52;
    }
    if(msg.researchReady52===task||s.data?.active===msg.researchReady52&&msg.researchReady52){
      const reload=()=>{
        if(!root()||root()!==el)return;
        if(s.busy){setTimeout(reload,50);return;}
        work(async owner=>{
          owner.data=await fetchTask(task);
          completed?.(owner);
        });
      };
      reload();
    }
  }
  function edit(s,root){
    const f=root()?.querySelector('[data-submit=check]');
    if(f)s.edit=values(f);
  }
  const coverage=register('coverage52',{
    async load(s,params){
      s.data=await fetchTask('coverage');
      s.edit={...(s.data.params||s.data.form),...params};
      s.confirm=null;
    },
    view,
    async action(s,k,v){
      edit(s,coverage.root);
      if(k==='check'){v.warmup=Number(v.warmup);return run(s,'coverage',v);}
      if(k==='inspect'){inspect(s.data.table.rows.find(i=>i.rowIndex===Number(v)));return false;}
      if(k==='supplement'){s.confirm=v;return;}
      if(k==='fill'&&v===s.confirm){
        const op=v==='next'?'deepenBars50':'deepen50';
        RadarUI.Work50.apply(await api().call(op,{scope:v,confirm:true}));s.confirm=null;return;
      }
      if(k==='stop50')return RadarUI.Work50.stop(v);
      return action(s,'coverage',k,v);
    },
    receive(s,msg,draw,work,root){
      if(!root())return;
      RadarUI.Work50.progress(root,msg);
      if(msg.workBadge50)RadarUI.Workspace51.update(document.getElementById('r52jobs'),RadarUI.Work50.jobs());
      if(msg.researchReady52)edit(s,root);
      receive(s,'coverage',msg,draw,work,root);
    }
  });
  RadarUI.Research52={periods,advanced,banner,progress,pager,source,fetchTask,run,action,receive,count};
})();
