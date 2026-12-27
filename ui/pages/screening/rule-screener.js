/* Keep the draft separate from the last screen. Comparisons are evaluated by the engine. */
(() => {
  'use strict';
  const ui=()=>RadarUI, $=id=>document.getElementById(id), root=()=>$('rules21View');
  const esc=t=>ui().esc(t), fmt=(v,n=2)=>ui().fmt(v,n), icon=(k,n=16)=>ui().icon(k,n);
  const option=(value,label,current)=>`<option value="${esc(value)}" ${current===value?'selected':''}>${esc(label)}</option>`;
  const action=(key,text,cls='link',value='',extra='')=>
    `<button type="button" data-r21="${key}" data-val="${esc(value)}" class="${cls}" ${extra}>${text}</button>`;
  const segment=(key,entries,current)=>`<div class="seg">${entries.map(([v,label])=>
    action(key,label,current===v?'on':'',v,`aria-pressed="${current===v}"`)).join('')}</div>`;
  const copy=rule=>({...rule,conditions:rule.conditions.map(c=>({...c}))});
  const sameRule=(a,b)=>a.logic===b.logic&&a.conditions.length===b.conditions.length&&
    a.conditions.every((c,i)=>['metric','days','op','value'].every(k=>c[k]===b.conditions[i][k]));
  const pools={local:'本地股票',watch:'我的自选',positions:'手动持仓',custom:'指定代码'};
  const operators={'>=':'≥','<=':'≤','>':'>','<':'<','=':'='};
  const operator=op=>esc(operators[op]||op);
  const metric=key=>state.data.metrics.find(m=>m.key===key);
  let state;
  const resetPage=()=>{
    if(root()){root().inert=false;root().removeAttribute('aria-busy');root().replaceChildren();}
    state={data:null,rule:null,source:'',edited:false,stale:false,pending:false,error:'',
      day:'',pool:'local',codes:'',result:null,request:null,filter:'matched',sort:'change',desc:true};
  };
  resetPage();

  function selectRule(key, incoming){
    const s=state, data=s.data;
    let rule=incoming;
    if(!rule){
      if(key==='draft'){
        const m=data.metrics[0];
        rule={name:'新建规则',logic:'all',conditions:[{metric:m.key,days:m.days,op:'>=',value:0}]};
      }else rule=key.startsWith('t')?data.templates[Number(key.slice(1))]:data.rules.find(r=>'r'+r.id===key);
    }
    s.rule=copy(rule);s.source=key;s.edited=!!incoming&&key==='draft';
    s.full=key==='draft';
    s.stale=!!s.result;s.error='';
  }
  function picker(){
    const {data,source,rule}=state;
    const rules=data.rules.map(r=>option('r'+r.id,r.name,source));
    return `<div class="q21-picker">
      <select id="q21Picker" aria-label="选择选股模板或已保存规则">
        ${source==='draft'?option(source,rule.name+' · 草稿',source):''}
        <optgroup label="内置模板">${data.templates.map((r,i)=>option('t'+i,r.name,source)).join('')}</optgroup>
        ${rules.length?`<optgroup label="我的规则">${rules.join('')}</optgroup>`:''}
      </select>${action('new',icon('add')+'新建','btn')}</div>`;
  }
  function line(c,i){
    const m=metric(c.metric), index=i+1;
    const number=(name,label,value,unit,attrs)=>`<label class="q21-number">
      <input type="number" name="${name}" aria-label="条件 ${index} ${label}" value="${esc(value)}" required ${attrs}>
      <small>${esc(unit)}</small></label>`;
    return `<div class="q21-line" data-line="${i}">
      <small>${index}</small>
      <span class="q62-name">${esc(m.label)}${m.days?' · '+esc(c.days)+' 日':''} <b>${operator(c.op)}</b></span>
      ${i>=3?`<span class="q62-value">${esc(c.value)}${esc(m.unit)}</span>`:''}
      <select name="metric" aria-label="条件 ${index} 指标" title="${esc(m.description)}">
        ${state.data.metrics.map(k=>option(k.key,k.label,c.metric)).join('')}</select>
      ${m.days?number('days','周期',c.days,'日',`min="${esc(m.minDays)}" max="${esc(m.maxDays)}" step="1"`):'<small class="q21-fixed">当日</small>'}
      <select name="op" aria-label="条件 ${index} 比较">${Object.entries(operators).map(([op,label])=>option(op,label,c.op)).join('')}</select>
      ${number('value','阈值',c.value,m.unit,'step="any" min="-100000000" max="100000000"')}
      ${action('remove',icon('close',15),'dim',i,`title="移除条件 ${index}" aria-label="移除条件 ${index}" ${state.rule.conditions.length<2?'disabled':''}`)}
    </div>`;
  }
  function editor(){
    const s=state,{rule:r,data:d}=s, saved=!!r.id;
    const options=Object.entries(pools).map(([key,label])=>option(key,label+(key==='custom'?'':' · '+d.poolCounts[key]),s.pool));
    return `<div class="q21-editor ${s.full?'':'quick62'}">
      <section class="panel">
        <div class="panelTop"><h2>${icon('settings',18)}选股规则</h2>
          <span id="q21Status" class="tag ${s.edited?'wait':''}">${s.edited?'未保存':saved?'已保存':s.source==='draft'?'草稿':'内置模板'}</span></div>
        ${picker()}
        <div class="q21-band">${action('expand',s.full?'收起编辑':'编辑全部条件','link','',`aria-expanded="${!!s.full}"`)}
          ${s.full?`<small>${r.conditions.length} / 10</small>`:''}
          ${segment('logic',[['all','全部满足'],['any','任一满足']],r.logic)}</div>
        <div class="q21-line q21-label"><span></span><span>指标</span><span>周期</span><span>比较</span><span>阈值</span></div>
        ${r.conditions.map(line).join('')}
        ${action('add',icon('add',15)+'添加条件','q21-add','',r.conditions.length===10?'disabled':'')}
        <details class="q21-help"><summary>指标说明与周期范围</summary>
          ${d.metrics.map(m=>`<p><b>${esc(m.label)}</b> ${m.days?`（${esc(m.minDays)}–${esc(m.maxDays)} 日）`:''}${esc(m.description)}</p>`).join('')}
        </details>
        <div class="btns q21-save">
          ${saved?action('rename','重命名')+action('delete','删除','q21-del'):''}
          <div class="grow"></div>${saved?action('copy','另存为','btn'):''}
          ${action('save',icon('save',15)+(saved?'保存修改':'保存规则'),'btn')}
        </div>
      </section>
      <section class="panel">
        <div class="panelTop"><h2>${icon('database',18)}选股范围</h2><small>本地日线 · ${ui().live()?'联网库':'示例库'}</small></div>
        <div class="q21-pool">
          <label class="field">股票池<select id="q21Pool">${options.join('')}</select></label>
          <label class="field">截止日期
            <input type="date" id="q21Day" value="${esc(s.day)}" ${d.last?`max="${esc(d.last)}"`:''}></label>
        </div>
        ${s.pool==='custom'?`<label class="field q21-codes">六位股票代码，最多 500 只
          <textarea rows="2" maxlength="6000" id="q21Codes" placeholder="600519, 000001">${esc(s.codes)}</textarea></label>`:''}
        <div class="q21-latest"><small>日期留空取最新日线 ${esc(d.last||'')}</small>${s.day?action('latest','恢复最新'):''}</div>
        <div class="q21-run">${action('run',icon('select',18)+'运行选股','primary')}</div>
      </section>
    </div>`;
  }

  function checkRow(item){
    const {passed,actual,value,op,label,unit,reason}=item;
    const decimals=actual!=null&&Math.abs(actual-value)<.001?8:3;
    const actualText=actual==null?'—':Number(actual).toLocaleString('en-US',{maximumFractionDigits:decimals})+esc(unit);
    return `<div class="q21-check"><span>${esc(label)} ${operator(op)} ${esc(value)}${esc(unit)}</span>
      <b title="${esc(actual)}${esc(unit)}">${actualText}</b><span class="${passed==null?'gold':passed?'q21-ok':'dim'}">${passed==null?'缺数据':passed?'满足':'未满足'}</span>
      ${reason?`<small>${esc(reason)}</small>`:''}</div>`;
  }
  function resultRow(r,i){
    const {code,change,matched,available,checks}=r;
    const listed=ui().state().quotes.some(q=>q.code===code);
    const actions=listed?ui().btn('reviewFrom20','个股诊断','link','review20',code)+
      ui().btn('watch',ui().starred(code)?'编辑自选':'加入自选','btn','star',code):ui().btn('nav','前往行情中心加载个股','link','market','market');
    return `<details class="q21-result" ${i===0?'open':''}>
      <summary class="q21-grid">
        <span class="q21-stock"><b>${esc(r.name)}</b><small>${esc(code)}</small></span>
        <span class="num">${fmt(r.close)}</span>
        <span class="num ${change>0?'up':change<0?'dn':'dim'}">${ui().pct(change)}</span>
        <span class="num q21-amount">${fmt(r.amount)}</span>
        <span class="num q21-first">${fmt(checks[0]?.actual)}</span>
        <span class="q21-count">${esc(r.passed)} / ${state.result.rule.conditions.length}</span>
        <span>${ui().tag(matched?'入选':available?'未入选':'缺数据',matched?'good':available?'':'wait')}</span>
        ${icon('down',14)}
      </summary>
      <div class="q21-evidence">
        ${checks.map(checkRow).join('')}
        <div class="btns"><small>诊断使用当前行情</small><div class="grow"></div>${actions}</div>
      </div>
    </details>`;
  }
  function tableHead(){
    const s=state,c=s.result.rule.conditions[0],first=metric(c.metric);
    const sort=(key,label,cls='')=>action('sort',esc(label)+(s.sort===key?(s.desc?' ↓':' ↑'):''),
      cls+(s.sort===key?' blue':''),key,`title="按${esc(label)}排序"`);
    return `<div class="q21-grid q21-head">
      ${sort('code','股票代码')}${sort('close','收盘价')}${sort('change','涨跌幅')}
      ${sort('amount','成交额(亿)','q21-amount')}${sort('first',(c.days?c.days+'日':'')+first.label,'q21-first')}
      ${sort('passed','满足项')}<span>状态</span>
    </div>`;
  }
  function results(){
    const s=state,r=s.result;
    if(!r)return `<div class="empty">${s.error||!s.pending?'设置条件后，点击「运行选股」查看结果。':'正在读取日线…'}
      ${!s.data.last?ui().btn('nav','前往数据中心','link','database','center17'):''}</div>`;
    const count=(label,value)=>`<div><small>${label}</small><b class="num">${fmt(value,0)}</b></div>`;
    const rate=r.available?(100*r.matched/r.available):0;
    const blocked=['黑名单','ST','退市',...(!s.data.growth?['创业板']:[]),...(!s.data.tech?['科创板']:[])];
    const filters=[['matched','入选'],['all','全部'],['unmatched','未入选'],['missing','缺数据']];
    const nodata=!r.universe?'股票池中没有可评估的股票，请检查选股范围。':!r.available?'当前样本缺少可计算的日线，请查看缺数据原因。':
      s.filter==='matched'?'没有股票满足这组条件。切换到「全部」可逐项核对。':'这个分类下暂无股票。';
    const c=r.rule.conditions[0];
    const duplicate=['close','amount'].includes(c.metric)||(c.metric==='change'&&c.days===1);
    return `<div class="panelTop">
        <h2>${icon('select',19)}选股结果</h2>
        <small>${esc(r.day||'暂无日线')}</small><div class="grow"></div>
        ${action('edit26','转入工坊','link')}${action('study',icon('study',16)+'历史检验','btn')}
      </div>
      <div class="q21-meta"><strong>${esc(r.rule.name)}</strong> · ${r.rule.logic==='all'?'全部':'任一'}满足 · ${esc(pools[r.pool])}</div>
      <div class="q21-kpi">
        ${count('入选',r.matched)}${count('可计算',r.available)}${count('缺数据',r.missing)}${count('评估总数',r.universe)}
        <div><small>入选率</small><b class="num">${r.available?fmt(rate,1)+'%':'—'}</b></div>
      </div>
      <div class="q21-rate"><i style="width:${rate}%"></i></div>
      <details class="q21-help"><summary>样本说明 · 排除 ${fmt(r.blocked+r.excluded,0)} 只${r.partial?' · 部分指标缺失 '+fmt(r.partial,0)+' 只':''}</summary>
        <p>已剔除黑名单 ${fmt(r.blocked,0)} 只，其他排除 ${fmt(r.excluded,0)} 只。排除范围包括${blocked.join('、')}。</p>
        <p>入选率按可计算样本统计。${r.rule.logic==='any'?'有一项可计算即计入样本，任一项满足即入选。':'全部指标可计算才计入样本。'} 仅供研究，结果不表示未来收益。</p></details>
      <div class="q21-toolbar">${segment('filter',filters,s.filter)}<small>共 ${fmt(r.total,0)} 只</small></div>
      ${r.rows.length?`<div class="${duplicate?'q21-simple':''}">${tableHead()}${r.rows.map(resultRow).join('')}</div>`:`<div class="empty">${nodata}${ui().btn('nav','查看数据中心','link','database','center17')}</div>`}
      ${r.pages>1?`<div class="line pagination">
        ${action('page','上一页','btn',r.page-1,r.page<=1?'disabled':'')}
        <small>${esc(r.page)} / ${esc(r.pages)} 页</small>
        ${action('page','下一页','btn',r.page+1,r.page>=r.pages?'disabled':'')}</div>`:''}`;
  }
  const warning=()=>`<div id="q21Stale" class="notice" ${state.stale?'':'hidden'}>条件或范围已更改，当前仍显示上次结果。 ${action('run','重新运行')}</div>`;
  function markup(){
    const s=state;
    if(!s.data)return s.error?`<div class="notice">${esc(s.error)} ${action('retry','重试')}</div>`:'<div class="empty">正在读取选股规则…</div>';
    return `<div id="q21Error" class="notice" role="alert" ${s.error?'':'hidden'}>${esc(s.error)}</div>
      <div class="q21-layout">${editor()}<div class="q21-results">${warning()}<section class="panel" id="q21Results">${results()}</section></div></div>`;
  }
  function draw(){
    if(root())root().innerHTML=markup();
  }
  function changed(rule=true){
    const s=state;
    if(rule){
      s.edited=true;
      $('q21Status').textContent='未保存';$('q21Status').className='tag wait';
    }
    s.error='';$('q21Error').hidden=true;
    if(s.result){s.stale=true;$('q21Stale').hidden=false;}
  }
  function problem(message){
    state.error=message;
    if(!root())return;
    if(!$('q21Error'))return draw();
    if(!state.result)$('q21Results').innerHTML=results();
    const node=$('q21Error');
    node.textContent=message;node.hidden=false;node.scrollIntoView({block:'nearest'});
  }
  function busy(on){
    state.pending=on;
    if(!root())return;
    root().toggleAttribute('aria-busy',on);
    root().inert=on;
  }
  function valid(){
    for(const field of root().querySelectorAll('.q21-line input')){
      if(!field.checkValidity()){
        problem(field.name==='days'?`周期须为 ${field.min} 至 ${field.max} 之间的整数。`:'请输入有效阈值，绝对值不得超过 1 亿。');
        field.focus();return false;
      }
    }
    return true;
  }
  async function screen(change={}){
    const s=state,fresh=!s.request||!Object.keys(change).length;
    if(fresh&&!valid())return;
    if(fresh&&!$('q21Day').checkValidity())return problem('请检查截止日期，不能晚于本地最新日线。');
    if(fresh&&s.pool==='custom'){
      const codes=s.codes.trim().split(/[\s,，、;；]+/);
      if(codes.some(code=>!/^\d{6}$/.test(code)))return problem('请输入沪深 A 股六位代码，多个代码用空格或逗号分隔。');
    }
    const args=fresh?{rule:copy(s.rule),pool:s.pool,codes:s.pool==='custom'?s.codes:'',day:s.day,
      sort:s.sort,desc:s.desc,page:1,filter:'matched'}:{...s.request,...change};
    busy(true);
    const run=root().querySelector('.q21-run button');
    run.textContent='正在选股…';
    try{
      const data=await ui().call('screen21',args);
      if(s!==state)return;
      s.result=data;s.request={...args,day:data.day,rule:copy(data.rule),page:data.page};
      s.error='';s.filter=args.filter;s.sort=args.sort;s.desc=args.desc;
      if(fresh)s.stale=false;
      draw();
      if(root()&&change.page)$('q21Results').scrollIntoView({block:'start'});
    }catch(e){if(s===state)problem(e.message);}
    finally{
      if(s===state){
        busy(false);
        if(run.isConnected)run.innerHTML=icon('select',18)+'运行选股';
        if(s.next&&root()){
          const params=s.next;
          delete s.next;
          openPage(params);
        }
      }
    }
  }

  function dialog(mode,key=''){
    const s=state, name=s.rule.name;
    const title={delete:'删除规则',switch:'放弃未保存的修改？',save:'保存规则',copy:'另存为',rename:'重命名规则'}[mode];
    const text=mode==='delete'?`确认删除「${esc(name)}」？删除后无法恢复。`:mode==='switch'?'切换规则将放弃当前的编辑内容。':'';
    const node=document.createElement('dialog');
    node.className='modal';node.id='q21Dialog';node.setAttribute('aria-label',title);
    node.innerHTML=`<div class="panelTop"><h2>${title}</h2>${action('cancel',icon('close'),'dim','','aria-label="关闭"')}</div>
      <form class="pad" data-mode="${mode}" data-key="${esc(key)}">
        ${text?`<p>${text}</p>`:`<label class="field">规则名称（最多 32 字）
          <input name="name" required maxlength="32" autocomplete="off" value="${esc(mode==='copy'?name.slice(0,29)+' 副本':name)}"></label>`}
        <p role="alert" class="gold" hidden></p>
        <div class="line">${action('cancel','取消','btn')}<button type="submit" class="${text?'danger':'primary'}">${mode==='delete'?'确认删除':mode==='switch'?'放弃并切换':'确认保存'}</button></div>
      </form>`;
    root().append(node);node.addEventListener('close',()=>node.remove(),{once:true});
    node.showModal();node.querySelector('input')?.select();
  }
  function switchTo(key){
    selectRule(key);
    draw();
    if(key!=='draft')return screen();
    $('q21Picker').focus();
  }
  async function persist(mode,form){
    const s=state;
    if(mode==='switch')return switchTo(form.dataset.key);
    const name=form?.elements.namedItem('name')?.value.trim()??s.rule.name;
    const rename=mode==='rename';
    const rule=copy(rename?s.data.rules.find(r=>r.id===s.rule.id):s.rule);
    rule.name=name;
    if(mode==='copy')delete rule.id;
    if(form&&mode!=='delete'&&s.data.rules.some(r=>r.id!==rule.id&&r.name===name)){
      const alert=form.querySelector('[role=alert]');
      alert.textContent='已有同名自定义规则，请更换名称。';alert.hidden=false;return;
    }
    busy(true);
    try{
      const data=mode==='delete'?await ui().call('deleteRule21',{id:rule.id}):await ui().call('saveRule21',{rule});
      if(s!==state)return;
      s.data=data;s.error='';
      if(mode==='delete'){
        selectRule('t0');s.result=s.request=null;s.stale=false;
      }else if(rename){
        s.rule.name=name;
      }else selectRule('r'+data.saved);
      if(s.result){
        const shown=s.result.rule;
        if(sameRule(shown,s.rule)){
          s.request.rule=s.result.rule=copy(s.rule);
          s.stale=s.pool!==s.request.pool||(s.pool==='custom'&&s.codes!==s.request.codes)||(s.day||s.data.last)!==s.request.day;
        }
      }
      draw();
    }catch(e){
      if(s!==state)return;
      const alert=form?.querySelector('[role=alert]');
      if(alert?.isConnected){alert.textContent=e.message;alert.hidden=false;}
      else problem(e.message);
    }finally{if(s===state)busy(false);}
    if(s===state&&mode==='delete'&&!s.result&&root())await screen();
  }

  const pageHtml=()=>`<div id="rules21View" ${state.pending?'inert aria-busy="true"':''}>${markup()}</div>`;
  const openPage=async({rule,pool,codes,end}={})=>{
    const s=state;
    if(s.pending){if(rule)s.next={rule,pool,codes,end};return;}
    busy(true);
    try{
      const data=await ui().call('rules21');
      if(s!==state)return;
      s.data=data;
      if(rule){
        const matches=r=>r.name===rule.name&&sameRule(r,rule);
        const saved=data.rules.find(matches),t=data.templates.findIndex(matches);
        const key=saved?'r'+saved.id:t>=0?'t'+t:'draft';
        selectRule(key,key==='draft'?{name:rule.name,logic:rule.logic,conditions:rule.conditions}:null);
        if(Object.hasOwn(pools,pool))s.pool=pool;
        if(codes!=null)s.codes=Array.isArray(codes)?codes.join(', '):codes;
        if(end!=null)s.day=end;
      }else if(!s.rule)selectRule('t0');
      draw();
    }catch(e){if(s===state)problem(e.message);return;}
    finally{if(s===state)busy(false);}
    if(root()&&(rule||!s.result))await screen();
  };
  const onMessage=msg=>{
    if(!root()||!msg.state||state.pending)return;
    if(!state.data)openPage();
  };

  RadarUI.events.onPage('rules21', 'input',e=>{
    const el=e.target;
    if(!el.closest('#rules21View')||state.pending)return;
    if(el.id==='q21Codes'){state.codes=el.value;changed(false);return;}
    const row=el.closest('[data-line]');
    if(!row||el.tagName!=='INPUT')return;
    state.rule.conditions[Number(row.dataset.line)][el.name]=el.value===''?'':el.valueAsNumber;
    changed();
  });
  RadarUI.events.onPage('rules21', 'change',e=>{
    const el=e.target,s=state;
    if(!el.closest('#rules21View')||s.pending)return;
    if(el.id==='q21Picker'){
      const key=el.value;el.value=s.source;
      return s.edited?dialog('switch',key):switchTo(key);
    }
    if(el.id==='q21Pool'){s.pool=el.value;changed(false);draw();return;}
    if(el.id==='q21Day'){s.day=el.value;changed(false);draw();return;}
    const row=el.closest('[data-line]');
    if(!row||el.tagName!=='SELECT')return;
    const c=s.rule.conditions[Number(row.dataset.line)];
    changed();
    c[el.name]=el.value;
    if(el.name==='metric'){c.days=metric(c.metric).days;c.value=0;draw();}
  });
  RadarUI.events.onPage('rules21', 'submit',e=>{
    if(!e.target.closest('#rules21View #q21Dialog'))return;
    e.preventDefault();
    if(!state.pending)persist(e.target.dataset.mode,e.target);
  });
  RadarUI.events.onPage('rules21', 'click',e=>{
    const b=e.target.closest('#rules21View [data-r21]'),s=state;
    if(!b||s.pending||b.disabled)return;
    const {r21:k,val:v}=b.dataset;
    switch(k){
      case 'retry':return openPage();
      case 'expand':
        if(s.full&&!valid())return;
        s.full=!s.full;draw();root().querySelector('[data-r21=expand]').focus({preventScroll:true});return;
      case 'cancel':return $('q21Dialog').close();
      case 'new':return s.edited?dialog('switch','draft'):switchTo('draft');
      case 'logic':if(v!==s.rule.logic){s.rule.logic=v;changed();draw();}return;
      case 'add':{
        const m=s.data.metrics.find(item=>!s.rule.conditions.some(c=>c.metric===item.key))||s.data.metrics[0];
        s.rule.conditions.push({metric:m.key,days:m.days,op:'>=',value:0});
        changed();draw();root().querySelector(`[data-line="${s.rule.conditions.length-1}"] select`).focus();return;
      }
      case 'remove':s.rule.conditions.splice(Number(v),1);changed();draw();return;
      case 'latest':s.day='';changed(false);draw();return;
      case 'rename':case 'delete':return dialog(k);
      case 'copy':case 'save':
        if(!valid())return;
        return k==='save'&&s.rule.id?persist(k):dialog(k);
      case 'run':return screen();
      case 'page':return screen({page:Number(v)});
      case 'filter':return screen({filter:v,page:1});
      case 'sort':return screen({sort:v,desc:v===s.sort?!s.desc:v!=='code',page:1});
      case 'edit26':return ui().navigate('formula26',{rule:copy(s.result.rule)});
      case 'study':return ui().navigate('study22',{rule:copy(s.result.rule),pool:s.request.pool,codes:s.request.codes,end:s.result.day});
    }
  });

  RadarUI.Studio.register('rules21', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
