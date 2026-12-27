/* The page sees account aliases, model choices and an ephemeral UI revision only. */
(() => {
  'use strict';
  const ui=()=>window.RadarUI, esc=v=>ui().esc(v), call=x=>ui().call('account662',x);
  const format=n=>Number(n||0).toLocaleString('zh-CN');
  const usage=(cls='link')=>`<button type="button" class="${cls}" data-plan-usage>管理用量</button>`;
  const badge=()=>`<span class="plan662-badge">使用 ChatGPT 套餐 ${usage()}</span>`;
  const action=(k,t,cls='btn',off=false)=>`<button type="button" class="${cls}" data-m29="plan-${k}" ${off?'disabled':''}>${t}</button>`;
  const active=p=>p?.accounts?.find(item=>item.id===p.active);
  const login=()=>action('login','Continue with ChatGPT','plan662-login');
  function panel(s){
    const p=s.plan;
    if(!p)return `<div class="plan662-box" role="status">${s.error?esc(s.error)+action('reload','重新读取'):'正在读取本机登记…'}</div>`;
    const list=p.accounts||[],current=active(p),u=p.usage;
    const system=s.planProxy??!!p.systemProxy;
    const network=`<details id="m29-network" class="plan662-switch" ${s.networkOpen?'open':''}>
      <summary>连接选项 · <span id="m29-network-name">${system?'系统代理':'默认直连'}</span></summary>
      <label class="m29-check"><input type="checkbox" id="m29-network-proxy" ${system?'checked':''}>本次登录使用系统 HTTPS 代理</label>
      <small>仅选择可信网络。支持无需密码的 HTTP CONNECT 代理，保留证书验证。切换线路需重新登录。</small>
      <div class="m29-actions">${action('check','检查登录网络','link')}<small>只读取 OpenAI 公开身份公钥，不登录，不消耗模型额度。</small></div>
    </details>`;
    const selected=s.account??current?.id??list[0]?.id??'';
    const choose=list.length?`<label>本机登记<select id="m29-account" ${p.busy?'disabled':''}>
      ${list.map(a=>`<option value="${esc(a.id)}" ${selected===a.id?'selected':''}>${esc(a.label)}${current?.id===a.id?' · 当前':''}</option>`).join('')}
      <option value="" ${selected?'':'selected'}>添加账号或工作区</option>
    </select></label>`:'';
    const status=`<div class="m29-head"><b>${current?esc(current.label):'使用 ChatGPT 订阅'}</b>
      ${current?(p.allowed&&!p.problem?badge():usage(p.blocked?'primary':'link')):ui().tag('预览','wait')}</div>`;
    const tip=`<small>在系统浏览器登录并确认套餐权限。用量与其他应用共享，可能使用账号余额。此处不会启用 API 计费。</small>`;
    const activity=u?`<small>本次会话已收到 ${format(u.reports)} 份用量回报${u.reports?' · 共 '+format(u.inputTokens+u.outputTokens)+' token':''}。${u.calls>u.reports?'未报告部分不计入。':''}实际额度以 ChatGPT 为准。</small>`:'';
    let body='';
    if(p.busy){
      const text=({planCheck662:'正在检查 OpenAI 登录网络…',planLogin662:'请在浏览器完成授权，随后返回观潮。',planLogout662:'正在撤销本次登录…',planModels662:'正在核对当前账号可用的模型…'})[p.busy];
      body=`<div class="m29-actions" role="status">${text}${p.busy==='planLogout662'?'':action('cancel','取消')}</div>`;
    }else if(!current){
      body=tip+choose+network+`<div class="m29-actions">${login()}<small>无需填写 API 密钥</small></div>`;
    }else{
      const controls=p.allowed?action('refresh',p.blocked?'已核对，重新检查':'刷新目录','link'):action('consent','授权使用套餐','primary');
      const change=`<details class="plan662-switch" ${s.switching?'open':''}><summary>切换或重新登录</summary>
        ${tip}${choose}${network}<small>切换成功会停用本应用内所有使用旧订阅的授权。请单独重新启用。</small>${login()}</details>`;
      body=`${activity}${p.systemProxy?'<small>本次连接使用系统 HTTPS 代理。</small>':''}<div class="m29-actions">${controls}${action('logout','断开连接','link')}</div>${change}`;
    }
    const diagnostic=p.diagnostic?`<small>${esc(p.diagnostic)}</small>`:'';
    const problem=p.problem?`<div class="gold" role="alert">${esc(p.problem)}</div>`:'';
    const notice=s.networkError?`<small class="gold" role="alert" id="m29-network-note">${esc(s.networkError)}</small>`:
      !p.busy&&p.note?`<small role="status" id="m29-network-note">${esc(p.note)}</small>`:'';
    const picker=p.models?.length?`<label>可用模型<select id="m29-model" ${s.busy||s.saving||p.busy?'disabled':''}>
      ${p.models.map(m=>`<option value="${esc(m.id)}" ${s.form.model===m.id?'selected':''}>${esc(m.label)}${m.label!==m.id?' · '+esc(m.id):''}</option>`).join('')}
      </select></label>`:'';
    return `<div class="plan662-box">${status}${problem}${body}${notice}${diagnostic}</div>${picker}`;
  }
  function sync(s,p){
    if(!s.form||s.form.provider!=='chatgpt')return;
    if(s.plan&&s.plan.session!==p.session){
      s.form.enabled=false;s.dirty=true;s.preview=null;s.switching=false;s.account=undefined;
      s.networkOpen=false;s.planProxy=undefined;
      if(s.data.provider==='chatgpt'){s.data.enabled=false;s.data.ready=false;s.data.reason='请重新启用模型';}
    }
    s.plan=p;
    if(!p.models?.some(m=>m.id===s.form.model)){
      s.form.model=p.models?.[0]?.id||'';
      s.form.enabled=false;
      if(s.form.model!==s.data.model){s.preview=null;s.dirty=true;}
    }
    if(p.problem&&s.data.provider==='chatgpt'){
      s.data.ready=false;s.data.reason=p.problem;s.preview=null;
    }else if(p.allowed&&s.data.provider==='chatgpt'&&s.data.enabled&&!s.dirty){
      s.data.ready=true;s.data.reason='';
    }
  }
  function dialog(title,body,buttons){
    const d=document.createElement('dialog');
    d.className='plan662-dialog';
    d.setAttribute('aria-label',title);
    d.innerHTML=`<h2>${title}</h2><p>${body}</p><div class="m29-actions">${buttons}</div>`;
    d.addEventListener('keydown',e=>e.stopPropagation());
    d.addEventListener('close',()=>d.remove(),{once:true});
    document.body.appendChild(d);
    d.showModal();
    return d;
  }
  function welcome(){
    const d=dialog('已连接 ChatGPT 套餐','你在观潮里授权的模型请求将使用 ChatGPT 套餐或账号余额。可以在 ChatGPT 设置里调整用量和访问权限。研究、历史实验与模拟操盘分别启用。',
      usage()+ '<button class="primary" type="button" autofocus>知道了</button>');
    d.querySelector('.primary').onclick=()=>d.close();
  }
  async function handle(s,k){
    s.networkError='';
    if(k==='logout'){
      const yes=await new Promise(resolve=>{
        const d=dialog('断开 ChatGPT 连接','使用此账号的研究、历史实验和模拟操盘将停止请求。已保存的数据和本机账号登记会保留。',
          '<button type="button" class="btn" autofocus>取消</button><button type="button" class="danger">确认断开</button>');
        d.querySelector('.btn').onclick=()=>d.close();
        d.querySelector('.danger').onclick=()=>d.close('yes');
        d.addEventListener('close',()=>resolve(d.returnValue==='yes'),{once:true});
      });
      if(!yes)return;
    }
    const select=document.getElementById('m29-account');
    const id=k==='consent'?s.plan.active:select?.value||'';
    const systemProxy=k==='consent'?!!s.plan.systemProxy:!!document.getElementById('m29-network-proxy')?.checked;
    if(k==='check'||k==='login'){
      s.planProxy=systemProxy;
      s.networkOpen=!!document.getElementById('m29-network')?.open;
      s.switching=!!s.plan.active;
    }
    try{
      const state=await call({action:k==='consent'?'login':k==='reload'?'state':k,confirm:true,session:s.plan?.session,id,consent:k==='consent',systemProxy});
      sync(s,state);
    }catch(error){
      if(k!=='check'&&k!=='login'&&k!=='consent')throw error;
      s.networkError=error.message;
    }
  }
  document.addEventListener('click',e=>{
    if(e.target.closest('[data-plan-usage]')){
      e.preventDefault();
      call({action:'usage'}).catch(err=>ui().toast(err.message));
    }
  });
  window.Plan662={badge,usage,panel,sync,welcome,handle,read:()=>call({action:'state'})};
})();
