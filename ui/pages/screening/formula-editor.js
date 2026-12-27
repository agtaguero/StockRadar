/* Structured strategy editor. The engine owns indicator definitions and evaluation. */
(() => {
  'use strict';
  const ui=()=>RadarUI, $=id=>document.getElementById(id), root=()=>$('formula26View');
  const esc=v=>ui().esc(v), icon=(k,n=16)=>ui().icon(k,n), fmt=(v,n=2)=>ui().fmt(v,n);
  const copy=x=>structuredClone(x);
  const option=(key,label,current)=>`<option value="${esc(key)}" ${key===current?'selected':''}>${esc(label)}</option>`;
  const action=(key,label,cls='link',val='',attrs='')=>
    `<button type="button" data-f26="${key}" data-val="${esc(val)}" class="${cls}" ${attrs}>${label}</button>`;
  const segment=(key,choices,current)=>`<div class="seg">${Object.entries(choices).map(([k,label])=>
    action(key,label,current===k?'on':'',k,`aria-pressed="${current===k}"`)).join('')}</div>`;
  const periods={D:'日',W:'周',M:'月'}, sides={buy:'买入',sell:'卖出'};
  const ops={'>=':'≥','<=':'≤','>':'>','<':'<','=':'='};
  const pools={local:'本地股票',watch:'我的自选',positions:'手动持仓',custom:'指定代码'};
  const risk={takeProfit:['止盈',1000],stopLoss:['止损',100]};
  const metric=key=>state.data.metrics.find(m=>m.key===key);
  const active=()=>state.rule[state.side];
  const at=(path,tree=active())=>path?path.split('.').reduce((node,i)=>node.conditions[i],tree):tree;
  const leaves=node=>node?.conditions?node.conditions.flatMap(leaves):node?[node]:[];
  const signature=node=>!node?null:node.conditions?[node.logic,node.conditions.map(signature)]:
    [node.metric,node.days,node.op,node.value,node.period,node.streak];
  const keyOf=r=>JSON.stringify([r.name,signature(r.buy),signature(r.sell),r.takeProfit,r.stopLoss]);
  let state;
  const resetPage=()=>{
    state={data:null,rule:null,source:'',side:'buy',dirty:false,mode:'',error:'',progress:'',stopping:false,
      pool:'local',day:'',codes:'',result:null,request:null,offSell:null};
    root()?.replaceChildren();root()?.removeAttribute('aria-busy');
  };
  resetPage();

  function leaf(m){
    return {metric:m.key,days:m.days,op:'>=',value:0,period:'D',streak:1};
  }
  function load(source,incoming){
    const s=state,d=s.data;
    let rule=incoming;
    if(!rule){
      if(source==='draft')rule={name:'新建策略',buy:{logic:'all',conditions:[leaf(d.metrics[0])]},sell:null,takeProfit:0,stopLoss:0};
      else if(source.startsWith('t'))rule=d.templates[Number(source.slice(1))];
      else if(source.startsWith('l'))rule=d.legacy[Number(source.slice(1))];
      else rule=d.rules.find(r=>'r'+r.id===source);
    }
    s.source=source;s.rule=copy(rule);s.dirty=!!incoming;s.offSell=null;s.error='';s.side='buy';
    s.request=s.result=null;
  }
  function incomingRule(rule){
    if(rule.buy)return copy(rule);
    // Convert old flat screens into independent drafts. IDs belong to different tables.
    const conditions=rule.conditions.map(c=>({...c,period:'D',streak:1}));
    return {name:rule.name,buy:{logic:rule.logic,conditions},sell:null,takeProfit:0,stopLoss:0};
  }
  function picker(){
    const {source,rule,data,dirty}=state;
    const group=(label,items,prefix)=>items?.length?`<optgroup label="${label}">${items.map((r,i)=>
      option(prefix+(prefix==='r'?r.id:i),r.name,source)).join('')}</optgroup>`:'';
    const status=dirty?'未保存':rule.id?'已保存':source.startsWith('t')?'内置模板':source.startsWith('l')?'旧版规则':'草稿';
    return `<section class="panel f26-tools">
      <select id="f26Picker" aria-label="选择模板或已保存的策略">
        ${source==='draft'?option(source,rule.name,source):''}
        ${group('内置模板',data.templates,'t')}${group('我的策略',data.rules,'r')}${group('条件选股 · 导入买入条件',data.legacy,'l')}
      </select><span id="f26Status" class="tag ${dirty?'wait':''}">${status}</span>
      ${action('new',icon('add')+'新建','btn')}${action('import',icon('save')+'导入 JSON','btn')}
      ${action('export',icon('save')+'导出 JSON','btn')}
      <div class="grow"></div>
      ${rule.id?action('rename','重命名')+action('delete','删除','f26-delete')+action('copy','另存为','btn'):''}
      ${action('save',icon('check')+(rule.id?'保存修改':'保存策略'),'btn f26-save')}
    </section>`;
  }
  function numeric(name,label,value,min,max,unit='',step='1'){
    return `<label class="f26-number"><input type="number" required name="${name}" aria-label="${esc(label)}"
      min="${esc(min)}" max="${esc(max)}" step="${step}" value="${esc(value)}">${unit?`<small>${esc(unit)}</small>`:''}</label>`;
  }
  function condition(c,path,only){
    const m=metric(c.metric),label=`条件 ${path.split('.').map(n=>Number(n)+1).join('.')}`,unit=periods[c.period];
    return `<div class="f26-line" data-path="${path}">
      <select name="metric" aria-label="${label} 指标" title="${esc(m.label+' · '+m.description)}">
        ${state.data.metrics.map(item=>option(item.key,item.label,c.metric)).join('')}</select>
      <select name="period" aria-label="${label} 周期">${Object.entries(periods).map(([k,v])=>option(k,v+'线',c.period)).join('')}</select>
      ${m.days?numeric('days',label+' 参数',c.days,m.minDays,m.maxDays):'<small title="无需设置参数">固定</small>'}
      <select name="op" aria-label="${label} 比较">${Object.entries(ops).map(([k,v])=>option(k,v,c.op)).join('')}</select>
      ${numeric('value',label+' 阈值',c.value,-1e12,1e12,m.unit,'any')}
      ${numeric('streak',label+' 连续周期数',c.streak,1,20,unit)}
      ${action('remove',icon('close',15),'f26-remove',path,`title="移除${label}" aria-label="移除${label}" ${only?'disabled':''}`)}
    </div>`;
  }
  function group(node,path='',depth=1){
    const items=node.conditions,full=leaves(active()).length>=20,only=items.length===1;
    const heading=`<div class="f26-line f26-head"><span>指标</span><span>周期</span><span>参数 N</span><span>比较</span><span>阈值</span><span>连续</span></div>`;
    return `<div class="f26-group" data-group="${path}">
      <div class="f26-row">
        ${segment('logic',{all:'全部 AND',any:'任一 OR'},node.logic)}
        <div class="grow"></div>
        ${action('add',icon('add',14)+'条件','link',path,full?'disabled':'')}
        ${action('group',icon('add',14)+'条件组','link',path,`title="每侧最多 20 项，支持 4 层嵌套" ${depth>=4||full?'disabled':''}`)}
        ${path?action('remove',icon('close',15),'f26-remove',path,`aria-label="删除条件组" title="删除条件组" ${at(path.split('.').slice(0,-1).join('.')).conditions.length<2?'disabled':''}`):''}
      </div>
      ${items.map((item,i)=>{
        const key=path?path+'.'+i:String(i);
        return item.conditions?group(item,key,depth+1):((i===0||items[i-1].conditions)?heading:'')+condition(item,key,only);
      }).join('')}
    </div>`;
  }
  function editor(){
    const s=state,r=s.rule;
    const tab=(side)=>`${sides[side]}条件　${leaves(r[side]).length}`;
    return `<section class="panel f26-editor">
      <div class="panelTop">
        ${segment('side',{buy:tab('buy'),sell:tab('sell')},s.side)}
        <div class="grow"></div>${action('help',icon('study')+'指标说明')}
      </div>
      <div class="f26-content">
        ${active()?RadarUI.Forms62.fold('formula26','编辑'+sides[s.side]+'条件',group(active()),describe(active())):`<div class="empty">尚未设置卖出条件。可以单独使用止盈或止损。
          ${action('sell',icon('add')+(s.offSell?'恢复卖出条件':'添加卖出条件'),'btn')}</div>`}
        ${active()?`<div class="f26-row f26-note"><small>参数与连续次数按所选周期计算，周线、月线只用已结束周期。</small>
          ${s.side==='sell'?action('sell','停用卖出条件','f26-delete'):''}</div>`:''}
        <div class="f26-risk f26-row">
          ${Object.entries(risk).map(([key,[label,max]])=>`<span>${label}</span>`+numeric(key,label,r[key],0,max,'%','any')).join('')}
          <small>填 0 关闭 · 仅回测使用</small>
        </div>
      </div>
    </section>`;
  }
  function scope(){
    const {data:d,pool,day,codes,side}=state;
    return `<section class="panel f26-scope">
      <div class="panelTop"><h2>${icon('rules21',18)}筛选范围</h2><small>${ui().live()?'联网库':'示例库'} · 本地收盘日线</small></div>
      <div class="f26-content">
        <div class="f26-row">
          <label class="field">股票池<select id="f26Pool">${Object.entries(pools).map(([k,v])=>option(k,v+(k==='custom'?'':' · '+d.poolCounts[k]+' 只'),pool)).join('')}</select></label>
          <label class="field">截止日期<input id="f26Day" type="date" value="${esc(day)}" ${d.last?`max="${esc(d.last)}"`:''}></label>
        </div>
        ${pool==='custom'?`<textarea id="f26Codes" rows="2" maxlength="6000" aria-label="指定股票代码" placeholder="最多 500 只，用逗号或空格分隔  600519, 000001">${esc(codes)}</textarea>`:''}
        <div class="f26-row f26-note"><small>留空取最新交易日 ${esc(d.last||'')} · 筛选仅检查当前一侧的条件</small>${day?action('latest','恢复最新'):''}</div>
        <div class="f26-row f26-cta">${action('run',icon('select',17)+'筛选'+sides[side]+'信号','primary','',active()?'':'disabled')}
          ${action('tester',icon('lab16')+'带入回测','btn')}${action('joint',icon('joint30')+'联合回测','btn')}${action('alerts',icon('bell')+'设置提醒','btn')}</div>
      </div>
    </section>`;
  }

  // A row always refers to the last completed screen. Editing the draft cannot mutate it.
  function stale(){
    const {request:x,rule,pool,codes,day,data,side}=state;
    return x&&(keyOf(rule)!==keyOf(x.rule)||x.side!==side||x.pool!==pool||
      (pool==='custom'&&codes!==x.codes)||(day||data.last)!==x.day);
  }
  function check(c){
    const n=v=>v==null?'—':Number(v).toLocaleString('en-US',{
      maximumFractionDigits:Math.abs(c.value-v)<.001?8:3
    })+esc(c.unit);
    const outcome=c.passed==null?'缺数据':c.passed?'满足':'未满足';
    const period=periods[c.period],values=c.streak>1?(c.values||[]).map(n).join(' → '):'';
    return `<div class="f26-check">
      <small>${esc(c.path)} · ${esc(period)}线${c.streak>1?' · 连续 '+esc(c.streak)+period:''}</small><small>${esc(c.asOf||'')}</small>
      <span>${esc(c.label)} ${esc(ops[c.op])} ${esc(c.value)}${esc(c.unit)}</span>
      <span><b title="${esc(c.actual)}">${n(c.actual)}</b><em class="${c.passed==null?'gold':c.passed?'f26-met':'dim'}">${outcome}</em></span>
      ${values?`<small>由早至晚　${values}</small>`:''}${c.reason?`<small class="gold">${esc(c.reason)}</small>`:''}
    </div>`;
  }
  function stock(r,index){
    const {code,matched,available,change,checks}=r,listed=ui().state().quotes.some(q=>q.code===code);
    return `<details class="f26-stock" ${index?'':'open'}>
      <summary class="f26-grid">
        <span title="${esc(r.name)}"><b>${esc(r.name)}</b><small>${esc(code)}</small></span>
        <span class="num">${fmt(r.close)}</span>
        <span class="num ${change>0?'up':change<0?'dn':'dim'}">${ui().pct(change)}</span>
        <span class="num f26-amount">${fmt(r.amount)}</span>
        <span class="f26-count">${esc(r.passed)} / ${checks.length}</span>
        <span>${ui().tag(matched?'入选':available?'未入选':'缺数据',matched?'good':available?'':'wait')}</span>${icon('down',13)}
      </summary>
      <div class="f26-evidence">${checks.map(check).join('')}
        <div class="f26-row">
          ${listed?ui().btn('reviewFrom20','诊断','link','review20',code)+ui().btn('watch',ui().starred(code)?'自选':'加自选','link','star',code):''}
          <div class="grow"></div>${action('tester',icon('lab16',15)+'回测','btn',code)}${action('alerts',icon('bell',15)+'提醒','btn',code)}
        </div>
      </div></details>`;
  }
  function describe(node){
    if(!node)return '未设置';
    if(node.conditions){
      const children=node.conditions.map(describe);
      return children.length===1?children[0]:'（'+children.join(node.logic==='all'?' 且 ':' 或 ')+'）';
    }
    const m=metric(node.metric),period=periods[node.period];
    const days=m.days?'（'+(node.days||'…')+period+'）':'';
    const streak=node.streak===1?'':'连续 '+(node.streak||'…')+period+' ';
    return streak+period+'线 '+m.label+days+' '+ops[node.op]+' '+(node.value===''?'…':node.value)+m.unit;
  }
  function preview(){
    const r=state.rule;
    return Object.entries(sides).map(([key,label])=>
      `<div><b>${label}</b><p>${esc(describe(r[key]))}</p></div>`).join('');
  }
  function results(){
    const s=state,r=s.result,x=s.request;
    if(!r)return `<div class="f26-summary"><div class="panelTop"><h2>${icon('eye',18)}策略预览</h2><small>${esc(s.rule.name)}</small></div>
      <div class="f26-content" id="f26Preview">${preview()}</div></div>
      <div class="empty">${!s.data.last?'当前库暂无收盘日线。':s.mode==='screen'?'正在计算…':'运行筛选后，可在此核对每只股票的判断依据。'}
      ${!s.data.last?ui().btn('nav','前往数据中心','link','database','center17'):''}</div>`;
    const rate=r.available?r.matched*100/r.available:0;
    const stat=(label,value)=>`<div><small>${label}</small><b class="num">${value}</b></div>`;
    const sort=(k,v,cls='')=>action('sort',v+(x.sort===k?(x.desc?' ↓':' ↑'):''),cls+(x.sort===k?' blue':''),k);
    const message=!r.universe?'当前股票池没有可评估的股票。':!r.available?'没有可计算的样本，请查看缺数据原因。':
      x.filter==='matched'?'当前没有股票入选，可查看全部股票的判断依据。':'这个分类暂无股票。';
    return `<div class="f26-summary">
      <div class="panelTop"><h2>${icon('activity',18)}${sides[x.side]}信号</h2><small>${esc(pools[r.pool])} · ${esc(r.day)}</small></div>
      <div class="f26-content"><div class="f26-rule">${esc(r.rule.name)}</div>
        <div class="f26-stats">${stat('入选',fmt(r.matched,0))}${stat('可计算',fmt(r.available,0))}${stat('缺数据',fmt(r.missing,0))}${stat('入选率',r.available?fmt(rate,1)+'%':'—')}</div>
        <div class="f26-meter"><i style="width:${rate}%"></i></div>
        <details class="f26-info"><summary>评估 ${fmt(r.universe,0)} 只 · 排除 ${fmt(r.blocked+r.excluded,0)} 只 · 统计口径</summary>
          剔除黑名单 ${fmt(r.blocked,0)} 只及其他不符合股票池设置的股票 ${fmt(r.excluded,0)} 只。${r.partial?'有 '+fmt(r.partial,0)+' 只部分指标缺失。':''}
          入选率以可计算股票为分母。满足项数只统计单项，最终结果按组内逻辑合并。逐股回测和提醒沿用本次筛选的完整策略。仅供研究。
        </details>
      </div></div>
      <div class="f26-filters f26-row">${segment('filter',{matched:'入选',all:'全部',unmatched:'未入选',missing:'缺数据'},x.filter)}<small>${fmt(r.total,0)} 只</small></div>
      ${r.rows.length?`<div class="f26-grid f26-cols">${sort('code','股票')}${sort('close','收盘')}${sort('change','涨跌幅')}${sort('amount','额(亿)','f26-amount')}${sort('passed','满足项')}<span>结果</span></div>${r.rows.map(stock).join('')}`:
        `<div class="empty">${message}${x.filter!=='all'&&r.universe?action('filter','查看全部','link','all'):ui().btn('nav','前往数据中心','link','database','center17')}</div>`}
      ${r.pages>1?`<div class="pagination line">${action('page','上一页','btn',r.page-1,r.page<=1?'disabled':'')}
        <small>${esc(r.page)} / ${esc(r.pages)} 页</small>${action('page','下一页','btn',r.page+1,r.page>=r.pages?'disabled':'')}</div>`:''}`;
  }
  function markup(){
    const s=state;
    if(!s.data)return s.error?`<div class="notice">${esc(s.error)} ${action('retry','重试')}</div>`:'<div class="empty">正在读取策略…</div>';
    return `<div id="f26Error" role="alert" class="notice" ${s.error?'':'hidden'}>${esc(s.error)}</div>
      ${s.mode==='screen'?`<div class="notice f26-row f26-progress"><span role="status">${esc(s.progress)}</span>
        ${action('stop',s.stopping?'正在取消…':'取消筛选','btn','',s.stopping?'disabled':'')}</div>`:''}
      <div class="f26-body" ${s.mode?'inert':''}>${picker()}
        <div class="f26-layout"><div class="f26-stack">${editor()}${scope()}</div>
          <div class="f26-stack"><div id="f26Stale" class="notice" ${stale()?'':'hidden'}>条件或范围已更改，下方仍为上次结果。 ${action('run','重新筛选')}</div>
            <section id="f26Results" class="panel">${results()}</section></div>
        </div>
      </div>`;
  }
  function draw(){
    if(!root())return;
    root().toggleAttribute('aria-busy',!!state.mode);
    root().innerHTML=markup();
  }
  function problem(message){
    state.error=message;
    const el=$('f26Error');
    if(!el)return draw();
    el.textContent=message;el.hidden=false;el.scrollIntoView({block:'nearest'});
  }
  function changed(dirty=true){
    if(dirty){
      state.dirty=true;$('f26Status').textContent='未保存';$('f26Status').className='tag wait';
      RadarUI.Forms62.describe('formula26',describe(active()));
      if($('f26Preview'))$('f26Preview').innerHTML=preview();
    }
    state.error='';$('f26Error').hidden=true;$('f26Stale').hidden=!stale();
  }
  function valid(){
    const s=state;
    for(const side of Object.keys(sides)){
      for(const [i,c] of leaves(s.rule[side]).entries()){
        const m=metric(c.metric);
        for(const [name,min,max,title] of [['days',m.minDays,m.maxDays,'参数 N'],['value',-1e12,1e12,'阈值'],['streak',1,20,'连续周期数']]){
          const integral=name!=='value',x=c[name];
          if(Number.isFinite(x)&&x>=min&&x<=max&&(!integral||Number.isInteger(x)))continue;
          s.side=side;draw();
          problem(`${sides[side]}条件 ${i+1} 的${title}须为 ${min} 到 ${max} 之间的${integral?'整数':'数值'}。`);
          root().querySelectorAll('.f26-line[data-path]')[i].querySelector(`[name="${name}"]`)?.focus();return false;
        }
      }
    }
    for(const [key,[label,max]] of Object.entries(risk)){
      const el=root().querySelector(`[name="${key}"]`);
      if(!el.checkValidity()){problem(`${label}须在 0 至 ${max}% 之间。`);el.focus();return false;}
    }
    return true;
  }
  async function screen(change){
    const s=state;
    if(!change){
      if(!active())return problem('请先添加卖出条件。');
      if(!valid())return;
      if(!$('f26Day').checkValidity())return problem('截止日期不能晚于本地最新交易日。');
      if(s.pool==='custom'&&s.codes.trim().split(/[\s,，、;；]+/).some(c=>!/^\d{6}$/.test(c)))return problem('请填写六位股票代码，多个代码用空格或逗号分隔。');
    }
    const args=change?{...s.request,...change}:{rule:copy(s.rule),pool:s.pool,side:s.side,day:s.day,
      codes:s.pool==='custom'?s.codes:'',page:1,sort:'change',desc:true,filter:'matched'};
    s.mode='screen';s.error='';s.progress='正在检查'+sides[args.side]+'条件…';s.stopping=false;draw();
    try{
      const data=await ui().call('screen26',args);
      if(s!==state)return;
      s.result=data;s.request={...args,day:data.day,rule:copy(data.rule),page:data.page};
    }catch(e){if(s===state)s.error=e.message;}
    finally{
      if(s===state){
        s.mode='';draw();
        if(s.error)$('f26Error')?.scrollIntoView({block:'nearest'});
        else if(change?.page)$('f26Results')?.scrollIntoView({block:'start'});
        resume(s);
      }
    }
  }
  async function stop(){
    const s=state;
    s.stopping=true;draw();
    try{await ui().call('stopScreen26');}
    catch(e){if(s===state&&s.mode==='screen'){s.stopping=false;s.error=e.message;draw();}}
  }

  function dialog(mode,next){
    root().querySelector('#f26Dialog:not([open])')?.remove();
    const name=state.rule.name;
    const title={delete:'删除策略',switch:'放弃未保存的修改？',save:'保存策略',copy:'另存为',rename:'重命名策略',help:'指标说明'}[mode];
    const message=mode==='delete'?`确认删除「${esc(name)}」？删除后无法恢复。`:mode==='switch'?'切换策略将替换当前草稿，已保存的策略不受影响。':'';
    const node=document.createElement('dialog');
    node.className='modal'+(mode==='help'?' md':'');node.id='f26Dialog';node.setAttribute('aria-label',title);
    node.innerHTML=`<div class="panelTop"><h2>${title}</h2>${action('cancel',icon('close'),'dim','','aria-label="关闭"')}</div>`;
    if(mode==='help'){
      node.innerHTML+=`<div class="pad"><div class="f26-row"><input type="search" aria-label="搜索指标" placeholder="搜索名称或说明，如 RSI"><small>共 ${state.data.metrics.length} 个指标</small></div>
        <p>每侧最多 20 个条件、4 层条件组。AND 要求全部满足，OR 只需满足其中之一。连续 3 周表示最近 3 根完整周线都满足同一条件。</p>
        <div class="f26-catalog">${state.data.metrics.map(m=>`<div><b>${esc(m.label)}</b><small>${m.days?`N 为 ${esc(m.minDays)} 至 ${esc(m.maxDays)}`:'固定参数'}${m.unit?' · '+esc(m.unit):''}</small><p>${esc(m.description)}</p></div>`).join('')}</div></div>`;
      node.querySelector('input').oninput=e=>{
        const keyword=e.target.value.trim().toLowerCase();
        const entries=node.querySelectorAll('.f26-catalog>div');
        let count=0;
        entries.forEach(el=>{el.hidden=!el.textContent.toLowerCase().includes(keyword);if(!el.hidden)count++;});
        node.querySelector('.f26-row small').textContent=`共 ${count} 个指标`;
      };
    }else{
      node.innerHTML+=`<form class="pad">
        ${message?`<p>${message}</p>`:`<label class="field">策略名称（最多 32 字）<input name="name" required maxlength="32" autocomplete="off" value="${esc(mode==='copy'?name.slice(0,29)+' 副本':name)}"></label>`}
        <p role="alert" class="gold" hidden></p>
        <div class="line">${action('cancel','取消','btn')}<button type="submit" class="${message?'danger':'primary'}">${mode==='delete'?'确认删除':mode==='switch'?'放弃并切换':'确认保存'}</button></div>
      </form>`;
      node.querySelector('form').onsubmit=e=>{
        e.preventDefault();
        if(state.mode)return;
        if(mode==='switch'){node.close();next();return;}
        persist(mode,e.target);
      };
    }
    root().append(node);node.addEventListener('close',()=>node.remove(),{once:true});
    node.showModal();node.querySelector('input')?.select();
  }
  function useScope(params){
    const s=state;
    if(Object.hasOwn(sides,params.side)&&s.rule[params.side])s.side=params.side;
    if(Object.hasOwn(pools,params.pool))s.pool=params.pool;
    if(params.codes!=null)s.codes=Array.isArray(params.codes)?params.codes.join(', '):params.codes;
    if(params.code){s.pool='custom';s.codes=params.code;}
    if(params.end!=null)s.day=params.end;
  }
  function switchTo(source,incoming,params={}){
    const s=state;
    const apply=()=>{
      load(source,incoming);
      useScope(params);
      draw();
      if(source!=='draft'&&s.data.last)return screen();
    };
    if(s.dirty)dialog('switch',apply);else apply();
  }
  async function persist(mode,form){
    const s=state,name=form?.elements.namedItem('name')?.value.trim()??s.rule.name;
    const rule=copy(mode==='rename'?s.data.rules.find(r=>r.id===s.rule.id):s.rule);
    rule.name=name;
    if(mode==='copy')delete rule.id;
    s.mode='save';root().setAttribute('aria-busy','true');
    if(form)form.inert=true;
    else root().querySelector('.f26-body').inert=true;
    try{
      if(mode!=='delete'&&s.data.rules.some(r=>r.id!==rule.id&&r.name===name))throw Error('已有同名策略，请更换名称。');
      const data=await (mode==='delete'?ui().call('deleteFormula26',{id:rule.id}):ui().call('saveFormula26',{rule}));
      if(s!==state)return;
      s.data=data;s.error='';
      if(mode==='delete')load('t0');
      else{
        const matched=s.request&&keyOf(s.request.rule)===keyOf(s.rule);
        if(mode==='rename')s.rule.name=name;
        else{
          s.rule=copy(data.rules.find(r=>r.id===data.saved));s.source='r'+data.saved;s.dirty=false;
        }
        if(matched){s.request.rule=copy(s.rule);s.result.rule=copy(s.rule);}
      }
      s.mode='';draw();
    }catch(e){
      if(s!==state)return;
      const alert=form?.querySelector('[role=alert]');
      if(alert?.isConnected){alert.textContent=e.message;alert.hidden=false;}
      else problem(e.message);
    }finally{
      if(s===state){
        s.mode='';root()?.removeAttribute('aria-busy');
        if(form)form.inert=false;
        const body=root()?.querySelector('.f26-body');if(body)body.inert=false;
        resume(s);
      }
    }
  }
  async function file(mode){
    const s=state;
    if(mode==='export'&&!valid())return;
    s.mode='file';s.error='';draw();
    try{
      const data=await ui().call(mode+'Formula26',mode==='export'?{rule:copy(s.rule)}:{});
      if(s!==state)return;
      s.mode='';draw();
      if(!data.cancelled&&mode==='import'&&root()){
        const rule=copy(data.rule);delete rule.id;switchTo('draft',rule);
      }
    }catch(e){if(s===state){s.mode='';draw();problem(e.message);}}
    finally{if(s===state)resume(s);}
  }
  function resume(s){
    if(!s.next||!root())return;
    const params=s.next;delete s.next;openPage(params);
  }
  const pageHtml=()=>`<div id="formula26View" ${state.mode?'aria-busy="true"':''}>${markup()}</div>`;
  const openPage=async(params={})=>{
    const s=state,incoming=params.strategy||params.rule;
    if(s.mode){if(incoming)s.next=params;return;}
    const initial=!s.rule;s.mode='load';draw();
    try{
      const data=await ui().call('formula26');
      if(s!==state)return;
      s.data=data;
      if(initial)load('t0');
      s.mode='';draw();
      if(s.next)return resume(s);
      if(!root())return;
      if(incoming){
        const rule=incomingRule(incoming);
        if(!initial&&keyOf(rule)===keyOf(s.rule)){
          useScope(params);draw();return;
        }
        const matches=r=>keyOf(r)===keyOf(rule);
        const saved=incoming.buy&&data.rules.find(matches),template=data.templates.findIndex(matches);
        delete rule.id;
        if(saved)return switchTo('r'+saved.id,null,params);
        if(template>=0)return switchTo('t'+template,null,params);
        return switchTo('draft',rule,params);
      }
      if(initial&&data.last)return screen();
    }catch(e){if(s===state){s.mode='';s.error=e.message;draw();}}
  };
  const onMessage=msg=>{
    if(!root())return;
    if(msg.screenProgress26&&state.mode==='screen'){
      state.progress=msg.screenProgress26;
      const el=root().querySelector('.f26-progress [role=status]');if(el)el.textContent=state.progress;
    }
    if(msg.state&&!state.mode&&!state.data)openPage();
  };

  RadarUI.events.onPage('formula26', 'input',e=>{
    const el=e.target,s=state;
    if(!el.closest('#formula26View .f26-body')||s.mode)return;
    if(el.id==='f26Codes'){s.codes=el.value;changed(false);return;}
    if(el.id==='f26Day'){s.day=el.value;changed(false);return;}
    if(el.type!=='number')return;
    const row=el.closest('[data-path]'),node=row?at(row.dataset.path):s.rule;
    node[el.name]=el.value===''?'':el.valueAsNumber;changed();
  });
  RadarUI.events.onPage('formula26', 'change',e=>{
    const el=e.target,s=state;
    if(!el.closest('#formula26View .f26-body')||s.mode)return;
    if(el.id==='f26Picker'){
      const key=el.value;el.value=s.source;
      return switchTo(key);
    }
    if(el.id==='f26Pool'){s.pool=el.value;changed(false);draw();return;}
    if(el.id==='f26Day'){s.day=el.value;changed(false);draw();return;}
    const row=el.closest('[data-path]');
    if(!row||el.tagName!=='SELECT')return;
    const c=at(row.dataset.path);c[el.name]=el.value;
    if(el.name==='metric'){
      c.days=metric(c.metric).days;
      const binary=['macdGold','macdDeath','maBull'].includes(c.metric);
      c.value=binary?1:0;if(binary)c.op='=';
    }
    changed();if(el.name!=='op')draw();
  });
  RadarUI.events.onPage('formula26', 'click',e=>{
    const b=e.target.closest('#formula26View [data-f26]'),s=state;
    if(!b||b.disabled)return;
    const {f26:key,val:v}=b.dataset;
    if(s.mode){if(key==='stop'&&s.mode==='screen'&&!s.stopping)stop();return;}
    switch(key){
      case 'retry':return openPage();
      case 'cancel':return b.closest('dialog').close();
      case 'help':case 'delete':case 'rename':return dialog(key);
      case 'new':return switchTo('draft');
      case 'save':case 'copy':
        if(!valid())return;
        return key==='save'&&s.rule.id?persist('save'):dialog(key);
      case 'import':case 'export':return file(key);
      case 'side':s.side=v;draw();return;
      case 'sell':
        if(s.rule.sell){s.offSell=s.rule.sell;s.rule.sell=null;}
        else s.rule.sell=s.offSell||{logic:'all',conditions:[{...leaf(s.data.metrics[0]),op:'<'}]};
        break;
      case 'logic':{
        const node=at(b.closest('[data-group]').dataset.group);
        if(node.logic===v)return;
        node.logic=v;break;
      }
      case 'add':case 'group':{
        const node=at(v),items=leaves(active());
        const c=leaf(s.data.metrics.find(m=>!items.some(item=>item.metric===m.key))||s.data.metrics[0]);
        node.conditions.push(key==='add'?c:{logic:node.logic==='all'?'any':'all',conditions:[c]});
        changed();draw();
        const path=(v?v+'.':'')+(node.conditions.length-1)+(key==='group'?'.0':'');
        root().querySelector(`[data-path="${path}"] select`).focus();return;
      }
      case 'remove':{
        const path=v.split('.'),i=Number(path.pop());at(path.join('.')).conditions.splice(i,1);break;
      }
      case 'latest':s.day='';changed(false);draw();return;
      case 'run':return screen();
      case 'sort':return screen({page:1,sort:v,desc:v===s.request.sort?!s.request.desc:v!=='code'});
      case 'page':return screen({page:Number(v)});
      case 'filter':return screen({page:1,filter:v});
      case 'joint':
        if(!valid())return;
        return ui().navigate('joint30',{strategy:copy(s.rule),pool:s.pool,codes:s.codes,end:s.day});
      case 'tester':case 'alerts':
        if(!v&&!valid())return;
        return ui().navigate(key+'26',{strategy:copy(v?s.result.rule:s.rule),...(v?{code:v}:{}),
          ...(key==='alerts'?{side:v?s.request.side:active()?s.side:'buy'}:{})});
      default:return;
    }
    changed();draw();
  });

  RadarUI.Studio.register('formula26', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
