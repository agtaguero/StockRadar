/* Multi-round comparisons deliberately keep each unpaired or failed account visible. */
(() => {
  'use strict';
  const {api,e,n,note,warn,status,line,block,field,select,toggle,btn,go,tabs,submit,form,table,delta,pageTable,register,values}=RadarUI.Studio;
  const L=RadarUI.Lab55,call=(op,x={})=>api().call(op,x);
  const num=(k,label,v,lo,hi)=>field(k,label,v??'','number',`step="any" required min="${lo}" max="${hi}"`);
  const date=(d,k,t,v)=>field(k,t,v,'date',`max="${d.last}" required`);
  const grid=html=>`<div class="l55-grid">${html}</div>`;
  const fees={commissionBps:'佣金（基点）',minCommission:'最低佣金（元）',stampBps:'印花税（基点）',transferBps:'过户费（基点）',slippageBps:'滑点（基点）'};
  const extra56=(f,labels)=>(f.third?'策略三 · '+labels[f.third]+'　':'')+(f.sample?'已加入离线演练':'未加入离线演练');
  const participants56=f=>{
    const slots=Object.keys(f).filter(k=>k.startsWith('choose')&&f[k]).map(k=>k.slice(6));
    return (slots.length?'已选择 '+slots.join('、')+'，':'未选择云端模型，')+'预览时可核对参与者和费用。确认前不请求模型。';
  };
  function configure(s){
    const d=s.data,f=s.edit,labels=Object.fromEntries(Object.entries(d.fixed).filter(([k])=>!k.startsWith('rule-')));
    const optional={'':'不加入',...labels};
    const slots=Object.entries(d.profiles);
    const players=grid(select('base','固定对照',labels,f.base)+select('next','策略二',optional,f.next))+
      note('每轮重新以相同本金开始。使用相同的每日可见版本、候选范围和成本，最多持有 5 只，单股上限 20%、行业上限 40%。入场、退出及调仓频率属于策略本身。')+
      line(RadarUI.Forms62.fold('third56','添加第三种策略或离线演练',select('third','策略三',optional,f.third)+
        toggle('sample','加入离线协议演练（与云端分开）',f.sample),extra56(f,labels)),btn('p56','配置历史模型','btn','models'));
    const model=slots.length?slots.map(([slot,v])=>line(toggle('choose'+slot,slot+' · '+v.name+' · '+v.model,!!f['choose'+slot]),
        v.provider==='chatgpt'?RadarUI.Plan662.badge():line(field('in'+slot,'输入价格 / 百万',f['in'+slot]??v.rates?.input??'','number','step="any"')+field('out'+slot,'输出价格 / 百万',f['out'+slot]??v.rates?.output??'','number','step="any"')))).join('')+
      grid(num('calls','每个模型总调用上限',f.calls,1,2000)+num('tokens','每个模型令牌停止线',f.tokens,1000,50000000))+
      note('API 价格为美元，预填值仅供参考。订阅按套餐或余额使用。每个模型在各轮共享自己的总预算，最后一次可能超过令牌停止线。'):'';
    return form('prepare56',block('谁来参加？',players+(model?RadarUI.Forms62.fold('models56','选择历史模型和用量上限',model,participants56(f)):''),go('strategy54','编辑固定策略'))+
      block('设置共同区间',
        grid(date(d,'start','最近一轮开始',f.start)+date(d,'end','最近一轮结算',f.end)+select('rounds','向前取互不交叉的区间',{1:'只看这轮',2:'共 2 轮',3:'共 3 轮',4:'共 4 轮',5:'共 5 轮'},f.rounds))+
        grid(num('capital','每轮虚拟资金（元）',f.capital,1000,100000000))+
        note('公开预筛先确定共同的 40 个候选。持仓继续单独复核。评分的同组基准仍取当日可用成员。区间不够时请减少轮数。')+
        L.more('高级 · 留档范围、共同费用与滑点',select('selection','沪深全市场留档',d.selections,f.selection)+grid(Object.keys(fees).map(k=>num(k,fees[k],f[k]??d.costs[k],0,10000)).join(''))+
          note('所有账户按相同参数撮合。我的策略需与这里的资金和成本一致。'))+
        line(go('coverage52','先查数据'),submit('预览各轮与费用'))),'stack');
  }
  function preview(s){
    const p=s.data.preview,cloud=p.profiles>0;
    return block('核对同场条件',
      line(status(p.mode==='demo'?'示例数据':'联网库')+status(s.data.selections[p.base.selection])+note('每账户 '+n(p.base.capital,0)+' 元 · 仅用当时可见资料 · 每轮独立记账'))+
      L.fees(p.base.costs)+table(['区间','交易日','最少可用','共同数据摘要','每个模型最多'],p.rounds.map(a=>[
        e(a.start)+' — '+e(a.end),a.days,n(a.eligible,0),e(a.fingerprint.slice(0,12)),cloud?a.needed+' 次':'不联网']))+
      table(['账户','方法','版本 / 地址','预计调用','参考费用'],p.actors.map(a=>[
        e(a.name),e(L.callLabel[a.kind]),note(a.profile?.endpoint||a.hash?.slice(0,16)||'预设逻辑'),
        a.profile?n(a.calls,0):'—',a.profile?.provider==='chatgpt'?RadarUI.Plan662.badge():a.profile?L.money(a.estimate):'—']))+
      (cloud?warn('每个模型单独授权上限 '+n(p.base.calls,0)+' 次、令牌停止线 '+n(p.base.tokens,0)+'，各轮累计。订阅以 ChatGPT 设置为准，API 按估计输入和输出上限试算。'+(!p.allowed?'调用上限不足，请缩短区间或调整预算。':'')):'')+
      (p.system?L.boundary({kind:cloud?'cloud':'sample',system:p.system,first:p.rounds[0].first})+
        p.rounds.slice(1).map((a,i)=>L.more('第 '+(i+2)+' 轮首份消息',L.pre(a.first))).join(''):'')+
      L.more('固定规则与账户参数（仅本机）',L.pre(p.actors))+
      form('start56',(cloud?toggle('privacy','已核对全部模型和脱敏范围，已关闭服务端检索',false)+toggle('cost','已确认每个模型的调用预算与费用，允许执行上述全部轮次',false):'')+
        line(btn('discard56','返回调整'),submit(cloud?'授权并开始对照':'开始本地对照',!p.allowed)),'stack'));
  }
  const val=(v,u='%')=>v==null?'—':n(v)+u;
  const diff=v=>delta(v,' 点');
  function report(s){
    const d=s.data,r=s.report,a=Object.fromEntries(r.actors.map(p=>[p.key,p]));
    const title=v=>e(a[v].name)+note(L.callLabel[a[v].kind]);
    const data=r.results[s.round];
    const base=r.actors[0];
    const recap=block('同场记录 #'+r.id,
      line(status(r.mode==='demo'?'示例数据':'联网库')+status(d.selections[r.base.selection])+status('可比 '+r.paired+' / '+r.results.length+' 轮',r.paired===r.results.length?'good':'wait'))+
      note('对照为 '+base.name+'，每轮从 '+n(r.base.capital,0)+' 元独立开始。区间平均使用各轮扣费后净收益。胜负按相对固定对照的差额判定。')+
      table(['账户','平均收益','平均差额','胜 / 平 / 负','最深回撤','轮间波动','未完成'],r.stats.map(v=>[
        title(v.key),delta(v.avg),v.key===base.key?'基准':diff(v.excess),v.key===base.key||!v.paired?'—':v.wins+' / '+v.ties+' / '+v.losses,
        val(v.drawdown),val(v.stability,' 点'),v.failed+' / '+v.attempts]))+
      note('轮间波动为各轮收益率的总体标准差，至少两轮才显示。重叠、数据版本不一致、缺少持仓估值或未全部完成的轮次均不计入可比统计。少数轮次不足以证明策略稳定。')+
      (r.stats.some(v=>v.calls)?L.more('所有轮次的请求与用量（含失败）',
        table(['账户','尝试','未采用','有用量报告','已报告费用参考'],r.stats.filter(v=>v.calls).map(v=>[
          title(v.key),v.calls,v.missed,v.reported,a[v.key].kind==='sample'?'离线演练':a[v.key].profile?.provider==='chatgpt'?'使用订阅':v.reported?L.money(v.cost):'无用量']))):''),btn('new56','新建对照'));
    return recap+block('逐轮核对',tabs('round56',Object.fromEntries(r.results.map((x,i)=>[i,'第 '+(i+1)+' 轮'+(x.paired?'':' · 不可比')])),String(s.round))+
      line(e(data.start+' 至 '+data.end)+note('共同摘要 '+data.fingerprint.slice(0,16)+' · 沪深 300 '+val(data.index)+' · 同池等权 '+val(data.equal.returnPct)))+
      warn(data.issues.join('。'))+
      table(['账户','状态','净收益','对照差','对指数','对等权','回撤','账本'],data.items.map(v=>[
        title(v.actor),L.stateBadge(d,v.state)+note(v.issue||''),delta(v.metrics?.returnPct),
        v.actor===base.key?'基准':diff(v.vsBase),diff(v.vsIndex),diff(v.vsEqual),val(v.metrics?.maxDrawdown),
        v.metrics?go('lab55','明细','link',{id:v.id}):'—']))+
      note('差额单位为百分点。同池等权为每天按决策日可用范围等权持有至下一收盘的理论参照，含已知分红送转，未计费用、整手和成交限制。仅用于比较市场表现。'+
        (data.equal.missing?'缺少 '+data.equal.missing+' 个可用价格，未计算等权表现。':''))+
      L.fees(r.base.costs));
  }
  function view(s){
    const d=s.data;
    if(d.active)return block('正在准备对照或逐户计算',line(`<span id="progress56" role="status">${e(d.paused?'已暂停，已发请求可能仍会计费。':d.progress)}</span>`,
      line((d.active==='contestRun56'?btn('pause56',d.paused?'继续':'暂停'):'')+btn('stop56','停止')))+note('可离开本页，实验在后台继续。未完成的账户不会从记录消失。'));
    if(d.preview)return preview(s);
    const header=line(tabs('p56',{setup:'新建对照',models:'历史模型',history:'历次对照'},s.tab),go('lab55','单次实验'));
    return header+warn(d.issue)+(s.report?report(s):s.tab==='setup'?configure(s):s.tab==='models'?
      L.model(s)+line(note('最多三个会话模型，确认实验前不会联网。'),btn('p56','返回选择账户','btn','setup')):
      block('历次对照',pageTable(s,'history',['编号','日期','入选范围','轮数','参与账户','报告'],d.items,v=>[
        '#'+v.id+note(v.created),e(v.start)+note('至 '+v.end),e(d.selections[v.selection]),v.rounds,v.actors,btn('report56','查看','link',v.id)],'完成预览并开始后，这里会保留所有尝试。',8)));
  }
  function capture(s){
    const el=page.root()?.querySelector('[data-submit=prepare56]');
    if(el)Object.assign(s.edit,values(el));
  }
  async function refresh(s){
    s.data=await call('contest56');
    if(s.wait&&!s.data.active){
      if(s.data.latest&&!s.data.preview){
        s.report=await call('report56',{id:s.data.latest});s.round=0;
      }
      s.wait=false;
    }
  }
  const page=register('arena56',{
    initial:()=>({tab:'setup',slot:'A',provider:'openai',auth:'memory',round:0}),
    async load(s,params){
      await refresh(s);
      if(params?.plan){s.tab='models';s.provider='chatgpt';s.model=null;s.report=null;}
      if(!s.edit)s.edit={...s.data.form,base:'built-balance',next:'built-trend',third:'',sample:false,selection:'all',capital:100000,rounds:1,calls:20,tokens:100000};
    },
    view,
    leave:()=>{capture(page.state());const secret=page.root()?.querySelector('input[type=password]');if(secret)secret.value='';},
    async action(s,k,v){
      capture(s);
      if(k==='p56'||k==='new56'){s.report=null;s.tab=k==='p56'?v:'setup';await refresh(s);return;}
      if(k==='round56'){s.round=Number(v);return;}
      if(k==='slot55'){s.slot=v;return;}
      if(k==='profile55'||k==='forget55'){
        const el=page.root().querySelector('input[type=password]');if(el)el.value='';
        await call(k,{...(k==='profile55'?v:{}),slot:s.slot});
        delete s.edit['in'+s.slot];delete s.edit['out'+s.slot];s.edit['choose'+s.slot]=k==='profile55';
        await refresh(s);return;
      }
      if(k==='prepare56'){
        const f=s.edit,slots=Object.keys(s.data.profiles).filter(k=>f['choose'+k]);
        const rates=Object.fromEntries(slots.filter(k=>s.data.profiles[k].provider!=='chatgpt').map(k=>[k,{input:Number(f['in'+k]),output:Number(f['out'+k])}]));
        await call('preview56',{start:f.start,end:f.end,capital:Number(f.capital),selection:f.selection,rounds:Number(f.rounds),
          sample:f.sample,slots,rates,calls:Number(f.calls),tokens:Number(f.tokens),costs:Object.fromEntries(Object.keys(fees).map(k=>[k,Number(f[k])])),
          fixed:[f.base,f.next,f.third].filter(Boolean)});
        s.wait=true;s.report=null;await refresh(s);return;
      }
      if(k==='start56'){
        if(s.data.preview.profiles&&(!v.privacy||!v.cost))throw Error('请逐一确认外发范围和费用。');
        try{await call('run56',{ticket:s.data.preview.ticket,confirm:true,privacy:v.privacy,cost:v.cost});}
        catch(err){await refresh(s);throw err;}
        s.wait=true;await refresh(s);return;
      }
      if(k==='report56'){s.report=await call('report56',{id:Number(v)});s.round=0;return;}
      if(['pause56','stop56','discard56'].includes(k))s.data=await call(k,{paused:!s.data.paused});
    },
    receive(s,msg,draw,work,root){
      if(!root())return;
      const el=document.getElementById('progress56');
      if(el&&msg.contestProgress56&&!s.data.paused)el.textContent=msg.contestProgress56;
      if(msg.contestReady56){
        const reload=()=>{
          if(!root()||s!==page.state())return;
          if(s.busy){setTimeout(reload,60);return;}
          work(refresh);
        };reload();
      }
    }
  });
  RadarUI.events.onPage('arena56', 'change',ev=>{
    const t=ev.target;
    if(t.closest('#arena56View [data-submit=prepare56]')){
      const f=values(t.form);
      RadarUI.Forms62.describe('third56',extra56(f,page.state().data.fixed));
      RadarUI.Forms62.describe('models56',participants56(f));
      return;
    }
    if(!t.closest('#arena56View [data-submit=profile55]')||!['provider','auth'].includes(t.name))return;
    const s=page.state();s[t.name]=t.value;s.model=t.name==='auth'?page.root().querySelector('[name=model]').value:null;page.draw();
  });
})();
