/* One close, one peer set. Do not attach a probability to a percentile rank. */
(() => {
  'use strict';
  const {api,e,n,note,warn,status,line,block,form,field,select,submit,btn,go,stats,table,register,values}=Studio;
  const R=Research52, task='factors';
  const num=(v,unit='',places=2)=>v==null?'—':n(v,places)+e(unit);
  const nameOf=(fields,k)=>fields[k]?.[0]||k;
  const summary=(fields,r)=>nameOf(fields,r.key)+' '+r.op+' '+r.value+(fields[r.key]?.[1]||'');
  const factor=(a,f)=>e(nameOf(f,a.key))+note((a.direction==='high'?' ↑ ':' ↓ ')+a.weight+'%'+(a.required?' · 必需':''));
  function preview(v,f){
    return `<div class="f53-preview">
      <div>${status(v.horizon,'good')} <b>${e(v.name)}</b>  ${e(v.description)}</div>
      <div class="f53-weights">${v.factors.map(a=>' <span>'+factor(a,f)+'</span>').join('')}</div>
      ${v.filters.length?note('还须满足 · '+v.filters.map(g=>summary(f,g)).join('，')):''}
      ${note('最低 '+v.minScore+' 分 · 至少 '+v.minCoverage+'% 权重有效 · 最多 '+v.limit+' 只。'+v.risk)}
    </div>`;
  }
  const verdict=a=>a.picked?status('入选','good'):a.eligible?status('备选'):status('未入选','wait');
  function detail(r,spec,fields){
    const a=r.proof;
    const rows=[['当日日线',R.source(a.price)],['财报',R.source(a.report)],['估值',R.source(a.value)],['资金',R.source(a.stock)]];
    for(const v of a.dividends)rows.push(['分红送转 · '+e(v.ex),R.source(v)]);
    for(const v of Object.values(a.disclosures))rows.push([e(v.value),R.source(v)]);
    let body=line(verdict(r)+`<b>${e(spec.name)} · ${num(r.score,' 分')}</b>`+note('权重覆盖 '+num(r.coverage,'%')+' · '+a.day))+
      note([r.reasons.join('，')||r.reason||'条件全部满足',...r.risks].join('。'))+
      table(['因子及方向','原始值','同组样本','方向分','加分'],r.parts.map(v=>[
        factor(v,fields),num(v.value,fields[v.key][1]),n(v.n,0),v.ratio==null?note(v.value==null?'缺数据':v.n<2?'缺对照':'范围排除'):n(v.ratio),num(v.contribution,' 分')]))+
      note('↑ 越高越好，↓ 越低越好。加分 = 方向分 × 该项权重 / 可用权重，合计因四舍五入可能有微差。')+
      (r.gates.length?table(['额外条件','实际值','判断'],r.gates.map(g=>[e(summary(fields,g)),num(g.actual,fields[g.key][1]),status(g.ok?'通过':g.actual==null?'缺数据':'未通过',g.ok?'good':'wait')])):'')+
      `<details><summary>指标怎么算</summary>${r.parts.map(v=>'<p>'+e(nameOf(fields,v.key))+' · '+e(fields[v.key][4])+'</p>').join('')}</details>`+
      `<details><summary>数据来源与版本</summary>${note('截至 '+a.asof.slice(0,19)+' · '+a.status)}
      ${note('连续日线 '+a.contiguous+' 根'+(a.window?'，从 '+a.window+' 起':'')+'。均线与涨幅按当时可见的分红送转调整。')}
      ${table(['依据','版本及可用时间'],rows)}
      ${a.flows.length?table(['资金日期','净流入（元）','版本'],a.flows.map(f=>[e(f.day),num(f.main),R.source(f)])):''}</details>`;
    api().modal(r.name+' · '+r.code,`<div class="studio stack f53-detail">${body}</div>`,'s51-wide');
  }
  function results(s){
    const d=s.data,r=d.report,m=r.meta,t=d.table,v=r.spec,b=r.environment;
    return block(v.name+' · '+m.last,R.banner(m)+stats([
      ['入选',r.picked+' 只','通过门槛 '+R.count(r.eligible)+' 只'],
      ['当日范围',R.count(r.members)+' 只','含缺项 '+R.count(r.missing)+' 只'],
      ['池内环境',b.label,'上涨占比 '+num(b.breadth,'%')+' · '+R.count(b.size)+' 只可比'],
      ['评分版本',r.engine,'规则 '+v.version+' · '+v.horizon]
    ])+(!r.picked?warn(r.members?'本次没有入选。查看排除原因，或打开数据体检核对缺失指标。':'没有可查的成员。请调整日期，或在数据体检中核对留档情况。'):'')+
      (r.exclusions.length?note('主要排除原因 · '+r.exclusions.map(([k,c])=>k+' '+R.count(c)+' 只').join('，')):'')+
      note('分数只用来比较本组股票，不代表上涨概率。每项在可交易的同日样本中排名，缺项不加分也不参与权重分配。')+
      R.pager(t,{all:'全部',picked:'只看入选',eligible:'通过门槛',missing:'有缺项',rejected:'未通过'})+
      table(['股票','结果','分数','权重覆盖','主要贡献或原因','核对'],t.rows.map(a=>[
        go('profile50',a.name,'link',{code:a.code})+'<br>'+note(a.code+(a.industry?' · '+a.industry:'')),verdict(a),num(a.score),num(a.coverage,'%',0),
        `<span class="f53-why">${e(a.reason||a.top||'—')}</span>`,btn('why53','看依据','link',a.rowIndex)
      ]),'这个范围没有匹配项，请调整筛选条件。'),
      go('coverage52','数据体检','link',{pool:m.pool,start:m.last,end:m.last,basis:m.basis,status:m.status,cutoff:m.cutoff}),'f53-results');
  }
  function view(s){
    const d=s.data,f=s.edit,c=d.catalog,v=c.templates[f.strategy]||c.templates.balance;
    const options=Object.fromEntries(Object.values(c.templates).map(x=>[x.key,x.horizon+' · '+x.name]));
    return block('选择投资思路',
      form('scan53',line(select('strategy','策略',options,v.key)+select('pool','股票范围',d.pools,f.pool)+field('end','收盘日',f.end,'date',`required max="${e(d.last)}"`),submit('开始选股',!!d.active))+
        `<div class="f53-live">${preview(v,c.fields)}</div>`+
        `<details ${f.basis!=='strict'?'open':''}><summary>资料口径 · ${e(d.bases[f.basis])}　${e(f.cutoff)}</summary>${line(select('basis','资料版本',d.bases,f.basis)+R.advanced(f))}
         ${note('当时可见只用已留档资料。当前资料重建有幸存者偏差和事后修订。')}</details>`,
        'stack r52-form')+R.progress(s,task),line(go('coverage52','先查数据')+btn('copy53','调整为我的策略')))+
      (d.report?results(s):'')+block('如何读懂结果',note('先试多因子均衡。点「看依据」逐项查看分数和缺口，点名称查看个股当前资料。高股息策略需有可核对的派息与可比较样本。')+
        line(go('rights33','核对分红')+go('multi','原多策略选股')+go('select','经典选股')))+
      block('另外两种思路需要多天数据',note('用过去的数据训练，留出最后一段对照简单规则。资料不足时会标明哪些日期只能使用基准。')+
        line(go('learn57','机器学习排名','btn',{style:'ridge'})+go('learn57','环境自适应组合','btn',{style:'adaptive'})));
  }
  function capture(s){
    const el=page.root()?.querySelector('form[data-submit=scan53]');
    if(el)s.edit=values(el);
  }
  const page=register('factor53',{
    async load(s,params){
      s.data=await R.fetchTask(task);
      s.edit={strategy:'balance',...(s.data.params||s.data.form),...params};
    },
    view,
    async action(s,k,v){
      capture(s);
      if(k==='scan53')return R.run(s,task,{...v,start:v.end});
      if(k==='copy53'){api().navigate('strategy54',{template:s.edit.strategy});return false;}
      if(k==='why53'){
        const row=await api().call('detailResearch52',{task,row:Number(v)});
        if(page.root())detail(row,s.data.report.spec,s.data.catalog.fields);
        return false;
      }
      return R.action(s,task,k,v);
    },
    receive(s,msg,draw,work,root){
      if(msg.researchReady52&&root())capture(s);
      R.receive(s,task,msg,draw,work,root,owner=>{
        if(msg.researchReady52===task&&!owner.data.errorText)requestAnimationFrame(()=>{
          if(!root()?.querySelector('input:focus,select:focus'))root()?.querySelector('.f53-results')?.scrollIntoView({block:'start'});
        });
      });
    }
  });
  document.addEventListener('change',ev=>{
    if(!ev.target.closest('#factor53View [data-submit=scan53]'))return;
    const s=page.state();capture(s);
    const f=s.edit,c=s.data.catalog;
    if(ev.target.name==='strategy')page.root().querySelector('.f53-live').innerHTML=preview(c.templates[f.strategy],c.fields);
    if(ev.target.name==='pool'){
      const end=s.data.bounds[f.pool]?.last;
      if(end)page.root().querySelector('[name=end]').value=s.edit.end=end;
    }
    page.root().querySelector('details summary').textContent='资料口径 · '+s.data.bases[f.basis]+'　'+f.cutoff;
  });
  window.Factors53={preview,detail,results,num,summary,nameOf};
})();
