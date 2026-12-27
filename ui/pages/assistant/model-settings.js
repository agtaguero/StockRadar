/* Keep typed credentials only in the password control until the user saves. */
(() => {
  'use strict';
  const ui=()=>RadarUI, $=id=>document.getElementById('m29-'+id), esc=x=>ui().esc(x);
  const icon=k=>ui().icon(k,16), tag=(x,c)=>ui().tag(x,c);
  const button=(k,title,cls='btn',off=false)=>
    `<button type="button" data-m29="${k}" class="${cls}" ${off?'disabled':''}>${title}</button>`;
  const request=(s,op,x={})=>ui().call(op,s.fromCloud?{...x,purpose:'cloud50'}:x);
  let state;
  const resetPage=()=>{
    if($('key'))$('key').value='';
    state={data:null,form:null,busy:false,saving:false,dirty:false,note:'',error:'',preview:null};
  };
  resetPage();

  function sync(s,data){
    const {enabled,provider,model,endpoint,auth}=data;
    Object.assign(s,{data,form:{enabled,provider,model,endpoint,auth},dirty:false,busy:data.busy,preview:null});
  }
  function credentials(s,p){
    const f=s.form;
    if(p.id==='ollama')return '';
    const inputKey=f.auth==='memory', env=f.auth==='env';
    const saved=s.data.hasKey&&s.data.auth==='memory'&&p.id===s.data.provider&&s.data.endpoint===f.endpoint;
    return `<div class="m29-credentials">
      <label>密钥来源<select id="m29-auth" ${s.busy||s.saving?'disabled':''}>
        <option value="memory" ${inputKey?'selected':''}>本次会话</option>
        <option value="env" ${env?'selected':''}>环境变量</option>
        ${p.id==='compatible'&&!s.fromCloud?`<option value="none" ${f.auth==='none'?'selected':''}>免密 · 仅本机</option>`:''}
      </select></label>
      ${inputKey?`<label>API 密钥<input type="password" id="m29-key" autocomplete="new-password" spellcheck="false" maxlength="1024" ${s.busy||s.saving?'disabled':''}
           placeholder="${saved?'已设置 · 留空保持，修改地址须重新输入':'仅留在内存中，关闭软件即失效'}"></label>`:
        env?`<div>启动软件前设置变量<code>${esc(p.env)}</code></div>`:
        '<small>仅适用于受信任的本机服务。请核对服务是否会将消息转发到外部。</small>'}
      </div>`;
  }
  function preset(p){
    return {provider:p.id,model:p.model,endpoint:p.endpoint,auth:p.id==='ollama'?'none':'memory',enabled:false};
  }
  function editor(s){
    const f=s.form, providers=s.data.providers, p=providers.find(item=>item.id===f.provider);
    const local=p.id==='ollama', custom=p.id==='compatible';
    const plan=p.id==='chatgpt',disabled=s.busy||s.saving;
    const offline=plan&&(!s.plan?.allowed||s.plan.problem||s.plan.busy||!f.model);
    return `<section class="panel m29-settings">
      <div class="m29-head"><h2>${icon('settings')} ${s.fromCloud?'操盘专用模型':'投研模型'}</h2>${tag(local?'仅本机':s.fromCloud?'实验另行授权':'按任务确认',local?'good':'wait')}</div>
      <div class="m29-choices" role="group" aria-label="模型服务">
        ${providers.map(item=>`<button type="button" data-m29="provider" data-id="${item.id}"
          aria-pressed="${p.id===item.id}" ${disabled?'disabled':''}>${esc(item.id==='openai'?'OpenAI API':item.name)}</button>`).join('')}
      </div>
      ${plan?RadarUI.Plan662.panel(s):`<label>模型名称<input id="m29-model" maxlength="128" autocomplete="off" spellcheck="false" ${disabled?'disabled':''}
        value="${esc(f.model)}" placeholder="请填服务提供的模型 ID"></label>
      ${p.id==='openai'?`<div class="m29-model-list" aria-label="常用模型">
        ${s.data.suggestions.map(id=>`<button type="button" data-suggest29="${esc(id)}" aria-pressed="${id===f.model}" ${disabled?'disabled':''}>${esc(id)}</button>`).join('')}
      </div>`:''}
      ${local?'<small>在终端运行 <b>ollama list</b>，填写已安装的完整名称与标签。只使用可核实本机权重的文本模型。</small>':
        '<small>请核对账号可用的模型 ID。服务须支持 Chat Completions 非流式文本对话。</small>'}
      ${custom?`<label>API 地址<input id="m29-endpoint" spellcheck="false" autocomplete="off" maxlength="320" ${disabled?'disabled':''}
          placeholder="https://api.example.com/v1" value="${esc(f.endpoint)}"></label>
          <small>${s.fromCloud?'只可使用带密钥的云端 HTTPS 服务。':'可填基础地址或完整对话地址。仅回环地址支持 HTTP。'}地址中禁止附加密钥。</small>`:
        `<div>对话地址<code>${esc(f.endpoint)}</code></div>`}
      ${credentials(s,p)}`}
      ${offline?'':`<label class="m29-check"><input id="m29-enabled" type="checkbox" ${f.enabled?'checked':''} ${disabled?'disabled':''}>
        ${local?'启用本机 Ollama':s.fromCloud?'本次会话启用操盘模型。测试、示例和五日实验需另行确认':'本次会话启用投研模型，发送前确认单次请求或研究任务'}</label>
      <div class="m29-actions">${button('save',icon('save')+'保存设置','primary',disabled)}
        ${button('reload','撤销修改','link',disabled||!s.dirty)}
        ${s.data.enabled&&s.data.cloud?button('clear',s.data.provider==='chatgpt'?'停用当前用途':s.fromCloud?'关闭操盘模型并清除密钥':'关闭投研模型并清除密钥','link',s.saving):''}</div>
      <small id="m29-dirty">${s.dirty?'有未保存的修改。保存后方可测试。':'保存设置不会连接模型。'}</small>`}
    </section>`;
  }
  function checkPanel(s){
    const test=s.preview,d=test||s.data;
    if(s.form.provider==='chatgpt'&&(!s.plan?.allowed||s.plan.problem||s.plan.busy||!s.form.model)){
      return `<section class="panel m29-test"><h2>${icon('activity')} 连接测试</h2>
        <small>${s.plan?.problem?'请先处理账号提示，再测试所选模型。':'登录后选择模型，勾选启用并保存，再发送一条不含个人资料的测试消息。'}</small>
        <div role="status" id="m29-status" class="gold">${esc(s.error||'')}</div></section>`;
    }
    if(s.dirty&&!s.busy){
      const p=s.data.providers.find(item=>item.id===s.form.provider);
      return `<section class="panel m29-test">
        <div class="m29-head"><h2>${icon('activity')} 连接测试</h2>${tag('待保存','wait')}</div>
        <div class="m29-service"><b>${esc(p.name)}</b><span>${esc(s.form.model.trim()||'模型名称待填')}</span></div>
        <small>${p.id==='openai'?'请使用 OpenAI API 账户可用的模型，调用按 API 计费。':''}保存后才可测试，保存设置不会发出模型请求。</small>
        <div role="status" id="m29-status" class="gold">${esc(s.error||s.note)}</div>
      </section>`;
    }
    return `<section class="panel m29-test">
      <div class="m29-head"><h2>${icon('activity')} ${test?'核对测试内容':'连接测试'}</h2>
         ${tag(s.busy?'测试中':d.ready?'已配置':d.enabled?'待配置':'已关闭',d.ready?'good':'wait')}</div>
      <div class="m29-service"><b>${esc(d.providerName)}</b><span>${esc(d.model)}</span></div>
      ${test?`<div>发送至<code>${esc(test.endpoint)}</code></div>
        <div>系统消息<p>${esc(test.system)}</p></div><div>用户消息<p>${esc(test.user)}</p></div>
        <small>${test.provider==='chatgpt'?'本次测试使用 ChatGPT 套餐或余额。':test.cloud?'密钥仅用于请求认证。服务方可能记录请求或收取费用。':'将先核验本机模型列表与权重信息。'}本次确认 2 分钟内有效。</small>
        <div class="m29-actions">${button('confirm','确认发送测试','primary')}${button('cancel','取消')}</div>`:
       `<small>${d.reason?esc(d.reason)+'。':'仅发送固定测试消息，不包含行情、持仓或历史对话。'}</small>
        ${s.busy?button('stop','停止测试','btn'):button('preview',icon('eye')+'预览连接测试','btn',!d.ready||s.dirty||s.saving)}`}
      <div role="status" id="m29-status" class="${s.error?'gold':'blue'}">${esc(s.error||s.note)}</div>
      ${s.fromCloud&&d.ready&&d.cloud&&!s.busy&&!test?button('back','返回操盘页核对方案','primary'):''}
      ${!s.fromCloud&&!s.fromLab&&d.ready&&!s.busy&&!test&&!s.dirty?button('research','打开自主研究','link'):''}
    </section>`;
  }
  function markup(){
    const s=state;
    if(!s.data)return `<div class="empty">${esc(s.error||'正在读取模型设置…')}${s.error?button('reload','重试'):''}</div>`;
    return `<div class="m29-head">${button('back',icon('undo')+(s.fromLab?'返回历史实验':s.fromCloud?'返回云端 AI 操盘':'返回 AI 投研助手'),'link')}
       <small>${s.fromCloud?'云端操盘':'AI 投研'} · ${s.data.enabled?esc(s.data.providerName):'未启用模型'}</small></div>
      <div class="m29-columns">${editor(s)}
       <div class="m29-side"><div id="m29-check">${checkPanel(s)}</div>
        <section class="panel m29-policy"><h2>${icon('tools')} 隐私与使用</h2>
         ${s.form.provider==='chatgpt'?`<p>在系统浏览器授权，观潮连接 OpenAI 官方服务。无需打开 Codex 桌面版。能否使用取决于你的账号、工作区和地区。</p>
         <p>${s.fromCloud?'设置仅用于虚拟账户。返回操盘页后，仍要单独核对五日授权。':s.fromLab?'登录后可直接返回历史实验，单独配置各席位。无需在此启用投研。':'AI 投研、历史实验与模拟操盘分别授权。'}同一时间只发送一个请求，每分钟合计最多 6 次。</p>
         <p>退出、锁定或切换行情库后需重新登录。断开或切换账号会停用此订阅的所有用途。</p>`:`<p>${s.fromCloud?'仅用于云端 AI 操盘。填入密钥，勾选启用并保存。返回操盘页后，可先用示例验证格式，再核对五日授权。':'用于 AI 投研、自然语言选股等手工请求。可使用本机 Ollama。每次请求或多步研究任务由你预览后确认。'}</p>
         <p>${s.fromCloud?'此处修改或关闭模型会暂停运行中的实验。不会更改投研模型。':'投研与云端操盘分开设置。这里的修改不会暂停操盘实验。'}两者共用请求限制，同一时间只能发送一次，每分钟合计最多 6 次。</p>
         <p>会话密钥不写入数据库。锁定、切换行情库或退出后需重新授权云端服务。关闭授权不会修改环境变量。</p>`}
        </section></div></div>`;
  }
  function draw(){
    if(!$('root'))return;
    $('root').dataset.purpose=state.fromCloud?'cloud50':'ai29';
    $('root').innerHTML=markup();
  }
  function dirty(s){
    s.dirty=true;s.preview=null;s.error=s.note='';
    $('dirty').textContent='有未保存的修改。保存后方可测试。';
    document.querySelector('#m29-root [data-m29=reload]').disabled=false;
    $('check').innerHTML=checkPanel(s);
  }
  async function load(s){
    try{
      const d=await request(s,'model29');
      if(s!==state)return;
      sync(s,d);
      if(s.preferPlan&&s.form.provider!=='chatgpt'){
        s.form=preset(d.providers.find(item=>item.id==='chatgpt'));s.dirty=true;
      }
      if(s.form.provider==='chatgpt')RadarUI.Plan662.sync(s,await RadarUI.Plan662.read());
    }catch(e){s.error=e.message;}
    if(s===state)draw();
  }

  function paint(){
    // Quotes and watchlist changes can redraw the shell while the user types.
    // Keep the editor itself mounted. Never copy its password field into state.
    if($('root'))return;
    document.getElementById('main').innerHTML='<div class="stack"><div id="m29-root"></div></div>';
    draw();
  }
  function openPage(x={}){
    resetPage();
    state.fromCloud=x.from==='cloud50';
    state.preferPlan=x.provider==='chatgpt';
    state.fromLab=['arena56','lab55'].includes(x.from)?x.from:'';
    draw();
    load(state);
  }
  const originOf=s=>({
    from:s.fromLab||(s.fromCloud?'cloud50':''),
    provider:s.preferPlan?'chatgpt':undefined
  });
  const onMessage=msg=>{
    if(msg.modelReset50){
      const origin=state.reopen||originOf(state);
      if($('root'))openPage(origin);
      else{
        // The editor is detached during a library switch. If it returns after a
        // session reset, reload its purpose and clear the revoked form first.
        resetPage();
        if(ui().here()==='model29')state.reopen=origin;
      }
      return;
    }
    if(msg.planWelcome662)RadarUI.Plan662.welcome();
    if(msg.planChanged662&&state.form?.provider==='chatgpt'){
      RadarUI.Plan662.sync(state,msg.planChanged662);draw();
    }
    const r=state.fromCloud?msg.paperModelTestResult50:msg.modelTestResult29;
    if(!r)return;
    Object.assign(state,{busy:false,note:r.note||'',error:r.error||''});draw();
  };

  RadarUI.events.onPage('model29', 'input',e=>{
    const el=e.target,s=state;
    if(!el.closest('#m29-root')||!s.form)return;
    if(el===$('account')){s.account=el.value;return;}
    if(el===$('network-proxy')){
      s.planProxy=el.checked;s.networkOpen=true;s.switching=!!s.plan?.active;
      s.networkError='';$('network-note')?.remove();
      $('network-name').textContent=el.checked?'系统代理':'默认直连';
      return;
    }
    if(el===$('model')){
      s.form.model=el.value;
      for(const b of document.querySelectorAll('#m29-root [data-suggest29]'))b.setAttribute('aria-pressed',b.dataset.suggest29===el.value.trim());
    }
    else if(el===$('endpoint')){
      if($('key'))$('key').value='';
      s.form.endpoint=el.value;s.form.enabled=false;$('enabled').checked=false;
    }else if(el===$('enabled'))s.form.enabled=el.checked;
    else if(el===$('auth')){s.form.auth=el.value;s.dirty=true;s.preview=null;s.note=s.error='';return draw();}
    else if(el!==$('key'))return;
    dirty(s);
  });
  RadarUI.events.onPage('model29', 'click',async e=>{
    const suggested=e.target.closest('#m29-root [data-suggest29]');
    if(suggested&&state?.form?.provider==='openai'&&!state.busy&&!state.saving){
      const el=$('model');
      el.value=suggested.dataset.suggest29;
      el.dispatchEvent(new Event('input',{bubbles:true}));
      return;
    }
    const btn=e.target.closest('#m29-root [data-m29]');
    if(!btn)return;
    const s=state,k=btn.dataset.m29;
    if(k==='research')return RadarUI.Guide51.research();
    if(k==='back')return ui().navigate(s.fromLab||(s.fromCloud?'cloud50':'ai29'),s.fromLab?{kind:'cloud',plan:true}:{});
    if(s.saving||(k==='provider'&&btn.dataset.id===s.form.provider))return;
    s.error=s.note='';
    if(k==='save'&&$('key')?.value&&!s.form.enabled){
      const tip='密钥尚未使用。请先勾选启用，或清空密钥后只保存模型名称。';
      $('dirty').textContent=tip;
      $('enabled').focus();
      return;
    }
    try{
      if(k==='reload')return openPage({from:s.fromLab||(s.fromCloud?'cloud50':'')});
      if(k.startsWith('plan-')){
        s.saving=true;
        return await RadarUI.Plan662.handle(s,k.slice(5));
      }
      if(k==='provider'){
        const p=s.data.providers.find(item=>item.id===btn.dataset.id);
        s.form=preset(p);
        s.planProxy=undefined;s.networkOpen=s.switching=false;s.networkError='';
        s.preview=null;s.dirty=true;
        if(p.id==='chatgpt'){s.saving=true;s.plan=null;draw();RadarUI.Plan662.sync(s,await RadarUI.Plan662.read());}
      }else if(k==='save'||k==='clear'){
        const f=s.form, key=$('key');
        const payload=k==='clear'?{}:{...f,model:f.model.trim(),endpoint:f.endpoint.trim(),
          cloud:f.provider!=='ollama'&&f.enabled,key:key?.value||''};
        if(f.provider==='chatgpt'&&k==='save')payload.session=s.plan?.session;
        if(key)key.value='';
        s.saving=true;draw();
        const d=await request(s,k==='clear'?'clearModelKey29':'saveModel29',payload);
        sync(s,d);
        s.note=f.provider==='chatgpt'?(k==='clear'?'已停用本用途，账号仍保持登录。':'设置已保存，未请求模型。'):k==='clear'?'授权已关闭，会话密钥已清除。':'设置已保存，尚未连接服务。';
      }else if(k==='preview'){
        s.saving=true;s.note='正在准备测试预览…';draw();
        const preview=await request(s,'previewModelTest29');
        if(!s.dirty&&s===state){s.preview=preview;s.note='';}
      }else if(k==='confirm'&&s.preview&&!s.busy){
        const ticket=s.preview.ticket;
        s.preview=null;s.busy=true;s.note='正在连接，首次加载本机模型可能需要一些时间。';draw();
        await request(s,'testModel29',{ticket,confirm:true});
      }else if(k==='cancel'||k==='stop'){
        s.saving=true;s.preview=null;s.note=s.busy?'正在停止…':'已取消，未发送。';draw();
        await request(s,'stopModelTest29');
      }
    }catch(e){s.error=e.message;if(k==='confirm')s.busy=false;}
    finally{s.saving=false;if(s===state)draw();}
  });

  RadarUI.Studio.register('model29', {
    paint, enter: openPage, leave: resetPage, receive: onMessage, reset: resetPage,
    switchFailed(){if(state.reopen)openPage(state.reopen);}
  });
})();
