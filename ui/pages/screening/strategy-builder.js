/* Local multi-factor builder. Only an immutable revision can run or be followed. */
(() => {
  'use strict';
  const {api,e,n,note,warn,status,line,block,field,select,toggle,btn,go,tabs,table,empty,delta,register,pageTable}=RadarUI.Studio;
  const R=RadarUI.Research52,F=RadarUI.Factors53,call=(op,x={})=>api().call(op,x);
  const titles={name:'名称',horizon:'周期',pool:'股票范围',industryName:'行业',cutoff:'每日截止',status:'证券状态',factors:'评分因子',filters:'入选条件',exits:'退出条件',entryLogic:'入选逻辑',exitLogic:'退出逻辑',custom:'定制因子',rotate:'调仓日退出落选股',costs:'费用参数',
    minScore:'最低分',minCoverage:'最低有效权重 %',limit:'入选名额',maxPositions:'最多持仓',maxWeight:'单股上限 %',industryCap:'同行上限 %',rebalance:'调仓间隔（交易日）',hold:'最多持有（交易日）',capital:'虚拟资金（元）',stopLoss:'止损 %',takeProfit:'止盈 %'};
  const fees={commissionBps:'佣金（基点）',minCommission:'最低佣金（元）',stampBps:'印花税（基点）',transferBps:'过户费（基点）',slippageBps:'滑点（基点）'};
  const logic={all:'全部满足',any:'任一满足'},ops={'>':'>','<':'<','>=':'≥','<=':'≤','=':'=','!=':'≠'};
  const clone=v=>JSON.parse(JSON.stringify(v));
  const tag=v=>v.name+' · v'+v.revision+' (#'+v.id+')';
  const selected=s=>s.current&&!s.dirty&&!s.textPending;
  const options=s=>Object.fromEntries(s.library.versions.map(v=>[v.id,tag(v)]));
  const names=s=>({...s.library.catalog.fields,...Object.fromEntries(s.draft.custom.map(c=>[c.key,[c.title||c.key,'','定制',1,c.expr]]))});
  const choices=s=>Object.fromEntries(Object.entries(names(s)).map(([k,t])=>[k,t[0]+(t[1]?' · '+t[1]:'')]));
  const num=(k,label,val,attrs='')=>field(k,label,val,'number','step="any" '+attrs);
  const controls=(s,keys)=>`<div class="s54-grid">${keys.split(' ').map(k=>num(k,titles[k],s.draft[k])).join('')}</div>`;
  const more=(s,k,title,body)=>`<details data-s54="${k}" ${s.open[k]?'open':''}><summary>${e(title)}</summary><div class="stack">${body}</div></details>`;
  const total=s=>s.draft.factors.reduce((a,f)=>a+Number(f.weight||0),0);
  const weight=s=>status('合计 '+n(total(s),2).replace(/\.00$/,'')+'%',Math.abs(total(s)-100)<1e-6?'good':'wait');
  const remove=(k,i)=>btn('remove54','移除','link',k+'.'+i);
  function pin(s,k,t){
    const fields=choices(s);
    return s.draft[k].map((v,i)=>{
      const p=k+'.'+i+'.';
      const extra=fields[v.key]?{}:{[v.key]:'已移除 · '+v.key};
      return `<div class="s54-field ${k==='factors'?'weights':'rules'}">
        ${select(p+'key','指标',{...fields,...extra},v.key)}
        ${k==='factors'?select(p+'direction','方向',{high:'越高越好',low:'越低越好'},v.direction)+
          num(p+'weight','权重 %',v.weight,'min="0" max="100"')+toggle(p+'required','必需',v.required):
          select(p+'op','比较',ops,v.op)+num(p+'value','阈值',v.value)}
        ${remove(k,i)}</div>`;
    }).join('')+btn('add54','＋ '+t,'link',k,s.draft[k].length>=20);
  }
  function formulas(s){
    const fields=s.library.catalog.fields;
    return more(s,'custom','本机公式与定制逻辑 · '+s.draft.custom.length,
      note('使用基础代号和 Python 数值表达式，例如 ret20 - ret5，或 roe / pe if pe > 0 else 0。可用四则运算、比较和 abs、min、max。缺少用到的值或除数为零时，该项缺失。每个公式最多 240 个半角字符。')+
      s.draft.custom.map((v,i)=>line(field('custom.'+i+'.title','名称 · '+v.key,v.title,'text','maxlength="24"')+
        field('custom.'+i+'.expr','公式',v.expr,'text','maxlength="240" spellcheck="false"')+remove('custom',i))).join('')+
      btn('add54','＋ 定制因子','link','custom',s.draft.custom.length>=5)+
      more(s,'fields','查看可用代号和计算方法',table(['代号','指标','口径'],Object.entries(fields).map(([k,a])=>[e(k),e(a[0]+' '+a[1]),note(a[4])]))));
  }
  function textBox(s){
    const r=s.conversion,p=r?.patch;
    const fieldList=(a,how)=>a.length?a.map(g=>F.summary(names(s),g)).join(how==='all'?' 且 ':' 或 '):'无';
    return more(s,'text','用一句话设置进出场和止盈止损',
      `<textarea rows="2" maxlength="600" name="input54" placeholder="涨幅大于0%，主力净流入大于0元，ROE大于0%，跌破10日均线卖出，止损6%" aria-label="文字条件">${e(s.text)}</textarea>`+
      line(btn('example54','填入例句','link')+btn('clear54','放弃文字草稿','link'),btn('parse54','本地转换'))+
      (r?warn(r.issues.join('。'))+note(r.notes.join('。'))+
        (r.issues.length?'':`<div class="s54-readout">
        <div>入选　${e((p.industryName?p.industryName+'行业 · ':'')+fieldList(p.filters,p.entryLogic))}</div>
        <div>退出　${e(fieldList(p.exits,p.exitLogic))}</div>
        <div>止盈 ${p.takeProfit}%　止损 ${p.stopLoss}%</div>
        ${note('应用将替换原入选、退出、行业和止盈止损设置。权重及最低分仍然生效。')}${btn('apply54','核对后应用','primary')}</div>`):''));
  }
  function weights62(s){
    const d=s.draft;
    return describe(s,'factors',d.factors)+'。最低 '+d.minScore+' 分 · 有效权重 ≥ '+d.minCoverage+'% · 最多 '+d.limit+' 只';
  }
  function rules62(s){
    const d=s.draft;
    const conditions=(k,how)=>d[k].length?d[k].map(i=>F.summary(names(s),i)).join(how==='all'?' 且 ':' 或 '):'无额外条件';
    return (d.industryName?d.industryName+' · ':'')+'入选 '+conditions('filters',d.entryLogic)+
      '。退出 '+conditions('exits',d.exitLogic)+'。止损 '+(d.stopLoss?d.stopLoss+'%':'关闭')+
      ' · 止盈 '+(d.takeProfit?d.takeProfit+'%':'关闭')+' · 最多持仓 '+d.maxPositions+' 只';
  }
  function editView(s){
    const d=s.draft,l=s.library;
    const choices=Object.fromEntries(Object.entries(l.presets).map(([k,v])=>[k,v.name]));
    const general=line(field('name','策略名称',d.name,'text','maxlength="36"')+select('horizon','周期',{短线:'短线',波段:'波段',长线:'长线'},d.horizon)+select('pool','股票范围',l.pools,d.pool),
      select('template54','内置方案',choices,s.template)+btn('copy54','载入副本'));
    const gate=(k,a,t)=>line(`<h3>${titles[k]}</h3>`,select(a,'',logic,d[a]))+pin(s,k,t);
    return block('我的策略',general+textBox(s)+`<div class="s54-unapplied">${s.textPending?warn('文字尚未应用。请转换并核对，或放弃文字草稿。'):''}</div>`,
      line(btn('import54','导入')+btn('export54','导出','btn','',!selected(s))))+
      `<div class="s54-split">${block('哪些条件更重要？',
        RadarUI.Forms62.fold('weights54','编辑因子、权重和最低分',
        note('分数按同日排名和权重合计。勾选「必需」后，缺少这项的股票不能入选。')+
        pin(s,'factors','添加因子')+formulas(s)+controls(s,'minScore minCoverage limit'),weights62(s)),
        `<span id="weight54">${weight(s)}</span>`)}
      ${block('什么时候买卖？',
        RadarUI.Forms62.fold('rules54','编辑买卖条件、风控和费用',
        field('industryName','行业全名（留空不限）',d.industryName,'text','maxlength="32"')+
        gate('filters','entryLogic','入选条件')+gate('exits','exitLogic','退出条件')+
        controls(s,'stopLoss takeProfit')+note('填 0 关闭。收盘触发后，下一交易日开盘尝试成交。跳空、跌停等可能导致更大损失。')+
        more(s,'risk','持仓、调仓与数据范围',controls(s,'capital maxPositions maxWeight industryCap rebalance hold')+
          toggle('rotate','调仓时卖出不再入选的持仓',d.rotate)+note('持有上限填 0 关闭。单股和行业按下单前最近净值限制新买入金额，涨价不会强制减持。行业未知时合并计算。')+line(R.advanced(d)))+
        more(s,'costs','手续费与滑点',`<div class="s54-grid">${Object.entries(fees).map(([k,t])=>num('costs.'+k,t,d.costs[k])).join('')}</div>`+note('一个基点为 0.01%。最低佣金按单笔计算。')),rules62(s)))}</div>`+
      `<div class="s54-save panel">${line(`<span id="dirty54">${mark(s)}</span>`+btn('check54','检查规则'),
        btn('save54',s.current?'保存为新版本':'保存策略','primary')+btn('tab54','选股与验证','btn','run',!selected(s)))}</div>`;
  }
  function mark(s){
    return s.dirty||!s.current?status(s.current?'基于 v'+s.current.revision+' 的草稿':'未保存草稿','wait'):
      status('已保存 · v'+s.current.revision,'good')+note(s.current.fingerprint.slice(0,12));
  }
  function followView(s){
    const l=s.log;
    const prompt=s.follow?(warn(s.follow==='paper'?'将从下一个收盘开始，用独立虚拟资金跟踪这个版本。不会连接券商。':'每个收盘日入选的股票会加入本机提醒。不会启用外部推送。')+
      line(select('followDays54','跟踪交易日',{5:'5 日',10:'10 日',20:'20 日'},s.duration),btn('cancelFollow54','取消')+btn('confirmFollow54','确认启用','primary'))):'';
    return block('收盘跟踪',note(api().live()?'仅使用本机留档。请在收盘后运行软件并更新行情。每个交易日采用首次满足评分覆盖且不晚于截止时间的快照，缺档时等待。':'示例库没有未来交易日。切到联网库，在该库保存版本后可启用提醒或独立模拟账户。')+prompt+
      (l.follows.length?pageTable(s,'follow',['版本','用途','日期','进度','状态'],l.follows,a=>[
        e(a.name)+' v'+a.revision,e(a.kind==='paper'?'模拟':'提醒'),e(a.start)+note('至 '+a.finish),
        e(a.last||'未开始')+note(a.note), (a.run?btn('openRun54','看账本','link',a.run):'')+(a.active?btn('stop54','结束','btn',a.id):note('已结束'))],'',5):''),
      line(btn('follow54','收盘提醒','btn','remind',!api().live()||!selected(s))+btn('follow54','虚拟跟踪','btn','paper',!api().live()||!selected(s))));
  }
  function runView(s){
    const v=s.current,d=s.data,r=d.report,t=s.task;
    const controls=selected(s)?block(tag(v),
      note('固定版本 '+v.fingerprint.slice(0,12)+' · '+s.library.pools[v.spec.pool]+' · 截至 '+v.spec.cutoff+' · 资金 '+n(v.spec.capital,0)+' 元 · 每 '+v.spec.rebalance+' 个交易日调仓')+
      line(select('testBasis54','资料口径',s.library.bases,s.period.basis)+
        field('start54','验证开始',s.period.start,'date',`max="${e(d.last)}"`)+field('end54','选股日 / 验证结束',s.period.end,'date',`max="${e(d.last)}"`),
        btn('launch54','选股','btn','custom',!!d.active)+btn('launch54','历史验证','primary','validate',!!d.active))+
        R.progress(s,t),go('coverage52','数据体检','link',{pool:v.spec.pool})):
      empty('先保存当前策略。选股、验证、提醒和模拟都使用已保存的固定版本。',btn('tab54','编辑策略','btn','edit'));
    const result=r&&v&&r.identity.id===v.id?(t==='custom'?F.results(s):RadarUI.Ledger54.run(r)):'';
    return controls+result+followView(s);
  }
  function describe(s,key,v){
    if(key==='factors')return v.map(i=>F.nameOf(names(s),i.key)+(i.direction==='high'?'↑':'↓')+i.weight+'%'+(i.required?' 必需':'')).join('，');
    if(['filters','exits'].includes(key))return v.map(i=>F.summary(names(s),i)).join('，')||'无';
    if(key==='custom')return v.map(i=>i.title+' = '+i.expr).join('，')||'无';
    if(key==='costs')return Object.entries(v).map(([k,x])=>fees[k]+' '+x).join('，');
    if(key==='pool')return s.library.pools[v];
    if(key==='status')return v==='strict'?'状态齐全':'过滤已知限制';
    if(typeof v==='boolean')return v?'开':'关';
    if(v===0)return '0';
    return Object.hasOwn(logic,v)?logic[v]:v||'—';
  }
  RadarUI.strategyText54=(spec,fields,pools)=>{
    const context={library:{catalog:{fields},pools},draft:spec};
    return Object.entries(titles).map(([key,label])=>[label,describe(context,key,spec[key])]);
  };
  function historyView(s){
    const o=options(s),items=s.library.versions,r=s.diff;
    const compare=items.length>1?line(select('before54','基准版本',o,s.before||items[1].id)+select('after54','比较版本',o,s.after||items[0].id)+btn('diff54','查看差异')):'';
    const table1=block('历史版本',compare+
      (r?(r.changes.length?table(['改动',tag(r.left),tag(r.right)],r.changes.map(v=>[e(titles[v.field]||v.field),note(describe(s,v.field,v.previous)),note(describe(s,v.field,v.current))])):note('两版参数完全相同。')):'')+
      pageTable(s,'versions',['版本','基于','保存时间','摘要','操作'],items,v=>[e(tag(v)),v.parent?'#'+v.parent:'新建',e(v.created),e(v.fingerprint.slice(0,12)),btn('load54','打开','link',v.id)],'还没有保存过策略。',6),btn('import54','导入 JSON'));
    const list=block('验证与模拟记录',note('只有范围、日期、数据版本、资金和费用相同的记录才适合直接比较。不同时间补采的资料也可能影响结果。')+
      pageTable(s,'runs',['版本','范围与口径','区间','收益','回撤','成交','账本'],s.log.runs,a=>[
        e(a.name)+' v'+a.version+note((a.kind==='paper'?'虚拟跟踪':'历史验证')+' #'+a.id),e(a.scope)+note(s.library.bases[a.basis]),e(a.first)+note('至 '+a.last),
        delta(a.metrics.returnPct),n(a.metrics.maxDrawdown)+'%',a.metrics.filled,btn('openRun54','打开','link',a.id)],'完成验证后，记录保存在当前资料库。',6));
    return (s.past?RadarUI.Ledger54.run(s.past)+line(btn('closeRun54','收起记录')):'')+table1+list+followView(s);
  }
  function view(s){
    return line(tabs('tab54',{edit:'编辑策略',run:'选股与验证',history:'版本与记录'},s.tab),go('factor53','返回内置方案'))+
      (s.message?line(note(s.message),btn('notice54','关闭','link')):'')+
      (s.backup?line(note('已暂存刚才的草稿。'),btn('undo54','恢复上一份草稿','link')):'')+
      (s.tab==='edit'?editView(s):s.tab==='run'?runView(s):historyView(s));
  }
  function initial(s,d,current=null){
    if(s.draft&&(s.dirty||s.textPending))s.backup={draft:s.draft,current:s.current,dirty:s.dirty,text:s.text,textPending:s.textPending,conversion:s.conversion};
    s.draft=clone(d);s.current=current;s.tab='edit';s.dirty=!current;
    s.text='';s.conversion=null;s.textPending=false;s.follow='';s.message='';s.open={};
    const b=s.library.bounds[d.pool];
    s.period={start:s.library.form.start,end:b?.last||s.library.last,basis:'strict'};
    if(s.period.start>s.period.end)s.period.start=b?.first||s.period.end;
  }
  function remember(s){
    const root=desk.root();
    if(!root)return;
    for(const a of root.querySelectorAll('details[data-s54]'))s.open[a.dataset.s54]=a.open;
  }
  function update(s,t){
    const k=t.name,x=t.type==='checkbox'?t.checked:t.type==='number'?(t.value===''?null:Number(t.value)):t.value;
    if(!k)return;
    if(k==='template54'){s.template=x;return;}
    if(k==='followDays54'){s.duration=Number(x);return;}
    if(k==='before54'||k==='after54'){s[k.slice(0,-2)]=Number(x);return;}
    if(k==='testBasis54'||k==='start54'||k==='end54'){s.period[k==='testBasis54'?'basis':k.slice(0,-2)]=x;return;}
    if(k==='input54'){
      if(x===s.text)return;
      s.text=x;s.textPending=!!x.trim();s.conversion=null;
      const view=desk.root();
      view.querySelector('.s54-unapplied').innerHTML=s.textPending?warn('文字尚未应用。请先转换并核对，或放弃文字草稿。'):'';
      view.querySelector('.s54-readout')?.remove();
    }else{
      const parts=k.split('.'),last=parts.pop();
      let p=s.draft;
      for(const k of parts){if(!Object.hasOwn(p,k))return;p=p[k];}
      if(!Object.hasOwn(p,last)||p[last]===x)return;
      p[last]=x;s.dirty=true;
      RadarUI.Forms62.describe('weights54',weights62(s));
      RadarUI.Forms62.describe('rules54',rules62(s));
      const badge=document.getElementById('weight54');if(badge)badge.innerHTML=weight(s);
      const dirty=document.getElementById('dirty54');if(dirty)dirty.innerHTML=mark(s);
    }
    const root=desk.root();
    for(const btn of root.querySelectorAll('.s54-save [data-do=tab54],[data-do=export54]'))btn.disabled=!selected(s);
  }
  for(const kind of ['input','change'])RadarUI.events.onPage('strategy54', kind,ev=>{
    if(ev.target.closest('#strategy54View [name]'))update(desk.state(),ev.target);
  });
  function add(s,k){
    const rows=s.draft[k];
    if(k==='custom'){
      const num=[1,2,3,4,5].find(i=>!rows.some(c=>c.key==='user'+i));
      if(!num)return;
      rows.push({key:'user'+num,title:'定制因子 '+num,expr:'ret20 - ret5'});s.open.custom=true;
    }else if(k==='factors'){
      const next=[...s.draft.custom.map(v=>v.key),...Object.keys(names(s))].find(k=>!rows.some(v=>v.key===k));
      rows.push({key:next,weight:5,direction:'high',required:false});
    }else rows.push({key:k==='exits'?'cross10':'ret1',op:k==='exits'?'<':'>',value:0});
    s.dirty=true;
  }
  async function textDraft(s){
    s.open.text=true;
    s.conversion=await call('textStrategy54',{text:s.text});
    s.textPending=true;
  }
  const snap=selector=>requestAnimationFrame(()=>desk.root()?.querySelector(selector)?.scrollIntoView({block:'start'}));
  const refresh=async s=>{s.log=await call('runs54');};
  function check(s){
    if(s.textPending)throw Error('请先应用完整文字条件，或放弃文字草稿。');
  }
  const desk=register('strategy54',{
    initial:()=>({template:'balance',tab:'edit',open:{},duration:5,task:'custom'}),
    async load(s,params){
      s.library=await call('strategies54');
      await refresh(s);
      if(params.id){
        const v=await call('loadStrategy54',{id:params.id});initial(s,v.spec,v);
      }else if(params.template&&Object.hasOwn(s.library.presets,params.template)){
        s.template=params.template;initial(s,s.library.presets[s.template]);
      }else if(!s.draft){
        const recent=s.library.versions[0];
        if(recent&&!params.text){const v=await call('loadStrategy54',{id:recent.id});initial(s,v.spec,v);}
        else initial(s,s.library.presets[s.template]);
      }
      if(params.text){
        s.tab='edit';s.text=params.text;s.textPending=true;
        if(params.pool&&Object.hasOwn(s.library.pools,params.pool)&&params.pool!==s.draft.pool){s.draft.pool=params.pool;s.dirty=true;}
        await textDraft(s);
      }
      s.data=await R.fetchTask(s.task);
    },
    view,
    leave:()=>remember(desk.state()),
    async action(s,k,v){
      remember(s);
      s.message='';
      if(k==='notice54')return;
      if(k==='tab54'){
        s.tab=v;s.follow='';
        if(v!=='edit'){s.data=await R.fetchTask(s.task);await refresh(s);}
        snap('.sr-body');return;
      }
      if(k==='undo54'){Object.assign(s,s.backup);s.backup=null;s.tab='edit';s.open.text=!!s.text;return;}
      if(k==='copy54'){initial(s,s.library.presets[s.template]);return;}
      if(k==='load54'){
        const record=await call('loadStrategy54',{id:Number(v)});
        initial(s,record.spec,record);snap('.sr-body');return;
      }
      if(k==='add54'){add(s,v);return;}
      if(k==='remove54'){
        const [a,b]=v.split('.');
        if(a==='custom'){
          const key=s.draft.custom[b].key;
          if(['factors','filters','exits'].some(j=>s.draft[j].some(m=>m.key===key)))throw Error('请先移除引用此公式的因子或条件。');
        }
        s.draft[a].splice(Number(b),1);s.dirty=true;return;
      }
      if(k==='example54'){
        s.text='涨幅大于0%，主力净流入大于0元，ROE大于0%，跌破10日均线卖出，止损6%';
        return textDraft(s);
      }
      if(k==='parse54')return textDraft(s);
      if(k==='apply54'||k==='clear54'){
        if(k==='apply54'){
          if(!s.conversion||s.conversion.issues.length||s.conversion.text!==s.text)throw Error('文字已变化，请重新转换。');
          Object.assign(s.draft,s.conversion.patch);s.dirty=true;
          s.message='已应用进出场与止盈止损。请检查评分和仓位后保存。';
        }
        s.text='';s.conversion=null;s.textPending=false;s.open.text=false;return;
      }
      if(k==='import54'){
        const data=await call('importStrategy54');if(data.cancelled)return false;
        initial(s,data.spec);s.message='已导入未保存的草稿。请核对每项参数及公式。';return;
      }
      if(k==='check54'||k==='save54'){
        check(s);
        const r=await call(k==='check54'?'checkStrategy54':'saveStrategy54',{spec:s.draft,parent:s.current?.id??null});
        if(k==='save54'){
          s.current=r;s.dirty=false;s.library=await call('strategies54');
          s.message='已保存 '+tag(r)+'。可进入选股与验证。';
          s.before=s.after=s.diff=null;
          if(s.period.end!==s.library.bounds[r.spec.pool]?.last&&s.library.bounds[r.spec.pool]?.last)s.period.end=s.library.bounds[r.spec.pool].last;
        }else s.message='规则检查通过 · 摘要 '+r.fingerprint.slice(0,12)+'。仍需验证数据覆盖和实际表现。';
        snap('.sr-body');return;
      }
      if(k==='diff54'){
        s.diff=await call('diffStrategy54',{before:s.before||s.library.versions[1].id,after:s.after||s.library.versions[0].id});return;
      }
      if(k==='openRun54'){
        s.past=await call('inspectRun54',{id:Number(v)});s.tab='history';snap('.sr-body');return;
      }
      if(k==='closeRun54'){s.past=null;return;}
      if(k==='ledgerPage'||k==='ledgerTab'){
        const run=s.tab==='history'?s.past:s.data.report;
        run.ledger=await call('inspectRun54',{id:run.runId,tab:k==='ledgerTab'?v:run.ledger.tab,page:k==='ledgerPage'?Number(v):0});
        return;
      }
      if(k==='stop54'){s.log=await call('stopFollow54',{follow:Number(v)});return;}
      if(k==='cancelFollow54'){s.follow='';return;}
      if(k==='cancel'||k==='page52'||k==='search52')return R.action(s,s.task,k,v);
      if(!selected(s))throw Error('请先保存策略版本');
      if(k==='export54'){const a=await call('exportStrategy54',{id:s.current.id});s.message=a.message||'';return;}
      if(k==='follow54'){s.follow=v;return;}
      if(k==='confirmFollow54'){
        s.log=await call('follow54',{id:s.current.id,kind:s.follow,days:s.duration,confirm:true});
        s.follow='';return;
      }
      if(k==='launch54'){
        const params={...s.period,id:s.current.id};
        if(v==='custom')params.start=params.end;
        await R.run(s,v,params);s.task=v;return;
      }
      if(k==='why53'){
        const data=await call('detailResearch52',{task:'custom',row:Number(v)});
        if(desk.root())F.detail(data,s.data.report.spec,s.data.report.fields);
        return false;
      }
    },
    receive(s,msg,draw,work,root){
      if(!root()||!s.data||s.tab==='edit')return;
      if(msg.researchReady52&&['remind','paper'].includes(msg.researchReady52)&&!s.busy){
        work(async s=>{s.data=await R.fetchTask(s.task);await refresh(s);});return;
      }
      R.receive(s,s.task,msg,draw,work,root,owner=>{
        if(!owner.data.errorText&&owner.tab==='run')snap('.s54-run,.f53-results');
      });
    }
  });
})();
