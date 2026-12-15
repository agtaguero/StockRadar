/* Keep typed credentials only in the password control until the user saves. */
(() => {
  'use strict';
  const ui=()=>window.RadarUI, $=id=>document.getElementById('m29-'+id), esc=x=>ui().esc(x);
  const icon=k=>ui().icon(k,16), tag=(x,c)=>ui().tag(x,c);
  const button=(k,title,cls='btn',off=false)=>
    `<button type="button" data-m29="${k}" class="${cls}" ${off?'disabled':''}>${title}</button>`;
  let state;
  window.resetModel29=()=>{
    if($('key'))$('key').value='';
    state={data:null,form:null,busy:false,saving:false,dirty:false,note:'',error:'',preview:null};
  };
  window.resetModel29();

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
      <label>密钥来源<select id="m29-auth" ${s.busy?'disabled':''}>
        <option value="memory" ${inputKey?'selected':''}>本次会话</option>
        <option value="env" ${env?'selected':''}>环境变量</option>
        ${p.id==='compatible'?`<option value="none" ${f.auth==='none'?'selected':''}>免密 · 仅本机</option>`:''}
      </select></label>
      ${inputKey?`<label>API 密钥<input type="password" id="m29-key" autocomplete="new-password" spellcheck="false" maxlength="1024" ${s.busy?'disabled':''}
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
    const disabled=s.busy||s.saving;
    return `<section class="panel m29-settings">
      <div class="m29-head"><h2>${icon('settings')} 模型服务</h2>${tag(local?'仅本机':'需授权',local?'good':'wait')}</div>
      <div class="m29-choices" role="group" aria-label="模型服务">
        ${providers.map(item=>`<button type="button" data-m29="provider" data-id="${item.id}"
          aria-pressed="${p.id===item.id}" ${disabled?'disabled':''}>${esc(item.name)}</button>`).join('')}
      </div>
      <label>模型名称<input id="m29-model" maxlength="128" autocomplete="off" spellcheck="false" ${disabled?'disabled':''}
        value="${esc(f.model)}" placeholder="请填服务提供的模型 ID"></label>
      ${p.id==='openai'?`<div class="m29-model-list" aria-label="常用模型">
        ${s.data.suggestions.map(id=>`<button type="button" data-suggest29="${esc(id)}" aria-pressed="${id===f.model}" ${disabled?'disabled':''}>${esc(id)}</button>`).join('')}
      </div>`:''}
      ${local?'<small>在终端运行 <b>ollama list</b>，填写已安装的完整名称与标签。只使用可核实本机权重的文本模型。</small>':
        '<small>请核对账号可用的模型 ID。服务须支持 Chat Completions 非流式文本对话。</small>'}
      ${custom?`<label>API 地址<input id="m29-endpoint" spellcheck="false" autocomplete="off" maxlength="320" ${disabled?'disabled':''}
          placeholder="https://api.example.com/v1" value="${esc(f.endpoint)}"></label>
          <small>可填基础地址或完整对话地址。禁止附加密钥。仅回环地址支持 HTTP。</small>`:
        `<div>对话地址<code>${esc(f.endpoint)}</code></div>`}
      ${credentials(s,p)}
      <label class="m29-check"><input id="m29-enabled" type="checkbox" ${f.enabled?'checked':''} ${disabled?'disabled':''}>
        ${local?'启用本机 Ollama':'我信任此地址，允许在本次会话内逐次确认或为云端操盘单独授权'}</label>
      <div class="m29-actions">${button('save',icon('save')+'保存设置','primary',disabled)}
        ${button('reload','撤销修改','link',disabled||!s.dirty)}
        ${s.data.enabled&&s.data.cloud?button('clear','关闭授权并清除会话密钥','link',s.saving):''}</div>
      <small id="m29-dirty">${s.dirty?'有未保存的修改。保存后方可测试。':'保存设置不会连接模型。'}</small>
    </section>`;
  }
  function checkPanel(s){
    const test=s.preview,d=test||s.data;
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
        <small>${test.cloud?'密钥仅用于请求认证。服务方可能记录请求或收取费用。':'将先核验本机模型列表与权重信息。'}本次确认 2 分钟内有效。</small>
        <div class="m29-actions">${button('confirm','确认发送测试','primary')}${button('cancel','取消')}</div>`:
       `<small>${d.reason?esc(d.reason)+'。':'仅发送固定测试消息，不包含行情、持仓或历史对话。'}</small>
        ${s.busy?button('stop','停止测试','btn'):button('preview',icon('eye')+'预览连接测试','btn',!d.ready||s.dirty||s.saving)}`}
      <div role="status" id="m29-status" class="${s.error?'gold':'blue'}">${esc(s.error||s.note)}</div>
      ${s.fromCloud&&d.ready&&d.cloud&&!s.busy&&!test?button('back','返回操盘页核对方案','primary'):''}
    </section>`;
  }
  function markup(){
    const s=state;
    if(!s.data)return `<div class="empty">${esc(s.error||'正在读取模型设置…')}${s.error?button('reload','重试'):''}</div>`;
    return `<div class="m29-head">${button('back',icon('undo')+(s.fromCloud?'返回云端 AI 操盘':'返回 AI 投研助手'),'link')}
       <small>当前生效 · ${s.data.enabled?esc(s.data.providerName):'未启用模型'}</small></div>
      <div class="m29-columns">${editor(s)}
       <div class="m29-side"><div id="m29-check">${checkPanel(s)}</div>
        <section class="panel m29-policy"><h2>${icon('tools')} 隐私与使用</h2>
         <p>${s.fromCloud?'云端 AI 操盘需要配置有密钥的云服务，例如 OpenAI。启用后先保存，再返回操盘页试用示例或核对授权。':'优先使用本机 Ollama。云端和其他兼容服务需要单独授权。'}重启或切换行情库后授权失效。</p>
         <p>测试与投研生成逐次确认。云端 AI 操盘还需在实验页单独授权，之后按本轮上限自动请求。更改设置会暂停运行中的云端实验。</p>
         <p>密钥不会写入数据库。可使用专用环境变量，关闭授权不会修改系统环境。</p>
        </section></div></div>`;
  }
  function draw(){
    if($('root'))$('root').innerHTML=markup();
  }
  function dirty(s){
    s.dirty=true;s.preview=null;s.error=s.note='';
    $('dirty').textContent='有未保存的修改。保存后方可测试。';
    document.querySelector('#m29-root [data-m29=reload]').disabled=false;
    $('check').innerHTML=checkPanel(s);
  }
  async function load(s){
    try{
      const d=await ui().call('model29');
      if(s===state)sync(s,d);
    }catch(e){s.error=e.message;}
    if(s===state)draw();
  }

  window.model29Page=()=>`<div id="m29-root">${markup()}</div>`;
  window.enterModel29=(x={})=>{window.resetModel29();state.fromCloud=x.from==='cloud50';draw();load(state);};
  window.receiveModel29=msg=>{
    if(!msg.modelTestResult29)return;
    const r=msg.modelTestResult29;
    Object.assign(state,{busy:false,note:r.note||'',error:r.error||''});draw();
  };

  document.addEventListener('input',e=>{
    const el=e.target,s=state;
    if(!el.closest('#m29-root')||!s.form)return;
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
  document.addEventListener('click',async e=>{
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
    if(k==='back')return ui().navigate(s.fromCloud?'cloud50':'ai29');
    if(s.saving||(k==='provider'&&btn.dataset.id===s.form.provider))return;
    s.error=s.note='';
    try{
      if(k==='reload')return window.enterModel29({from:s.fromCloud?'cloud50':''});
      if(k==='provider'){
        const p=s.data.providers.find(item=>item.id===btn.dataset.id);
        s.form=preset(p);
        s.preview=null;s.dirty=true;
      }else if(k==='save'||k==='clear'){
        const f=s.form, key=$('key');
        const payload=k==='clear'?{}:{...f,model:f.model.trim(),endpoint:f.endpoint.trim(),
          cloud:f.provider!=='ollama'&&f.enabled,key:key?.value||''};
        if(key)key.value='';
        s.saving=true;draw();
        const d=await ui().call(k==='clear'?'clearModelKey29':'saveModel29',payload);
        sync(s,d);
        s.note=k==='clear'?'授权已关闭，会话密钥已清除。':'设置已保存，尚未连接服务。';
      }else if(k==='preview'){
        const preview=await ui().call('previewModelTest29');
        if(!s.dirty&&s===state)s.preview=preview;
      }else if(k==='confirm'&&s.preview&&!s.busy){
        const ticket=s.preview.ticket;
        s.preview=null;s.busy=true;s.note='正在连接，首次加载本机模型可能需要一些时间。';draw();
        await ui().call('testModel29',{ticket,confirm:true});
      }else if(k==='cancel'||k==='stop'){
        s.preview=null;s.note=s.busy?'正在停止…':'已取消，未发送。';
        await ui().call('stopModelTest29');
      }
    }catch(e){s.error=e.message;if(k==='confirm')s.busy=false;}
    finally{s.saving=false;if(s===state)draw();}
  });
})();
