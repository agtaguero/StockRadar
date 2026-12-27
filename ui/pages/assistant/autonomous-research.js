/* In-app assistant. Keep the editor mounted during quote ticks and background work.
   Only the explicit preview can set the task scope. No page text, clipboard or chat history. */
'use strict';
RadarUI.Research662=(root,launcher,{minimize,isolated,context})=>{
  const ui=RadarUI, e=ui.esc;
  const $=id=>root.querySelector('#r662'+id);
  const op=(action,fields={})=>ui.call('agent662',{action,...fields});
  const btn=(k,label,cls='link',extra='')=>`<button type="button" data-r662="${k}" class="${cls}" ${extra}>${label}</button>`;
  const go=(page,options={})=>{minimize();ui.navigate(page,options);};
  const phases={running:'进行中',paused:'已暂停',stopping:'停止中',stopped:'已停止',done:'已完成',error:'未完成'};
  const active=t=>['running','paused','stopping'].includes(t?.status);
  const presets=[
    ['选短线候选','筛选涨幅为正、成交额靠前的股票。用趋势和回撤进一步比较，说明最值得跟踪的两只和各自风险。'],
    ['比较两只股票','比较 600519 和 002463 的趋势、估值与波动，说明数据缺口和各自风险。'],
    ['验证策略','为 600519 和 002463 拟定一套均线买卖规则，加入止损。用草案回测最近六十个交易日，说明样本局限。']
  ];
  let tab='chat',task=null,settings=null,preview=null,blind=isolated(),pending=false;
  let serial=0,visible=false,modelStamp='',paperStamp='',unread=false,confirmPaper=null,disposed=false;
  const modes=document.createElement('div');
  modes.id='r662tabs';
  modes.setAttribute('role','group');
  modes.setAttribute('aria-label','助手功能');
  modes.innerHTML=['智能问答','自主研究','自主操盘'].map((t,i)=>btn(['chat','research','paper'][i],t,'r662-tab')).join('');
  const body=document.createElement('div');
  body.id='r662body';
  body.hidden=true;
  root.querySelector('.s51-grip').after(modes,body);
  body.innerHTML=`<div class="r662-error" aria-live="polite" id="r662error" hidden></div>
    <div class="r662-stack" id="r662editor">
      <div class="r662-scroll">
        <div class="r662-line"><b>这次想研究什么？</b>${btn('prefill','带入当前股票','link','hidden')}</div>
        <textarea rows="3" maxlength="320" id="r662question" aria-label="研究问题" placeholder="例如，找出成交活跃的股票，再用历史数据验证我的想法"></textarea>
        <div class="r662-presets">${presets.map(([name],i)=>btn('idea',name,'',`data-idea="${i}"`)).join('')}</div>
        <div id="r662model" class="r662-model"></div>
        <div class="r662-line"><b>资料和轮数</b><select id="r662steps" aria-label="最多模型轮数">
          <option value="3">简短 · 3 轮</option><option value="5" selected>标准 · 5 轮</option><option value="8">深入 · 8 轮</option></select></div>
        <small id="r662scope"></small>
        <label class="r662-check"><input id="r662fresh" type="checkbox">联网更新行情，按需补取公开资料</label>
        <details id="r662personal"><summary>可选个人资料 <span id="r662count">默认关闭</span></summary>
          <label class="r662-check"><input id="r662watch" type="checkbox">只在我的自选里筛选</label>
          <label class="r662-check"><input id="r662holdings" type="checkbox">允许核对持仓代码与成本占比</label>
          <label class="r662-check"><input id="r662paper" type="checkbox">允许复盘上一轮虚拟操盘记录</label>
        </details>
      </div>
      <div class="r662-foot">${btn('exercise','离线演练','btn')}${btn('preview','预览研究范围','primary')}</div>
    </div>
    <div class="r662-stack" id="r662preview" hidden></div>
    <div class="r662-stack" id="r662task" hidden></div>
    <div class="r662-stack" id="r662virtual" hidden></div>`;
  const personal=['watch','holdings','paper'];
  const showError=t=>{$('error').textContent=t||'';$('error').hidden=!t;};
  const mask=txt=>ui.hideBalance()?'••••':e(txt);
  function plainFields(row,privateRow=false){
    return `<dl class="r662-values">${Object.entries(row).map(([k,v])=>`<div><dt>${e(k)}</dt><dd>${privateRow?mask(v):e(v)}</dd></div>`).join('')}</dl>`;
  }
  function resetInputs(){
    $('question').value='';$('steps').value='5';
    for(const name of ['fresh',...personal])$(name).checked=false;
    $('personal').open=false;
    counts();
  }
  function counts(){
    const n=personal.filter(k=>$(k).checked).length;
    $('count').textContent=n?`已选 ${n} 项`:'默认关闭';
  }
  function model(){
    const ready=settings?.ready;
    const line=settings?`<div class="r662-line"><b>${e(settings.providerName)}${ready?' · '+e(settings.model):' · 未启用'}</b>${btn('models','模型设置')}</div>
      ${ready?`<small>${settings.provider==='chatgpt'?RadarUI.Plan662.badge():settings.cloud?'确认范围后由云端模型选择工具。':'仅使用本机安装的 Ollama 模型。'}</small>`:
        `<small>${e(settings.reason)}　${btn('connect','连接 ChatGPT')}</small>`}`:
      `<small>正在读取模型设置…</small>`;
    if(line!==modelStamp){$('model').innerHTML=line;modelStamp=line;}
    const p=root.querySelector('[data-r662=preview]');
    p.disabled=pending;
    p.textContent=ready?'预览研究范围':settings?'配置研究模型':'预览研究范围';
    $('fresh').parentElement.hidden=!ui.live();
    $('scope').textContent=ui.live()?'默认用已存资料，首次使用可勾选联网更新。轮数含汇总。':'演示库只用合成行情。使用云端模型仍会发送问题和结果。';
    const q=context().quote;
    const prefill=root.querySelector('[data-r662=prefill]');
    prefill.hidden=!q?.code;
    if(q?.code)prefill.textContent='带入 '+q.code;
  }
  function badge(){
    const has=!!task&&!blind;
    const text=has&&active(task)?(task.status==='paused'?'研究已暂停':'研究 '+task.turn+'/'+task.steps):has&&unread?'查看研究':'AI 助手';
    const label=launcher.querySelector('span');
    if(label.textContent!==text)label.textContent=text;
    launcher.setAttribute('aria-label',text==='AI 助手'?'打开 AI 助手':text+' · 打开助手');
    launcher.title=text+' · Ctrl + I';
    launcher.classList.toggle('r662-live',has&&(active(task)||unread));
    modes.querySelector('[data-r662=research]').classList.toggle('r662-dot',has&&(active(task)||unread));
  }
  function review(){
    const p=preview,m=p.settings;
    const extra=p.watch.length||Object.keys(p.holdings).length||p.paper.length;
    const personalData=extra?`<details class="r662-private"><summary>已选个人资料 · 展开核对</summary>
      ${p.watch.length?`<p>仅在以下 ${p.watch.length} 只自选中筛选。问题中写明的股票及已选持仓也可单独查询。</p><small>${e(p.watch.join('、'))}</small>`:''}
      ${Object.keys(p.holdings).length?`<p>持仓共 ${p.holdingCount} 只，按成本占比展示前十二只</p>${plainFields(Object.fromEntries(Object.entries(p.holdings).slice(0,12).map(([k,v])=>[k,v+'%'])),true)}`:''}
      ${p.paper.length?`<p>最近一次模拟的账面摘要和至多十笔成交</p>${p.paper.map(row=>plainFields(row,true)).join('')}`:''}
      <small>不包含股数、成本价、持仓金额或笔记。${ui.hideBalance()?'已开启金额隐藏，获准字段仍会按实际值使用。':''}</small>
    </details>`:'<small>未选择自选、持仓或虚拟账户。请勿在问题里填入私密信息。</small>';
    $('preview').innerHTML=`<div class="r662-scroll"><h3>${p.exercise?'先试一次离线演练':'确认这一次研究'}</h3>
      <div class="r662-quote">${e(p.question)}</div>
      ${p.exercise?'<p>本机按固定步骤运行，使用合成行情和真实回测引擎。无需登录，不请求模型，不联网。</p>':
        `<b>${e(m.providerName)} · ${e(m.model)}</b>
        <small>${e(m.endpoint)}</small>
        <p>最多 ${p.steps} 轮，含汇总和一次可能的引用纠正。${m.cloud?'每轮向上方服务发送问题、覆盖情况、工具规则和已有结果摘要。':'只向已选本机模型发送问题、工具规则和结果摘要。'}</p>
        ${m.provider==='chatgpt'?RadarUI.Plan662.badge():m.cloud?'<small>按该服务的 API 规则计费。</small>':''}
        <p>${p.mode==='demo'?'合成示例，无法代表市场。':p.fresh?'更新沪深行情，可向行情服务查询至多七个代码、十八项补充资料。含选中的私人代码时，服务可能获知相应代码。':'仅使用本机已存的公开行情和资料，不向行情源发请求。'}</p>${personalData}`}
      <details><summary>可用工具 · ${p.tools.length} 项</summary><div class="r662-tools">${p.tools.map(t=>`<span>${e(t)}</span>`).join('')}</div></details>
      <small>只读研究。不会修改持仓、启动模拟或执行交易。授权仅本次有效，收起后可在后台继续，三十分钟后停止。</small>
    </div><div class="r662-foot">${btn('edit','返回修改','btn')}${btn('start',p.exercise?'开始演练':m.cloud?'确认发送并开始':'确认本机研究','primary')}</div>`;
  }
  const sensitive=t=>ui.hideBalance()&&(t.scope.holdings||t.scope.paper);
  function evidence(item,t){
    const privacy=['paper','holdings'].includes(item.tool);
    return `<details class="r662-evidence" id="r662ev${e(item.id)}"><summary><span>${e(item.id)}</span>
      <b>${e(item.title)}</b><i>${item.rows.length?item.rows.length+' 条':'资料不足'}</i></summary>
      <div class="r662-facts"><p>${sensitive(t)?'已隐藏本步说明':e(item.reason)}</p><small>${e(item.source)} · ${e(item.asOf)}</small>
      ${item.note?`<small>${e(item.note)}</small>`:''}
      ${item.rows.map(row=>plainFields(row,privacy)).join('')}
      ${item.gaps.map(g=>`<p class="r662-gap">${e(g)}</p>`).join('')}</div>
    </details>`;
  }
  function report(t){
    if(!t.summary)return '';
    if(sensitive(t))return '<small>当前已隐藏金额。这份报告涉及个人资料，关闭金额隐藏后可查看。</small>';
    const lines=items=>items.map(line=>`<p>${e(line.text)} ${line.evidence.map(id=>btn('cite',e(id),'r662-cite',`data-ref="${e(id)}" aria-label="查看证据 ${e(id)}"`)).join('')}</p>`).join('');
    const gaps=t.summary.missing||[];
    const note=gaps.length?`<p class="r662-gap" role="note">引用的记录没有覆盖 ${e(gaps.join('、'))}。请先补查这些股票，暂时无法据此比较。</p>`:'';
    return `<div class="r662-report">${note}<b>${t.exercise?'演练小结':gaps.length?'部分结果':'研究结论'}</b>${lines(t.summary.findings)}
      <b class="r662-caution">风险与局限</b>${lines(t.summary.risks)}</div>`;
  }
  function saveView(t){
    if(!t.draftId)return '';
    const item=t.items.find(x=>x.id===t.draftId);
    if(!item)return '';
    if(t.saved)return `<p>已另存「${e(t.name)}」　${btn('formula','查看策略')}</p>`;
    return `<details class="r662-save"><summary>审阅并另存策略草案 · ${e(t.draftId)}</summary>
      ${plainFields(item.rows[0])}<label>新策略名称<input id="r662name" type="text" maxlength="32" value="研究草案 ${e(t.started.slice(5,16))}"></label>
      <small>只新增本地策略，不会开启信号提醒或操盘。</small>${btn('save','确认存为新策略','btn')}</details>`;
  }
  function updateText(name,value){
    const node=$(name);
    if(node.textContent===value)return;
    if(node.firstChild?.nodeType===Node.TEXT_NODE)node.firstChild.data=value;
    else node.textContent=value;
  }
  function status(t){
    const n=t.usage||{},hold=t.status==='paused';
    const top=hold?'已暂停。正在等待的回复可能仍会消耗额度。':t.stage;
    const bar=$('bar');
    const value=t.status==='done'?t.steps:t.turn;
    if(bar.max!==t.steps)bar.max=t.steps;
    if(!bar.hasAttribute('value')||bar.value!==value)bar.value=value;
    updateText('stage',t.status==='done'?(t.exercise?'离线演练 · 合成行情':'逐项核对引用后再使用结果') :top);
    $('stage').classList.toggle('r662-caution',['error','paused'].includes(t.status));
    updateText('turn',t.status==='done'?`已完成 · 共 ${t.turn} 轮`:`${phases[t.status]} · ${t.turn}/${t.steps} 轮`);
    updateText('usage',t.exercise?'合成演练 · 未请求模型':
      n.reports?`${n.reports} 轮已报告 · 输入 ${n.inputTokens} / 输出 ${n.outputTokens} token`:'用量尚未报告');
  }
  function taskView(t,full=false){
    const view=$('task'),key=t.id+'-'+t.status+'-'+(t.saved||0)+'-'+ui.hideBalance();
    const same=view.dataset.key===key;
    if(!same||full){
      const y=view.querySelector('.r662-scroll')?.scrollTop||0;
      const keep=[...view.querySelectorAll('details[open][id]')].map(d=>d.id);
      const name=$('name')?.value;
      const running=active(t);
      const paused=t.status==='paused',stopping=t.status==='stopping';
      view.dataset.key=key;
      view.innerHTML=`<div class="r662-progress">
          <div class="r662-line"><b id="r662turn"></b><small>${e(t.model)}</small></div>
          <progress id="r662bar" max="${t.steps}"></progress>
          <div role="status" id="r662stage"></div>
        </div>
        <div class="r662-scroll"><div id="r662summary">${report(t)}</div>
          <details id="r662limits"><summary>问题与资料范围</summary><p>${sensitive(t)?'已隐藏问题':e(t.question)}</p><div id="r662intro"></div></details>
          <div class="r662-line"><b>工具记录</b><small>点击展开原始依据</small></div>
          <div id="r662items"></div>
          <div id="r662save">${saveView(t)}</div>
          <small id="r662usage"></small>
          ${t.provider==='chatgpt'?RadarUI.Plan662.badge():''}
          <small>${running?'收起后继续。停止不能撤回已发送的请求。':'仅本次会话保留。请对照证据核实，模型可能误读资料。'}</small>
        </div>
        <div class="r662-foot">${running?(stopping?'<small>正在安全停止…</small>':
          btn('stop','停止研究','btn')+btn(paused?'resume':'pause',paused?'继续研究':'暂停','primary')):
          (t.status==='error'?btn('models','模型设置'):t.draftId&&!t.saved?btn('review','审阅策略草案'):btn('formula','策略工坊'))+btn('clear','清除并新建','btn')}</div>`;
      for(const item of t.items)$('items').insertAdjacentHTML('beforeend',evidence(item,t));
      for(const id of keep){const el=document.getElementById(id);if(el)el.open=true;}
      if(same&&typeof name==='string'&&$('name'))$('name').value=name;
      if(!t.summary||same)view.querySelector('.r662-scroll').scrollTop=y;
    }
    if(t.intro&&!$('intro').childElementCount){
      const a=t.intro;
      $('intro').innerHTML=`<small>${e(a.资料)} · ${e(a.截至)}<br>报价日 ${e(a.报价日)} · 收盘日 ${e(a.最近收盘日)}<br>
        可用报价 ${e(a.可用报价)} 只 · 筛选范围 ${e(a.筛选范围)} 只${t.scope.watch?' · 已选自选范围':''}
        ${t.scope.holdings?' · 含持仓摘要':''}${t.scope.paper?' · 含虚拟操盘摘要':''}</small>
        ${a.限制.map(s=>`<p class="r662-gap">${e(s)}</p>`).join('')}`;
      if(!t.exercise&&!t.summary&&a.限制.length)$('limits').open=true;
    }
    for(let i=$('items').childElementCount;i<t.items.length;i++)$('items').insertAdjacentHTML('beforeend',evidence(t.items[i],t));
    status(t);
  }
  let trader;
  function paperView(cloud){
    const live=ui.live(),c=live?(cloud||ui.state().cloudBadge50||{}):{},v=c.overview;
    if(confirmPaper&&(!live||c.status!=='running'||c.id!==confirmPaper))confirmPaper=null;
    const marker=JSON.stringify([live,c,trader?.model,trader?.ready,confirmPaper,ui.hideBalance()]);
    if(marker===paperStamp)return;
    paperStamp=marker;
    const el=$('virtual'),y=el.querySelector('.r662-scroll')?.scrollTop||0;
    const ready=trader?.ready&&trader.cloud;
    const progress=Math.max(0,Math.min(5,c.days||0));
    el.innerHTML=`<div class="r662-scroll">
      <div class="r662-line"><b>云端模型 · 虚拟账户</b><span class="r662-state">${e(c.label||'尚未开始')}</span></div>
      <div class="r662-overview">
        ${v?`<small>虚拟总资产（元）</small><strong>${mask(ui.fmt(v.equity))}</strong>
          <div class="r662-line"><span>收益 ${mask(ui.pct(v.rate))}</span><span>持仓 ${mask(v.size+' 只')}</span></div>`:
          '<small>默认虚拟本金（元）</small><strong>100,000.00</strong><span>沪深市场 · 5 个交易日</span>'}
        <div class="r662-days" aria-label="已结算 ${progress} 天">${Array.from({length:5},(_,i)=>`<i class="${i<progress?'filled':''}"></i>`).join('')}</div>
        <small>已结算 ${progress} / 5 日${v?.mark?' · '+e(v.mark):''}</small></div>
      ${c.issue||c.task?`<p class="r662-gap">${e(c.issue||c.task)}</p>`:''}
      ${v?.decision?`<p>最近判断　${e(v.decision)}<br>${v.orders?e(v.orders)+' 笔提议，成交以记录为准。':'本次未提出委托。'}</p>`:''}
      <p>模型自主选股和决定买卖时点，观潮核对行情、资金、交易规则和风险。可查看每次判断依据与期末复盘。</p>
      ${live?`<div class="r662-model"><div class="r662-line"><b>${ready?e(trader.providerName+' · '+trader.model):'独立设置操盘模型'}</b>${btn('trader','模型设置')}</div>
        ${trader?.provider==='chatgpt'&&ready?RadarUI.Plan662.badge():!ready?btn('useplan','使用 ChatGPT 订阅'):''}</div>`:
        '<p class="r662-gap">演示库可查看示例。开展实验请先在主窗口切换到联网行情。</p>'}
      <small>仅模拟，不连接券商。请在专页核对范围后单独授权，运行期间保持观潮开启和联网。</small>
    </div>${confirmPaper?`<div class="r662-stopnote">暂停将取消未成交指令，恢复需重新授权。已发出的请求仍可能计费。</div>
      <div class="r662-foot">${btn('cancelPaper','返回','btn')}${btn('confirmPaper','确认暂停本轮','btn')}</div>`:
      `<div class="r662-foot">${c.id&&c.status==='running'?btn('pausePaper','暂停操盘','btn'):btn('history','历史操盘')}
      ${btn('cloud',v?'查看判断与记录':live?'核对操盘方案':'查看模拟示例','primary')}</div>`}`;
    el.querySelector('.r662-scroll').scrollTop=y;
  }
  function pages(force=false){
    modes.hidden=blind;
    const chat=tab==='chat';
    root.classList.toggle('r662-active',!chat);
    for(const node of modes.children)node.setAttribute('aria-pressed',String(tab===node.dataset.r662));
    root.querySelector('[data-g51=pop]').hidden=!chat;
    body.hidden=chat;
    badge();
    if(chat||!visible)return;
    for(const key of ['editor','preview','task','virtual'])$(key).hidden=true;
    if(tab==='paper'){
      $('virtual').hidden=false;paperView();
    }else if(task){
      $('task').hidden=false;taskView(task,force);
    }else if(preview){
      $('preview').hidden=false;review();
    }else{
      $('editor').hidden=false;model();
    }
  }
  function update(t,force=false){
    if(task&&t&&task.id===t.id&&task.revision>t.revision)return;
    const was=task;
    task=t?.id?t:null;
    if(task)preview=null;
    if(!task){
      $('task').innerHTML='';
      delete $('task').dataset.key;
      unread=false;
    }else if(!active(task)&&active(was)&&(!visible||tab!=='research'))unread=true;
    if(!visible||tab!=='research'||blind)return badge();
    unread=false;
    pages(force);
  }
  function discard(){
    const p=preview;preview=null;
    $('preview').replaceChildren();
    if(p)op('discard',{ticket:p.ticket}).catch(()=>{});
  }
  function lock(value){
    pending=value;body.setAttribute('aria-busy',String(pending));
    for(const button of body.querySelectorAll('.r662-foot button'))button.disabled=pending;
    for(const el of $('editor').querySelectorAll('textarea,input,select,button'))el.disabled=pending;
  }
  async function refresh(){
    if(!visible||blind||tab==='chat')return;
    const n=++serial;
    try{
      if(tab==='paper'){
        if(!ui.live())return;
        const res=await ui.call('model29',{purpose:'cloud50'});
        if(n===serial&&!disposed){trader=res;paperView();}
        return;
      }
      const res=await op('state');
      if(n!==serial||disposed)return;
      settings=res.settings;
      if(preview?.settings&&preview.settings.revision!==settings.revision){
        discard();showError('模型设置已改变，请重新预览。');
      }
      update(res.task);
    }catch(err){if(!disposed&&n===serial)showError(err.message);}
  }
  function select(value,focus=false){
    tab=blind?'chat':value;
    if(tab==='research')unread=false;
    if(tab!=='paper')confirmPaper=null;
    serial++;showError('');pages();
    if(!pending)refresh();
    if(focus&&tab==='chat')root.querySelector('#s51ask').focus({preventScroll:true});
    if(focus&&tab==='research'&&!task&&!preview)$('question').focus({preventScroll:true});
  }
  function sync(open){
    const was=visible;
    visible=open;
    const privacyChanged=visible&&body.dataset.mask!==String(ui.hideBalance());
    if(privacyChanged)body.dataset.mask=String(ui.hideBalance());
    if(blind!==isolated()){
      blind=isolated();serial++;
      discard();resetInputs();tab='chat';confirmPaper=null;
      $('task').replaceChildren();delete $('task').dataset.key;
      $('virtual').replaceChildren();paperStamp='';showError('');pages();
    }
    if(was!==open||privacyChanged){
      if(!open){confirmPaper=null;return;}
      pages();
      if(!pending)refresh();
    }else if(open&&tab==='research'&&!task&&!preview&&!pending)model();
    else if(open&&tab==='paper')paperView();
  }
  function receive(msg){
    if(disposed)return;
    if(msg.agentChanged662)update(msg.agentChanged662);
    if(msg.agentProgress662){
      const {id,evidence,revision,...delta}=msg.agentProgress662;
      if(task?.id===id&&revision>task.revision){
        if(revision!==task.revision+1){if(visible)refresh();return;}
        if(evidence)task.items.push(evidence);
        Object.assign(task,delta,{revision});
        if(visible&&tab==='research'&&!blind)taskView(task);
        badge();
      }
    }
    if(!visible||blind)return;
    if(msg.cloudBadge50&&tab==='paper')paperView(msg.cloudBadge50);
    if(msg.planChanged662&&!pending&&!active(task)&&!preview)refresh();
  }
  function ask(text){
    $('question').value=text;
    $('question').focus();
    $('question').setSelectionRange(text.length,text.length);
  }
  async function action(button){
    const k=button.dataset.r662;
    if(disposed||blind||pending)return;
    if(['chat','research','paper'].includes(k))return select(k,true);
    showError('');
    if(k==='idea')return ask(presets[Number(button.dataset.idea)][1]);
    if(k==='prefill'){
      const code=context().quote?.code;
      if(code)ask(`请核对 ${code} 的行情、趋势和资金，分析值得关注的变化与风险。`);
      return;
    }
    if(k==='models'||k==='connect'||(k==='preview'&&!settings?.ready))
      return go('model29',(k==='connect'||(k==='preview'&&settings?.provider==='chatgpt'))?{provider:'chatgpt'}:{});
    if(k==='formula')return go('formula26');
    if(k==='trader'||k==='useplan')return go('model29',{from:'cloud50',provider:k==='useplan'?'chatgpt':''});
    if(k==='cloud')return go('cloud50');
    if(k==='history')return go('lab55');
    if(k==='edit'){discard();pages();$('question').focus();return;}
    if(k==='pausePaper'||k==='cancelPaper'){
      confirmPaper=k==='pausePaper'?ui.state().cloudBadge50?.id:null;
      paperView();return;
    }
    if(k==='review'){
      const el=$('save').querySelector('details');
      if(el){el.open=true;el.scrollIntoView({block:'start'});el.querySelector('summary').focus({preventScroll:true});}
      return;
    }
    if(k==='cite'){
      const el=$('ev'+button.dataset.ref);
      if(el){el.open=true;el.querySelector('summary').focus({preventScroll:true});el.scrollIntoView({block:'start'});}
      return;
    }
    if(k==='preview'&&!$('question').value.trim()){
      showError('请输入研究问题，或选择一个示例。');$('question').focus();return;
    }
    lock(true);
    const n=++serial;
    const current=()=>n===serial&&!disposed&&!blind;
    try{
      if(k==='confirmPaper'&&confirmPaper){
        await ui.call('pauseAccount60',{id:confirmPaper,source:'cloud',confirm:true});
        if(current()){confirmPaper=null;paperView();ui.toast('本轮模拟操盘已暂停');}
      }else if(k==='preview'||k==='exercise'){
        const fields=k==='exercise'?{exercise:true}:{question:$('question').value,steps:Number($('steps').value),
          fresh:ui.live()&&$('fresh').checked,...Object.fromEntries(personal.map(name=>[name,$(name).checked]))};
        const data=await op('preview',fields);
        if(!current()){op('discard',{ticket:data.preview.ticket}).catch(()=>{});return;}
        preview=data.preview;pages();
      }else{
        let data;
        if(k==='start'&&preview){
          data=await op('start',{ticket:preview.ticket,confirm:true});
          if(!current())return;
          preview=null;$('preview').replaceChildren();
          for(const name of ['fresh',...personal])$(name).checked=false;
          counts();
        }else if(k==='save'&&task){
          data=await op('saveDraft',{id:task.id,evidence:task.draftId,name:$('name').value,confirm:true});
        }else if(task&&['clear','pause','resume','stop'].includes(k)){
          data=await op(k,{id:task.id});
        }
        if(data&&current()){
          if(k==='clear')resetInputs();
          settings=data.settings;update(data.task);
        }
      }
    }catch(err){
      if(current()){
        if(k==='start'){discard();pages();}
        showError(err.message);
        if(['start','resume','preview','stop','pause','save'].includes(k))refresh();
      }
    }finally{
      if(!disposed)lock(false);
    }
  }
  root.addEventListener('click',ev=>{
    const button=ev.target.closest('[data-r662]');
    if(button)action(button).catch(err=>showError(err.message));
  });
  $('personal').addEventListener('change',counts);
  $('question').addEventListener('keydown',ev=>{
    if(!ev.isComposing&&ev.keyCode!==229&&ev.ctrlKey&&ev.key==='Enter'){
      ev.preventDefault();root.querySelector('[data-r662=preview]').click();
    }
  });
  modes.hidden=blind;
  pages();
  return {receive,sync,research:()=>select('research',true),opened(forceChat){
    if(forceChat||blind)select('chat',true);
    else if(unread)select('research');
    else if(tab==='chat')root.querySelector('#s51ask').focus({preventScroll:true});
  },dispose(){disposed=true;serial++;}};
};
