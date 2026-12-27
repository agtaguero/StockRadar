/* Offline model validation. Keep validation statistics separate from the final paper account. */
(() => {
  'use strict';
  const {api,e,n,note,warn,status,line,block,form,field,select,submit,btn,go,stats,table,tabs,register,values,delta,pageTable}=RadarUI.Studio;
  const R=RadarUI.Research52,L=RadarUI.Lab55,task='learn',num=RadarUI.Factors53.num;
  const fees={commissionBps:'佣金（基点）',minCommission:'最低佣金（元）',stampBps:'印花税（基点）',transferBps:'过户费（基点）',slippageBps:'滑点（基点）'};
  const grid=html=>`<div class="l55-grid">${html}</div>`;
  const accounts={base:'简单基准',ridge:'机器学习排名',adaptive:'环境自适应组合'};
  const dates=(k,t,v,opts)=>select(k,t,Object.fromEntries(opts.map(n=>[n,n+' 个交易日'])),v);
  function setup(s){
    const d=s.data,f=s.edit;
    return block('用没参与训练的行情检验策略',
      note('本机计算，使用当时可见的资料。先看最后一段的模拟收益，再和不使用模型的简单规则比较。')+
      form('fit57',grid(select('style','重点查看',d.styles,f.style)+select('pack','学习依据',d.packs,f.pack)+
          dates('holdout','最后留出',f.holdout,[5,10,20]))+
        grid(R.periods(d,f,false))+
        L.more('调整学习窗口、资料要求和交易成本',
          grid(dates('lookback','最多训练',f.lookback,[20,40,60,120])+dates('horizon','预测与调仓间隔',f.horizon,[1,3,5])+
          field('capital','各账户本金（元）',f.capital,'number','min="1000" max="100000000" required')+R.advanced(f))+
          grid(Object.entries(fees).map(([k,t])=>field(k,t,f[k]??f.costs?.[k]??d.costs[k],'number','min="0" max="10000" step="any" required')).join('')))+
        line(submit('开始验证',!!d.active),note('建议至少 55 个连续交易日。窗口太短，只能演示基准。')),'stack r52-form')+
        R.progress(s,task),go('coverage52','先查资料'));
  }
  function settings(v){
    const out={...v,basis:'strict',costs:{}};
    for(const k of ['capital','lookback','horizon','holdout'])out[k]=Number(v[k]);
    for(const k of Object.keys(fees)){out.costs[k]=Number(v[k]);delete out[k];}
    return out;
  }
  function compare(s,r){
    const u=r.params.style,m=r.metrics[u],v=r.metrics.base,c=r.daily.filter(a=>!a.fallback).length;
    const absent=r.noBase?'没有足够的有效日线可供对照。':!r.comparable?'持仓缺少可靠报价，结果只供排查。':'';
    const reason=c===0?'整个保留期使用简单基准。'+(r.final.reason||r.daily.at(-1).why):c<r.daily.length?'部分日期特征覆盖不足，使用简单基准。':'';
    return stats([['保留期收益',delta(m.returnPct),r.style+' · '+r.params.holdout+' 日'],
        ['与简单基准之差',r.comparable&&c?delta(m.returnPct-v.returnPct,' 点'):'—','扣除交易费和滑点后'],
        ['最大回撤',num(m.maxDrawdown,'%'),'按收盘净值计算'],
        ['采用模型的日期',c+' / '+r.daily.length,'包含非调仓日']])+
      warn([absent,reason].filter(Boolean).join(' '))+
      table(['独立账户','收益率','期末资产','最大回撤','费用 / 滑点','成交 / 失败','未平仓'],Object.entries(accounts).map(([k,a])=>{
        const m=r.metrics[k];return [btn('book57',a,'link',k),delta(m.returnPct),num(m.ending),num(m.maxDrawdown,'%'),n(m.fees)+' / '+n(m.slippage),m.filled+' / '+m.failed,m.held];
      }))+note('各账户从 '+r.holdStart+' 以 '+n(m.capital,0)+' 元开始，收盘后决定，下一开盘尝试成交。点击账户名核对。')+
      RadarUI.Ledger54.metrics({metrics:m,curve:r.curve})+L.fees(r.params.costs)+
      note('简单规则按 20 日趋势、低波动和成交额以 60%、25%、15% 合成。新买入单股上限 20%，同行业 40%，最多五只。沪深 300 仅作市场参照。');
  }
  function timeline(s,r){
    const f=r.final;
    return note('每段重新开始，前段只作研究。最后 '+r.params.holdout+' 日完全留出，不再训练。各段成绩不能连乘。')+
      table(['模拟区间','有效训练','验证 · 领先','排序相关','领先幅度','保留规则','模拟收益'],r.folds.map(a=>[
        (a.heldOut?status('最后留出','good')+'<br>':'')+e(a.first)+'<br>'+note('至 '+a.last),
        a.trainDays+' 日<br>'+note(n(a.training,0)+' 条'),a.positive+' / '+a.check.length+' 日',num(a.correlation,'',3),
        delta(a.advantage,' 点'),a.used?status('通过独立验证','good'):`<span class="f53-why">${e(a.reason)}</span>`,delta(a.outcomes[r.params.style])]))+
      line(status('最后一段')+note('训练及标签 '+(f.trainStart||'无')+' 至 '+(f.labelEnd||'无')+' · 验证及标签 '+(f.validationStart||'无')+' 至 '+(f.validationEnd||'无')))+
      table(['独立验证日','可比股票','排序相关','前 20% 较基准领先'],f.check.map(a=>[e(a.day),n(a.peers,0),num(a.correlation,'',4),delta(a.advantage,' 个百分点')]),'样本不足，未完成验证。')+
      note('至少训练 10 天，连续验证 5 天。平均排序相关和领先幅度都为正，且至少领先 3 天，模型才有机会参与。验证比较下一开盘起的毛收益，账户另算费用。')+
      L.more('特征覆盖与留档编号 · '+r.version,pageTable(s,'coverage',['交易日','基准可用','特征完整'],r.coverage.slice().reverse(),x=>[e(x.day),n(x.eligible,0),n(x.complete,0)],'',12)+
        `<p>样本摘要 SHA-256 · ${e(r.fingerprint)}</p>`,!!s.pages.coverage);
  }
  function daily(r){
    return note('用当日池内上涨占比和 5 日涨幅中位数判断环境。自适应组合按模型、趋势、低波动加权，弱势时减少目标数量。特征缺失或验证未通过时使用简单基准。')+
      table(['日期','池内环境','上涨占比','5 日中位数','模型 / 趋势 / 低波动','目标上限','当日排名靠前'],r.daily.map(a=>[
        e(a.day)+'<br>'+note(a.issued?'调仓日':'只看排名'),e(a.env.label)+'<br>'+note(n(a.env.peers,0)+' 只'),num(a.env.breadth,'%'),num(a.env.median,'%'),
        a.fallback?status('简单基准','wait'):r.params.style==='adaptive'?[a.env.ml,a.env.trend,a.env.lowRisk].join(' / '):'100 / 0 / 0',a.limit,
        `<span class="f53-why">${e(a.candidates.join('、')||'无')}</span>`]))+
        note('名单表示收盘时的排序。是否真的成交，见账户委托。完整特征少于 6 只或不足可比范围的一半时，整日退回基准。');
  }
  function ranking(d,r){
    const t=d.table;
    return note(r.meta.last+' 收盘 · '+r.style+'。这是收盘候选排序，不能当作成交或未来上涨概率。')+
      R.pager(t,{all:'全部',picked:'只看前列',eligible:'能排名',missing:'有缺项',rejected:'未排名'})+
      table(['名次','股票','实际得分','简单基准','采用模型分','说明','核对'],t.rows.map(a=>[
        a.rank??'—',e(a.name)+'<br>'+note(a.code),num(a.score),num(a.baseline),num(a.model),
        `<span class="f53-why">${e(a.reason||(a.picked?'入围':'候选'))}</span>`,btn('why57','看贡献','link',a.rowIndex)
      ]),'本组没有匹配项。');
  }
  function detail(a,r){
    const mix=a.mix;
    api().modal(a.name+' · '+a.code,`<div class="studio stack f53-detail">`+
      line(status(r.style)+note('截至 '+a.asof.slice(0,19)+' · 得分 '+num(a.score)))+warn(a.reason)+
      (mix?note('模型贡献 '+n(mix.ml)+'，趋势 '+n(mix.trend)+'，低波动 '+n(mix.risk)+'。'):'')+
      note(a.intercept==null?'没有完整的模型贡献可显示。':'岭回归截距 '+n(a.intercept,5)+'，研究排名分 '+n(a.trial)+'。'+(a.model==null?'以下试算没有用于此次排名。':'各项贡献与截距相加后，在当天完整样本中重新排名。'))+
      table(['依据','原始值','同日百分位','回归系数','原始贡献'],a.parts.map((b,j)=>[
        e(r.fields[b.key][0]),num(b.value,r.fields[b.key][1]),num(b.rank),num(r.final.coefficients[j+1],'',5),num(b.contribution,'',5)]))+
      note('百分位换算到 −1 至 1 后乘系数得到原始贡献。缺失字段不作零处理。')+'</div>','s51-wide');
  }
  function view(s){
    const d=s.data,r=d.report;
    const history=d.recent.length?block('以往验证',pageTable(s,'recent',['记录','范围','留出期结果','末日',''],d.recent,a=>[
        e(a.created)+'<br>'+note(a.style+' · '+a.pack),e(a.scope)+'<br>'+note(a.first+' 至 '+a.last),a.comparable?delta(a.returnPct):'缺资料',
        e(a.fallback?'简单基准':'模型参与'),btn('restore57','查看','link',a.id,!!d.active)],'',6)):'';
    const content={results:'组合对比',roll:'验证过程',daily:'每日环境',ranks:'末日排名',books:'账户明细'};
    return setup(s)+(r?block(r.style+' · 第 '+r.runId+' 次验证',R.banner(r.meta)+
        note(r.pack+' · 训练窗口 '+r.params.lookback+' 日 · 预测与调仓每 '+r.params.horizon+' 日 · 只需本机数据')+
        tabs('tab57',content,s.tab)+(
          s.tab==='roll'?timeline(s,r):s.tab==='daily'?daily(r):s.tab==='ranks'?ranking(d,r):
          s.tab==='books'?tabs('book57',accounts,s.account)+RadarUI.Ledger54.ledger(s.ledger):compare(s,r)
        ),'','result57'):'')+history;
  }
  const capture=s=>{
    const el=page.root()?.querySelector('[data-submit=fit57]');
    if(el)s.edit=settings(values(el));
  };
  async function details(s,account,tab='orders',index=0){
    s.ledger=await api().call('ledger57',{task,account,tab,page:index});
    s.account=account;s.tab='books';
  }
  function reset(s){s.tab='results';s.ledger=null;s.account=s.data.report?.params.style;s.pages={};}
  const reveal=()=>requestAnimationFrame(()=>{
    const el=page.root();
    if(el&&!el.querySelector('input:focus,select:focus'))el.querySelector('.result57')?.scrollIntoView({block:'start'});
  });
  const page=register('learn57',{
    async load(s,params){
      s.data=await R.fetchTask(task);reset(s);
      s.edit={...s.data.form,...s.data.params,...params};
    },
    view,
    async action(s,k,v){
      capture(s);
      if(k==='fit57'){reset(s);return R.run(s,task,settings(v));}
      if(k==='restore57'){
        s.data=await api().call('open57',{task,id:Number(v)});
        s.edit={...s.data.params};reset(s);reveal();return;
      }
      if(k==='book57')return details(s,v);
      if(k==='ledgerTab')return details(s,s.account,v);
      if(k==='ledgerPage')return details(s,s.account,s.ledger.tab,Number(v));
      if(k==='tab57'){
        if(v==='books')return details(s,s.account||s.data.report.params.style);
        s.tab=v;return;
      }
      if(k==='why57'){
        const a=await api().call('detailResearch52',{task,row:Number(v)});
        if(page.root())detail(a,s.data.report);
        return false;
      }
      return R.action(s,task,k,v);
    },
    receive(s,msg,draw,work,root){
      if(msg.researchReady52&&root())capture(s);
      R.receive(s,task,msg,draw,work,root,owner=>{
        if(msg.researchReady52===task&&!owner.data.errorText){reset(owner);reveal();}
      });
    }
  });
})();
