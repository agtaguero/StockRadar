/* One small brief on the stock page. Recommendation evidence always comes from a frozen edition. */
(() => {
  'use strict';
  const {api,e,n,delta,note,status,go,line,form,field,select,submit,btn,block,table}=Studio;
  const periods={short:[1,3,5],swing:[5,10,20],long:[60,120,250]};
  const labels={short:'短线',swing:'波段',long:'长线'};
  const stageNames={picked:'入选',reserve:'达标未入围',score:'分数不足',rule:'未达条件',missing:'缺资料',outside:'范围或交易限制',unpriced:'无收盘'};
  const reasons=(label,texts,negative=false)=>`<div class="e58-col ${negative?'caution':''}"><h3>${e(label)}</h3>${texts.length?
    '<ul>'+texts.map(t=>'<li>'+e(t)+'</li>').join('')+'</ul>':note(negative?'已核对的资料中没有触发预设反面条件。缺项仍需核实。':'现有资料中缺乏可确认的支持信号。')}</div>`;
  function facts(a,isProfile){
    const summary=`<div class="e58-together">${reasons('支持继续观察',a.support)}${reasons('需要留意的风险',a.counter,true)}</div>`;
    const records=a.items.map(i=>`<div class="e58-row">
      <div class="e58-key">${isProfile?btn('kind',i.label,'link',i.section):'<b>'+e(i.label)+'</b>'}
      ${status(i.status,i.status==='已核对'?'good':'wait')}</div>
      <div>${e(i.fact||i.gap)}${i.fact&&i.gap?note(i.gap):''}${i.source?note(window.RadarUI.sourceLabel(i.source)):''}</div></div>`).join('');
    return summary+line(status('已核对 '+a.ready+' / '+a.items.length+' 项')+note('收盘基准日 '+a.day+' · 已核对只说明资料可用。'))+
      `<div class="e58-facts">${records}</div>`+
      note('净流入来自大额成交分类估算，同行分位只比较同日同源正市盈率。公告风险词是核对线索，需查看原文。');
  }
  function profile(d){
    const a=d.evidence58;
    if(!a)return block('研究摘要',note('尚无可核实资料。'));
    return block('先看机会与疑点',note('以下只整理已有的资料。点击项目名查看明细，盘中最新报价独立显示在上方。')+facts(a,true),
      go('facts41','查证券状态','link',{code:d.code}),'w50');
  }
  function evidence(p){
    const a=p.evidence58;
    if(!a)return '';
    const detail=a.counter[0]||a.gaps[0]||'已核对 '+a.ready+' 项';
    return `<details class="w50-evidence e58-saved" data-reading50="e58-${e(p.code)}">
      <summary>当时的支持与反面依据　<small>${e(detail)}</small></summary>
      <div class="w50-v">${note('这是该版本发布时保存的资料，额外观察不改变评分。最新数据请看个股资料。')+facts(a,false)}</div>
      </details>`;
  }
  function follow(p,report,kind){
    if(!report.tracking||report.demo)return '';
    const t=report.tracking;
    const points=periods[kind].map(n=>t.targets.find(r=>r.n===n)).filter(Boolean);
    const rows=points.map(c=>{
      const row=(p.windows||[]).find(r=>r.n===c.n);
      const message=row?.issue||(row?.benchmarkIssue?'基准'+row.benchmarkIssue:window.RadarUI.sourceLabel(row?.source))||(!c.day?'待核交易日历':c.day>t.through?'等待收盘':'缺到期价格');
      return [c.n+' 日',e(c.day||'—'),n(row?.price),delta(row?.change),delta(row?.excess,' 点'),e(message)];
    });
    return `<details class="w50-evidence" data-reading50="verify58-${e(p.code)}"><summary>验证这次推荐 · ${periods[kind].join(' / ')} 日</summary>
      ${table(['观察期','到期日','价格','相对入选','超额','说明'],rows)}
      ${note('从入选收盘算起，只看后续归档价格，不计交易成本。超额以沪深 300 为参照。')}</details>`;
  }
  const names=rows=>rows.map(r=>r.name+' '+r.code).join('、')||'无';
  function changes(r,k){
    const d=r.changes58,g=d?.groups?.[k];
    if(!g)return '';
    const scope=d.changed.length?'清单、可选范围、可用数量或所需报告期有变化，名单调整也可能来自资料变化。':'';
    const m=d.method!==(r.method||1)?'两版评分方法不同。':'';
    const before=d.previous;
    return `<details class="w50-evidence" data-reading50="changes58-${e(k)}">
      <summary>与${r.day===d.day?'当日首版':e(d.day)+' 第 '+d.revision+' 版'}相比　新增 ${g.added.length} · 保留 ${g.kept} · 移出 ${g.left.length}</summary>
      <div class="w50-v">${note('新增　'+names(g.added))+note('移出　'+names(g.left))+
        note('当时可选 '+(before.eligible??'—')+' 只，本版 '+(r.coverage.eligible??'—')+' 只。'+scope+m)}
        ${btn('edition','查看对照版','link',d.day+'|'+d.revision)}</div></details>`;
  }
  const auditKey=(r,k)=>[r.day,r.revision,k].join('|');
  const matches=(s,r=s.data.report)=>!!s.audit58&&!!r&&auditKey(r,s.horizon)===auditKey(s.audit58,s.audit58.kind);
  function auditView(s){
    const d=s.audit58,r=s.data.report,k=s.horizon;
    if(!matches(s))return '';
    const coverage=r.groups[k].audit;
    const controls=form('query58',select('stage','判断结果',{all:'全部',...d.stages},d.stage)+
      field('term','核对股票',d.term,'search','maxlength="50" placeholder="名称或六位代码"')+submit('查询',false,'btn'));
    const page=line(note(n(d.total,0)+' 条 · '+(d.page+1)+' / '+d.pages)+
      btn('move58','上一页','btn',d.page-1,d.page===0)+btn('move58','下一页','btn',d.page+1,d.page+1>=d.pages));
    const items=d.items.map(a=>[
      go('profile50',a.name,'link',{code:a.code,kind:'brief'})+'<br>'+note(a.code),status(d.stages[a.stage],a.stage==='picked'?'good':''),
      n(a.grade,1),a.rank??'—',`<span class="e58-why">${e(a.reason)}${note(window.RadarUI.sourceLabel(a.source)||'')}</span>`,
      a.stage==='picked'?btn('ideaJump','入选依据','link',a.code):go('profile50','最新资料','link',{code:a.code,kind:'brief'})
    ]);
    return block('为什么没入选 · '+labels[k],line(note(r.day+' 收盘 · 第 '+r.revision+' 版 · '+
        Object.entries(stageNames).map(([j,t])=>coverage.byStage[j]?t+' '+coverage.byStage[j]:'').filter(Boolean).join('　')))+
      line(controls,page)+table(['股票','结论','分数','排名','首个未通过条件或排序依据','查看'],items,
       '本版没有匹配记录。未收到报价或未收录的证券不能推断为筛选失败。')+
      note('只列当时可核对的股票与第一处未通过条件。排名只在达标股票中比较，评分相同按代码排序。点击股票名查看最新资料。'),
      btn('hide58','收起','link'),'w50 e58-audit');
  }
  function market(s){
    const r=s.data.report,k=s.horizon,m=r.market,g=r.groups[k],a=g.audit;
    const total=r.coverage?.listed;
    const context=total&&r.coverage.complete?'清单 '+n(total,0)+' 只':'当前收盘样本';
    const desc=m.ratio!=null?'上涨占比 '+n(m.ratio,1)+'%，涨跌中位 '+n(m.median)+'%。':'暂无可比数据。';
    const message={short:'关注次日是否延续',swing:'关注均线支撑与回撤',long:'后续再核对现金流和利润增长'}[k];
    return line(status(m.trend||'样本不足')+note(context+' · '+desc+message+'。'),
      a&&!matches(s)?btn('audit58','查入选与落选','btn'):!a?note('旧版未记录逐股落选原因。'):'')+changes(r,k);
  }
  async function action(s,k,v){
    const d=s.audit58,r=s.data.report;
    if(k==='hide58'){s.audit58=null;return;}
    const query={day:r.day,revision:r.revision,kind:s.horizon};
    if(k==='query58')Object.assign(query,v);
    if(k==='move58')Object.assign(query,{page:Number(v),term:d.term,stage:d.stage});
    s.audit58=await api().call('shortlist58',query);
    requestAnimationFrame(()=>document.querySelector('#ideas50View .e58-audit')?.scrollIntoView({block:'start'}));
  }
  window.Evidence58={profile,evidence,changes,market,auditView,action,follow,matches};
})();
