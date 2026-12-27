/* A separate, offline scorecard within Daily Ideas. Never reranks a published list. */
(() => {
  'use strict';
  const {api,e,n,btn,line,block,stats,note,warn,empty,table,field,form,select,submit,tabs}=RadarUI.Studio;
  const kinds={short:'短线',swing:'波段',long:'长线'};
  const terms={short:[1,3,5],swing:[10,20,30],long:[120,250]};
  const fees={commissionBps:'佣金 · 基点',minCommission:'最低佣金 · 元',stampBps:'印花税 · 基点',transferBps:'过户费 · 基点',slippageBps:'单边滑点 · 基点'};
  const modes={replay:'历史回放',published:'真实名单'};
  const scopes={auto:'优先当时股票池',market:'当日全市场留档',local:'当日本地股票池',rebuild:'现有股票重建'};
  const states={ok:'可比较',pending:'未到期或顺延中',picks:'候选资料未齐',peers:'合格组未齐',benchmark:'缺指数开盘'};
  const trades={closed:'已卖出',marked:'按收盘估值',rejected:'未买入',rights:'权益待核',gap:'缺资料',pending:'顺延中'};
  const kindOf=h=>Object.keys(terms).find(k=>terms[k].includes(h));
  const notice=(text,count)=>count?text+' '+n(count,0):'';
  const size=v=>n(v,0);
  const qty=v=>v==null?'—':size(v);
  // A rounded zero can mask a small loss or change how a confidence limit reads.
  function number(v,digits=2){
    if(!Number.isFinite(v))return '—';
    if(v===0)return n(0,digits);
    const a=Math.abs(v);
    if(a>=10**(-digits))return n(v,digits);
    if(a<1e-6)return v.toExponential(1);
    return n(v,Math.max(4,1-Math.floor(Math.log10(a)))).replace(/0+$/,'');
  }
  const percent=v=>v==null?'—':number(v)+'%';
  function delta(v,unit='%'){
    if(v==null)return '—';
    return `<span class="${v>0?'up':v<0?'dn':'dim'}">${v>0?'+':''}${number(v)}${unit}</span>`;
  }
  const points=v=>delta(v,'');
  function reading(t){
    if(!t.n)return '';
    if(!t.filled)return '可比日的推荐均未买入，资金留作现金。';
    const amount=v=>Math.abs(v)<.0001?'不足 0.0001':' '+number(Math.abs(v));
    const result=t.net===0?'盈亏持平':(t.net>0?'盈利':'亏损')+amount(t.net)+'%';
    const direction=t.excess>0?'高':'低';
    const diff=t.excess===0?'持平':Math.abs(t.excess)<.0001?
      '略'+direction+'（差距不足 0.0001 个百分点）':direction+amount(t.excess)+' 个百分点';
    return `扣费后，推荐组平均每期${result}，${t.excess===0?'与':'比'}同日全部合格股${diff}。`;
  }
  const price=v=>v==null?'—':n(v,2);
  const tone=v=>v==='历史上落后'?'poor64':v==='证据不足'?'few64':v==='历史上领先'?'ahead64':'plain64';
  const pick=(s,mode,h)=>s.test64?.reports?.[mode]?.groups[kindOf(h)]?.find(r=>r.h===h);
  const category=(s,k)=>k==='long'?'published':s.compare64||'replay';
  const report=s=>s.test64?.reports?.[s.panel64.mode];
  function badge(s,k){
    const mode=category(s,k),r=s.test64?.reports?.[mode];
    const rows=r?.groups[k];
    const labels=rows?rows.map(p=>`<span class="${tone(p.verdict)}">${p.h} 日 · ${e(p.verdict)} <small>${size(p.n)} 天</small></span>`).join(''):
      `<span class="few64">${terms[k].join(" / ")} 日 · 证据不足 <small>0 天</small></span>`;
    const caption=s.test64?.running&&s.test64.mode===mode?'检验中':!r?'检验表现':r.basis==='demo'?'示例检验':modes[mode];
    const spoken=rows?rows.map(t=>`持有 ${t.h} 日，${t.verdict}，${size(t.n)} 天`).join('。'):
      terms[k].join('、')+' 日，证据不足，0 天';
    return `<button type="button" data-do="open64" data-value="${k}" class="score64"
      aria-label="${kinds[k]}${caption}。与同日合格组比较。${e(spoken)}" title="与同日合格组比较。天数为可比较的信号日，点开查看依据">
      <b>${caption} ${api().icon('right',13)}</b>${labels}</button>`;
  }
  function panel(s,k,mode,origin=k){
    const saved=s.test64.reports[mode];
    const draft={days:saved?.sessions||250,basis:saved?.options?.basis||'auto',end:saved?.options?.end||'',...(saved?.costs||s.test64.defaults)};
    return {mode,h:terms[k][0],origin,draft,openFees:false,openOptions:false};
  }
  const costText=c=>Object.entries(fees).map(([key,label])=>label.split(' · ')[0]+' '+c[key]+(key==='minCommission'?' 元':' 基点')).join('，');
  const help=()=>`<details class="how64"><summary>费用、成交与判断方法</summary>
    <p>每只预算 20,000 元，信号日收盘后确定名单，次日开盘按整手买入。涨停、停牌或预算不足时保留现金。持有指定天数后在开盘卖出，遇跌停、停牌或送股未上市最多顺延 5 个交易日，仍未卖出按最后有效收盘估值。分红按税前应收计，无法核对权益时不计该日。</p>
    <p>合格组为同一日通过基础筛选的全部股票，费用相同。沪深 300 按计划买卖日开盘价、不扣费。三组须齐备，按信号日等权汇总，显示每期平均数。扣费前按原开盘价和同一股数计算，扣费后含滑点。1 基点等于 0.01%。</p>
    <p>至少 60 个有效信号日、20 段互不重叠的交易并有实际买入，才判断是否领先。按日期连续抽样 3,000 次，区块为持有天数加 6。相对合格组的净超额，95% 区间跨 0 或触及 0 时未证明有效，全部低于 0 表示历史上落后，全部高于 0 表示历史上领先。各期限单独检验，未做多重比较校正。</p>
    <p>回撤按不重叠区间的结算净值计算，盘中浮亏可能更大。历史结果不代表未来。长线只统计次日开盘前保存的真实名单，历史回放不补算当时的财报。</p></details>`;
  const disclaimer=()=>note('固定公开样本 · 2023 至 2025 年，142 只可用股票。短线 1、3、5 日扣费后均落后于合格组，波段未证实优势。样本不含期内退市股，不能代表全市场。详见 F1。');
  function controls(s){
    const {mode,draft:v,openFees}=s.panel64,a=s.test64,busy=a.running;
    if(busy)return line('<strong role="status" id="auditProgress64">'+e(a.progress)+'</strong>',
      btn('stop64','停止检验','btn','',a.progress.startsWith('正在停止')));
    if(mode==='published'&&a.demo)return note('示例库没有真实名单。切换到联网库后，可检验实际保存的短线、波段与长线名单。');
    const costFields=Object.entries(fees).map(([k,label])=>field(k,label,v[k],'number',
      'step="any" min="0" max="'+(k==='minCommission'?1000000:10000)+'" required')).join('');
    const scope=mode==='replay'&&!a.demo?select('basis','股票范围',scopes,v.basis):'';
    return form('start64',`<div class="parameters64">${scope}
      ${field('days','回看交易日数',v.days,'number',`step="1" min="3" max="${a.limits.sessions}" required`)}
      ${field('end','截至收盘日',v.end,'text','maxlength="10" placeholder="最近收盘" title="留空或输入 YYYY-MM-DD"')}
      <div class="grow"></div>${submit('开始检验')}</div>
      <details class="costs64" ${openFees?'open':''}><summary>调整费用与滑点</summary>
        <div class="parameters64">${costFields}${btn('reset64','恢复默认','link')}</div>
        ${note('每个基点为 0.01%。费用只用于本次检验，不修改模拟账户与其他回测。')}</details>`,'controls64')+
      note('截止日留空取最近收盘。只读本机资料，不联网、不下单。可切到其他页面等待，停止后保留上次完整结果。');
  }
  function limits(t,r,rules){
    if(t.verdict!=='证据不足')return '';
    const min=rules.minimum[t.h],span=x=>x.toLocaleString('zh-CN');
    const missing=[];
    if(t.n<rules.signals)missing.push(`还差 ${rules.signals-t.n} 个有效信号日`);
    if(t.independent<rules.intervals)missing.push(`独立区间 ${t.independent} / ${rules.intervals} 段`);
    if(t.n&&!t.filled)missing.push('可比日期内没有模拟买入成交');
    const more=min>rules.sessions?
      `此期限仅供跟踪。至少需 ${span(min)} 个交易日，超过单次上限 ${span(rules.sessions)} 天。`:
      r.sessions<min?`即使每天都有信号且没有顺延，至少也要回看 ${span(min)} 个交易日。`:'';
    return `<div class="limits64">${note(missing.join('，')+'。'+more)}</div>`;
  }
  function whyEmpty(t,r){
    if(t.signals&&t.skips.pending===t.signals)
      return '入选的交易都还没到期或仍在顺延，请等到期后再检验。';
    if(t.skips.benchmark)
      return '缺少沪深 300 在计划买入或卖出日的开盘价。请在数据状态核对指数日线。';
    if(t.skips.peers||t.skips.picks)
      return '同日候选或合格股中有资料待核。展开逐日明细，检查缺少的行情和权益。';
    if(r.basis==='published')
      return '未找到这个期限可用的真实名单。需要在次日开盘前保存当日推荐和逐股依据，再积累后续日线。';
    if(!t.signals&&r.issues.缺当日股票池)
      return '所选日期缺少当时的股票池。可缩短范围，或改用现有股票重建。重建会漏掉已退市股票，结果可能偏高。';
    if(!r.stocks)return '股票范围内没有可回放的记录，请先在数据状态检查本机日线。';
    return '所选范围内没有可比较的信号，请展开资料缺口与剔除原因。';
  }
  function breakdown(t){
    const selected=t.selected,peers=t.peers;
    const skipped=Object.entries(t.skips).map(([key,num])=>states[key]+' '+num+' 天').join('，');
    const gap=(name,c)=>name+' '+size(c.orders)+' 笔，未买 '+size(c.rejected)+'，顺延 '+size(c.delayed)+'，仍未卖出 '+size(c.marked)+'，权益待核 '+size(c.rights)+'，缺价或状态待核 '+size(c.gap);
    const reasons=Object.entries(t.refused).map(([k,v])=>k+' '+size(v)+' 笔').join('，');
    return note('信号 '+size(t.signals)+' 日，可配对 '+size(t.n)+' 日。'+(skipped?'未计入 · '+skipped:'无未配对日期。'))+
      note(gap('全部候选',selected)) + note(gap('全部合格股',peers))+(reasons?note(reasons):'');
  }
  function ledger(p,r){
    const pages=p.detail;
    if(!pages||pages.id!==r.id||pages.h!==p.h)return '';
    const {page,rows}=pages;
    const regs=rows.map(row=>{
      const label=e(row.day)+(row.revision?' · 第 '+row.revision+' 版':'');
      const summary=`<span>${label}</span><span>${row.status==='ok'?delta(row.net):e(states[row.status])}</span>
        <span>${delta(row.peer)}</span><span>${delta(row.index)}</span><span>${points(row.excess)}</span>`;
      const items=row.orders.map(x=>[e(x.code),e(trades[x.state]),qty(x.qty),price(x.buy),price(x.sale),
        e(x.exit||'—'),x.net==null?'—':RadarUI.Studio.delta(x.net/100,' 元'),e(x.reason||'—')]);
      return `<details><summary>${summary}</summary>${note('计划买入 '+(row.buyDay||'待到期')+'，计划卖出 '+(row.due||'待到期')+'。合格组 '+size(row.peers.orders)+' 只，缺项 '+(row.peers.rights+row.peers.gap)+' 只。')}
        ${table(['代码','状态','股数','买入价','卖出价','退出或估值日','净盈亏','原因'],items,'尚未到期')}</details>`;
    }).join('');
    const pageBtn=(txt,index)=>btn('days64',txt,'btn',index,index<0||index>=pages.pages);
    return `<div class="ledger64"><div><span>信号日</span><span>推荐净收益</span><span>合格组</span><span>沪深 300</span><span>净超额（百分点）</span></div>${regs}
      ${line(note('第 '+(page+1)+' / '+pages.pages+' 页'),pageBtn('上一页',page-1)+pageBtn('下一页',page+1))}</div>`;
  }
  function results(s){
    const p=s.panel64,r=report(s);
    if(!r)return block('如何看结果',disclaimer()+help(),'','w50');
    const t=pick(s,p.mode,p.h),i=r.issues,cal=r.calibration;
    const groups=Object.entries(r.groups).map(([kind,items])=>`<div><b>${kinds[kind]}</b>${items.map(v=>
      `<button type="button" data-do="term64" data-value="${v.h}" aria-pressed="${v.h===p.h}" class="${tone(v.verdict)}">${v.h} 日 · ${e(v.verdict)} <small>${v.n} 天</small></button>`).join('')}</div>`).join('');
    const metrics=stats([['扣费后平均',delta(t.net),'扣费前 '+percent(t.gross)],
      ['比合格组（百分点）',points(t.excess),'合格组扣费后 '+percent(t.peer)],['比沪深 300（百分点）',points(t.indexExcess),'指数 '+percent(t.index)],
      ['买入成交率',percent(t.fillPct),t.filled+' / '+t.orders+' 笔 · 仅可比日']]);
    const years=table(['信号年','有效日','扣费前','扣费后','合格组','净超额（百分点）','沪深 300','回撤'],t.years.map(y=>[
      e(y.year),size(y.n),delta(y.gross),delta(y.net),delta(y.peer),points(y.excess),delta(y.index),percent(y.drawdown)]),'暂无到期样本');
    const caps=t.low==null?'区间样本不足':`相对合格组的 95% 区间 [${number(t.low,3)}, ${number(t.high,3)}] 个百分点`;
    const source=note(`${r.label} · ${r.first} 至 ${r.through} · ${size(r.stocks)} 只 · 规则 v${r.version} · 计算于 ${r.created}`);
    return block('',`<div class="results64">${line('<h2>'+kinds[kindOf(p.h)]+' · 持有 '+p.h+' 日</h2>',
        '<b class="'+tone(t.verdict)+'">对比合格组 · '+e(t.verdict)+'</b>')}${source}
      ${warn(r.warning)}<div class="periods64">${groups}</div>
      ${t.n?'<div class="reading64">'+e(reading(t))+'</div>':''}
      ${note('天数为资料齐备的信号日。同一天多只股票只计一个样本。所有历史表现都不代表未来。')}
      ${limits(t,r,s.test64.limits)}
      ${t.n?metrics:empty(whyEmpty(t,r),btn('go','数据状态','link',JSON.stringify(['quality30',{}])))}
      ${t.n?note(t.n+' 个信号日 · '+t.independent+' 个不重叠区间 · '+caps):''}
      ${t.n?note('结算最大回撤 '+percent(t.drawdown)+' · 最差一次 '+percent(t.worst)+'（'+t.worstDay+'）'):''}
      ${t.signals?breakdown(t):''}${i.估算成交额?note('成交额估算 '+size(i.估算成交额)+' 个股票日。2022 年 '+size(cal.n)+' 条校验，中位误差 '+percent(cal.median)+'，P95 '+percent(cal.p95)+'。'):''}
      ${note(costText(r.costs))}
      ${t.years.length?years:''}
      ${t.signals?btn('days64',p.detail?'收起逐日明细':'逐日明细与成交','btn',p.detail?-1:0)+ledger(p,r):''}
      <details class="how64"><summary>查看资料缺口与剔除原因</summary>
        ${note(Object.entries(i).map(([k,v])=>notice(k,v)).join('，')||'未记录其他缺口。')}</details>
      ${help()}${disclaimer()}</div>`,'','w50');
  }
  function view(s){
    const p=s.panel64,a=s.test64;
    const formBody=controls(s);
    const options=report(s)&&!a.running?
      `<details class="options64" ${p.openOptions?'open':''}><summary>调整范围与费用，重新检验</summary>${formBody}</details>`:formBody;
    return `<div class="stack audit64">${block('',line('<h2 id="auditHeading64" tabindex="-1">检验每日推荐</h2>'+tabs('source64',modes,p.mode),btn('return64','返回名单'))+
      (report(s)?'':note(p.mode==='published'?'只检验次日开盘前保存的真实名单。长线 120、250 日仅供跟踪，单次范围不足以判断领先或落后。':'用收盘时的资料检验短线和波段。长线依赖当时的财报，不做历史回放。'))+
      (!report(s)&&a.demo?note('示例数据 · 只用于练习，未接入真实市场。'):'')+options+
      (a.notice?warn(a.notice):'')+(a.note&&!a.running&&a.mode===p.mode?note(a.note):''),'','w50')}${results(s)}</div>`;
  }
  async function load(s){
    s.test64=await api().call('audit64');
    s.panel64=null;
    s.compare64=s.test64.reports.replay?'replay':s.test64.reports.published?'published':'replay';
  }
  async function action(s,a,v,locate){
    const p=s.panel64;
    const focusChoice=(action,value)=>locate(s,root=>root.querySelector(
      `[data-do="${action}"][data-value="${CSS.escape(String(value))}"]`),'nearest');
    if(a==='open64'){
      RadarUI.IdeaTape50.detach();
      s.panel64=panel(s,v,category(s,v));
      document.getElementById('main').scrollTop=0;
      locate(s,'auditHeading64','nearest');
      return;
    }
    if(a==='return64'){
      if(p.h<=30&&s.test64.reports[p.mode])s.compare64=p.mode;
      s.panel64=null;
      RadarUI.IdeaTape50.select(s);
      document.getElementById('main').scrollTop=0;
      focusChoice('open64',p.origin);
      return;
    }
    if(a==='source64'){
      s.panel64=panel(s,v==='replay'&&p.h>30?'short':kindOf(p.h),v,p.origin);
      focusChoice('source64',v);
      return;
    }
    if(a==='term64'){p.h=Number(v);p.detail=null;focusChoice('term64',v);return;}
    if(a==='days64'){
      if(Number(v)<0){p.detail=null;return;}
      const x={mode:p.mode,id:report(s).id,h:p.h,page:Number(v)};
      p.detail={...x,...await api().call('auditPage64',x)};
      requestAnimationFrame(()=>document.querySelector('.ledger64')?.scrollIntoView({block:'nearest'}));
      return;
    }
    if(a==='reset64'){Object.assign(p.draft,s.test64.defaults);p.openFees=true;return;}
    if(a==='start64'){
      const costs=Object.fromEntries(Object.keys(fees).map(k=>[k,Number(v[k])]));
      const opts={days:Number(v.days),end:v.end,basis:p.mode==='published'?'published':v.basis||'auto',costs,confirm:true};
      Object.assign(p.draft,v);
      p.openFees=false;
      s.test64=await api().call('startAudit64',opts);
      p.openOptions=false;
    }else if(a==='stop64'){
      s.test64=await api().call('stopAudit64',{id:s.test64.id});
    }
    s.test64=await api().call('audit64');
  }
  const receive=(s,msg,root,draw)=>{
    if(msg.progress64&&s.test64?.running){
      s.test64.progress=msg.progress64;
      const el=root()?.querySelector('#auditProgress64');
      if(el)el.textContent=msg.progress64;
    }
    if(msg.audit64){
      s.test64=msg.audit64;
      if(s.busy)return;
      if(s.panel64){
        s.panel64.detail=null;
        RadarUI.Work50.preserve(root,draw);
      }else{
        // A completed calculation must never recreate the live search field,
        // interrupt IME composition, or shift the selected stock.
        for(const el of root()?.querySelectorAll('.ideas65 .score64')||[]){
          const focused=el===document.activeElement,k=el.dataset.value;
          el.outerHTML=badge(s,k);
          if(focused)root().querySelector('.score64[data-value="'+k+'"]')?.focus({preventScroll:true});
        }
      }
    }
  };
  RadarUI.Assessment64={badge,view,load,action,receive};
})();
