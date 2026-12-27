/* The credential input lives only in its password element until submitted.
   No quote data, arbitrary user text or settings are forwarded as model messages. */
(() => {
  'use strict';
  const {api,e,n,note,warn,status,line,block,field,select,toggle,btn,go,tabs,submit,form,stats,table,empty,delta,pageTable,register,values}=RadarUI.Studio;
  const R=RadarUI.Research52,call=(op,x={})=>api().call(op,x);
  const pre=v=>`<pre class="l55-pre">${e(typeof v==='string'?v:JSON.stringify(v,null,2))}</pre>`;
  const more=(title,body,open=false)=>`<details class="l55-more" ${open?'open':''}><summary>${e(title)}</summary>${body}</details>`;
  const num=(k,label,val,min,max,step=1)=>field(k,label,val,'number',`min="${min}" max="${max}" step="${step}" required`);
  const control=(s,key)=>btn('kind55',s.data.choices[key],s.edit.kind===key?'on':'',key);
  const callLabel={fixed:'本机回放',sample:'离线演练',cloud:'云端逐日'};
  const badge=k=>status(callLabel[k],k==='cloud'?'wait':'good');
  const stateBadge=(d,state)=>status(d.states[state],state==='done'?'good':'wait');
  const money=v=>v==null?'未报告':'$'+n(v,6);
  function model(s){
    const d=s.data,slot=s.slot||'A',configured=d.profiles[slot],p=s.provider||'openai',details=d.providers[p];
    const plan=p==='chatgpt',ready=plan&&details.models?.length&&!details.problem;
    const choices=ready?select('model','可用模型',Object.fromEntries(details.models.map(m=>[m.id,m.label])),s.model)+
      `<input type="hidden" name="session" value="${e(details.session)}">`:'';
    const fields=select('provider','服务商',Object.fromEntries(Object.entries(d.providers).map(([k,v])=>[k,v.label])),p)+
      (plan?choices:field('model','模型名',s.model??details.model,'text','required maxlength="128" autocomplete="off" spellcheck="false"')+
      select('auth','密钥来源',{memory:'仅本次会话',env:'环境变量 · '+details.env},s.auth));
    return block('历史模型 · '+slot,
      note(plan?'历史模拟单独授权。仅发送匿名编号和当时可见的分档数据，不启用检索。':'此处单独授权，不复用实时操盘或投研密钥。仅接受纯文本对话服务。请核对 HTTPS 地址，兼容服务的隐私与计费由其运营方决定。')+
      (configured?line(status('已配置','good')+e(configured.name+' · '+configured.model)+note(configured.endpoint),btn('forget55','撤销并清除')):'')+
      (api().live()?form('profile55',`<div class="l55-grid">${fields}</div>`+
        (p==='compatible'?field('endpoint','兼容服务 HTTPS 地址','','text','required maxlength="320" autocomplete="off"'):note(details.endpoint))+
        (plan?(ready?RadarUI.Plan662.badge():line(note(details.problem||'请先登录，在此单独启用历史模型。'),go('model29','连接 ChatGPT','btn',{from:api().here(),provider:'chatgpt'}))):s.auth==='env'?note('只在本机读取 '+details.env+'，应用重启后需要重新授权。'):field('key','本次会话密钥','','password','required autocomplete="new-password" maxlength="1024" spellcheck="false"'))+
        line(toggle('consent','允许本次会话使用此历史模型，开始实验还要另行确认',false),submit('保存到会话',plan&&!ready)),'stack'):
        warn('示例库只支持本机回放和协议演练，无法填写或启用云端密钥。')),
      d.slots?.length>1?tabs('slot55',Object.fromEntries(d.slots.map(k=>[k,'模型 '+k])),slot):'');
  }
  function tariff(s){
    const d=s.data,f=s.edit,r=d.profiles[s.slot]?.rates;
    return `<div class="l55-grid">${num('calls','最多调用（次）',f.calls,1,2000)+num('tokens','令牌停止线',f.tokens,1000,50000000)}</div>`+
      (d.profiles[s.slot]?.provider==='chatgpt'?RadarUI.Plan662.badge()+note('按 ChatGPT 套餐或余额使用。达到令牌停止线或缺少用量回报时停止后续请求，最后一次可能超出。'):
      RadarUI.Forms62.fold('rates55','服务商单价 · 请在授权前核对',`<div class="l55-grid">${num('rateIn','输入价格（美元 / 百万）',f.rateIn??r?.input??'',0.000001,100000,'any')+num('rateOut','输出价格（美元 / 百万）',f.rateOut??r?.output??'',0.000001,100000,'any')}</div>`)+
      note((r?'预填价格示例日期 '+r.day+'，':'')+'请按服务商实际报价填写。达到已报告的令牌停止线后不再发起新请求，最后一次可能超出。若缺少用量回报则停止后续请求。'));
  }
  const fees=t=>note('佣金 '+t.commissionBps+' 基点，最低 '+t.minCommission+' 元，印花税 '+t.stampBps+' 基点，过户费 '+t.transferBps+' 基点，滑点 '+t.slippageBps+' 基点。');
  function setup(s){
    const d=s.data,f=s.edit,local=f.kind==='fixed',cloud=f.kind==='cloud',saved=local&&f.fixed.startsWith('saved-'),configured=d.profiles[s.slot];
    const params=(local?select('fixed','固定规则（含已在策略工坊核对并保存的 AI 草稿）',d.fixed,f.fixed):select('selection','候选范围',d.selections,f.selection))+
      (saved?note('将沿用此版本的范围、资金、参数和费用。预览时可逐项核对。'):'')+
      `<div class="l55-grid">${local&&!saved?select('pool','当时股票范围',d.pools,f.pool):''}
        ${field('start','开始日',f.start,'date',`required max="${d.last}"`)+field('end','结算日',f.end,'date',`required max="${d.last}"`)}
        ${saved?'':num('capital','初始虚拟资金（元）',f.capital,1000,100000000)}</div>`+
      (!local?note('只使用沪深全市场留档。公开预筛根据中期趋势、成交额和短期表现的分档，取前 40 只。全部评审时每组最多 80 只，分组提名后再做最后决定。'):'')+
      (cloud?tariff(s):'')+(!saved?fees(d.costs):'')+
      line(note('2 至 60 个交易日，最多 15 万个股票交易日。最后一天只结算。'),submit(cloud?'查看外发预览':'核对本次实验',cloud&&!configured));
    return block('选择验证方式',
      `<div class="seg sr-tabs">${Object.keys(d.choices).map(k=>control(s,k)).join('')}</div>`+
      (local?note('固定买卖规则只在本机执行。先试内置策略，也可打开「我的策略」修改权重，或选择已经保存的技术条件。'):
        cloud?warn('云端按当日证据独立决策，可能产生费用。模型可能识别历史情境，回放不能替代后续真实行情验证。'):
        note('按预设规则演示完整的脱敏、回答校验和模拟成交。不会访问模型，演练收益不能用来评价 AI。')),
      line(go('strategy54','我的策略')+go('coverage52','历史数据体检')))+
      (cloud?model(s):'')+block('设置实验',form('prepare55',params,'stack l55-form'),cloud?status(configured?'使用模型 '+s.slot:'尚未启用',configured?'good':'wait'):'');
  }
  function boundary(p){
    return `<div class="sr-split l55-boundary"><div>
      <h3>留在这台电脑</h3>
      <b>个人资料</b><p>实际资金、持仓、交割单、自选、日志和笔记</p>
      <b>私人策略</b><p>定制公式、权重、买卖条件和本地信号</p>
      <b>历史身份</b><p>公司名称、证券代码、真实日期和编号对照表</p>
      <b>不会进入提示词</b><p>原始行情、新闻原文、未来表现和密钥</p></div>
      <div><h3>${p.kind==='sample'?'本次演练生成的摘要':'本轮将发送的摘要'}</h3>
      <b>相对时间与临时编号</b><p>从第 1 个交易日起，临时编号仅在本轮有效</p>
      <b>可核对的公开资料</b><p>表现、资金、盈利、估值、波动等 1 至 5 档，缺失留空</p>
      <b>独立虚拟账户</b><p>可用资金、已持有编号及其权重，以 5 个百分点为一档</p>
      <b>可接受的回答</b><p>买入、卖出或观望。每笔委托须有与分档一致的理由和引用。</p></div></div>`+
      more('核对系统指令与第一个完整用户消息',pre(p.system)+pre(p.first)+note('每次只发送这两类消息，后续候选和虚拟仓位随当日资料与成交变化。程序不接入检索工具，无法控制第三方服务内部实现。'));
  }
  function preview(s){
    const p=s.data.preview,local=p.kind==='fixed',cloud=p.kind==='cloud',v=p.profile;
    return block(local?'核对本机规则':'核对隐私与调用范围',R.banner(p.meta)+
      note('数据摘要 '+p.fingerprint.slice(0,16)+' · 每日可用 '+Math.min(...p.meta.counts.map(i=>i.eligible))+' 至 '+Math.max(...p.meta.counts.map(i=>i.eligible))+' 只')+
      (local?line(status('不联网','good')+e(p.name)+note('版本摘要 '+p.rule.slice(0,16)+' · 虚拟资金 '+n(p.spec.capital,0)+' 元'))+fees(p.spec.costs)+
        (p.legacy?note('策略工坊口径 · 最多使用连续 251 根不复权日线预热。同日按代码取前十，只按已保存的退出信号或止盈止损退出。'):'')+
        more('核对完整规则',pre(p.original||p.spec)):note(s.data.selections[p.selection]+' · 虚拟资金 '+n(p.capital,0)+' 元 · 最多 5 只 · 新买单股上限 20%，同行 40%。')+fees(p.costs)+boundary(p))+
      (cloud?line(status(v.name,'wait')+e(v.model)+note(v.endpoint))+
        (v.provider==='chatgpt'?RadarUI.Plan662.badge()+stats([['预计最多请求',n(p.cap,0)+' 次','授权上限 '+n(p.calls,0)+' 次'],['令牌停止线',n(p.tokens,0),'服务端控制输出长度']])+note('用量与其他应用共享，每分钟合计最多 6 次。'):
        stats([['预计最多请求',n(p.cap,0)+' 次','授权上限 '+n(p.calls,0)+' 次'],['每次输出上限',n(p.limit,0),'到停止线后不再请求'],['令牌停止线',n(p.tokens,0),'依赖服务商返回用量'],['粗略费用参考',money(p.estimate),'美元 · 非账单或硬上限']])+
        note('按每次输入约 1,000 加每股 42 个令牌、输出上限和填写的价格估算，推理、缓存与分词均会影响实际费用。每分钟共享最多 6 次请求。'))+
        warn('分档降低可识别性，无法保证匿名。服务商会处理请求，可能从历史特征识别股票。请确认服务端没有启用检索。'+(!p.allowed?'预计调用超过授权上限，请减少时段、切换范围或修改次数。':'')):
        local?'':note('离线演练 · 最多 '+p.cap+' 次本地答复，费用为零。'))+
      form('start55',(cloud?toggle('privacy','已核对外发字段、服务和第三方隐私边界',false)+toggle('cost','确认本次调用上限、费用和令牌停止线',false):'')+
        line(btn('discard55','返回设置'),submit(cloud?'仅授权本轮并开始':local?'开始本机回放':'开始离线演练',cloud&&!p.allowed)),'stack'),badge(p.kind));
  }
  function audit(s){
    const a=s.audit;
    if(!a)return '';
    return block('逐次核对 · 请求 #'+a.number,
      line(status(a.accepted?'已通过':'未采用',a.accepted?'good':'wait')+note('第 '+a.request.round+' 日 · '+(a.request.stage==='scout'?'分组提名':'最终决定')+' · '+a.request.candidates.length+' 只 · 摘要 '+a.hash.slice(0,14)),
        line(btn('audit55','上一次','btn',a.number-2,a.number<=1)+btn('audit55','下一次','btn',a.number,a.number>=s.report.requests)))+
      warn(a.error)+(a.answer?pre(a.answer):'')+
      more('查看实际指令、输入和用量',pre(a.system)+pre(a.prompt)+pre(a.usage))+
      more('仅本机可见 · 编号对照',table(['临时编号','证券代码'],Object.entries(a.aliases).map(([k,v])=>[e(k),e(v)]))),btn('hideAudit55','收起'),'l55-audit');
  }
  function report(s){
    const d=s.data,v=s.report,m=v.metrics,u=v.usage,p=v.profile;
    return block('实验 #'+v.id+' · '+(p?.model||v.local?.spec.name||'离线演练'),R.banner(v.meta)+
      line(badge(v.kind)+stateBadge(d,v.state)+note('完成判断 '+v.ready+' / '+(v.meta.days-1)+' 日 · 数据摘要 '+v.fingerprint.slice(0,16)))+
      warn(v.issue)+(v.sample?warn('离线演练使用预设答案，不能用来判断真实模型的能力。'):'')+
      (v.kind==='fixed'&&v.selection?note('同场候选 · '+d.selections[v.selection]):'')+
      (v.kind!=='fixed'?line(note(d.selections[v.selection]+' · '+(v.sample?'演练':'尝试')+' '+u.attempted+' 次 · 采纳 '+u.accepted+' · 无效 '+u.errors+
        (v.sample?' · 未产生费用':' · 已报告 '+u.reports+' 次，共 '+n(u.inputTokens+u.outputTokens,0)+' 令牌'+(v.profile?.provider==='chatgpt'?' · 使用 ChatGPT 套餐':' · 已报告部分估算 '+money(u.estimated))+
        ' · 返回的模型版本 '+(u.versions.join('、')||'未报告'))),
        v.requests?btn('audit55','逐次核对','btn',0):''):'')+
      (v.rejected.length?table(['日期','未采用的原因'],v.rejected.map(a=>[e(a.day),e(a.reason)])):'')+
      (v.state==='done'?line(go('challenge59','用这组行情练一次','btn',{source:v.id})+go('habits59','复盘交易行为','link',{source:'history',id:v.id})):'' )+
      (m?RadarUI.Ledger54.metrics(v)+RadarUI.Ledger54.ledger(v.ledger):empty('没有足够的已完成交易日。'))+
      more('费用参数、覆盖与本机记录',fees(v.settings.costs)+table(['交易日','成员','可用'],v.meta.counts.map(a=>[e(a.day),n(a.members,0),n(a.eligible,0)]))+
        (v.local?pre(v.local):pre(v.profile))),btn('new55','新实验'))+audit(s);
  }
  function history(s){
    const d=s.data;
    return block('全部实验记录',pageTable(s,'runs55',['实验','类型','区间','状态','收益','查看'],d.items,v=>[
      e(v.name)+note('#'+v.id+' · '+v.created),badge(v.kind)+note(d.selections[v.selection]||v.scope),
      e(v.first)+note('至 '+v.last),stateBadge(d,v.state),delta(v.metrics?.returnPct),v.metrics?btn('report55','查看','link',v.id):note(v.issue||'没有完整结果')],'尚未运行实验，建议先用离线演练。',8));
  }
  const top=s=>line(tabs('p55',{setup:'新实验',history:'历史记录'},s.tab),line(go('arena56','同场对照','btn')+go('cloud50','实时云端模拟')));
  function view(s){
    const d=s.data;
    if(d.active)return block(d.active==='historyPreview55'?'核对本机数据':'逐日操盘中',
      line(`<span class="r52-run" id="progress55" role="status">${e(d.paused?'已暂停。已发出的请求可能仍会计费。':d.progress)}</span>`,
      line((d.active==='historyRun55'?btn('pause55',d.paused?'继续':'暂停'):'')+btn('stop55','停止')))+note('可切换页面。程序关闭后不会擅自恢复付费请求。'));
    if(d.preview)return preview(s);
    return top(s)+warn(d.issue)+(s.report?report(s):s.tab==='history'?history(s):setup(s));
  }
  function capture(s){
    const f=page.root()?.querySelector('[data-submit=prepare55]');
    if(f)Object.assign(s.edit,values(f));
  }
  const refresh=async s=>{
    s.data=await call('experiment55');
    if(s.data.latest&&!s.data.active&&!s.data.preview&&s.wait)s.report=s.data.latest;
    if(!s.data.active)s.wait=false;
  };
  const topOfPage=()=>requestAnimationFrame(()=>page.root()?.querySelector('.sr-body')?.scrollIntoView({block:'start'}));
  const page=register('lab55',{
    initial:()=>({slot:'A',provider:'openai',auth:'memory',tab:'setup',report:null}),
    async load(s,params){
      await refresh(s);
      if(!s.edit)s.edit={...s.data.form,kind:'fixed',fixed:'built-balance',capital:100000,calls:20,tokens:100000,selection:'short'};
      if(params.plan){s.provider='chatgpt';s.model=null;s.tab='setup';s.report=null;}
      if(params.kind&&Object.hasOwn(s.data.choices,params.kind))s.edit.kind=params.kind;
      if(params.id){s.report=await call('report55',{id:params.id});s.audit=null;}
    },
    view,
    leave:()=>{capture(page.state());const el=page.root()?.querySelector('input[type=password]');if(el)el.value='';},
    async action(s,k,v){
      capture(s);
      if(k==='kind55'){s.edit.kind=v;return;}
      if(k==='p55'||k==='new55'){s.tab=k==='new55'?'setup':v;s.report=s.audit=null;topOfPage();return;}
      if(k==='slot55'){s.slot=v;s.edit.rateIn=s.edit.rateOut=undefined;return;}
      if(k==='profile55'){
        const field=page.root().querySelector('input[type=password]');if(field)field.value='';
        s.data=await call('profile55',{...v,slot:s.slot});
        s.edit.rateIn=s.edit.rateOut=undefined;
        return;
      }
      if(k==='forget55'){s.data=await call(k,{slot:s.slot});return;}
      if(k==='prepare55'){
        const f=s.edit;
        const payload={kind:f.kind,capital:Number(f.capital),fixed:f.fixed,pool:f.kind==='fixed'?f.pool:'market',selection:f.selection,
          start:f.start,end:f.end,slot:s.slot,useSaved:f.kind==='fixed'&&f.fixed.startsWith('saved-')};
        if(f.kind==='cloud')for(const key of ['rateIn','rateOut','calls','tokens'])if(f[key]!==undefined)payload[key]=Number(f[key]);
        await call('preview55',payload);s.report=s.audit=null;s.wait=true;await refresh(s);topOfPage();return;
      }
      if(k==='start55'){
        if(s.data.preview.kind==='cloud'&&(!v.privacy||!v.cost))throw Error('请核对隐私范围和费用，勾选两项确认后继续。');
        try{await call('run55',{ticket:s.data.preview.ticket,confirm:true,privacy:v.privacy,cost:v.cost});}
        catch(err){s.data=await call('experiment55');throw err;}
        s.wait=true;await refresh(s);topOfPage();return;
      }
      if(k==='pause55'||k==='stop55'||k==='discard55'){
        s.data=await call(k,{paused:!s.data.paused});return;
      }
      if(k==='report55'){
        s.report=await call(k,{id:Number(v)});s.audit=null;topOfPage();return;
      }
      if(k==='ledgerPage'||k==='ledgerTab'){
        const r=s.report;
        r.ledger=await call('report55',{id:r.id,tab:k==='ledgerTab'?v:r.ledger.tab,page:k==='ledgerPage'?Number(v):0});
        return;
      }
      if(k==='audit55'){
        s.audit=await call(k,{id:s.report.id,index:Number(v)});
        requestAnimationFrame(()=>page.root()?.querySelector('.l55-audit')?.scrollIntoView({block:'start'}));return;
      }
      if(k==='hideAudit55'){s.audit=null;return;}
    },
    receive(s,msg,draw,work,root){
      if(!root())return;
      if(msg.experimentProgress55&&!s.data?.paused){
        const el=document.getElementById('progress55');
        if(el)el.textContent=msg.experimentProgress55;
      }
      if(msg.experimentReady55){
        const reload=()=>{
          if(!root()||page.state()!==s)return;
          if(s.busy){setTimeout(reload,60);return;}
          work(async s=>{await refresh(s);topOfPage();});
        };
        reload();
      }
    }
  });
  RadarUI.events.onPage('lab55', 'change',ev=>{
    const field=ev.target;if(!field.closest('#lab55View'))return;
    const s=page.state();
    if(field.closest('[data-submit=prepare55]')){
      capture(s);
      if(field.name==='fixed')page.draw();
      return;
    }
    if(field.name==='provider'||field.name==='auth'){
      capture(s);s[field.name]=field.value;
      s.model=field.name==='auth'?page.root().querySelector('[name=model]').value:null;
      page.draw();
    }
  });
  RadarUI.Lab55={pre,more,model,boundary,tariff,fees,stateBadge,money,report,audit,history,callLabel};
})();
