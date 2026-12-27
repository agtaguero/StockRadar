/* Five-session experiment. Only the native service owns money, model state and the clock. */
(() => {
  'use strict';
  const {api,e,n,delta,status,note,warn,btn,go,tabs,line,block,empty,field,select,submit,form,stats,table,pageTable,register}=RadarUI.Studio;
  const labels={running:'运行中',paused:'已暂停',finished:'已完成',ended:'提前结束'};
  const strategies={blend:'机器学习 + 多因子',ridge:'仅机器学习 · 岭回归'};
  const pools={sample:'内置样本',watch:'自选股',manual:'指定代码'};
  const fields={capital:'虚拟本金（元）',slots:'最多持有（只）',hold:'持有期（交易日）',stop:'止损（%）',take:'止盈（%）'};
  const cash=x=>n(x/100), gain=x=>delta(x/100,''), pp=x=>delta(x,' 个百分点');
  const hint='只用虚拟资金。未接入券商，不会提交真实订单。';
  const guide=()=>go('manual41','操作手册','link',{topic:'AI 自动交易'});
  const atTop=()=>{document.getElementById('main').scrollTop=0;};
  const mark=(v,extra='')=>`<span class="q47-mark ${extra}">${e(v)}</span>`;
  function timeline(dates,done,clock){
    return `<div class="q47-days">${dates.map((d,i)=>`<div class="${i<done?'done':d===clock?'today':''}">
      <small>${i<done?'已结算':i===4?'退出与复盘':'第 '+(i+1)+' 日'}</small><strong>${e(d.slice(5))}</strong></div>`).join('')}</div>`;
  }
  function headline(d,title,sub,actions=''){
    return `<div class="q47-header">${line(mark(d.demo?'示例数据':'联网模拟',d.demo?'demo':'')+`<h2>${e(title)}</h2>`,actions)}
      ${note(sub)}</div>`;
  }
  function rules(){
    return `<details class="q47-rules"><summary>成交规则、模型和费用</summary>
      <p>从同一股票池运行两个独立组合。每天仅用上一交易日及以前的未复权价量数据训练。岭回归预测次日开盘到再下一日开盘的涨跌幅，混合策略按机器学习 65% 和多因子 35% 评分。多因子对照独立使用趋势、波动和量能。</p>
      <p>至少需要连续 75 根有效日线。日线或本批新报价覆盖不足股票池的一半，暂停开仓。只考虑超过 50 分的标的，按排名依序买入。每只预算为本金除以仓位数，不借款、不加仓，当日卖出后不回补。</p>
      <p>仅在 09:30–11:30、13:00–14:57 接受 120 秒内的新报价。14:50 起只卖不买。按最新价估算，涨停不买、跌停不卖，买入股数不超过累计成交量的 1%。当日买入触发风控会记下原因，次一交易日起尝试卖出。第五天不新买，14:50 起尝试清仓。</p>
      <p>按股价变动触发止盈或止损。双边佣金各万分之 2.5，最低 5 元，过户费各万分之 0.1，卖出印花税万分之 5。双边滑点各万分之 5，按分取整。未模拟盘口排队、分红和送转。模型可能亏损，短期结果不能保证未来表现。</p>
    </details>`;
  }
  function setup(s){
    const d=s.data,c=s.draft||d.defaults;
    const numeric=k=>{
      const [min,max]=d.limits[k];
      return field(k,fields[k],c[k],'number',`min="${min}" max="${max}" step="1" required`);
    };
    const summary=d.demo?'用合成行情体验五个交易日的选股、成交和复盘。跟随真实行情请先切换右上角的「联网行情」。':
      '启动后自动获取日线与最新行情，在本机选股、模拟买卖，按交易日生成日报和期末复盘。';
    const actions=(d.run?btn('back','返回本轮'):'')+guide();
    const intro=headline(d,'五日量化模拟',summary,actions);
    const choices={sample:`内置样本 · ${d.sample} 只`,watch:`自选股 · ${d.watch} 只`,manual:'指定沪深 A 股代码'};
    const inputs=`<div class="q47-grid">${numeric('capital')}${select('strategy','主组合策略',strategies,c.strategy)}${select('pool','股票池',choices,c.pool)}</div>
      <label class="sr-field q47-manual" ${c.pool==='manual'?'':'hidden'}><span>1–50 只六位代码，用空格或逗号分隔</span>
      <input name="manual" maxlength="1000" placeholder="600036 000001 601318" value="${e(s.manual)}"></label>
      <div class="q47-grid risks">${['slots','hold','stop','take'].map(numeric).join('')}</div>`;
    const end=line(note('等额分仓 · T+1 · 计入费用和滑点 · 同额对照组独立核算'),submit('预览五日计划'));
    return block('',intro+form('preview',inputs+end,'q47-form'),'','q47-setup')+
      block('开始前请留意',`<div class="q47-hints"><div><b>${d.demo?'演示与联网隔离':'保持应用运行'}</b>${note(d.demo?'演示不会发出网络请求，也不会修改手工模拟账户。':'可驻留托盘。退出、锁屏保护、切换到演示或电脑休眠时不成交，回来后不补单。')}</div>
      <div><b>本机模型，无需 API 密钥</b>${note('每日滚动验证。没有合格信号时可以空仓。'+hint)}</div></div>`+rules());
  }
  function preview(s){
    const d=s.data,p=s.plan,c=p.config;
    return block('',headline(d,'确认五日计划',hint,btn('edit','返回修改'))+
      timeline(p.dates,0,d.clock.slice(0,10))+
      stats([['主组合本金',n(c.capital,0)+' 元',strategies[c.strategy]],['单只预算',n(c.capital/c.slots)+' 元','最多 '+c.slots+' 只'],
       ['持有期',c.hold+' 个交易日','第五天尝试清仓'],['止损 / 止盈',c.stop+'% / '+c.take+'%','按模拟买入价计算']])+
      `<div class="q47-list"><b>${pools[c.pool]} · ${c.codes.length} 只</b>${p.excluded?note('已排除 '+p.excluded+' 只黑名单股票'):''}${note(c.codes.join('　'))}</div>`+
      (d.demo?note('仅回放合成数据，每天模拟两次盘中报价和一次收盘，不使用联网行情。'):
       warn('确认后，即使通用自动刷新关闭，本轮也会请求所列代码和沪深 300 的公开行情。休市顺延，暂停或退出不延长周期。请保持联网库运行。'))+
      line(note('不会自动上传账本或调用大模型。'),btn('start',d.demo?'回放五个交易日':'确认启动模拟','primary'))+rules(),'','q47-setup');
  }
  function controls(s){
    const d=s.data,r=d.run,active=d.active===r.id;
    const tools=active?btn('control',r.status==='paused'?'继续运行':'暂停','btn',r.status==='paused'?'resume':'pause')+btn('control','提前结束','btn','end'):
      d.active?btn('open','查看运行中','primary',d.active):btn('new','新建模拟','primary');
    const selectRun=Object.fromEntries(d.recent.map(v=>[v.id,`第 ${v.id} 轮 · ${v.first} · ${labels[v.status]}`]));
    const action=select('runId','',selectRun,r.id)+tools+btn('export','导出复盘')+guide();
    let dialog='';
    if(active&&s.control){
      const end=s.control==='end';
      const text=end?'提前结束会按最后可用估值归档，未卖出的持仓不再交易。本轮无法恢复。':
        s.control==='pause'?'暂停后不再采集或交易。仍按原定日期结算，恢复时不会补单。':'恢复后继续使用原有股票池、交易日期及风控设置，仅接受恢复后的新报价。';
      dialog=`<div class="q47-confirm">${line(e(text),btn('cancel','取消')+btn('apply',end?'确认结束':s.control==='pause'?'确认暂停':'确认继续','primary'))}</div>`;
    }
    return line(mark(d.demo?'示例数据':'联网模拟',d.demo?'demo':'')+status(labels[r.status],r.status==='paused'?'wait':'good'),action)+dialog;
  }
  function hero(s){
    const d=s.data,r=d.run,ai=r.summary.ai,c=r.config,live=d.active===r.id;
    const cov=r.coverage[d.clock.slice(0,10)];
    const sub=live?[r.next,d.jobs.includes('learn47')?'正在下载日线并训练':r.message,
      r.updated?'最近检查 '+r.updated:'',cov?'新报价 '+cov.latest+'/'+c.codes.length+' 只':''].filter(Boolean).join(' · '):
      `${r.message} · ${r.daily.length}/5 天已结算 · ${r.weekly?.active||0} 天有盘中报价`;
    return block('',controls(s)+stats([['总权益（元）',cash(ai.equity),'本金 '+n(c.capital,0)+' 元'],
       ['净盈亏（元）',gain(ai.pnl),'浮动 '+cash(ai.floating)+' 元'],['累计收益',delta(ai.rate),'最大回撤 '+n(ai.drawdown)+'%'],
       ['可用资金（元）',cash(ai.cash),'持仓市值 '+cash(ai.market)+' 元']],'q47-numbers')+
       timeline(r.dates,r.daily.length,d.clock.slice(0,10))+note(sub)+
       (live&&cov?.failures?warn(cov.failures):'')+
       (live&&cov&&Object.keys(cov.missing).length?missingQuotes(cov):'')+
       (live&&Object.keys(r.frozen).length?warn('有持仓遇到除权除息，冻结并沿用旧价格，请核对估值。'):'')+
       line(tabs('tab',{overview:'业绩对比',ledger:'持仓与成交',model:'模型选股',report:'日报与复盘'},s.tab),
       note(`${strategies[c.strategy]} · ${c.codes.length} 只样本`)),'','q47-hero');
  }
  function missingQuotes(cov){
    const rows=Object.entries(cov.missing);
    return '<details><summary>最近未采纳的报价 · '+rows.length+' 项</summary>'+
      table(['股票或指数','未采纳原因'],rows.map(([c,x])=>[e(c==='sh000300'?'沪深 300':c),e(x)]))+'</details>';
  }
  function curve(r){
    if(!r.daily.length)return note('每天收盘确认后绘制三条累计收益曲线。');
    const series=[{name:'主组合',color:'#69abff',key:'ai'},{name:'多因子对照',color:'#f0b864',key:'factor'},{name:'沪深 300',color:'#a798ee',key:'index'}];
    const points=[{ai:0,factor:0,index:r.index.since?.startsWith(r.dates[0])?0:null},
      ...r.daily.map(d=>({ai:d.ai.rate,factor:d.factor.rate,index:d.index}))];
    const values=points.flatMap(p=>Object.values(p)).filter(Number.isFinite);
    const pad=Math.max(.1,...values.map(Math.abs))*.22;
    const top=Math.max(...values,pad),low=Math.min(...values,-pad);
    const x=i=>62+i*(605/(points.length-1)),y=v=>16+106*(top-v)/(top-low);
    const grid=[top,0,low].map(v=>`<line x1="62" y1="${y(v)}" x2="667" y2="${y(v)}"/>
      <text x="0" y="${y(v)+4}">${n(v)}%</text>`).join('');
    const paths=series.map((c,k)=>{
      let path='',dots='',missing=true;
      points.forEach((p,i)=>{
        const v=p[c.key];
        if(v==null){missing=true;return;}
        path+=(missing?'M':'L')+x(i)+' '+y(v)+' ';missing=false;
        dots+=`<circle cx="${x(i)}" cy="${y(v)}" r="${3.5-k*.5}" fill="${c.color}"><title>${c.name} · ${n(v)}%</title></circle>`;
      });
      return `<path d="${path}" stroke="${c.color}" stroke-width="2.2" stroke-dasharray="${k?'6 4':'none'}" fill="none"/>${dots}`;
    }).join('');
    return `<div class="q47-curve">${line('<b>每日累计收益</b>',series.map(c=>`<small style="color:${c.color}">● ${c.name}</small>`).join(''))}
       <svg viewBox="0 0 700 151" role="img" aria-label="两组虚拟账户及沪深 300 的每日累计收益率">
       ${grid}${paths}${points.map((_,i)=>`<text x="${x(i)}" text-anchor="middle" y="145">${i?r.dates[i-1].slice(5):'起点'}</text>`).join('')}</svg></div>`;
  }
  function overview(r){
    const cfg=r.config,idx=r.index;
    const rows=['ai','factor'].map(k=>{
      const b=r.summary[k];
      return [k==='ai'?'主组合':'多因子对照',delta(b.rate),gain(b.realized),gain(b.floating),cash(b.fees),cash(b.slippage),n(b.drawdown)+'%',b.winRate==null?'—':n(b.winRate,1)+'%'];
    });
    return block('同一股票池 · 独立记账',table(['组合','收益率','已实现','浮动','费用','滑点','最大回撤','平仓胜率'],rows)+
      line(`<b>沪深 300　${delta(r.comparison)}</b>`,note(idx.since?`${idx.since} 至 ${idx.asof} · ${idx.source}`:'等待首次有效盘中指数报价'))+
      curve(r)+note('金额单位为元。滑点已反映在成交价中，费用已扣除。回撤按实际采样计算，胜率只统计已平仓笔数。'))+
      block('本轮设置',line(e(`${pools[cfg.pool]} · 最多 ${cfg.slots} 只 · 持有 ${cfg.hold} 日 · 止损 ${cfg.stop}% · 止盈 ${cfg.take}%`))+
        note(cfg.codes.join('　'))+rules()+note(hint));
  }
  function ledger(s,r){
    const book=r[s.book],positions=Object.values(book.holdings),trades=[...book.trades].reverse();
    const head=tabs('book',{ai:'主组合',factor:'多因子对照'},s.book);
    return block('持仓与估值',table(['股票','股数','成交价','估值价','浮动盈亏','最近估值','状态'],positions.map(p=>[
        e(p.name)+note(p.code),n(p.qty,0),cash(p.price),cash(p.mark),gain(p.mark*p.qty-p.cost),e(p.asof.slice(5))+note(p.source),
        note(r.frozen[p.code]||p.trigger||(r.weekly?'按最后估值归档':'买于 '+p.opened.slice(5)))
      ]),'当前为空仓'),head)+
      block('逐笔成交',pageTable(s,'fills',['时间','股票','方向','股数','成交价','费用','净盈亏','依据'],trades,(t,i)=>[
        e(t.time.slice(5)),e(t.name)+note(t.code),status(t.side,t.side==='买入'?'bad':'good'),n(t.qty,0),cash(t.price),cash(t.fees),
        t.pnl==null?'—':gain(t.pnl),btn('fill','查看','link',trades.length-i-1)
      ],'目前没有成交。检查模型覆盖、得分和下方的受限原因。'))+
      block('最近受限原因',pageTable(s,'blocked',['日期与时间','代码','当日最后一次受限记录'],
        Object.values(book.blocks).sort((a,b)=>b.time.localeCompare(a.time)),v=>[e(v.time),e(v.code),note(v.reason)],'暂无受限记录',10));
  }
  function fill(s,i){
    const r=s.data.run,t=r[s.book].trades[i],buy=t.signal;
    const detail=buy?r.models[buy.day]?.signals[t.code]:null;
    api().modal('模拟成交依据',`<div class="q47-fill stack"><h3>${e(t.name)}　${e(t.code)} · ${e(t.side)} ${n(t.qty,0)} 股</h3>
      ${note(t.time+' · '+t.source)}<b>${e(t.reason)}</b>
      ${stats([['报价 / 成交',cash(t.quote)+' / '+cash(t.price)],['金额（元）',cash(t.amount)],['净现金变动',gain(t.cashFlow)],['余额（元）',cash(t.cash)]])}
      ${note(`佣金 ${cash(t.commission)}　过户 ${cash(t.transfer)}　印花税 ${cash(t.stamp)}　滑点 ${cash(t.slippage)} 元`)}
      ${detail?note(`信号日 ${buy.day} · 日线截至 ${r.models[buy.day].cutoff} · ${detail.source} · 机器学习 ${n(detail.ml)} 分 / 多因子 ${n(detail.factor)} 分`):
      note(`买入于 ${t.entryTime} · 本次扣除买卖费用后净盈亏 ${cash(t.pnl)} 元`)}
      ${note(hint)}</div>`);
  }
  function evidence(s,code){
    const r=s.data.run,m=r.models[modelDay(s,r)],row=m.signals[code];
    api().modal('模型证据 · '+e(code),`<div class="stack">
      ${note(`${m.version} · 截至 ${m.cutoff} · ${row.source} · ${row.bars} 根日线 · 收盘 ${n(row.prev)} 元`)}
      ${table(['特征','变换值','岭回归系数','贡献（百分点）'],m.features.map((f,i)=>[e(f),n(row.values[i],4),n(m.coefficients[i+1],4),delta(row.impact[i],'')]))}
      ${note(`截距 ${n(m.coefficients[0],4)}，合计 ${n(row.prediction,4)} 个百分点。这是历史关系估计，未扣交易成本。`)}
      ${note('训练输入摘要 SHA-256 · '+m.digest)}</div>`);
  }
  function modelDay(s,r){
    const days=Object.keys(r.models);
    return days.includes(s.selected)?s.selected:days.at(-1);
  }
  function model(s,r){
    const days=Object.keys(r.models),d=modelDay(s,r),m=r.models[d];
    if(!m)return block('滚动训练',empty(s.data.jobs.includes('learn47')?'正在获取未复权日线并训练本地模型…':'尚无模型。计划交易日 09:10 起准备日线，收盘后不补做交易。')+rules());
    const ranks=Object.entries(m.signals).sort((a,b)=>b[1].score-a[1].score||a[0].localeCompare(b[0]));
    const v=m.stats,denom=r.config.codes.length,head=select('modelDay','',Object.fromEntries(days.map(k=>[k,k+' 选股'])),d);
    const body=v?stats([['合格股票',ranks.length+' / '+denom,'截至 '+m.cutoff],
      ['样本总数',n(m.size,0),'留出验证 '+n(v.validation,0)+' 条'],['方向命中',n(v.hit)+'%','最近 20 个信号日'],
      ['平均绝对误差',n(v.mae,3),'零涨跌基线 '+n(v.baseline,3)+' 个百分点']])+
       note(`训练标签截至 ${v.labelEnd}，从 ${v.split} 起验证。剔除跨界标签，验证后用全部 ${m.size} 条样本重训当日模型。方向命中按涨与不涨计算。`)+
       (v.mae>=v.baseline?warn('这次验证的预测误差未优于零涨跌基线。保持审慎，勿把评分当作盈利概率。'):''):'';
    const exclusions=Object.entries(m.excluded);
    return block(m.version+' · 模型验证',body+
      (ranks.length*2<denom?warn('有效日线覆盖不足一半，暂停买入。交易时段内将定期重试。'):'')+
      (exclusions.length?`<details><summary>${exclusions.length} 只缺少合格训练数据</summary>${table(['股票','原因'],exclusions.map(([c,x])=>[e(c),e(x)]))}</details>`:'')+
      rules(),head)+block('按主组合得分排序',pageTable(s,'ranking',['排名','代码','主组合','机器学习','多因子','主要贡献','证据'],ranks,([c,v],i)=>[
        i+1,e(c),`<b class="${v.score>50?'blue':'dim'}">${n(v.score)}</b>`,n(v.ml),n(v.factor),note(v.why),btn('evidence','查看','link',c)
      ],'暂时没有可用信号',12),note(d===r.dates[4]?'第五日只跟踪评分，不会开仓。':'高于 50 分才会进入候选，仍须核对新报价、预算和交易限制。'));
  }
  function report(s,r){
    const w=r.weekly;
    let out=w?block(w.title,
      stats([['主组合净收益',delta(w.ai.rate),'已实现 '+cash(w.ai.realized)+' 元'],['相对多因子',pp(w.lead),'同条件独立组合'],
        ['相对沪深 300',pp(w.excess),'起止不完整时留空'],['平仓盈利笔数',w.ai.wins+' / '+w.ai.exits,'有效行情 '+w.active+' 天']])+
      line(note('平仓统计（元）'),['meanWin','meanLoss','worst'].map((k,i)=>
        '<span>'+['平均盈利','平均亏损','最大单笔亏损'][i]+'　'+(w.ai[k]==null?'—':gain(w.ai[k]))+'</span>').join(''))+
      (w.notes.length?warn(w.notes.join(' ')):'')+`<ul class="q47-review">${w.findings.map(f=>`<li>${e(f)}</li>`).join('')}</ul>`+
      table(['退出原因','平仓笔数','净盈亏（元）'],w.groups.map(v=>[e(v.reason),v.count,gain(v.pnl)]),'暂无已平仓交易'),
      btn('research','用投研助手解读','btn')):block('五日策略复盘',empty('第五个交易日收盘后自动汇总。提前结束只保留阶段结果。'));
    out+=block('逐日复盘',r.daily.length?[...r.daily].reverse().map(day=>{
      const cov=r.coverage[day.day];
      return `<details class="q47-daily"><summary>${e(day.day)}　${gain(day.ai.change)} 元　·　权益 ${cash(day.ai.equity)} 元　${day.notes.length?status('有缺口','wait'):''}</summary>
        ${note(day.narrative)}${note(`主组合持有 ${day.ai.positions} 只 · 累计收益 ${n(day.ai.rate)}% · 多因子 ${n(day.factor.rate)}% · 沪深 300 ${day.index==null?'—':n(day.index)+'%'}`)}
        ${note(`盘中采样 ${day.frames} 次 · ${day.seen} 只 · ${cov.first||'—'} 至 ${cov.last||'—'}`)}
        ${day.notes.length?warn(day.notes.join(' · ')):''}${day.ai.old.length?note('主组合未确认收盘 '+day.ai.old.join(' ')):''}
        ${day.ai.noExit?.length?note('主组合期末卖出时段缺报价 '+day.ai.noExit.join(' ')):''}
      </details>`;
    }).join(''):empty('首个交易日确认收盘后显示日报。'),
      note('未获收盘确认时，最早 15:05 按最后估值注明缺口。'));
    return out+block('运行记录',r.events.slice().reverse().map(ev=>note(ev.time+'　'+ev.text)).join('')+
      note('投研助手只接收本轮汇总。调用模型需要另外预览并确认，模型解读不会触发交易。'));
  }
  function view(s){
    const d=s.data,r=d.run,errors=d.fault?warn(d.fault):'';
    if(d.jobs.includes('demo47'))return block('回放合成行情',empty('正在逐日训练，计算两组账户的成交、盈亏与复盘…'));
    if(s.plan)return errors+preview(s);
    if(!r||s.creating)return errors+
      line(note('本地模型与多因子比较 · 使用指定股票池，不调用云端服务。'),go('cloud50','云端 AI 操盘','btn'))+setup(s);
    return errors+hero(s)+({overview:()=>overview(r),ledger:()=>ledger(s,r),model:()=>model(s,r),report:()=>report(s,r)})[s.tab]();
  }
  function resetPage(s){
    Object.assign(s,{pages:{},tab:'overview',book:'ai',control:'',plan:null,creating:false,selected:''});
  }
  const page=register('quant47',{
    initial:()=>({manual:'',tab:'overview',book:'ai'}),
    async load(s,params){
      resetPage(s);
      s.data=await api().call('quant47',params);
    },
    view,
    async action(s,act,v){
      const d=s.data,id=d.run?.id;
      if(act==='preview'){
        s.manual=v.manual||'';delete v.manual;
        for(const k in fields)v[k]=Number(v[k]);
        s.draft=v;
        s.plan=await api().call('previewQuant47',{config:v,manual:s.manual});
        atTop();
      }else if(act==='edit')s.plan=null;
      else if(act==='start'){
        s.data=await api().call('startQuant47',{config:s.draft,manual:s.manual,check:s.plan.check,confirm:true});
        resetPage(s);atTop();
      }else if(act==='new'){s.creating=true;atTop();}
      else if(act==='back')resetPage(s);
      else if(act==='tab'){s.tab=v;s.pages={};}
      else if(act==='book'){s.book=v;s.pages={};}
      else if(act==='control')s.control=v;
      else if(act==='cancel')s.control='';
      else if(act==='apply'){
        s.data=await api().call('controlQuant47',{id,action:s.control,confirm:true});
        s.control='';
      }else if(act==='open'){
        s.data=await api().call('quant47',{id:Number(v)});
        resetPage(s);atTop();
      }else if(act==='fill'){fill(s,Number(v));return false;}
      else if(act==='evidence'){evidence(s,v);return false;}
      else if(act==='export'){await api().call('exportQuant47',{id});return false;}
      else if(act==='research'){
        await api().call('researchQuant47',{id});
        if(page.state()===s&&page.root())api().navigate('ai29',{simulation:true});
        return false;
      }
    },
    receive(s,msg,draw,work,root){
      if(!msg.quantChanged47||!root())return;
      clearTimeout(s.refresh);
      const refresh=async()=>{
        if(s!==page.state()||!root())return;
        // A tiny replay can finish before the response to Start reaches the view.
        if(s.busy){s.refresh=setTimeout(refresh,150);return;}
        if(s.plan||s.creating)return;
        const run=s.data?.run,id=run?.id;
        if(id&&run.weekly&&!s.data.jobs.includes('demo47'))return;
        const seq=s.seq;
        try{
          const data=await api().call('quant47',s.data?.jobs.includes('demo47')?{}:{id});
          if(page.state()!==s||!root())return;
          if(s.seq!==seq||s.busy){s.refresh=setTimeout(refresh,150);return;}
          s.data=data;
          if(data.run?.weekly)s.control='';
          const expanded=[...root().querySelectorAll('details')].map(t=>t.open);
          const main=document.getElementById('main'),y=main.scrollTop;
          draw();
          root().querySelectorAll('details').forEach((t,i)=>{t.open=!!expanded[i];});
          main.scrollTop=y;
        }catch(err){api().toast(err.message);}
      };
      s.refresh=setTimeout(refresh,80);
    }
  });
  RadarUI.events.onPage('quant47', 'change',ev=>{
    const t=ev.target;
    if(!t.closest('#quant47View'))return;
    if(t.name==='pool')page.root().querySelector('.q47-manual').hidden=t.value!=='manual';
    if(t.name==='modelDay'){page.state().selected=t.value;page.state().pages.ranking=0;page.draw();}
    if(t.name==='runId')page.enter({id:Number(t.value)});
  });
})();
