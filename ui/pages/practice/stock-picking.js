/* Read-only self-test. The question contains no identity or future return.
   Notes and choices live solely in this page until leave, reset or lock. */
(() => {
  'use strict';
  const {api,e,n,delta,status,note,btn,line,block,stats,table}=RadarUI.Studio;
  const op='pickLesson50',id=i=>String(i+1).padStart(2,'0');
  const peer=p=>p.q.example?'示例':'模型';
  const fields={
    time:'报价时间',price:'价格 / 元',pct:'较昨收',amountYi:'成交额 / 亿',turnoverPct:'换手率',
    openPct:'开盘涨幅',rangePct:'振幅',location:'日内位置',pct5:'5 日涨幅',pct20:'20 日涨幅',
    volRatio:'量比',drawdown60:'距 60 日高',ma20:'20 日均价',peHint:'行情 PE',pbHint:'行情 PB',
    liveMainWan:'盘中主力 / 万',flowWan:'上日主力 / 万',roe:'加权 ROE',profitGrowth:'归母同比',
    revenueGrowth:'营收同比',debt:'负债率',margin:'毛利率'
  };
  const groups={
    '当日量价':['time','price','pct','amountYi','turnoverPct','openPct','rangePct','location'],
    '趋势估值':['price','pct5','pct20','volRatio','drawdown60','ma20','peHint','pbHint'],
    '资金财务':['liveMainWan','flowWan','roe','profitGrowth','revenueGrowth','debt','margin']
  };
  const hint={
    '当日量价':'涨幅均以昨收为基准。日内位置表示当前价在截至报价时的高低区间中的位置，100% 为最高。',
    '趋势估值':'涨幅、均价与高点取自当时可见的历史日线。量比参考前 5 日均量，行情 PE、PB 仅供参考。',
    '资金财务':'主力为数据源估算的净流入，单位万元。财务数据仅用原判断已知的披露值，归母同比指归母净利润同比变化。'
  };
  function value(k,x){
    if(x==null)return '—';
    if(k==='time')return e(x);
    if(['pct','openPct','pct5','pct20','drawdown60','profitGrowth','revenueGrowth'].includes(k))return delta(x);
    if(['flowWan','liveMainWan'].includes(k))return delta(x,'');
    if(['rangePct','turnoverPct','location','roe','debt','margin'].includes(k))return n(x)+'%';
    return n(x,k==='amountYi'&&Math.abs(x)<1?4:2);
  }
  function matrix(p){
    const cols=p.groups[p.tab],{q,chosen,sort,dir}=p;
    const order=q.rows.map((_,i)=>i).filter(i=>!p.only||chosen.has(i));
    if(sort)order.sort((i,j)=>{
      const a=q.rows[i][sort],b=q.rows[j][sort];
      if(a==null||b==null)return Number(a==null)-Number(b==null)||i-j;
      return a===b?i-j:(a<b?-1:1)*dir;
    });
    const th=(key,label)=>{
      const active=key===sort;
      const how=active?dir>0?'ascending':'descending':'none';
      const mark=key&&active?(dir>0?' ↑':' ↓'):'';
      return `<th scope="col" aria-sort="${how}"><button type="button" data-pick-sort="${key}" title="${key?'按'+label+'排序':'恢复编号顺序'}">${label}${mark}</button></th>`;
    };
    const rows=order.map(i=>`<tr><td><label class="sr-check"><input type="checkbox" aria-label="选择候选 ${id(i)}" data-pick-index="${i}"
      ${chosen.has(i)?'checked':chosen.size>=q.limit?'disabled':''}>${id(i)}</label></td>${cols.map(k=>`<td>${value(k,q.rows[i][k])}</td>`).join('')}</tr>`).join('');
    const ordered=sort&&!cols.includes(sort)?'沿用'+fields[sort]+(dir===1?'升序':'降序')+'，点编号恢复。':'';
    return `<div class="tablewrap sr-table" tabindex="0" aria-label="匿名候选"><table><thead><tr>${th('','编号')}${cols.map(k=>th(k,fields[k])).join('')}</tr></thead><tbody>${rows}</tbody></table></div>`+
      note(ordered+hint[p.tab]+' 未提供的值显示为 —。');
  }
  function question(p){
    const {q}=p;
    const tabs=Object.keys(p.groups).map(k=>`<button type="button" data-pick-tab="${k}" aria-pressed="${k===p.tab}" class="${k===p.tab?'on':''}">${k}</button>`).join('');
    const label=Object.keys(p.groups).length>1?`<div class="seg sr-tabs">${tabs}</div>`:'<h2>当日量价</h2>';
    const choose=q.rows.length===1?'选中或不选':'选 1 至 '+Math.min(q.limit,q.rows.length)+' 只或不选';
    const filter=`<label class="sr-check"><input type="checkbox" id="onlyPick50" ${p.only?'checked':''} ${!p.chosen.size?'disabled':''}>只看已选</label>`;
    const progress=`<b id="countPick50" aria-live="polite">${count(p)}</b>`;
    const reason=`<textarea id="memoPick50" rows="2" maxlength="200" autocomplete="off" aria-label="我的选股依据" placeholder="可选 · 写下判断依据或不选的理由。这段文字只在本次练习中可见。">${e(p.memo)}</textarea>`;
    const action=btn('lessonSkip','本次不选','btn','',p.chosen.size>0)+
      btn('lessonReveal','提交选择','primary','',!p.chosen.size);
    return block('',line(label,filter+progress)+
      `<div id="pickGrid50">${matrix(p)}</div>`+reason+
      line(note(`${q.rows.length} 只未持有候选 · ${choose}。点列名排序，提交后揭晓。`),action),'','w50 p50-choose');
  }
  const scored=g=>!g.total?'未选':g.mean!=null?delta(g.mean):'缺收盘';
  const size=g=>g.priced===g.total?'选 '+g.total+' 只':'收盘齐全 '+g.priced+' / '+g.total+' 只';
  const diff=d=>d==null?'不可比':delta(d,' 个百分点');
  const count=p=>'已选 '+p.chosen.size+' / '+Math.min(p.q.limit,p.q.rows.length);
  function takeaway(p){
    const a=p.answer,s=a.scores.at(-1),who=peer(p);
    const summary=stats([
      ['我的选择',scored(s.mine),size(s.mine)],[who+'买入意向',scored(s.model),size(s.model)],
      ['共同选中',s.common+' 只'],['我的涨跌幅 − '+who,diff(s.delta)]
    ]);
    const other=a.rows.map((r,i)=>({r,i})).filter(({r})=>r.buy);
    const reason=(label,why,risk='',facts=[])=>`<div><b>${e(label)}</b><span>${e(why)}${facts.length?
      note(facts.map(f=>f.label+' '+f.value+(f.asof&&f.asof!==a.now?'（'+f.asof+'）':'')).join('　')):''}${risk?note('风险 · '+risk):''}</span></div>`;
    const decisions=other.map(({r,i})=>reason(who+' · '+id(i)+' '+r.name,r.why,r.risk,r.facts)).join('');
    const why=`<div class="p50-why">${p.memo.trim()?reason('我的依据',p.memo):''}${decisions||reason(who+'未选','当时判断 · '+a.view,a.risk)}</div>`;
    const priority=r=>Number(r.chosen)*2+Number(r.buy);
    const order=a.rows.map((r,i)=>({r,i})).sort((x,y)=>priority(y.r)-priority(x.r)||x.i-y.i);
    const prices=table(['编号','股票','入选','当时 / 元','收盘 / 元','至收盘','收盘时间与来源'],order.map(({r,i})=>[
      id(i),e(r.name)+(r.code?note(r.code):''),
      r.chosen||r.buy?status(r.chosen&&r.buy?'共同选中':r.chosen?'我':who,r.chosen?'good':''):'—',
      n(r.given.price)+note(r.given.time),r.close==null?'—':n(r.close),delta(r.rate),
      r.closeTime?e(r.closeTime.slice(11))+note(RadarUI.sourceLabel(r.source)):'缺收盘'
    ]));
    const rows=a.scores.map((r,i)=>[e(r.day),scored(r.mine),scored(r.model),r.common+' 只',diff(r.delta),
      p.notes[i]?`<details><summary>查看</summary><div>${e(p.notes[i])}</div></details>`:'—']);
    const paired=`可比较 ${a.comparable} / ${a.scores.length} 日`;
    const basis='从判断报价到当日确认收盘等权计算，含未成交的买入意向，不计费用、滑点或后续操作。任一方未选或所选收盘缺失时不比较。';
    return block('判断 #'+a.number+' · '+a.now,summary+why+prices+note(basis),forward(p),'w50 p50-result')+
      block(p.q.step===p.q.total?'本次练习结果':'逐日对照',
        table(['交易日','我',who,'重合','我的涨跌幅 − '+who,'我的依据'],rows)+
        line(note('日差均值只计算可比日，不能用作账户收益或策略可靠性结论。'),forward(p)),
        status(paired)+`<b>日差均值　${diff(a.mean)}</b>`,'w50 p50-scores');
  }
  function forward(p){
    return p.q.step===p.q.total?btn('lessonDone','结束练习','primary'):btn('lessonNext','下一题','primary');
  }
  function render(s){
    const p=s.ownLesson,{q}=p;
    const mode=q.example?'离线教学 · 行情虚构，选择由人工预设':'第 '+p.source.id+' 轮实验 · 只用原始判断快照';
    const info=mode+'。不调用模型，离开后清除个人答案。';
    const extra=q.skipped?note('另有 '+q.skipped+' 个结算日无可核对的首轮候选，已跳过。'):'';
    const step='第 '+q.step+' / '+q.total+' 题';
    const bar=RadarUI.Work50.head('cloud50','自己选一次',info,status(step,'good')+btn('lessonDone','退出练习'));
    return `<div class="stack w50 c50-practice"><div class="p50-banner" tabindex="-1">${bar}${extra}</div>${p.answer?takeaway(p):question(p)}</div>`;
  }
  const release=ticket=>ticket&&api().call(op,{ticket,close:true}).catch(()=>{});
  function clear(s){
    const p=s.ownLesson;
    s.ownLesson=null;s.lessonEpoch=(s.lessonEpoch||0)+1;
    release(p?.q.ticket);
  }
  function init(q,base){
    const visible={};
    for(const [tab,cols] of Object.entries(groups)){
      const fields=cols.filter(k=>q.rows.some(r=>r[k]!=null));
      if(fields.length&&(fields.length>1||fields[0]!=='price'||tab==='当日量价'))visible[tab]=fields;
    }
    return {...base,q,chosen:new Set(),tab:'当日量价',groups:visible,sort:'',dir:1,only:false,memo:''};
  }
  async function action(s,a,v,cloud){
    const p=s.ownLesson,seq=s.seq,epoch=s.lessonEpoch;
    const valid=()=>cloud.root()&&cloud.state()===s&&s.seq===seq&&s.lessonEpoch===epoch&&s.ownLesson===p;
    const main=document.getElementById('main');
    if(a==='lessonStart'&&!p){
      const source=v==='example'?{example:true}:{id:s.data.session.id};
      clearTimeout(s.debounce);
      const top=main.scrollTop,q=await api().call(op,source);
      if(!valid())return release(q.ticket);
      s.ownLesson=init(q,{source,top,notes:[]});
    }else if(!p)return false;
    else if(a==='lessonDone'){
      clear(s);
      requestAnimationFrame(()=>{
        if(cloud.state()!==s||!cloud.root()||s.seq!==seq)return;
        main.scrollTop=p.top;
        cloud.root().querySelector('[data-do=lessonStart]')?.focus({preventScroll:true});
      });
      return;
    }else if(a==='lessonNext'&&p.answer){
      const q=await api().call(op,{ticket:p.q.ticket,next:true});
      if(!valid())return release(q.ticket);
      s.ownLesson=init(q,{source:p.source,top:p.top,notes:p.notes});
    }else if(!p.answer&&(a==='lessonReveal'||a==='lessonSkip')){
      const answer=await api().call(op,{ticket:p.q.ticket,selected:[...p.chosen],skip:a==='lessonSkip'});
      if(!valid())return false;
      p.answer=answer;p.notes.push(p.memo.trim());
    }else return false;
    main.scrollTop=0;
    requestAnimationFrame(()=>{
      if(s===cloud.state()&&s.seq===seq)cloud.root()?.querySelector('.p50-banner')?.focus({preventScroll:true});
    });
  }
  // Keep the table independent of Studio's full-page draws so an IME draft survives.
  function connect(current){
    const active=target=>{
      const s=current();
      return target.closest('#cloud50View .p50-choose')&&!s.busy&&!s.ownLesson?.answer?s.ownLesson:null;
    };
    const grid=()=>document.getElementById('pickGrid50');
    function paint(p,retain=false){
      const frame=grid(),prev=frame.firstElementChild;
      const y=retain?prev.scrollTop:0;
      frame.innerHTML=matrix(p);
      frame.firstElementChild.scrollTop=y;
    }
    RadarUI.events.onPage('cloud50', 'input',ev=>{
      const el=ev.target;
      if(el.id!=='memoPick50')return;
      const p=active(el);
      if(p)p.memo=el.value;
    });
    RadarUI.events.onPage('cloud50', 'click',ev=>{
      const el=ev.target.closest('[data-pick-tab],[data-pick-sort]');
      if(!el)return;
      const p=active(el);
      if(!p)return;
      const tab=el.dataset.pickTab;
      if(tab){
        if(p.tab===tab)return;
        p.tab=tab;
        for(const item of el.parentElement.children){
          item.setAttribute('aria-pressed',item===el);item.classList.toggle('on',item===el);
        }
        paint(p,true);
      }else{
        const k=el.dataset.pickSort;
        p.dir=k&&p.sort===k?-p.dir:k&&k!=='time'?-1:1;
        p.sort=k;
        paint(p);
        grid().querySelector(`[data-pick-sort="${k}"]`).focus({preventScroll:true});
      }
    });
    RadarUI.events.onPage('cloud50', 'change',ev=>{
      const el=ev.target;
      if(el.id!=='onlyPick50'&&!el.hasAttribute('data-pick-index'))return;
      const p=active(el);
      if(!p)return;
      if(el.id==='onlyPick50'){
        p.only=el.checked;
        paint(p);return;
      }
      const i=Number(el.dataset.pickIndex);
      if(el.checked){
        if(p.chosen.size>=p.q.limit){el.checked=false;return;}
        p.chosen.add(i);
      }else p.chosen.delete(i);
      const root=el.closest('.p50-choose');
      const only=root.querySelector('#onlyPick50');
      only.disabled=!p.chosen.size;
      root.querySelector('#countPick50').textContent=count(p);
      root.querySelector('[data-do=lessonSkip]').disabled=p.chosen.size>0;
      root.querySelector('[data-do=lessonReveal]').disabled=!p.chosen.size;
      if(p.only){
        const boxes=[...root.querySelectorAll('[data-pick-index]')],at=boxes.indexOf(el);
        if(only.disabled)only.checked=p.only=false;
        paint(p,true);
        const next=[...root.querySelectorAll('[data-pick-index]')];
        (only.disabled?root.querySelector(`[data-pick-index="${i}"]`):next[Math.min(at,next.length-1)])?.focus({preventScroll:true});
      }else{
        for(const box of root.querySelectorAll('[data-pick-index]'))box.disabled=!box.checked&&p.chosen.size>=p.q.limit;
      }
    });
  }
  RadarUI.PickLesson50={render,action,clear,connect};
})();
