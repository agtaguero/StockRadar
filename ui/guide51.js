/* Context is projected from explicit records only. Never scrape text, forms or the clipboard. */
(() => {
  'use strict';
  const api=()=>RadarUI, $=id=>document.getElementById(id);
  const e=t=>api().esc(t), icon=(k,n)=>api().icon(k,n), prefs=()=>RadarUI.Workspace51.preferences();
  const glossary=[
    [/市盈率|\bpe\b/i,'市盈率把股价和每股盈利作比较。亏损时它很难解读。先核对利润的报告期，再与同行比较。','finance28'],
    [/市净率|\bpb\b/i,'市净率是股价除以每股净资产。资产减值或净资产为负会让这个指标失去参考价值。','finance28'],
    [/净资产收益|roe/i,'净资产收益率反映一段时间内股东投入的净资产产生了多少利润。高负债也可能推高它，要一起看现金流和负债。','finance28'],
    [/回撤/,'比如资产从 10 万涨到 12 万，又跌到 9 万。从最高点回落了 25%，这段回落就是回撤。即使总收益相同，回撤也可能不同。','lab16'],
    [/换手/,'换手率描述流通股份在一定时间里交易的活跃程度。换手增加本身不能判断之后的方向。','market50'],
    [/多因子|因子/,'因子是可核对的选股依据，例如盈利能力、近期涨幅或波动。多因子策略会给多项依据分配权重。相似依据叠加可能重复计分。','multi'],
    [/主力|净流入/,'资金流向通常按成交方向和订单金额分组估算。来源和大单门槛不同时，结果也会变化，不能据此确认真实交易者的身份。','funds28'],
    [/回测|样本外/,'回测是按过去每一刻可获得的资料尝试交易。把未用于设计规则的日期留出来验证，能减少对过去行情的过度适应。先核对股票范围、费用与无法成交的记录。','replay32'],
    [/均线|ma\d+/i,'常见的日均线取最近一段交易日的平均收盘价。收在均线下方和刚刚从上方跌破是两种不同条件。','language29'],
    [/涨停|跌停|t\+1/i,'A 股股票通常当天买入，到下一个交易日才能卖出。遇到停牌或单边封板，委托也可能无法成交。不同板块和品种的限制有差异。','paper16'],
    [/滑点|费用/,'成交价和预计价格的差别叫滑点。算收益时还要计入佣金、过户费和卖出印花税。频繁换股尤其敏感。','lab16'],
    [/超额|沪深\s*300/,'把同段时间的组合收益率减去基准收益率，就能看到相对表现。基准为负时，跑赢基准仍可能亏钱。','review50']
  ];
  let root,launch,modes,pinned=null,messages=[],float=false,standalone='',prior='',drag,version=0;
  const isolated=()=>['replay23','paper16','challenge59'].includes(api().here());
  const title=()=>api().pages()[api().here()]||'研究工具';
  function context(){
    if(isolated())return {page:api().here(),title:title()+' · 仅概念与规则'};
    if(pinned)return pinned;
    const here=api().here(),s=api().state();
    const q=here==='profile50'?RadarUI.guideStock51?.():null;
    const a=here==='home'?s.alerts[0]:null;
    return {page:here,title:title()+(q?.code?' · '+q.code+' '+(q.name||''):a?' · 最近提醒':''),
      quote:q?.code?{code:q.code,name:q.name,price:q.price,prev:q.prev,time:q.time,quality:q.quality}:null,
      alert:a?{code:a.code,time:a.time,message:a.message}:null};
  }
  const describe=()=> (pinned&&!isolated()?'固定 · ':'当前 · ')+context().title;
  function question(input){
    const raw=input.trim(),ctx=context(),d=api().state(),blind=isolated();
    const base={text:'',keys:[],source:'本机 · 使用说明'};
    const result=(text,keys=[],source=base.source,extra={})=>({text,keys,source,...extra});
    if(!blind&&ctx.alert&&/提醒|触发|报警/.test(raw)&&!/设置|创建|如何添加/.test(raw)){
      const a=ctx.alert,q=api().quote51(a.code);
      const stamp=q?.time&&q.price>0?`\n另一次报价 · ${q.time}，${q.price} 元（${q.quality||'本地记录'}）。`:'\n暂无可比较的新报价。';
      return result(`${a.time} · ${a.message}${stamp}\n提醒依据触发时的快照。之后价格回到阈值另一侧，已发送的提醒仍然保留。`,
        ['radar'],'本机 · 提醒记录及行情时点');
    }
    if(!blind&&/(选出|选股|筛选|涨幅.{0,3}[><大于]|均线.{0,3}[上下]|净流入大于)/.test(raw)&&
        /[0-9%％><]|大于|小于|超过|高于|低于|跌破|突破/.test(raw)){
      return result('可以把这句话交给本机条件解析器。请逐项核对买入、卖出、单位和未识别条件，确认后再筛选。',[],'本机 · 待核对的原句',{draft:raw});
    }
    const item=glossary.find(([test])=>test.test(raw));
    if(item)return result(item[1],blind?[]:[item[2]],'观潮 · 术语说明');
    if(blind)return result('训练或独立账户中不读取外部股票、提醒、研究报告或其他日期的报价。可以问「回撤」「滑点」等概念。');
    const code=raw.match(/(?:^|\D)(\d{6})(?!\d)/)?.[1],q=code?api().quote51(code):ctx.quote;
    if((code||q)&&/股|价格|代码|涨|跌|行情|报价|刚才|这只|怎么样|\d{6}/.test(raw)){
      if(!q?.price||!q?.time)return result('当前没有这只股票的有效报价。可进个股资料核对数据来源和日期。',['profile50'],'本机 · 缺少报价',{code});
      const change=q.prev?'，较昨收 '+api().pct((q.price/q.prev-1)*100):'，缺少昨收';
      return result(`${q.name||''}（${q.code}）在 ${q.time} 的报价为 ${q.price} 元${change}。请核对报价时点和停牌状态。`,['profile50'],
        (api().live()?'本地行情':'示例数据')+' · '+(q.quality||'时点快照'),{code:q.code});
    }
    if(/报告|盘后|复盘|市场怎么样|推荐理由/.test(raw)){
      const r=d.workBadge50?.close;
      if(r?.n)return result(`${r.day} 收盘复盘共覆盖 ${r.n} 只，${r.trend||'可查看涨跌分布'}。\n短线、波段和长线观察期限不同。复盘只反映当日已收集的资料，查看候选时请核对风险和未覆盖部分。`,['review50','ideas50'],'本机 · 收盘复盘');
      return result('本库尚无可读取的收盘报告，可先检查收盘资料再生成。',['review50','center17']);
    }
    if(ctx.page==='cloud50'&&/如何|操作|怎么|收益|什么/.test(raw)){
      const a=d.cloudBadge50;
      return result(a?.status?`这轮虚拟账户${a.label}，已经结算 ${a.days} 个交易日。可在判断记录中区分模型提议和实际成交。`:
        '先切换联网库并检查数据、预算与发送范围。确认授权后，模型只管理独立的虚拟账户。',['cloud50'],'本机 · 模拟进度');
    }
    const found=RadarUI.Workspace51.match(raw).slice(0,4);
    if(found.length)return result('这些工具可能用得上。\n'+found.map(k=>api().pages()[k]+' · '+(RadarUI.Workspace51.hints[k]||'查看详情')).join('\n'),found,'本机 · 功能目录');
    const about=RadarUI.Workspace51.context[ctx.page];
    return result((about?.desc||RadarUI.Workspace51.hints[ctx.page]||'可以查找工具、解释术语或核对本地报价。')+
      '\n本机未能进一步理解时，可改用更具体的说法，或自行预览模型请求。',about?.keys||['manual41']);
  }
  function syncNative(start=false){
    if(!standalone)return;
    const name=standalone,text=messages.map(m=>m.ask+'\n'+m.text+'\n'+m.source).join('\n\n');
    const data={session:name,open:start,context:describe(),text};
    if(!start&&prior===data.context+text)return;
    prior=data.context+text;
    api().call('companion51',data).then(r=>{
      if(name===standalone&&!r.ok){standalone='';sync();}
    }).catch(()=>{if(name===standalone){standalone='';sync();}});
  }
  function dock(){
    const session=standalone;
    if(session)api().call('companion51',{session,close:true}).catch(()=>{});
    standalone=prior='';
  }
  function draw(){
    if(!root)return;
    const items=messages.slice(-14);
    $('s51chat').innerHTML=items.map((m,i)=>`<div class="s51-q">${e(m.ask)}</div>
      <div class="s51-a">${e(m.text)}<small>${e(m.source)}</small>
        ${(m.keys||[]).map(k=>`<button class="link" data-g51="go" data-key="${k}" data-idx="${i}">${e(api().pages()[k])} ›</button>`).join('')}
        ${m.draft?`<button class="link" data-g51="draft" data-idx="${i}">查看本地解析 ›</button>`:''}</div>`).join('')||
      `<div class="s51-suggest"><b>想先了解什么？</b><small>本机可解释概念、核对行情或帮你找到工具。</small>
      ${['什么是回撤？','这个页面能做什么？','怎么设置股价提醒？','阅读收盘报告'].map(t=>`<button data-g51="hint">${t}</button>`).join('')}</div>`;
    $('s51chat').scrollTop=$('s51chat').scrollHeight;
    syncNative();
  }
  function add(ask,reply){
    messages.push({ask,...reply});
    if(messages.length>14)messages.shift();
    draw();
  }
  function ask(text){
    const input=text.trim();if(!input)return;
    add(input,question(input));
  }
  async function model(){
    if(isolated())return;
    const input=$('s51ask').value.trim();
    if(!input)return api().toast('先输入本次要提交的问题。历史对话不会随问题发送。');
    const v=version,ctx=context(),code=$('s51sendquote').checked?ctx.quote?.code:null;
    try{
      const text=await RadarUI.requestModel29({purpose:'guide',question:input,code});
      if(v!==version)return;
      add(input,{text,source:'所选模型 · E1 使用范围'+(code?' · E2 '+code+' 的预览行情':'')+' · 请核实解释'});
      $('s51ask').value='';
    }catch(err){if(v===version)api().toast(err.message);}
  }
  function clamp(x,lo,hi){return Math.max(lo,Math.min(hi,x));}
  function box(x,y,w,h){
    const margin=8;
    w=clamp(w,Math.min(338,innerWidth-16),innerWidth-16);
    h=clamp(h,Math.min(354,innerHeight-16),innerHeight-16);
    const right=innerWidth-w-margin,bottom=innerHeight-h-margin;
    x=clamp(x<28?margin:x>right-22?right:x,margin,right);
    y=clamp(y<28?margin:y>bottom-22?bottom:y,margin,bottom);
    Object.assign(root.style,{left:x+'px',top:y+'px',width:w+'px',height:h+'px'});
  }
  function initial(){
    const b=prefs().box;
    if(b?.[2])box(...b);
    else{
      const w=Math.min(440,innerWidth*.44),h=Math.min(592,innerHeight-102);
      box(innerWidth-w-30,innerHeight-h-46,w,h);
    }
  }
  function remember(){
    if(!root)return;
    const {x,y,width,height}=root.getBoundingClientRect();
    RadarUI.Workspace51.save({box:[x,y,width,height].map(Math.round)}).catch(err=>api().toast(err.message));
  }
  function mount(){
    if(root)return;
    launch=document.createElement('button');launch.id='s51launch';
    launch.title='打开 AI 助手 · Ctrl + I';launch.setAttribute('aria-label','打开 AI 助手');
    launch.innerHTML=icon('spark',19)+'<span>AI 助手</span>';launch.onclick=()=>open();
    root=document.createElement('section');root.id='s51guide';root.role='dialog';root.hidden=true;
    root.setAttribute('aria-label','观潮 AI 助手');
    root.innerHTML=`<div class="s51-grip"><b>${icon('spark',18)} 观潮助手</b>
      <button data-g51="pop" title="独立本机问答窗口">↗</button>
      <button data-g51="min" title="收起">−</button><button data-g51="hide" title="隐藏，可用 Ctrl + I 唤起">×</button></div>
      <div class="s51-scope"><span id="s51scope"></span><button class="link" data-g51="pin"></button></div>
      <div id="s51chat" aria-live="polite"></div>
      <div class="s51-actions"><button data-g51="clear">清空</button><button data-g51="report">投研报告</button>
        <button data-g51="setup">模型设置</button><button data-g51="cloud">预览模型请求</button>
      </div>
      <label id="s51optional"><input type="checkbox" id="s51sendquote">预览时附上本地代码和报价</label>
      <div class="s51-input"><textarea rows="2" id="s51ask" maxlength="320" aria-label="提问" placeholder="在本机提问…"></textarea>
      <div class="line"><small>本机问答 · 外发需单次确认</small><button class="primary" data-g51="ask">提问 ↑</button></div></div>
      <div class="s51-resize" title="调整大小"></div>`;
    document.body.append(launch,root);
    modes=RadarUI.Research662(root,launch,{minimize,isolated,context});
    root.addEventListener('pointerdown',ev=>{
      if(ev.target.closest('button')||ev.button!==0)return;
      const resize=!!ev.target.closest('.s51-resize');
      if(!resize&&!ev.target.closest('.s51-grip'))return;
      ev.preventDefault();root.setPointerCapture(ev.pointerId);
      drag={id:ev.pointerId,a:ev.clientX,b:ev.clientY,rect:root.getBoundingClientRect(),resize};
    });
    root.addEventListener('pointermove',ev=>{
      if(drag?.id!==ev.pointerId)return;
      const {x,y,width:w,height:h}=drag.rect,dx=ev.clientX-drag.a,dy=ev.clientY-drag.b;
      if(drag.resize)box(x,y,w+dx,h+dy);else box(x+dx,y+dy,w,h);
    });
    root.addEventListener('lostpointercapture',()=>{if(drag){drag=null;remember();}});
    root.addEventListener('click',ev=>{
      const el=ev.target.closest('[data-g51]');if(!el)return;
      const {g51:op,key,idx}=el.dataset,m=messages[idx]||{};
      switch(op){
        case 'min':return minimize();
        case 'hide':minimize();RadarUI.Workspace51.save({assistant:false}).catch(err=>api().toast(err.message));return;
        case 'pop':standalone='window-'+Date.now();syncNative(true);minimize();return;
        case 'pin':pinned=pinned?null:context();return sync();
        case 'hint':return ask(el.innerText);
        case 'ask':ask($('s51ask').value);$('s51ask').value='';$('s51ask').focus();return;
        case 'clear':messages=[];pinned=null;$('s51ask').value='';draw();sync();return;
        case 'setup':minimize();return api().navigate('model29');
        case 'cloud':return model();
        case 'report':minimize();return api().navigate('ai29',context().quote?{kind:'stock',code:context().quote.code}:{});
        case 'draft':minimize();return api().navigate('language29',{text:m.draft});
        case 'go':minimize();return api().navigate(key,key==='profile50'?{code:m.code}:{});
      }
    });
    root.addEventListener('keydown',ev=>{
      if(ev.isComposing||ev.keyCode===229)return;
      if(ev.key==='Enter'&&!ev.shiftKey&&ev.target.id==='s51ask'){
        ev.preventDefault();root.querySelector('[data-g51=ask]').click();
      }
      if(ev.key==='Escape'){ev.preventDefault();minimize();}
    });
    draw();
  }
  function minimize(){
    float=false;sync();
  }
  function open(text,research=false){
    if(!$('shell')||$('shell').inert||$('overlay').childElementCount||document.querySelector('dialog[open]'))return;
    dock();mount();float=true;sync();initial();modes.opened(!!text);
    if(research&&!isolated())modes.research();
    else if(text)ask(text);
  }
  let lastIsolated=false,lastCode='';
  function sync(){
    if(!api()?.state())return;
    mount();
    if(lastIsolated!==isolated()){
      messages=[];pinned=null;lastIsolated=isolated();version++;
      $('s51ask').value='';dock();draw();
    }
    root.hidden=!float;
    launch.hidden=float||!prefs().assistant||!!standalone;
    modes.sync(float);
    if(!float&&!standalone)return;
    $('s51scope').textContent=describe();
    const pin=root.querySelector('[data-g51=pin]');
    pin.textContent=pinned?'取消固定':'固定';pin.hidden=isolated();
    for(const button of root.querySelectorAll('[data-g51=report],[data-g51=setup],[data-g51=cloud]'))button.hidden=isolated();
    const code=context().quote?.code||'';
    if(code!==lastCode){$('s51sendquote').checked=false;lastCode=code;}
    $('s51optional').hidden=!code;
    syncNative();
  }
  function apply(){if(!prefs().assistant){dock();float=false;}sync();if(float)initial();}
  function reset(){
    version++;messages=[];pinned=null;drag=null;float=false;
    dock();
    modes?.dispose();modes=null;
    root?.remove();launch?.remove();root=launch=null;
  }
  function receive(msg){
    if(msg.modelReset50){reset();if(api()?.state())sync();return;}
    modes?.receive(msg);
    if(!standalone||standalone!==msg.companion51?.session)return;
    if(msg.companion51.question)return ask(msg.companion51.question);
    standalone='';
    if(msg.companion51.dock)open();else sync();
  }
  window.addEventListener('resize',()=>{
    if(!float||drag)return;
    const {x,y,width,height}=root.getBoundingClientRect();
    box(x,y,width,height);
  });
  document.addEventListener('keydown',ev=>{
    if(ev.isComposing||ev.keyCode===229||ev.repeat||!api()?.state())return;
    if(ev.ctrlKey&&!ev.shiftKey&&!ev.altKey&&ev.key.toLowerCase()==='i'){
      ev.preventDefault();if(float)minimize();else open();
    }
  });
  RadarUI.Guide51={sync,open,reset,receive,apply,research:()=>open('',true)};
})();
