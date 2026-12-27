/* Local text never leaves the application unless the user invokes and approves the model dialog. */
(() => {
  'use strict';
  const ui=()=>RadarUI, $=id=>document.getElementById(id), root=()=>$('language29View');
  const esc=v=>ui().esc(v), icon=(k,n=16)=>ui().icon(k,n);
  const act=(k,t,cls='link',v='',off=false)=>`<button type="button" data-l29="${k}" data-val="${esc(v)}" class="${cls}" ${off?'disabled':''}>${t}</button>`;
  const examples=[
    ['短线放量','涨幅大于2%，量比超过1.2，站上20日均线，跌破10日均线卖出，止盈12%，止损6%'],
    ['波段回踩','近20日涨幅大于0%，缩量回踩20日均线，MACD死叉卖出，止损5%，止盈15%'],
    ['日周共振','连续2日站上5日均线，周线涨幅大于0%，RSI(14)在45到75之间，跌破10日均线卖出'],
    ['行业估值','行业为银行，PE大于0，市盈率小于30，PB不超过3，ROE大于5%'],
    ['资金流向','主力净流入超过1000万，涨幅大于0%，成交额不低于3亿'],
    ['联合回测','涨幅大于0%，主力净流入大于0元，ROE大于0%，跌破10日均线卖出，止损6%']
  ];
  const pools={local:'本地股票',watch:'我的自选',positions:'手动持仓'};
  const classes={matched:'入选',all:'全部',unmatched:'未入选',missing:'缺数据'};
  const period={D:'日',W:'周',M:'月'}, ops={'>=':'≥','<=':'≤'};
  let state;
  const resetPage=()=>{
    state={data:null,text:examples[0][1],pool:'local',draft:null,result:null,model:false,confirmed:false,
      busy:'',error:'',progress:'',filter:'matched',side:'buy',next:null};
    root()?.replaceChildren();
  };
  resetPage();

  function heading(key,text,right=''){
    return `<div class="l29-row"><h2>${icon(key,18)}${text}</h2><div class="grow"></div>${right}</div>`;
  }
  function input(s){
    const d=s.data;
    const choices=Object.entries(pools).map(([k,t])=>`<option value="${k}" ${s.pool===k?'selected':''}>${t} · ${d.counts[k]} 只</option>`).join('');
    return `<section class="panel l29-input">
      ${heading('search','描述选股条件',ui().tag(ui().live()?'联网库 · 本地数据':'示例库 · 虚构数据',ui().live()?'good':'wait'))}
      <div class="l29-row l29-examples"><small>试一试</small>${examples.map(([t,text],i)=>act('example',t,s.text===text?'on':'',i)).join('')}</div>
      <textarea id="l29Text" aria-label="选股条件或策略需求" rows="2" maxlength="600" placeholder="用逗号分隔条件，例如量比大于1.2，收盘站上20日均线，止损5%">${esc(s.text)}</textarea>
      <div class="l29-row"><select id="l29Pool" aria-label="股票池">${choices}</select>
        <small>最近确认收盘 ${esc(d.last||'暂无')}</small><div class="grow"></div>
        ${act('clear','清空')}${act('strategy54','转多因子策略','btn')}${act('model',icon('spark')+'AI 生成策略','btn')}${act('parse',icon('formula26')+'本地解析','primary')}
      </div>
      <details class="l29-help"><summary>可用句式和数据口径　·　本地解析无需联网，AI 仅在确认后发送输入</summary>
        <p>用逗号或「且」连接，纯技术条件也可以用「或」。含资金、财务或行业的需求自动在本地处理。同一侧混用两种逻辑时，请在策略工坊分组。</p>
        <p>例句　涨幅在 2% 到 5% 之间，量比大于 1.5，成交额超过 5 亿元，放量突破 20 日新高，周线 MACD 金叉，KDJ 的 J 值低于 30。</p>
        <p>行业按名称精确匹配。当前行情分类包括 ${esc(d.industries.slice(0,24).join('、')||'暂无')}。财务用本地最新快照，资金须与筛选日一致。</p>
        <p>技术指标使用本地不复权收盘数据和已完成的周、月线，量比按整期成交量计算。沿用黑名单、板块设置和 ST、退市名称过滤。只检查当前股票池，无法代表全市场。</p>
        <p>「跌破 10 日均线卖出」要求发生向下穿越。「低于 10 日均线」只判断当天位置。策略工坊可编辑和保存，回测页可设置区间、费用和样本外验证。历史表现不代表未来。</p>
      </details></section>`;
  }
  function amount(v,unit){
    if(v==null)return '—';
    if(typeof v==='string')return esc(v);
    if(unit==='元'&&Math.abs(v)>=1e4){
      const scale=Math.abs(v)>=1e8?1e8:1e4;
      return esc(Number((v/scale).toPrecision(10)))+(scale===1e8?'亿':'万')+'元';
    }
    return esc(v)+esc(unit);
  }
  function describe(c){
    const [label,unit]=state.data.metrics[c.metric],u=period[c.period];
    const periodText=u?(c.days?c.days+u:u+'线'):'快照';
    if(c.metric==='priceCross'&&c.value===0&&['>','<'].includes(c.op)){
      return `<span>收盘价${c.op==='>'?'上穿':'跌破'}${esc(periodText)}均线</span><b>当期穿越</b>`;
    }
    return `<span>${esc(periodText)} ${esc(label)}${c.streak>1?' · 连续 '+c.streak+u:''}</span>
      <b>${esc(ops[c.op]||c.op)} ${amount(c.value,unit)}</b>`;
  }
  function tree(group,title){
    if(!group)return '';
    const label=group.logic==='all'?'全部满足':'任一满足';
    return `<div class="l29-group"><div class="l29-sub">${title}<small>${label}</small></div>
      ${group.conditions.map(c=>c.conditions?tree(c,'条件组'):`<div class="l29-term">${describe(c)}</div>`).join('')}</div>`;
  }
  function plan(s){
    const d=s.draft,r=d?.rule;
    if(!d)return `<section class="panel">${heading('formula26','执行条件')}<div class="empty">输入条件后，先用本地解析检查每条规则。</div></section>`;
    const disabled=s.model&&!s.confirmed, joint=RadarUI.canJoint30?.(d);
    const actions=`<div class="l29-row l29-actions">${act('run',icon('select')+'确认筛选','primary','buy',disabled)}
      ${d.canTest&&r.sell?act('run','查卖出信号','btn','sell',disabled):''}
      ${d.canTest?act('edit','策略工坊','btn','',disabled)+act('test',icon('tester26')+'带入回测','btn','',disabled):''}
      ${joint?act('joint',icon('joint30')+(r?'联合回测':'添加技术条件后回测'),'btn','',disabled):''}</div>`;
    return `<section class="panel l29-plan">
      ${heading('formula26','执行条件',ui().tag(s.model?'AI 草稿':'本地解析',s.model?'wait':'good'))}
      ${d.issues.length?`<div class="l29-warn" role="alert"><b>请修改后重新解析</b>${d.issues.map(m=>`<div>${esc(m)}</div>`).join('')}</div>`:''}
      ${r&&s.model?`<p>${esc(r.name)}</p>`:''}
      ${tree(r?.buy,'买入')}${d.extra.length?tree({logic:'all',conditions:d.extra},'快照筛选'):''}
      ${tree(r?.sell,'卖出')}
      ${r?`<div class="l29-risk">止盈 ${r.takeProfit?r.takeProfit+'%':'关闭'}　止损 ${r.stopLoss?r.stopLoss+'%':'关闭'} <small>仅回测</small></div>`:''}
      ${d.extra.length?`<div class="l29-info">本页按最新财务和同日资金筛选。${joint?(r?'联合回测按历史时点核对数据，每轮最多选 200 只。':'可带入这些条件并添加日线收涨模板，核对后再运行。'):'联合回测需有技术买入条件，且每项数据均在支持范围内。'}</div>`:''}
      ${d.notes.map(m=>`<small class="l29-note">${esc(m)}</small>`).join('')}
      ${d.issues.length?'':`${s.model?`<label class="l29-confirm"><input id="l29Confirm" type="checkbox" ${s.confirmed?'checked':''}>我已核对 AI 生成的条件及参数</label>`:''}
        ${actions}<small>筛选仅检查所选方向。回测前请在回测页核对股票池、区间和交易成本。</small>`}
    </section>`;
  }
  function evidence(c){
    const t=c.passed==null?'缺数据':c.passed?'满足':'未满足';
    return `<div class="l29-check">
      <small>${esc(c.path)}　${esc(c.asOf||'')}</small>
      <div class="l29-term">${describe(c)}</div>
      <div class="l29-row"><span>实测 ${(c.values||[c.actual]).map(v=>amount(v,c.unit)).join(' → ')}</span>
        <div class="grow"></div>${ui().tag(t,c.passed==null?'wait':c.passed?'good':'')}</div>
      ${c.reason?`<small class="gold">${esc(c.reason)}</small>`:''}</div>`;
  }
  function stock(row,i){
    const {name,code,matched,available,change,checks}=row;
    const known=ui().state().quotes.some(q=>q.code===code);
    return `<details class="l29-stock" ${i?'':'open'}>
      <summary class="l29-grid"><span><b>${esc(name)}</b><small>${esc(code)}</small></span>
        <span class="${change>0?'up':change<0?'dn':'dim'}">${ui().pct(change)}</span>
        <span>${row.passed} / ${checks.length}</span>
        <span>${ui().tag(matched?'入选':available?'未入选':'缺数据',matched?'good':available?'':'wait')}</span>${icon('down',14)}</summary>
      <div class="l29-details">${checks.map(evidence).join('')}
        <div class="l29-row">${known?ui().btn('reviewFrom20','个股诊断','link','review20',code)+ui().btn('watch',ui().starred(code)?'自选':'加自选','link','star',code):''}
          <div class="grow"></div>${state.draft.canTest?act('test','单股回测','btn',code):''}</div></div></details>`;
  }
  function results(s){
    const r=s.result,title=s.side==='sell'?'卖出信号':'选股结果';
    if(!r)return `<section class="panel">${heading('activity','选股结果')}<div class="empty l29-empty">${icon('rules21',33)}
        <p>确认筛选后，查看每只股票的判断依据。</p>
        <small>缺失的数据会单独标记，未识别的条件会暂停筛选。</small>
        ${!s.data.last?ui().btn('nav','前往数据中心','link','center17','center17'):''}</div></section>`;
    const stat=(k,t)=>`<div><small>${t}</small><b>${ui().fmt(r[k],0)}</b></div>`;
    return `<section class="panel" id="l29Results">
      ${heading('activity',title,`<small>${esc(pools[r.pool])} · ${esc(r.day)}</small>`)}
      <div class="l29-stats">${stat('matched','入选')}${stat('available','可计算')}${stat('missing','缺数据')}${stat('universe','已检查')}</div>
      <small>股票池排除 ${r.blocked+r.excluded} 只。${r.partial?'已检查股票中，'+r.partial+' 只可计算但部分指标缺失。':''}
        ${s.draft.rule?'涨跌幅取筛选日收盘。':'仅检查快照，未计算涨跌幅。'}展开核对实测值和缺失原因。</small>
      <div class="l29-row"><div class="seg">${Object.entries(classes).map(([k,t])=>act('filter',t,s.filter===k?'on':'',k)).join('')}</div>
        <div class="grow"></div><small>${r.total} 只</small></div>
      ${r.rows.length?`<div class="l29-grid l29-head"><span>股票</span><span>涨跌幅</span><span>满足项</span><span>结果</span></div>${r.rows.map(stock).join('')}`:
        `<div class="empty">${!r.universe?'股票池为空':!r.available?'缺少可计算的样本':'此分类暂无股票'}
          ${r.universe&&s.filter!=='all'?act('filter','查看全部依据','link','all'):ui().btn('nav','数据中心','link','center17','center17')}</div>`}
      ${r.pages>1?`<div class="l29-row pagination">${act('page','上一页','btn',r.page-1,r.page<=1)}<small>${r.page} / ${r.pages}</small>${act('page','下一页','btn',r.page+1,r.page>=r.pages)}</div>`:''}
    </section>`;
  }
  function markup(s){
    const error=s.error?`<div role="alert" class="notice l29-warn">${esc(s.error)}${s.data?'':act('retry','重试')}</div>`:'';
    if(!s.data)return error||'<div class="empty">读取本地指标…</div>';
    const progress=s.busy?`<div class="notice l29-row"><span role="status" id="l29Progress">${esc(s.progress)}</span><div class="grow"></div>${s.busy==='screen'?act('stop','取消筛选','btn'):''}</div>`:'';
    return `${error}${progress}<div class="l29-body" ${s.busy?'inert':''}>${input(s)}<div id="l29Content">${plan(s)}${results(s)}</div></div>`;
  }
  function draw(s){
    if(s!==state||!root())return;
    root().toggleAttribute('aria-busy',!!s.busy);
    root().innerHTML=markup(s);
  }
  async function job(s,mode,message,fn){
    s.busy=mode;s.progress=message;s.error='';draw(s);
    try{await fn();}
    catch(e){s.error=e.message||String(e);}
    finally{
      s.busy='';draw(s);
      if(s===state&&root()){
        if(s.error)root().querySelector('[role=alert]')?.scrollIntoView({block:'nearest'});
        if(s.next){const params=s.next;s.next=null;openPage(params);}
      }
    }
  }
  function resetDraft(s,text){
    Object.assign(s,{text,draft:null,result:null,error:'',model:false,confirmed:false,side:'buy',filter:'matched'});
  }
  async function parse(s,model=false){
    if(!s.text.trim())throw Error('请输入选股条件或策略需求');
    resetDraft(s,s.text);
    const text=s.text;
    const local=await ui().call('parseLanguage29',{text});
    if(s!==state)return;
    if(model&&local.snapshotIntent){
      local.notes.unshift('资金、行业和财务条件由本地解析，未发送给模型。');
      s.draft=local;
    }else if(model){
      const raw=await RadarUI.requestModel29({purpose:'strategy',text});
      if(s!==state)return;
      s.draft=await ui().call('modelLanguage29',{text,raw});
      s.model=true;
    }else s.draft=local;
  }
  function ready(s){
    return !!s.draft&&!s.draft.issues.length&&(!s.model||s.confirmed);
  }
  async function screen(s,side,filter,page){
    if(!ready(s))return;
    await job(s,'screen','正在检查选股条件…',async()=>{
      const d=s.draft,args={pool:s.pool,filter,page,side};
      let data;
      if(d.rule)data=await ui().call('screen26',{...args,rule:d.rule});
      if(s!==state)return;
      if(d.extra.length)data=await ui().call('pageLanguage29',{...args,text:s.text});
      Object.assign(s,{result:data,side,filter});
    });
    if(s===state&&!s.error)$('l29Results')?.scrollIntoView({block:'nearest'});
  }
  const pageHtml=()=>`<div id="language29View" ${state.busy?'aria-busy="true"':''}>${markup(state)}</div>`;
  const openPage=(params={})=>{
    const s=state;
    if(s.busy){if(params.text)s.next=params;return;}
    const initial=!s.data;
    return job(s,'load','正在读取股票池…',async()=>{
      s.data=await ui().call('language29');
      if(s!==state)return;
      if(typeof params.text==='string')resetDraft(s,params.text);
      if((initial||params.text)&&s.text)await parse(s);
    });
  };
  const onMessage=msg=>{
    const s=state;
    if(msg.screenProgress26&&s.busy==='screen'){
      s.progress=msg.screenProgress26;
      if($('l29Progress'))$('l29Progress').textContent=s.progress;
    }
    if(msg.state&&root()&&!s.data&&!s.busy)openPage();
  };
  RadarUI.events.onPage('language29', 'input',e=>{
    if(e.target.id!=='l29Text'||state.busy)return;
    const s=state;
    resetDraft(s,e.target.value);
    $('l29Content').innerHTML=plan(s)+results(s);
    root().querySelector('[role=alert]')?.remove();
    root().querySelectorAll('.l29-examples button').forEach((b,i)=>b.classList.toggle('on',examples[i][1]===s.text));
  });
  RadarUI.events.onPage('language29', 'change',e=>{
    const s=state;
    if(e.target.id==='l29Pool'){s.pool=e.target.value;s.result=null;draw(s);}
    if(e.target.id==='l29Confirm'){s.confirmed=e.target.checked;s.result=null;draw(s);}
  });
  RadarUI.events.onPage('language29', 'click',async e=>{
    const b=e.target.closest('#language29View [data-l29]'),s=state;
    if(!b||b.disabled)return;
    const {l29:k,val:v}=b.dataset;
    if(k==='stop'&&s.busy==='screen'){
      b.disabled=true;
      try{await ui().call('stopScreen26');}catch(err){s.error=err.message;draw(s);}
      return;
    }
    if(s.busy)return;
    switch(k){
      case 'retry':return openPage();
      case 'strategy54':return ui().navigate('strategy54',{text:$('l29Text').value,pool:$('l29Pool').value});
      case 'clear':resetDraft(s,'');draw(s);return $('l29Text').focus();
      case 'example':resetDraft(s,examples[Number(v)][1]);break;
      case 'parse':case 'model':break;
      case 'run':return screen(s,v,'matched',1);
      case 'filter':return screen(s,s.side,v,1);
      case 'page':return screen(s,s.side,s.filter,Number(v));
      case 'joint':
        if(!ready(s)||!RadarUI.canJoint30?.(s.draft))return;
        return ui().navigate('joint30',{strategy:structuredClone(s.draft.rule),extra:structuredClone(s.draft.extra),pool:s.pool});
      case 'edit':case 'test':
        if(!ready(s)||!s.draft.canTest)return;
        return ui().navigate(k==='edit'?'formula26':'tester26',{strategy:structuredClone(s.draft.rule),code:v||undefined});
      default:return;
    }
    await job(s,k,k==='model'?'等待确认或模型返回…':'正在本地解析…',()=>parse(s,k==='model'));
  });

  RadarUI.Studio.register('language29', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
