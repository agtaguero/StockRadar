/* A model session has a separate, short-lived start ticket. Nothing in this view can reach a broker. */
(() => {
  'use strict';
  const {api,e,n,delta,status,note,warn,btn,go,line,tabs,block,empty,field,toggle,submit,form,stats,table,pageTable,register}=RadarUI.Studio;
  const {head,name,fmt,icon,pager,preserve}=RadarUI.Work50;
  const stateName={running:'运行中',paused:'已暂停',finished:'已完成',ended:'提前结束'};
  const stateTag=state=>status(stateName[state],state==='paused'?'wait':state==='ended'?'':'good');
  const category={all:'全部',trades:'决策与成交',market:'全市场初选',calls:'云端请求',issues:'异常',reports:'结算'};
  const kinds={start:'启动',consent:'本轮授权',scan:'全市场',request:'发起请求',scout:'初选判断',coverage:'覆盖情况',
    enrich:'补充资料',empty:'空仓',pause:'暂停',resume:'恢复',expire:'超时',decision:'模型判断',error:'异常',gap:'间断',
    price:'价位复查',usage:'服务用量',compare:'首轮对照',fill:'已成交',reject:'未执行',close:'日结',finish:'五日结算',end:'提前结束'};
  const kind=k=>status(kinds[k]||k,['error','reject','pause','expire','gap'].includes(k)?'wait':['fill','decision','finish'].includes(k)?'good':'');
  const sections={account:'虚拟账户',universe:'选股过程',journal:'决策记录',review:'日报与周报'};
  const fields={capital:'虚拟本金 / 元',slots:'最多持有 / 只',maxPct:'单股上限 / %',requests:'每日请求上限 / 次',batch:'每批最多 / 只',scans:'每日全市场扫描上限',tokenLimit:'每日 token 停止线 / 0 关闭',requestGap:'最短请求间隔 / 秒',outputLimit:'单次输出上限 / token'};
  const setupModel=(title='模型设置',cls='link')=>go('model29',title,cls,{from:'cloud50'});
  const practice=(sample=false)=>btn('lessonStart',sample?'自己选一次 · 示例':'自己选一次','btn',sample?'example':'archive');
  const help=()=>'<button type="button" class="link" data-help41 title="使用说明 (F1)">使用说明</button>';
  const local=()=>go('lab55','AI 历史操盘')+go('quant47','本地量化对照');
  const tagName=m=>[m.providerName,m.model].join(' · ');
  const fen=v=>v==null?'—':n(v/100);
  const pnl=v=>v==null?'—':delta(v/100,'');
  const percent=v=>v==null?'—':n(v)+'%';
  const points=v=>delta(v,' 个百分点');
  const detail=(title,html,open=false)=>`<details class="c50-more" ${open?'open':''}><summary>${e(title)}</summary>${html}</details>`;
  const pre=t=>`<pre class="c50-json">${e(typeof t==='string'?t:JSON.stringify(t,null,2))}</pre>`;
  const text=(t,cls='')=>`<div class="c50-text ${cls}">${e(t)}</div>`;
  const chips=items=>`<div class="w50-chips">${items.join('')}</div>`;
  const summaryList=rows=>`<ul class="w50-list">${rows.map(x=>`<li>${e(x)}</li>`).join('')}</ul>`;
  const viewNumber=n=>btn('number','判断 #'+n,'link',n);
  const modelLine=p=>`<div class="c50-address"><b>${e(tagName(p))}</b><span>${e(p.endpoint)}</span>${p.provider==='chatgpt'?RadarUI.Plan662.badge():''}</div>`;
  const numbered=(i,title,sub)=>`<div><span>0${i}</span><div><b>${e(title)}</b>${note(sub)}</div></div>`;
  const costs='佣金万分之 2.5，最低 5 元。卖出印花税万分之 5，过户费万分之 0.1，单边滑点万分之 5。';
  const simulation=()=>detail('模拟执行规则与风险',summaryList([
    '只使用当日沪深 A 股清单及可核实的公开行情。至少 5,000 只股票的清单且有效报价覆盖达到 80% 才可初选。缺项、停牌和无效报价会减少实际范围。',
    '每个交易日分批初选，统一复核候选与所有虚拟持仓的最新行情。模型可空仓，安排 2–60 分钟后复查。刷新报价不等于调用模型。达到请求上限后只跟踪估值。',
    '只在连续交易时段接受委托。成交需决策后 120 秒内的新报价，价格偏离超过 2.5% 时拒单。检查本地黑名单、停牌、涨跌停、最小申报量、T+1 和可用现金。默认不重复加仓，卖出按整仓处理。授权分批调仓后可追加预算和指定卖出股数。',
    costs+'成交股数不超过当日累计成交量的 1%。免费快照可能延迟，无法反映排队与真实成交深度。',
    '按北京时间运行，14:50 起新建实验从下个交易日开始。保持应用打开或驻留托盘。退出、锁定、切换行情库或更改操盘模型后须重新授权。暂停不延长实验，不追补错过的交易。',
    '期末以最新可用价格估值，不强行卖出。单周结果不足以判断模型长期能力。仅供模拟研究，无券商接口。'
  ]));
  function timeline(dates,{done=[],current='',currentLabel='进行中',later='待开市'}={}){
    const during=dates.findIndex(d=>d===current);
    return `<div class="c50-days">${dates.map((d,i)=>{
      const p=done.find(a=>a.day===d);
      return `<div class="${p?'done':i===during?'current':''}"><small>D${i+1}</small>
         <b>${e(d.slice(5))}</b>${p?pnl(p.change):note(i===during?currentLabel:later)}</div>`;
    }).join('')}</div>`;
  }
  function sessionDays({session:a,now}){
    const day=a.today.day,done=a.daily;
    // Use the recorded end time even when this archive is viewed on another date.
    if(a.status==='ended'){
      const stopped=day===a.clock.slice(0,10)?day:'';
      return timeline(a.dates,{done,current:stopped,currentLabel:'提前结束',later:'未进行'});
    }
    if(a.status==='finished')return timeline(a.dates,{done,later:'未结算'});
    if(day!==now.slice(0,10))return timeline(a.dates,{done});
    if(a.status==='paused')return timeline(a.dates,{done,current:day,currentLabel:'已暂停'});
    return timeline(a.dates,{done,current:now.slice(11,16)>='09:30'?day:''});
  }
  function studyActions(d){
    if(!d.session?.weekly)return '';
    return btn('study','同方案对照','btn')+(d.active?'':btn('reuse','复用本轮参数','link'));
  }
  function study(s){
    const d=s.study,t=d.totals;
    const top=btn('returnHistory','返回档案','link')+(s.data.active?'':btn('reuse','复用本轮参数','btn'));
    if(d.issue)return block('同方案对照',note(d.issue),top,'w50');
    const group=d.rows.length,valid=t.included;
    const summary=valid?stats([['净收益中位数',delta(t.rate),'盈利 '+t.profitable+' / '+valid+' 轮'],
      ['超额中位数',points(t.excess),'跑赢沪深 300 共 '+t.ahead+' / '+valid+' 轮'],
      ['最大单轮回撤',percent(t.worst),'各轮独立起算'],
      ['无成交',fmt(t.idle)+' 轮','含主动观望']]):note('暂无符合全部条件的轮次，请核对下方的覆盖情况。');
    const picks=t.comparedDays?note('有 '+t.comparedDays+' 日可对照首轮选股。其中 '+t.pickedBetter+
      ' 日想买入的股票表现更好，日差额中位数 '+n(t.difference)+' 个百分点。按等权价格计算，不含交易费用。'):'';
    const scope='按第 '+d.id+' 轮的服务、接口、模型、规则和参数核对最近 '+fmt(d.searched-(d.extra?1:0))+' 轮归档'+
      (d.extra?'及所选旧轮':'')+'。同组 '+fmt(group)+' 轮，其中 '+fmt(valid)+' 轮纳入。'+
      (d.legacy?'缺少可核对方案的旧档 '+fmt(d.legacy)+' 轮，未分组。':'');
    const rows=pageTable(s,'study',['轮次','计划日期','纳入情况','净收益','超额 / 点','最大回撤','费用 / 元','每日覆盖','请求异常'],
      d.rows,r=>[btn('round','第 '+r.id+' 轮','link',r.id)+note(r.id===d.id?'参照轮':'查看'),
        e(r.first)+note('至 '+r.last),r.issues.length?status('未纳入','wait')+note(r.issues.join('，')):status('已纳入','good'),
        delta(r.rate),delta(r.excess,''),percent(r.drawdown),fen(r.fees)+note(r.count+' 笔成交'),
        fmt(r.minimum)+' 只',fmt(r.errors)+' 次'],'没有同组实验',10);
    return block('同方案对照',line(status(d.model)+status('本金 '+fmt(d.capital)+' 元'),note('各轮重新授权，资金独立核算'))+
      note(scope)+summary+picks+warn('只看五日区间，不累算复利。行情环境、接口内容和同名模型均可能改变，覆盖不足的周次也可能影响结论。')+
      detail('哪些轮次可以比较',summaryList([
        '每轮五日均需完成全市场初选，取得有效判断和指数、持仓收盘。主动观望和亏损的实验照常统计。异常请求单列。',
        '首末采样分别不晚于 09:35、不早于 14:50，连续交易时段没有超过 4 分钟的断档。每日覆盖列取五天中最低的单日最大初选接收量。',
        '提前结束不纳入。日期重叠时先纳入较早开始的合格轮次。同日先取编号较小者。',
        '各轮按收盘估值，含未卖出部分、交易费用和滑点，模型费用另计。正收益与跑赢指数均按严格大于零统计。'
      ])),top,'w50 c50-study')+block('逐轮检查',rows,note('点击轮次查看原始记录。'),'w50');
  }
  function history(s){
    if(s.study)return study(s);
    const h=s.data.history;
    if(!h.total)return '';
    const body=note('按独立实验比较，时间和本金可能不同。超额为相对沪深 300 的百分点。覆盖统计只计已结算日。')+
      table(['轮次与模型','计划日期','状态与覆盖','净收益','超额 / 点','最大回撤','费用与成交','本金 / 元'],
      h.rows.map(x=>[
        btn('round','第 '+x.id+' 轮 · '+(x.id===s.data.session?.id&&!s.creating?'返回':'查看'),'link',x.id)+note(x.model||'—'),
        e(x.first)+note('至 '+x.last),stateTag(x.status)+note(`${x.days||0} 日结算 · ${x.observed||0} 日决策 · ${x.gaps||0} 日有缺口`),
        delta(x.rate)+note(x.pnl==null?'—':fen(x.pnl)+' 元'),delta(x.excess,''),percent(x.drawdown),fen(x.fees)+note((x.count||0)+' 笔'),fmt(x.capital)]))+
      (h.total>20?pager('history',h.page,Math.ceil(h.total/20),h.total):'');
    return block('实验档案',body,s.creating?'':studyActions(s.data),'w50 c50-history');
  }
  function consumption(t,limit=0){
    const measured=t.reports>0,total=(t.inputTokens||0)+(t.outputTokens||0);
    return stats([['服务商已报用量',measured?fmt(total):'—','输入及输出 token 合计'],
       ['输入 token',measured?fmt(t.inputTokens):'—',t.cacheReports?'含已报缓存 '+fmt(t.cachedTokens):''],
       ['输出 token',measured?fmt(t.outputTokens):'—'],['用量回报',fmt(t.reports||0)+' / '+fmt(t.calls),'涵盖的请求次数']])+
       (limit?note('每日停止线 '+fmt(limit)+' token，达到后或未收到用量时停止当天新请求。'):'')+
       (t.calls>(t.reports||0)?note('尚有请求未返回可核对的用量，仅合计已回报值。'):'');
  }
  function parameters(p,trial=false){
    const a=p.parameters;
    if(!a?.decide)return '';
    return note('推理参数 · '+(trial?'':'初选 '+a.scout+'，')+'交易判断 '+a.decide+'。申请的输出上限包含模型推理用量。');
  }
  // What-if calculator only. These inputs live outside both authorization forms.
  function charges(input,output,inRate,outRate,daily,projected=false){
    if([input,output,inRate,outRate].some(v=>v==null||v===''||!Number.isFinite(+v)||+v<0)||
        !Number.isSafeInteger(+input)||!Number.isSafeInteger(+output)||+input>1e9||+output>1e9||
        +inRate>1e6||+outRate>1e6)return '请补全有效的单价与用量。';
    const amount=(input*inRate+output*outRate)/1e6;
    const value=v=>v>0&&v<.0001?'不足 0.0001':v.toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:4});
    return daily?'一次约 '+value(amount)+' 美元 · 每天按 '+fmt(daily)+' 次约 '+value(amount*daily)+' 美元 · 五天约 '+value(amount*daily*5)+' 美元':
      (projected?'初选约 ':'已报用量折算约 ')+value(amount)+' 美元';
  }
  function calculator(info,budget,t){
    if(info?.plan)return budget?'':RadarUI.Plan662.badge();
    if(!budget&&!t?.reports)return '';
    const rate=info?.rates,daily=budget?.daily||0;
    const i=daily?25000:t.inputTokens,o=daily?600:t.outputTokens;
    const fields=field('inRate','输入单价 / 美元',rate?.input??'','number','min="0" step="any" placeholder="手动填写"')+
      field('outRate','输出单价 / 美元',rate?.output??'','number','min="0" step="any" placeholder="手动填写"')+
      (daily?field('inCount','假设每次输入 token',i,'number','min="1" step="1"')+
      field('outCount','假设每次输出 token',o,'number',`min="0" max="${budget.outputTokens}" step="1"`):'');
    const notice=daily?'每次输入输出均为示例，按每天用满请求数计算，实际可能更高或更低。':
      '只使用已回报的输入与输出用量，缺少用量的请求不计入。';
    return detail(daily?'试算云端费用 · 仅在本机计算':'按已报用量试算云端费用',
      `<div class="c50-cost" data-daily="${daily}" data-in="${i}" data-out="${o}">
        ${note(rate?'预填 OpenAI 在 '+rate.day+' 的标准文本公开价，每百万 token，使用前请核对当前单价。':'请填服务商每百万 token 的美元单价。')}
        <div class="sr-grid">${fields}</div>
        <output aria-live="polite">${e(charges(i,o,rate?.input,rate?.output,daily))}</output>
        ${note(notice+' 未计缓存、税费、阶梯价及其他调整。试算不会设置消费上限，也不会扣减虚拟资金。')}
      </div>`);
  }
  function updateCost(box){
    const el=k=>box.querySelector('[name="'+k+'"]'),a=el('inCount'),b=el('outCount');
    box.querySelector('output').textContent=a&&(!a.validity.valid||!b.validity.valid)?
      '请填写有效整数，假设输出不能超过本轮上限。':
      charges(a?a.value:box.dataset.in,b?b.value:box.dataset.out,el('inRate').value,el('outRate').value,+box.dataset.daily);
  }
  function startDates(d,full){
    if(!d.dates.length)return warn(d.notice)+line(note('联网行情下，在数据中心点「核验后续年度」。若通知未发布，请稍后再试。'),go('center17','核对交易日历'));
    return timeline(full?d.fullDates:d.dates,{current:d.partial&&!full?d.dates[0]:'',currentLabel:'已开盘'})+(d.partial&&!full?
      note('今天已开盘，今天算第 1 天。只从启动后观察，不会补做今天早些时候的交易。'):
      d.dates.length?note('从计划首日开盘开始观察，请保持应用运行、联网并处于解锁状态。'):'');
  }
  function available(d){
    return d.settings.ready&&!d.demo&&d.dates.length>0&&!d.trial?.running;
  }
  function schedule(s){
    const d=s.data,full=d.partial&&d.fullDates.length>0&&s.draft.full===true;
    return `<div id="dates50">${startDates(d,full)}</div>`+
      (d.partial?(d.fullDates.length?toggle('full','从下一个完整交易日开始',full):note('完整首日不可选 · '+d.fullNotice)+go('center17','核对交易日历')):'');
  }
  function reschedule(s,plan){
    const d=s.data;
    if(d.active||d.session&&!s.creating)return;
    if(!plan.partial||!plan.fullDates.length||d.dates[0]!==plan.dates[0])delete s.draft.full;
    Object.assign(d,plan);
    const section=document.getElementById('schedule50');
    if(!section)return;
    const active=section.querySelector('input[name=full]')===document.activeElement;
    section.innerHTML=schedule(s);
    section.closest('form').querySelector('[type=submit]').disabled=!available(d);
    if(active)section.querySelector('input[name=full]')?.focus({preventScroll:true});
  }
  function trialPreview(p){
    const back=btn('trialCancel','返回五日计划','btn');
    if(p.preparing||p.issue)return block('本机准备初选样本',line(p.issue?warn(p.issue):note('正在模拟 5,300 只股票的分批，只在本机计算。'),back),'','w50');
    const batch=p.kind==='scout',sample=p.packet,items=sample.rows;
    const toggleTask=tabs('trialType',{decide:'交易判断 · 2 只',scout:'批量初选'},p.kind);
    const explain=batch?
      text('按 5,300 只虚构股票分成 '+fmt(sample.parts)+' 批。仅发送第 '+sample.part+' 批的 '+fmt(items.length)+' 只，用于检查上下文和回答格式。')+
      note('代码均为占位符。示例行情与对应公司无关。批量测试的费用可能较高。')+
      line(note('本次最多入围 '+sample.limit+' 只，只显示前三行。可展开完整示例。'),btn('batchSize','调整每批数量','link')):
      text('用两只虚构股票检查模型能否按操盘格式返回一份判断，并验证它引用的指标。不会发出初选请求或启动五日实验。');
    const rows=batch?items.slice(0,3).map(row=>Object.fromEntries(sample.columns.map((k,i)=>[k,row[i]]))):items;
    const effort=batch&&p.parameters?.scout?note('推理参数 · 初选 '+p.parameters.scout+'。输出上限包含推理用量。'):batch?'':parameters(p,true);
    return block('用示例试一次',modelLine(p.model)+toggleTask+
      line(status('1 次模型调用','wait')+status('只发虚构样本')+status('不会产生模拟委托'))+
      explain+table(['示例','价格 / 元','涨跌幅','成交额 / 亿'],rows.map(r=>[e(r.name),n(r.price),delta(r.pct),n(r.amountYi)]))+
      note('固定指令和示例约 '+fmt(p.chars)+' 字符，另有协议开销。'+(p.model.provider==='chatgpt'?'请求会使用套餐或余额。':'最多申请 '+fmt(p.outputLimit)+' 个输出 token。')+'独立于五日计划的请求上限。')+effort+
      (sample.priceReview?note('本次也会检查提前复查的回答格式。'):'')+
      (sample.rebalance?note('本次也会检查分批调仓格式，每笔分别注明预算和卖出股数。'):'')+
      detail('查看完整示例与指令',pre(p.system)+pre(sample)+(p.schema?pre(p.schema):note('此模型将在本地核验返回格式。')))+
      form('trialConfirm',toggle('trialFee',batch?'我同意向上述服务发送这批虚构股票，了解大批量输入可能产生较高费用。':'我同意向上述服务发送一次示例，了解服务商可能计费。')+
        line(back,submit('确认发送一次',true)),'c50-form'),
        '','w50 c50-authorize');
  }
  function trialState(d){
    const t=d.trial,r=t?.report;
    if(t?.preparing)return note('正在本机生成虚构样本，未请求模型。');
    if(t?.running)return line(status('正在等待一次示例判断','wait')+note('已发出的请求可能产生费用。'),btn('trialStop','停止测试','btn'));
    if(!r)return '';
    const batch=r.kind==='scout',u=r.usage,result=r.ok?status('示例通过 · 回答格式有效','good'):status('示例未通过','wait');
    let hint='';
    if(batch&&r.ok&&u?.inputTokens){
      const tokens=(u.inputTokens+u.outputTokens)*r.parts,rates=r.parameters?.rates;
      const cost=rates?'按 '+rates.day+' 标准文本价，'+charges(u.inputTokens*r.parts,u.outputTokens*r.parts,rates.input,rates.output,0,true)+'。':'';
      hint=note('如 '+fmt(r.parts)+' 批都用这么多，一轮初选约 '+fmt(tokens)+' token。'+cost+'未计后续交易判断、重选、缓存或税费。真实用量随数据和回复变化。');
    }
    const check=batch?'只检查了这一次批量初选。连续请求的限速、实际投资表现仍需单独验证。':
      '小请求已验证。还可以在「用示例试一次」中测试一批虚构股票的初选。';
    return line(result+note((batch?'批量初选 · '+fmt(r.rows)+' 只':'交易判断')+(r.seconds!=null?' · '+n(r.seconds)+' 秒':'')))+
      (r.issue?warn(r.issue):'')+hint+(r.ok?note(check):batch?note('可核对上下文和限速，或在五日计划里减小每批数量。'):'')+
      detail('查看示例结果与用量',(r.answer?reasoning(r.answer,true):'')+
        (u?.inputTokens!=null?consumption({...u,calls:1}):note('没有可核实的用量回报。')));
  }
  function poolInfo(s){
    const badge=api().state().workBadge50||{},r=badge.poolCheck;
    const task=RadarUI.Work50.jobs(['checkPool50']);
    if(badge.progress?.checkPool50)return task;
    const check=btn('checkPool50',r?'重新检查':'联网检查股票池','btn','',false,'refresh');
    if(!r||task)return task+line(note('先看多少只符合初选条件。只查询公开清单和行情，无需密钥。'),check);
    const c={...s.data.defaults,...s.draft},strict=c.strictCoverage===1;
    const eligible=!r.stale&&r.enough&&(!strict||r.strict);
    const stage=r.live?'盘中样本':'上次收盘样本';
    const headline=status(stage,r.live?'':'wait')+' '+e(r.day)+'　'+status(fmt(r.valid)+' / '+fmt(r.listed)+' 只符合条件',eligible?'good':'wait');
    const reasons=Object.entries(r.excluded).map(([k,v])=>k+' '+fmt(v)+' 只');
    const sources=Object.entries(r.providers).map(([k,v])=>api().sourceLabel(k)+' '+fmt(v)+' 只');
    const counts=`清单 ${fmt(r.listed)} 只，取得报价 ${fmt(r.quoted)} 只。未取得 ${fmt(r.missing)} 只有效报价，其中 ${fmt(r.noTrades)} 只无成交。`;
    const detailText=note('检查于 '+r.checked+' · '+RadarUI.sourceLabel(r.source)+' '+r.directoryDay+' · '+sources.join('、'))+
      note(counts)+note(reasons.length?'报价中另排除 · '+reasons.join('、'):'已取得的报价均符合检查条件。')+
      note('本次没有请求模型。正式初选会重新核实当天的名录和盘中行情，数量可能变化。');
    let message='';
    if(r.stale)message=note('上次检查时间 '+r.checked+'。该样本已过期，请重新检查当前覆盖。');
    else if(!r.enough)message=warn('样本中符合条件的股票不足八成，正式初选遇到该情况会等待重查。');
    else if(!r.strict)message=note(strict?'已选择至少 5,000 只。正式初选若不足，会等待 15 分钟再查。':'样本不足 5,000 只。勾选下方的严格数量要求后，数量不足会等待重查。');
    if(eligible){
      const min=r.parts+1,requests=Number(c.requests);
      const text=`按每批最多 ${fmt(r.batch)} 只，本次样本分 ${r.parts} 批，初选和首次判断至少需要 ${min} 次请求。`;
      message+=Number(c.batch)!==r.batch?note('每批数量已更改，重新检查可核对当前批数。'):
        requests<min?warn(text+'超过当前每日请求上限。'):note(text+'授权前还会按完整清单估算。');
    }
    return line(headline,check)+message+detail('核对报价覆盖与排除原因',detailText);
  }
  function paintPool(s){
    const box=document.getElementById('poolCheck50');
    if(!box||!s.data)return;
    const html=poolInfo(s);
    if(box.lastContent===html)return;
    const open=box.querySelector('details')?.open;
    box.lastContent=html;box.innerHTML=html;
    if(open&&box.querySelector('details'))box.querySelector('details').open=true;
  }
  function start(s){
    const d=s.data,c={...d.defaults,...s.draft},m=d.settings;
    const badge=d.demo?'示例库 · 仅预览':m.ready?'模型已配置，待本轮授权':'尚未配置云端模型';
    const reason=d.demo?'切换至联网行情，使用公开市场报价运行实验。':m.ready?tagName(m):m.reason;
    const action=d.demo?api().btn('switchDesk50','切换联网','primary','database'):setupModel(m.ready?'更换模型':'配置云端模型',m.ready?'btn':'primary');
    const headline=`<div class="c50-title"><div>${status('独立模拟账户','good')}${status('沪深 A 股')}${status('5 个交易日')}</div>
      <h2>让云端模型独立操盘一周</h2>
      <p>模型从全市场挑选候选，自主决定买卖、仓位和复查时间。每次判断保留理由、风险和当时的数据。</p></div>`;
    const explainer=`<div class="c50-steps">${numbered(1,'连接云端模型','订阅登录或使用 API')}
      ${numbered(2,'核对预算与授权','仅本轮可自动调用，随时暂停')}
      ${numbered(3,'回看判断与盈亏','对比沪深 300，逐笔查验依据')}</div>`;
    const hero=block('',`<div class="c50-cover">${headline}<div class="c50-principal">
      ${note('起始虚拟资金 · 元')}<strong id="capital50">${fmt(c.capital)}</strong>${note('仅限模拟 · 无实盘交易')}</div></div>`+explainer,
      '','w50 c50-hero');
    const sample=m.ready&&!d.demo&&!d.active&&!d.trial?.running?btn('trialAsk','用示例试一次','btn'):'';
    const lesson=!d.active&&!d.trial?.running?practice(true)+btn('example','看示例周报','btn'):'';
    const check=d.demo?'':`<div id="poolCheck50" aria-live="polite">${poolInfo(s)}</div>`;
    const connect=block('',head('cloud50',badge,reason,lesson+sample+action+help())+(m.provider==='chatgpt'?RadarUI.Plan662.badge():'')+check+trialState(d)+
      (s.trialNote?note(s.trialNote):''),
      '','w50');
    const input=k=>field(k,fields[k],c[k],'number',`required step="1" min="${d.bounds[k][0]}" max="${d.bounds[k][1]}"`);
    const controls=form('preview',`<div class="c50-form" id="schedule50" aria-live="polite">${schedule(s)}</div><div class="sr-grid">${['capital','slots','maxPct','requests'].map(input).join('')}</div>`+
      toggle('strictCoverage','合格股票达到 5,000 只才初选，数量不足时等待 15 分钟再核对',c.strictCoverage===1)+
      RadarUI.Forms62.fold('model50','提前复查与分批调仓',
        toggle('priceReview','允许模型设定观察价位，满足条件可提前调用模型，计入当日上限',c.priceReview===1)+
        toggle('rebalance','允许分批调仓，模型可追加买入或卖出部分可卖股数',c.rebalance===1),permissions62(c))+
      detail('调整初选批次、每日扫描与模型用量',`<div class="sr-grid">${input('batch')+input('scans')+input('requestGap')+input('tokenLimit')+(m.provider==='chatgpt'?'':input('outputLimit'))}</div>`+
        toggle('liveFlow','判断前核对候选和模拟持仓的盘中资金，额外查询东方财富',c.liveFlow===1)+
        note(m.provider==='chatgpt'?'套餐由服务端控制输出长度。按实际回报核对每日 token 停止线。':'单次输出默认 2,048，允许 2,048–8,192。若模型经常截断可调高上限，费用和等待时间也可能增加。')+
        note('将扫描上限调到 2 或 3 轮时，模型可申请再选。整轮没有入围且空仓时，最后一批也可约定 2–60 分钟后重选。每批按一次请求计。')+
        note('服务商限速时可把最短间隔调到 30 或 60 秒，限制上下文时可减小批次。停止线为当天输入与输出 token 合计。收到回复后才检查，可能超出。启用后若未收到用量，也停止当天新请求。'))+
      line(note(m.provider==='chatgpt'?'预览不使用额度。确认后按 ChatGPT 套餐和余额设置执行。':'预览不会发起模型请求。费用由账号服务商收取。'),local()+submit('预览本轮授权',!available(d))),'c50-form');
    const copied=s.creating&&s.draft.from?line(note('已带入第 '+s.draft.from+' 轮的计划参数。按当前日期重新排期，持仓与授权均不沿用。'+
      (sameModel(d)?'请再次核对模型与费用。':'当前模型未配置或与原方案不同，请核对本轮要使用的服务和模型。')),
      btn('defaults','恢复默认参数','link')):'';
    return hero+connect+block('五日计划',copied+controls+simulation(),s.data.session?btn('round','返回实验','link',d.session.id):note('北京时间 · 模型可自主观望'),'w50')+history(s);
  }
  const permissions62=c=>'提前复查'+(c.priceReview===1?'已选':'未选')+' · 分批调仓'+(c.rebalance===1?'已选':'未选');
  const expiredPlan=()=>warn('授权预览已过期或日期已变化，本次未授权。请返回并重新核对计划。');
  function expirePreview(root){
    const notice=root.querySelector('#expiredPlan50'),consent=root.querySelector('form[data-submit=consent]');
    if(notice)notice.innerHTML=expiredPlan();
    if(consent)consent.innerHTML=expiredPlan()+line(btn('cancel','返回核对','btn'));
  }
  function preview(s){
    const p=s.preview,m=p.model,c=p.config,b=p.budget;
    const usage=stats([['每日最多',fmt(b.daily)+' 次','含初选、交易判断和失败请求'],['五日上限',fmt(b.weekly)+' 次','恢复后不重置已用额度'],
      ['预计每轮初选',fmt(b.batches)+' 批',p.listed?`按最近清单 ${fmt(p.listed)} 只估算`:'暂按 5,300 只估算'],['单轮初选输入','约 '+n(b.estimate/1e4,1)+' 万字','按字符估算，实际以服务商为准']]);
    const confirm=form('consent',p.expired?expiredPlan()+line(btn('cancel','返回核对','btn')):toggle('costs','我了解所选云服务可能计费，并同意本轮按以上范围自动发送数据。')+
      line(note('核对有效期 5 分钟。可随时暂停，已发出的请求可能产生费用。'),
        btn('cancel','取消','btn')+submit(p.id?'重新授权并恢复':'授权并启动五日模拟',true)),'c50-form');
    return block('',head('cloud50',p.id?'恢复第 '+p.id+' 轮':'核对五日实验授权',p.dates.join('　'),btn('cancel','返回','btn'))+
      `<div id="expiredPlan50" role="alert">${p.expired?expiredPlan():''}</div>`+
      (p.partial?warn('今天已经开盘，第一天将只观察剩余时段。若希望观察完整五日，可返回选择下一个完整交易日。'):p.full?note('从 '+p.dates[0]+' 开盘开始，今天不调用模型。'):'')+
      modelLine(m)+usage+parameters(p)+calculator(p.parameters,b)+
      note(`两次自动请求至少间隔 ${fmt(c.requestGap)} 秒。按 ${fmt(b.batches)} 批计算，从首批初选到首次交易判断至少需 ${fmt(b.minSeconds)} 秒。另需采集行情和等待答复。`)+
      note(c.strictCoverage?'需要至少 5,000 只合格股票。开盘成交不足、行情延迟或风险排除可能使整天无法初选。':'要求清单至少 5,000 只且有效覆盖达到八成。实际交给模型的股票可能少于 5,000 只。')+
      note(c.rebalance?'分批调仓已开启。追加时按持仓市值与含费成本较高者占用单只额度。模型须指定卖出股数，按先买先卖分摊成本。当日新增部分仍受 T+1 限制，每笔单独收费。':'不重复加仓。卖出时按整仓处理。')+
      (c.liveFlow?note('允许额外查询候选和模拟持仓的公开盘中资金。仅在与独立报价相符时向模型附上当日累计主力、大单、超大单净额及时间。查不到仍可判断，模型输入可能增加。'):'')+
      (c.priceReview?note('已允许提前复查。每次判断最多提出 3 个价位，2 分钟后约每 45 秒抽样。连续两笔新报价满足才可提前询问一次，计入费用和当日额度。价位不能直接成交，午休、暂停、到期即失效。'):'')+
      (c.scans>1?note('允许模型安排再次初选，包括整轮没有入围且空仓后重选。每批均消耗请求次数。'):'')+
      note(m.provider==='chatgpt'?'使用 ChatGPT 套餐和 Responses 接口，按本地规则逐项检查。':p.structured?'使用 OpenAI 结构化输出及本地逐项检查。':'使用 Chat Completions 接口及本地逐项检查。')+
      (c.tokenLimit?note('每日停止线 '+fmt(c.tokenLimit)+' token。收到回报后达到或缺用量时停止当天新请求。最后一次可能越线。'):'')+
      warn(m.provider==='chatgpt'?'本轮使用 ChatGPT 套餐或余额，额度与其他请求共享。请先核对使用限制。暂停和退出期间不补单。':'请求次数上限无法限制实际账单。请先在服务商处核对模型单价及预算。每次最多申请 '+fmt(b.outputTokens)+' 个输出 token。暂停和退出期间不补单。')+
      chips([status('虚拟本金 '+fmt(c.capital)+' 元'),status('最多 '+c.slots+' 只'),status('单只 ≤ '+c.maxPct+'%'),
        status('每批 ≤ '+c.batch+' 只'),status('每日全市场 ≤ '+c.scans+' 轮'),...(p.id?[status('当日剩余 '+p.remaining+' 次')]:[])])+
      summaryList(['自动请求会发送沪深股票名称、代码、带时间的公开行情、交易所行业门类与同业比较、入围价和变化、可用财务及技术指标（含报告期、披露日、归母与扣非利润、每股指标）、沪深 300 和本轮虚拟账本。',
        '做交易判断时，可附同一份公开报价的买一、卖一、价差、五档买卖量和委比。仅取判断前 30 秒内的完整盘口，挂单可能取整或撤销，不用于模拟成交。',
        '入围后会查询候选与模拟持仓的日线、资金和公开公告。上次收盘主力净额以东方财富估算为准。公告仅发送采集时间、样本数量和标题关键词计数。',
        '复查持仓时，可附上最早和最近剩余买入批次的已核实指标、时间、数量、价格及持仓采样高低点。不传旧的判断原文。'+
        '交易判断会附上本轮估值与盈亏、模拟持仓、最近十笔成交和上次委托结果。只发送固定结果类别，不回传模型原文和本地拒单详情。',
        '不发送你的手工持仓、自选备注、私人日志。授权凭据仅用于认证。模型建议需通过本地校验，无法操作真实资金。',
        '授权仅适用于本轮、此模型和当前会话。请保持联网并让应用运行或驻留托盘，重启后需要重新授权。'])+
      detail('核对模型指令与可发送的指标',chips(Object.values(p.fields).map(t=>status(t)))+pre(p.scouts)+pre(p.decisions))+
      runtime(p.runtime)+simulation()+confirm,'','w50 c50-authorize');
  }
  function runtime(r,showLinks=false){
    if(!r)return '';
    const location=r.hide?'关窗后转入托盘':r.tray?'关窗可选择转入托盘':'无系统托盘，关窗可选择最小化';
    const mode={full:'本地及全市场复盘',local:'仅自动本地复盘',off:'每日自动复盘已关闭'}[r.review];
    const tip=r.review==='full'?'收盘复盘会尝试核对当天全市场初选。':'要比较初选和未入围股票，请在收盘复盘页开启全市场更新，或在盘后手动更新。';
    const privacy=r.secure&&r.idle?warn('加密库闲置 '+r.idle+' 分钟会自动锁定并暂停实验，解锁后需要重新授权。'):'';
    return `<div class="c50-runtime">
      ${line(chips([status(location),status(mode),...(r.secure?[status(r.idle?'自动锁定已开启':'加密资料库')]:[])]),
        showLinks?go('review50','复盘设置')+(r.secure?go('vault41','锁定设置'):''):'')}
      ${privacy}${note('请保持电脑唤醒、联网和资料库解锁。退出后须重新授权。错过的时段不补单，实验日期不顺延。'+tip)}
    </div>`;
  }
  function sameModel(d){
    const m=d.session.model;
    return d.settings.ready&&m.provider===d.settings.provider&&m.model===d.settings.model&&m.endpoint===d.settings.endpoint;
  }
  function activity(d){
    const a=d.session,t=a.today,p=d.progress;
    const latest=Object.values(p);
    const insight=latest.length?latest.join(' · '):d.caption;
    const fail=['paused','running'].includes(a.status)&&t.lastFailure;
    const issue=fail?`<div class="c50-call-failure">${warn(fail.time.slice(11)+' · '+(fail.stage==='scout'?'初选 ':'交易判断 ')+fail.text)}
      ${note(`本次未生成委托。连续失败 ${fail.consecutive} 次 · 今日已计 ${t.calls} 次，次数余额 ${t.callsLeft} 次。费用以服务商为准。`)}</div>`:'';
    return `<div id="progressCloud50" class="w50-progress" role="status">${latest.length?'<i></i>':''}<span>${e(insight)}</span></div>`+
      issue+(a.status==='running'&&!fail&&a.message!==d.caption?note('最近记录 · '+a.message):'')+
      (a.status==='running'&&!d.authorized?warn('本轮授权失效，请暂停后重新授权。'):'')+
      (a.status==='paused'&&!sameModel(d)?line(warn(d.settings.ready?'请切回本轮使用的服务、模型与地址，再恢复。':d.settings.reason),setupModel('恢复模型设置','btn')):'')+
      (a.status==='running'&&t.day===d.now.slice(0,10)&&!t.callsLeft?warn('当日请求已用完，下一交易日重新计数。'):'');
  }
  function toolbar(s){
    const d=s.data,a=d.session,r=a.result;
    const current=d.active===a.id,playing=current&&a.status==='running';
    const options=current?(playing?btn('pause','暂停','btn'):btn('resume','恢复授权','primary','',!sameModel(d)))+
      btn('askEnd','提前结束','link'):d.active?btn('round','返回当前实验','primary',d.active):btn('create','新建实验','primary');
    const kpis=stats([['虚拟权益 / 元',fen(r.equity),'初始 '+fmt(a.config.capital)+' 元'],['累计盈亏 / 元',pnl(r.pnl),'含浮动盈亏与交易成本'],
      ['累计收益',delta(r.rate)],['沪深 300',delta(r.benchmark),r.benchmark==null?'尚无有效基准':'首个有效点位起算'],
      ['超额收益',points(r.excess),r.comparisonIssue?'暂不比较':''],['最大回撤',percent(r.drawdown),'按采样估值']]);
    return block('',head('cloud50','第 '+a.id+' 轮 · '+stateName[a.status],tagName(a.model)+' · '+a.dates[0]+' 至 '+a.dates.at(-1),options+help())+
      (s.confirm?warn('将撤销未成交的委托，按最后可用估值生成提前结束报告，无法继续本轮。')+
        line(btn('cancel','继续本轮','btn')+btn('end','确认提前结束','danger')):'')+
      kpis+(r.comparisonIssue?note(r.comparisonIssue):'')+activity(d)+sessionDays(d)+
      line(tabs('section',sections,s.tab),btn('sync','刷新','link','',false,'refresh')+btn('archives','实验档案','link')+setupModel('操盘模型')),
      '','w50 c50-hero');
  }
  function proof(items=[],compact=false){
    const summary=chips(items.map(x=>status(x.label+' '+x.value)));
    if(compact||!items.some(x=>x.asof))return summary;
    const group=items.find(x=>x.comparison)?.comparison.group;
    const rows=items.map(x=>{
      const c=x.comparison;
      return [e(x.label),e(String(x.value)),e(x.asof||'—')+(x.published?note('披露 '+x.published):'')+(x.reference?note(x.reference):''),
        c?e(String(c.median))+note('另 '+fmt(c.count)+' 只'):'—',c?fmt(c.below)+' / '+fmt(c.equal):'—'];
    });
    return summary+`<div class="c50-proof">${detail('核对原始数值与时点'+(group?' · '+group:''),table(['指标','当时值','报价或资料日期','参照中位数','更低 / 相同'],rows)+
      note('取自当次请求。'+(group?'只比较同次请求中其他有值的股票，至少 3 只。资料按同一日期比较，不代表全市场或行业排名。':'没有适合横向比较的指标或样本不足。'))+
      note('模型文字属于判断。本机核实引用字段及部分明确数字，无法验证所有观点。'))}</div>`;
  }
  const origin=c=>c.origin?note(`入围快照 ${c.origin.at} · ${n(c.origin.price)} 元${c.origin.category?' · '+c.origin.category+' · 相对同行 '+(c.origin.gap>0?'+':'')+c.origin.gap+' 个百分点':''}`):'';
  function proposal(o,sample=false){
    const direction=o.side==='buy'?'买入 · 预算 '+fmt(o.amount)+' 元':o.side==='sell'?
      (o.sellQty?'卖出 '+fmt(o.sellQty)+' 股':'卖出全部可用股数'):'入围';
    return `<article class="c50-proposal" data-reading50="order-${e(o.code)}-${e(o.side||'pick')}-${e(o.accepted||o.origin?.at||'')}">${line((sample?status(o.name||'合成示例'):go('profile50',o.name?o.name+' '+o.code:o.code,'link',{code:o.code}))+status(direction,o.side==='sell'?'violet':'')+
      (o.accepted?note(o.accepted+' 提交 · '+o.expires.slice(11)+' 到期'):''))}
      ${text(o.why)}${origin(o)}${proof(o.evidence)}${o.risk?note('风险 · '+o.risk):''}</article>`;
  }
  const threshold=r=>(r.direction==='above'?'≥ ':'≤ ')+n(r.price)+' 元';
  function observePrices(answer){
    return (answer.levels||[]).map(r=>`<article class="c50-proposal" data-reading50="price-${e(r.code)}-${e(r.direction)}">${line(go('profile50',r.name+' '+r.code,'link',{code:r.code})+status('观察 '+threshold(r)))}
      ${text(r.why)}${proof(r.evidence)}</article>`).join('');
  }
  function liveLevels(w){
    const list=table(['代码','观察条件','判断时 / 元','最新采样 / 元','采样时间','状态'],w.items.map((r,i)=>[
      go('profile50',r.code,'link',{code:r.code}),e(threshold(r)),n(r.base),n(r.last),
      e(r.observed?.slice(11)||'—')+(r.source?note(RadarUI.sourceLabel(r.source)):''),r.invalid?status('原报价冲突','wait'):
      w.hits?.[i]?status('等待确认','wait'):r.fresh?status('未达到'):note(w.checks?'缺本次报价':'等待采样')]));
    return block('盘中观察价位',line(note(w.start.slice(11)+' 至 '+w.stop.slice(11)+' · 已采样 '+w.checks+' 次'),viewNumber(w.number))+list+
      note('两笔新报价都满足时提前请求一次判断。抽样可能错过短暂变化，观察价不能直接成交。'),'','w50');
  }
  function triggerInfo(signal){
    if(!signal)return '';
    const rows=signal.matches.map(r=>[e(r.code),e(threshold(r)),n(r.first)+note(r.sample),n(r.current)+note(r.confirmed)]);
    return line(status('价位提前复查'),viewNumber(signal.number))+table(['代码','原观察条件','首次触及 / 元','再次确认 / 元'],rows);
  }
  function reasoning(answer,sample=false){
    return text(answer.view)+(answer.risk?note('风险 · '+answer.risk):'')+
      (answer.next?line(status('申请 '+answer.next+' 分钟后复查')+(answer.rescan?status('申请重新扫描'):'')):'')+
      (answer.revisit?note('若所有批次都未入围且空仓，建议 '+answer.revisit+' 分钟后重新扫描。'):'')+
      ((answer.orders||answer.picks||[]).map(o=>proposal(o,sample)).join('')||note(answer.orders?'主动观望，没有委托。':'本批没有入围标的。'))+
      observePrices(answer)+(answer.levelStatus?note('当时安排 · '+answer.levelStatus):'')+triggerInfo(answer.priceTrigger);
  }
  function progressStats(t){
    return stats([['云端调用',fmt(t.calls)+' 次',`还可用 ${t.callsLeft} 次`],['决策',fmt(t.decisions)+' 次','主动观望 '+t.waits+' 次'+(t.advanced?' · 提前复查 '+t.advanced+' 次':'')],
      ['提交委托',fmt(t.orders)+' 笔','未执行 '+t.rejected+' 笔'],['盘中采样',fmt(t.frames)+' 次','间断 '+t.gaps+' 段'],['当日异常',fmt(t.errors)+' 次','可回查决策记录']]);
  }
  function inventory(a){
    const list=table(['股票','股数','含费成本价','估值价','市值 / 元','浮动盈亏','估值时间','来源','状态'],
      a.positions.map(p=>[name(p),fmt(p.qty),n(p.cost/100/p.qty,3),fen(p.mark),fen(p.mark*p.qty),pnl(p.mark*p.qty-p.cost),e(p.asof),e(RadarUI.sourceLabel(p.source)),
        a.frozen[p.code]?note(a.frozen[p.code]):p.available!=null?status('可卖 '+fmt(p.available)+' 股',p.available?'good':'wait'):
          status(p.opened.slice(0,10)===a.today.day?'当日买入':'已跨日')]),'当前虚拟账户没有股票');
    const lots=a.positions.flatMap(p=>(p.lots||[]).map(r=>[name(p),e(r.opened),fmt(r.qty),fen(r.cost),
      r.opened.slice(0,10)===a.today.day?status('当日买入','wait'):status('已跨日'),viewNumber(r.decision)]));
    const stockLots=lots.length?detail('查看剩余买入批次 · '+fmt(lots.length)+' 批',
      table(['股票','买入时间','剩余股数','含费成本 / 元','批次','买入依据'],lots)+
      note('按 '+a.today.day+' 计算 T+1 可卖数量。实际卖出还需核对行情、限价与成交量，按先买先卖分配成本。')):'';
    const r=a.result;
    return block('模拟持仓',stats([['可用现金',fen(r.cash)],['持仓市值',fen(r.market)],['已实现盈亏',pnl(r.realized)],['浮动盈亏',pnl(r.floating)]])+list+stockLots+
        (a.pending.length?detail('待成交委托 · '+a.pending.length,a.pending.map(o=>proposal(o)).join(''),true):''),
      note(a.positions.length+' / '+a.config.slots+' 只 · 单只上限 '+a.config.maxPct+'% · '+(a.config.rebalance?'分批调仓':'整仓卖出')+' · 单位为元'),'w50');
  }
  const effects=a=>(a?.daily||[]).flatMap(d=>d.impact?.rows||[]);
  const impactOf=(a,t)=>effects(a).find(r=>r.code===t.code&&r.decision===t.decision&&r.time===t.time);
  const sampleLabel=(at,price,source)=>fen(price)+note((at||'').slice(11)+' '+(api().sourceLabel(source)||''));
  function impactTrade(r,linked=true,teaching=false){
    const title=line((teaching?status(r.name):name(r))+status(r.side)+' '+fmt(r.qty)+' 股',linked?viewNumber(r.decision):note('判断 #'+r.decision));
    if(r.issue)return title+note('无法核对 · '+r.issue);
    const metrics=stats([['方向差',pnl(r.direction)],['等待影响',pnl(r.wait)],['滑点',pnl(r.slip)],['费用',pnl(r.expenses)],['操作差额',pnl(r.net)]]);
    const prices=table(['模型所见 / 元','收到判断','成交报价 / 元','成交价 / 元','当日收盘 / 元'],[[
      sampleLabel(r.sample,r.proposal,r.sampleSource),e(r.decided.slice(11)),sampleLabel(r.time,r.quote,r.source),
      fen(r.price),sampleLabel(r.close.time,r.close.price,r.close.source)]]);
    return `<article class="c50-proposal">${title}${metrics}${prices}${r.pnl==null?'':line(note('自买入到卖出的已实现盈亏 / 元')+pnl(r.pnl),note('操作差额只看卖出还是持有到当日收盘更有利。'))}</article>`;
  }
  function impactBlock(a){
    const v=a.impact;
    if(!v?.days)return '';
    const cover=status(`已核对 ${v.valid} / ${v.days} 天`,v.valid===v.days?'good':'wait');
    const totals=v.net==null?note(v.valid<v.days?'部分日期缺少可靠对照，不合计。':'已结算日没有成交，暂不评价操作。'):
      stats([['逐日差额合计',pnl(v.net),`${v.active} 天有成交，${v.improved} 天改善`],['方向差',pnl(v.direction)],['等待影响',pnl(v.wait)],['滑点',pnl(v.slip)],['费用',pnl(v.expenses)]]);
    const days=table(['交易日','不交易权益','实际权益','原持仓变动','操作差额','成交'],a.daily.map(d=>{
      const b=d.impact;
      return [e(d.day),fen(b?.baseline),fen(d.equity),pnl(b?.carry)+(b?.estimate?note('期初含估值'):''),
        b?.net==null?status('缺对照','wait'):pnl(b.net),fmt(d.buys+d.sells)+' 笔'];
    }));
    const data=a.daily.map(d=>{
      const b=d.impact;
      if(!b)return note(d.day+' · 缺开盘账本，无法比较。');
      const reason=b.issue?note(d.day+' · '+b.issue):'';
      return reason+(b.count?detail(d.day+' · 核对 '+b.count+' 笔成交',b.rows.map(r=>impactTrade(r)).join('')):'');
    }).join('');
    return block('当天操作与不交易对照',note('实际收盘权益减去当天不交易的收盘权益。正数表示操作改善结果，单位为元。')+
      totals+days+data+detail('如何计算操作差额',summaryList([
        '操作差额 = 实际权益 − 当天不交易的权益。原持仓变动加上操作差额，等于当日盈亏。期初有估值缺口时会单独标记。',
        '方向差按模型看到的报价到收盘的变化计算，买入看上涨，卖出看下跌。等待影响来自样本到可成交报价的变化。再减去滑点和费用，得到操作差额。',
        '买入与继续持有现金对比，卖出与继续持股对比。保持未卖出持仓，按确认收盘计价。逐日差额仅反映当天的选择，不能当作连续五天不交易的收益差。',
        '仅计入已结算的日期。缺收盘、报价冲突或账本不符时不给出相应比较。'
      ])),cover,'w50 c50-impact');
  }
  function trades(s,a){
    const table50=pageTable(s,'trades',['时间','股票','方向','股数','成交价','费用','滑点','已实现盈亏','当日操作差额','决策依据'],a.trades,
      t=>[e(t.time),name(t),status(t.side,t.side==='卖出'?'violet':''),fmt(t.qty),fen(t.price),fen(t.fees),fen(t.slippage),pnl(t.pnl),pnl(impactOf(a,t)?.net),viewNumber(t.decision)],'本轮尚无成交，可在决策记录中检查观望与拒单原因。',10);
    return block('模拟成交',table50+note('最近 50 笔，完整记录可按决策查阅。成交依据为判断后的新快照，费用和滑点已计入。操作差额在收盘核对后给出，详见日报。'),
      btn('section','查看决策记录','link','journal'),'w50');
  }
  function account(s){
    const a=s.data.session,t=a.today,last=a.lastDecision;
    const activity50=block(t.day+' · 运行情况',progressStats(t)+
      line(note(`最近估值 ${a.lastMark||'—'} · 本轮累计 ${fmt(a.serial)} 次请求`),
        btn('section','选股过程','link','universe'))+
      (['paused','running'].includes(a.status)?runtime(s.data.runtime,true):''),'','w50');
    const choice=last?block('最近判断 · '+last.time,reasoning(last),viewNumber(last.number),'w50'):'';
    return activity50+(a.watchLevels?liveLevels(a.watchLevels):'')+choice+inventory(a)+trades(s,a)+block('',modelLine(a.model)+simulation(),'','w50');
  }
  function distribution(scan){
    const mix=scan.distribution;
    if(!mix||mix.method!=='boards-v1')return '';
    const boards=Object.keys(mix.boards);
    return detail('各批股票数与板块分布',
      note('按交易日与代码确定分组，各板块轮流分入各批。批内顺序每日变化。入围上限按批计算，无法排除分组对模型判断的影响。')+
      table(['批次','股票总数',...boards,'答复'],mix.sizes.map((size,i)=>[
        i+1,fmt(size),...boards.map(k=>fmt(mix.boards[k][i])),i<scan.index?status('已核验','good'):'—'
      ])));
  }
  function sectors(scan){
    const rows=Object.values(scan.industries||{});
    if(!rows.length)return '';
    return detail('初选同行参照 · '+fmt(rows.reduce((n,r)=>n+r.count,0))+' 只',
      note('按本轮合格初选样本计算。表中数据包含本股，提供给模型的单股涨幅差值排除了本股，至少三家其他公司。交易所门类通常比细分行业更宽。')+
      table(['行业门类','样本','上涨','下跌','中位数','报价时段'],rows.map(r=>[e(r.title),fmt(r.count),fmt(r.up),fmt(r.down),n(r.median,4)+'%',e(r.first.slice(11)+(r.first===r.last?'':'–'+r.last.slice(11)))])));
  }
  function coverage(scan){
    if(!scan?.parts)return note('该时段尚无完整的市场快照。');
    const hint=scan.shortfall?'未达到 5,000 只，未发初选':scan.completed?'初选完成':scan.abandoned?'已中断，结果不用于交易':'正在分批研究';
    const exclusions=Object.entries(scan.excluded||{});
    return stats([['沪深清单',fmt(scan.listed)],['获取报价',fmt(scan.quoted)],['符合初选',fmt(scan.valid)],
      ['模型已答复',fmt(scan.seen),hint],['完成批次',fmt(scan.index)+' / '+fmt(scan.parts),'含重试请求 '+fmt(scan.attempts)+' 次']])+
      `<progress max="${scan.valid}" value="${scan.seen}" aria-label="已完成的股票数"></progress>`+
      note(RadarUI.sourceLabel(scan.source)+' · '+scan.started+' 至 '+scan.observed+(scan.completed?' · 模型完成于 '+scan.completed:''))+
      RadarUI.Work50.checkup(scan)+(scan.breadth?note(`初选时的有效样本 · 上涨 ${fmt(scan.breadth.up)} 只，持平 ${fmt(scan.breadth.flat)} 只，下跌 ${fmt(scan.breadth.down)} 只，涨跌中位数 ${n(scan.breadth.medianPct)}%`):'')+
      chips([status('未取到报价 '+fmt(scan.missing)),...exclusions.map(([k,v])=>status(k+' '+fmt(v),'wait')),
        ...Object.entries(scan.providers||{}).map(([k,v])=>status(k+' '+fmt(v)))])+
      note('已答复按通过校验的批次累计。异常请求计入上限，未产生完整结果的批次不计入已答复。')+distribution(scan)+sectors(scan);
  }
  function universe(s){
    const a=s.data.session;
    return block('最近一次全市场初选',coverage(a.scan)+
      note('按批交给模型独立初选。入围后，用更新的报价、可用的公开财务和技术数据，以及本轮虚拟持仓统一决策。'),
      btn('category','查看各批答复','link','market'),'w50')+
      block('最近完整一轮的候选',pageTable(s,'shortlist',['股票','入围理由','原始依据','查看'],a.candidates,
        c=>[name(c),text(c.why)+origin(c),`<div data-reading50="picked-${e(c.code)}-${e(c.number)}">${proof(c.evidence,true)}</div>`,viewNumber(c.number)],'暂无已完成的入围名单',10),
        status(fmt(a.candidates.length)+' 只 · 非排名'),'w50 c50-candidates')+
      block('调用量',consumption(a.today,a.config.tokenLimit)+stats([['当日输入字符',fmt(a.today.inputChars)],['有效返回及校验字符',fmt(a.today.outputChars)],
        ['当日剩余请求',fmt(a.today.callsLeft)],['当日完整初选',fmt(a.today.scans)+' / '+fmt(a.config.scans)]])+
        note('输入按预留请求计，输出不含未收到的答复。字符数与计费 token 不等，请以服务商账单为准。'),
        btn('category','查看请求原文','link','calls'),'w50');
  }
  function journal(s){
    const j=s.data.journal;
    return block('决策记录',tabs('category',category,s.filter)+
      (j.rows.length?`<div class="c50-journal">${j.rows.map(r=>`<button type="button" data-do="event" data-value="${r.id}">
         ${kind(r.kind)}<span><small>${e(r.time)}${r.number?'　#'+r.number:''}</small>${e(r.text)}</span>${icon('right',16)}</button>`).join('')}</div>`:empty('本类暂无记录'))+
      pager('journal',j.page,j.pages,j.total),note('点击一条记录，核对相关的报价、判断与执行结果。'),'w50');
  }
  const compareNote='首次有效判断时尚未持有的候选，按买入意向分组，含拒单。比较从提供给模型的报价到确认收盘的等权涨跌，不含费用和滑点。缺数或任一组为空时不计算差值。';
  function comparison(c,rows){
    const group=g=>g.total?delta(g.rate)+note(`${g.count} / ${g.total} 只有收盘，${g.up} 只上涨`):note('无样本');
    return table(['首次判断','有买入意向','未选入','差值 / 百分点','依据'],c.map(x=>[
      e(x.now),group(x.buy),group(x.other),delta(x.difference,''),x.buy.total+x.other.total?
       (rows?viewNumber(x.number):btn('compare','逐股核对','link',x.number)):viewNumber(x.number)]))+note(compareNote)+
      (rows?table(['股票','买入意向','判断前报价','样本时间','收盘价','涨跌幅','来源与确认时间'],
        rows.map(x=>[name(x),status(x.buy?'提出买入':'未选',x.buy?'violet':''),n(x.start),e(x.at),n(x.close),delta(x.rate),
         x.close?e(RadarUI.sourceLabel(x.source))+note(x.priceTime):note(x.issue||'缺确认收盘')])):'');
  }
  function trail(d,screen=false,a,review=false){
    const k=d.item,t=k.trade,o=k.order;
    let body='';
    if(k.answer)body+=reasoning(k.answer);
    if(k.levelStatus)body+=note('当时安排 · '+k.levelStatus);
    if(k.priceTrigger||k.request?.priceTrigger)body+=triggerInfo(k.priceTrigger||k.request.priceTrigger);
    if(k.nextNumber)body+=line(note('查看提前复查'),viewNumber(k.nextNumber));
    if(k.usage)body+=consumption({...k.usage,calls:1});
    if(o)body+=proposal(o);
    if(t)body+=line(name(t)+status(t.side)+note(RadarUI.sourceLabel(t.source)+' · '+t.time))+
      stats([['成交股数',fmt(t.qty)],['触发价 / 元',fen(t.quote)],['成交价 / 元',fen(t.price)],['费用 / 元',fen(t.fees)],['已实现盈亏',pnl(t.pnl)]])+
      line(note('原始判断 · '+t.decided+'　决策样本 · '+t.sample+'　报价 '+n(t.proposal)))+text(t.reason)+proof(t.evidence)+
      note('风险 · '+t.risk)+note(`佣金 ${fen(t.commission)} 元 · 印花税 ${fen(t.stamp)} 元 · 过户费 ${fen(t.transfer)} 元 · 滑点 ${fen(t.slippage)} 元`);
    if(t?.afterQty!=null)body+=line(note('持仓变化 · '+fmt(t.beforeQty)+' 股 → '+fmt(t.afterQty)+' 股'),
      note('成交后按 T+1 可卖 '+fmt(t.sellableAfter)+' 股'));
    if(t?.allocations?.length)body+=text('本次卖出分摊 · 元','strong')+
      table(['对应买入','买入时间','股数','含费成本','卖出费用','已实现盈亏'],
        t.allocations.map(b=>[viewNumber(b.decision),e(b.opened),fmt(b.qty),fen(b.cost),fen(b.fees),pnl(b.pnl)]))+
      note('按先买先卖匹配原始买入批次，本次卖出按总量收一次费用，再按股数分摊。');
    if(t||k.kind==='decision'){
      const linked=t?[impactOf(a,t)].filter(Boolean):effects(a).filter(r=>r.decision===d.number);
      if(linked.length)body+=text('与当日不交易对照 · 元','strong')+linked.map(r=>impactTrade(r,false)).join('');
    }
    if(k.scan)body+=coverage(k.scan);
    if(k.choice)body+=comparison([k.choice],k.rows);
    const links=d.links.map(x=>btn('event',(kinds[x.kind]||x.kind)+' · '+x.time.slice(11),'btn',x.id));
    const related=links.length?line(note('同一次调用'),links.join('')):'';
    const raw={...k};delete raw.request;
    const heading=k.kind==='scout'&&k.answer?.view&&k.text.endsWith(' · '+k.answer.view)?
      k.text.slice(0,-3-k.answer.view.length):k.text;
    return block('',line(kind(k.kind)+note(k.time+(d.number?' · #'+d.number:'')),btn('back',screen?'返回逐批核对':k.choice||review?'返回日报':'返回记录','btn'))+
      (k.answer?.view===heading?'':text(heading,'strong'))+related+body+detail('查看完整事件内容',pre(raw)),'','w50')+
      (k.request?inputs(d,k.request):'');
  }
  function feedback({account:a,previous:p}){
    if(!a)return '';
    const past=p?line(note('上次交易判断 · '+p.at),p.orders.length?chips(p.orders.map(o=>
      status(o.code+' '+(o.action==='buy'?'买入':'卖出')+' · '+o.result,o.result==='已成交'?'good':'wait'))):status('主动观望')):note('本轮首次交易判断');
    const ref=a.benchmark;
    return stats([['当时权益 / 元',n(a.equity)],['已实现 / 元',delta(a.realized,'')],['浮动 / 元',delta(a.floating,'')],
      ['采样最大回撤',percent(a.sampledMaxDrawdownPct)],['沪深 300',ref?delta(ref.returnPct):'—']])+
      (a.missingQuotes.length?warn('本次沿用旧估值或冻结的模拟持仓 · '+a.missingQuotes.join('、')):'')+
      (ref?note('沪深 300 采样区间 · '+ref.since+' 至 '+ref.asof):note('本次没有可比的基准起点或最新指数报价。'))+past;
  }
  function entryReview(entries,packet){
    if(packet.omitted?.includes('entryChecks'))return note('本次数据较多，未向模型附上买入依据回顾。可在原判断中查阅。');
    if(!entries?.length)return '';
    const reading=(v,at,published)=>v==null?note('本次缺项'):e(String(v))+note(at||'日期缺失')+(published?note('披露 '+published):'');
    const items=entries.map(x=>{
      const range=x.heldPeak==null?'':line(status('采样高点 '+n(x.heldPeak)+' 元')+status('采样低点 '+n(x.heldTrough)+' 元')+
        status('较高点 '+percent(x.fromHeldPeakPct),'wait'),note('高点 '+x.heldPeakAt+' · 低点 '+x.heldTroughAt));
      return `<article class="c50-proposal">
        ${line(name(x)+status('当时共 '+fmt(x.lotCount)+' 批'),viewNumber(x.decision))}
        ${note(x.opened+' 买入 · 成交价 '+n(x.fillYuan)+' 元 · 本次判断前该批剩余 '+fmt(x.remaining)+' 股')}
        ${table(['引用指标','买入判断时','本次判断时'],x.pairs.map(p=>[
          e(p.label),reading(p.value,p.asof,p.published),reading(p.current,p.when,p.publication)
        ]))}${range}</article>`;
    });
    return `<div class="c50-entry-review">${detail('回看买入依据 · '+entries.length+' 个批次',
      note('取当时仍持有的最早和最近批次。逐项核对日期，缺项不沿用旧值。可点判断编号查看买入理由。')+
      items.join('')+note('采样极值从最早剩余批次买入算到本次报价。可能错过盘中高低点，不能据此认定可以成交。'))}</div>`;
  }
  function inputs(d,packet){
    const columns=packet.columns;
    const list=columns?packet.rows.map(v=>Object.fromEntries(columns.map((k,i)=>[k,v[i]]))):packet.rows;
    const other={...packet};delete other.rows;
    const ids=['code','name','at'];
    const labels={heldPeakAt:'持仓采样高点时刻',heldTroughAt:'持仓采样低点时刻',industry:'交易所门类',scanAt:'入围报价时点',noticeAt:'公告采集时点',seriesDay:'技术截止日',flowDay:'上次收盘资金日期',liveFlowAt:'盘中资金时点',reportDay:'财报期',reportPublished:'财报披露日',valuationDay:'估值日期'};
    const head=['代码与简称','报价时间','原始输入'];
    const info=table(head,list.map(v=>[name(v),e(v.at),chips(Object.entries(v)
      .filter(([k,val])=>!ids.includes(k)&&val!=null)
      .map(([k,val])=>status((d.units[k]||labels[k]||k)+' '+val)))]),'未附个股样本');
    return block('发给模型的数据',note('按当次输入保留，日期和金额以字段单位为准。表格只展示非空项。')+
      (d.item.liveFlowCount!=null?note('盘中资金 '+fmt(d.item.liveFlowCount)+' / '+fmt(d.count)+' 只 · 东方财富按成交单大小估算，核对时以各行资金时点为准。'):'')+
      (d.item.liveFlowHint?note(d.item.liveFlowHint+'。未附金额不代表净额为零。'):'')+
      (list.some(r=>r.flowWan!=null)?note('上次收盘主力净额按东方财富成交单分类估算，请对照资金日期。'):'')+
      entryReview(d.entries,packet)+feedback(packet)+detail('查看批次或虚拟组合上下文',pre(other))+
      pager('snap',d.page,d.pages,d.count)+info+detail('本页原始样本',pre(packet.rows)),
      note('共 '+fmt(d.count)+' 只 · 每页 25 只'),'w50 c50-inputs');
  }
  function attribution(s,w){
    if(!w.attribution.length)return '';
    return block('个股盈亏贡献',pageTable(s,'attr',['股票','买 / 卖笔数','已实现','浮动','总盈亏','费用','贡献百分点','最近买入依据'],
      w.attribution,x=>[name(x),x.buys+' / '+x.sells,pnl(x.realized),pnl(x.floating),pnl(x.pnl),fen(x.fees),delta(x.weight,''),viewNumber(x.entryDecision)],'',10)+
      detail('对照最近一次买卖理由',w.attribution.map(x=>`<article class="c50-proposal">${line(name(x),viewNumber(x.entryDecision))}
        ${text('买入 · '+x.thesis)}${note(x.exit?'卖出 · '+x.exit:'尚未卖出')}</article>`).join('')),'','w50');
  }
  function paths(s,w){
    if(!w.paths?.length)return '';
    const point=x=>delta(x.change)+note(x.time.slice(5,16))+note(fen(x.price)+' 元 · '+RadarUI.sourceLabel(x.source));
    return block('持仓过程与离场时机',
      pageTable(s,'paths',['股票 / 判断','估值高点','估值低点','持仓盈亏 / 元','最佳可卖 / 元','与卖出差额 / 元'],w.paths,x=>[
        name(x)+note(fmt(x.qty)+' 股 · '+x.n+' 次采样')+viewNumber(x.number),point(x.high),point(x.low),
        pnl(x.net)+note(x.exit?'已卖出':'期末估值')+(x.exit?viewNumber(x.exit):''),
        x.best?pnl(x.best.pnl)+note(x.best.time.slice(5,16))+note('可卖 '+x.available+' 次'):note(x.split?'拆分或合并，不作比较':'无可卖报价'),
        x.gap==null?'—':fen(x.gap)],'',6)+
      note('高低点只取持有期间实际采到的报价，按含费买入成本计算。最佳可卖比较通过 T+1、时段、限价与成交量检查的报价，扣除卖出费用和滑点。')+
      note('差额是按最佳采样卖出与模型卖出的净盈亏之差。模型在交易时无法预知高低点，采样也可能遗漏实际波动。'),'','w50');
  }
  function marketMatch(d){
    const info=d.contrasts,a=d.session;
    const days=a.daily.filter(r=>r.scans>0).map(r=>r.day);
    if(!days.length||!info)return '';
    const rows=days.map(day=>info.rows.find(r=>r.day===day)||{day,issue:'缺当日收盘复盘'});
    const title=info.days?line(`<strong>逐日等权平均差 ${points(info.average)}</strong>`,status(info.days+' / '+days.length+' 日可比较')):
      note('暂时没有完整的同批对照。');
    return block('全市场初选对照',title+
      table(['初选日期','收盘核对','入围','入围均值','同批未入围','差值 / 点','高于同批','明细'],
        rows.map(x=>[e(x.day)+(x.revision?note('复盘 v'+x.revision):''),x.total?fmt(x.matched)+' / '+fmt(x.total):'—',
          x.selected??'—',delta(x.picks),delta(x.benchmark),points(x.difference),x.wins==null?'—':x.wins+' / '+x.selected,
          (x.issue?note(x.issue):'')+(x.total?btn('screen','逐批核对','link',x.day):'')]))+
      note(info.rule)+(info.days<days.length?line(note('缺收盘可在开盘前或收盘后更新收盘复盘。过往未采到的行情不会补造。'),go('review50','收盘复盘')):''),
      status('同批比较 · 非交易收益'),'w50 c50-screen');
  }
  function matchedDay(d){
    const s=d.summary,issues=Object.entries(s.issues).map(([k,v])=>k+' '+fmt(v)+' 只');
    const names=d.batches.flatMap(b=>b.picks.map(p=>[name(p),e(p.at),n(p.start),p.issue?note(p.issue):n(p.close)+note(RadarUI.sourceLabel(p.source)),
        delta(p.rate),delta(b.baseline),p.rate==null||b.baseline==null?'—':points(p.rate-b.baseline),
        btn('number','第 '+b.part+' 批','link',b.number)]));
    const totals=stats([['收盘已核对',fmt(s.matched)+' / '+fmt(s.total)],['入围',fmt(s.selected)+' 只'],
        ['入围均值',delta(s.picks)],['同批未入围',delta(s.benchmark)],['差值',points(s.difference)]]);
    return block('初选对照 · '+d.day,totals+note('收盘复盘 v'+d.revision+' · 输入报价 '+s.first+' – '+s.last+
      ' · 全部初选完成 '+s.completed.slice(11))+(s.issue?warn(s.issue+(issues.length?'。'+issues.join('，'):'')):'')+note(d.rule),
      btn('backReview','返回日报','btn'),'w50 c50-screen')+
      (names.length?block('逐只核对',table(['股票','采样','起点 / 元','收盘 / 元','涨跌幅','同批未入围','差值 / 点','依据'],names),
        note('点击批次查看模型原始入围理由。'),'w50'):'')+
      block('同批未入围样本',table(['批次','同批入围数','未入围核对','未入围均值','原始记录'],
        d.batches.map(b=>[b.part,b.picks.length,fmt(b.matched)+' / '+fmt(b.peers),delta(b.baseline),viewNumber(b.number)])),'','w50');
  }
  function statement(s){
    const a=s.data.session,w=a.weekly,r=a.result,t=w?.totals;
    const title=a.status==='ended'?'提前结束报告':'五日复盘';
    const questions=w?.checks?.length?`<div id="checks50">${w.checks.map(x=>
      `<div><b>${e(x.title)}</b><div><strong>${e(x.answer)}</strong>${note(x.detail)}</div></div>`
    ).join('')}</div>`+note('一次五日实验只说明这段时间的表现。比较多轮、不同市场环境和交易成本后，再评估能否重复。'):'';
    const own=['ended','finished'].includes(a.status)&&a.daily.some(d=>d.choice)?practice():'';
    const conclusion=w?block(title,stats([['已结算',w.days+' 日'],['云端请求',fmt(t.calls)],['有效决策',fmt(t.decisions)],['委托总数',fmt(t.orders)],['异常',fmt(t.errors)]])+
      (a.config.priceReview?note('提前复查 '+fmt(t.advanced||0)+' 次，已计入请求总数。'):'')+
      questions+detail('复盘说明与风险',summaryList(w.notes),!questions)+consumption(t)+calculator(s.data.parameters,null,t)+note('本轮输入 '+fmt(t.inputChars)+' 字符，返回 '+fmt(t.outputChars)+' 字符。实际用量和费用以服务商为准。'),
      own+studyActions(s.data)+btn('export','导出复盘文件','btn'),'w50'):block('五日复盘',note('第五个交易日结算后自动生成周报，实际覆盖时间和未成交原因会单独列示。'),
        own+status('已结算 '+a.daily.length+' / 5 日'),'w50');
    const report=block('逐日对照',table(['交易日','盈亏 / 元','期末权益','累计收益','沪深 300','买 / 卖','费用','有效决策','覆盖'],
      a.daily.map(d=>[e(d.day),pnl(d.change),fen(d.equity),delta(d.rate),delta(d.benchmark),d.buys+' / '+d.sells,fen(d.costs),fmt(d.decisions),
        d.notes.length?status('有缺口','wait'):status('已采样','good')]),'尚无结算日。等待交易日收盘后核对。')+
      a.daily.map(d=>detail(d.day+' · '+d.decisions+' 次判断 · '+d.held+' 只持仓',progressStats(d)+
        (d.notes.length?summaryList(d.notes):'')+(d.comparisonIssue?note('当日累计对照 · '+d.comparisonIssue):'')+note(`盘中首末采样 ${d.first||'—'} 至 ${d.last||'—'} · 期末持仓 ${d.holdings.join('、')||'无'}`)+
        coverage(d.marketReview))).join(''),'','w50');
    const perf=block('累计表现',stats([['已实现 / 元',pnl(r.realized)],['浮动 / 元',pnl(r.floating)],['卖出胜率',percent(r.winRate),`${r.wins} 胜 · ${r.losses} 负 · 共 ${r.exits} 笔`],
      ['费用 / 元',fen(r.fees)],['滑点 / 元',fen(r.slippage)]])+RadarUI.Trace50.render(s,a),
      status('虚拟账户')+status('沪深 300','wait'),'w50');
    const list=a.daily.map(d=>d.choice).filter(Boolean);
    const selection=list.length?block('首轮选股对照',comparison(list),note('意向表现 · 独立于模拟账本'),'w50'):'';
    return conclusion+perf+impactBlock(a)+marketMatch(s.data)+selection+(w?paths(s,w):'')+report+(w?attribution(s,w):'');
  }
  function example(s){
    const a=s.example,r=a.result;
    const bar=head('cloud50','五日示例周报','仅供教学 · 价格和指数均为虚构，操作与理由由人工预设。全程离线，不调用模型或写入档案。',
      practice(true)+btn('leaveExample','返回五日计划','btn')+help());
    const summary=block('',bar+stats([['期末权益 / 元',fen(r.equity),'本金 '+fmt(a.principal)+' 元'],
      ['累计盈亏 / 元',pnl(r.pnl),'已扣交易费用和滑点'],['收益率',delta(r.rate),'示例指数 '+percent(r.benchmark)],
      ['卖出胜率',percent(r.winRate),r.wins+' 胜 · '+r.losses+' 负']]),'','w50 c50-lesson');
    const at=s.exampleDay,d=a.daily[at],c=d.choice,tr=d.rows[0];
    const select=tabs('exampleDay',Object.fromEntries(a.daily.map((v,i)=>[String(i),'第 '+(i+1)+' 日'])),String(at));
    const action=tr?tr.side+' · '+tr.name:'观望';
    const take=[
      '当日买入的股票要到下一交易日才可卖出。预算还要覆盖佣金与过户费。',
      '卖出有盈利，收盘却比继续持有少赚了钱。已实现盈亏从买入算起，操作差额只看这一天。',
      '两只都没有买。当天没有操作差额，现金余额也不随股价变化。',
      '收盘回落，费用和滑点加重了浮亏。第四天的浮亏在第五天卖出时转为已实现盈亏，不能再扣一次。',
      '这笔卖出实现了亏损，但股价随后继续下跌。和当天不操作相比，卖出反而减少了损失。'
    ];
    const info=tr?proof(c.evidence,true):chips(c.info.map(q=>status(q.name+' '+n(q.price)+' 元 · '+percent(q.pct))));
    const scene=line(status('判断 #'+(at+1))+' '+e(c.time)+'　'+status(action,tr?'violet':'wait'),
      c.budget?note('含费预算 '+fmt(c.budget)+' 元'):'')+text(c.view)+info+note('风险 · '+c.risk);
    const question=at===1?'卖出赚了钱，为什么操作差额为负？':at===4?'卖出亏了钱，时机一定差吗？':'这一天发生了什么？';
    const exampleDay=block(question,scene+
      stats([['当日盈亏 / 元',pnl(d.change)],['收盘权益 / 元',fen(d.equity)],['当天不交易 / 元',fen(d.stay)],
        ['操作差额 / 元',pnl(d.delta),tr?.pnl!=null?'本笔已实现 '+fen(tr.pnl)+' 元':'']])+
      text(take[at],'strong')+
      (tr?detail('核对委托、费用与收盘报价',impactTrade(tr,false,true)+note(costs)):'')+
      line(note('离线教学 · 下一步可在曲线中定位成交，再点击判断编号。'),
        btn('exampleDay',at===4?'回到第一日':'看下一日','link',(at+1)%5)),select,'w50 c50-example-day');
    const chart=block('示例收益与回撤',RadarUI.Trace50.render(s,a),status('虚构数据 · 不代表模型表现','wait'),'w50');
    const daily=block('逐日核账',table(['交易日','操作','当日盈亏 / 元','收盘权益 / 元','浮动盈亏 / 元','操作差额 / 元','依据'],
      a.daily.map((v,i)=>[e(v.day),e(v.rows[0]?.side||'观望'),pnl(v.change),fen(v.equity),pnl(v.floating),pnl(v.delta),viewNumber(i+1)]))+
      note('本周交易费用 '+fen(r.fees)+' 元，滑点 '+fen(r.slippage)+' 元。逐日操作差额的对照是当天不交易，不能相加当成五日收益。')+
      line(note('示例无法检验模型能力。实际实验需要单独配置服务、核对费用和授权。'),btn('leaveExample','返回五日计划','btn')),
      status('离线教学'),'w50');
    return summary+exampleDay+chart+daily;
  }
  function content(s){
    const d=s.data;
    if(s.ownLesson)return RadarUI.PickLesson50.render(s);
    if(s.example)return example(s);
    if(s.trialPreview)return trialPreview(s.trialPreview);
    if(s.preview)return preview(s);
    if(!d.session||s.creating)return start(s);
    const body=s.entry?trail(s.entry,!!s.contrast,d.session,s.tab==='review'):s.archives?history(s):s.contrast?matchedDay(s.contrast):
      {account,universe,journal,review:statement}[s.tab](s);
    return toolbar(s)+`<div class="stack" id="c50-body">${body}</div>`;
  }
  function reset(s){
    RadarUI.PickLesson50.clear(s);
    s.archives=s.creating=s.confirm=false;
    s.trace=null;s.example=null;s.study=null;
    s.trialPreview=s.readyBatch=null;s.trialNote='';
    s.returnReview=s.contrast=s.entry=s.preview=null;s.pages={};s.at=1;s.roundPage=1;s.filter='all';
    s.tab='account';
  }
  const params=s=>({id:s.data?.session?.id,page:s.at,category:s.filter,roundPage:s.roundPage,
    ...(s.tab==='review'?{curve:true}:s.data?.session?.weekly?{curve:false}:{})});
  function refresh(s,request={}){
    return api().call('cloud50',request).then(d=>{s.data=d;});
  }
  const discard=p=>p&&!p.expired?api().call('discardPreview50',{serial:p.serial,check:p.check}):Promise.resolve();
  const cloud=register('cloud50',{
    initial:()=>({draft:{}}),
    leave(s){
      RadarUI.PickLesson50.clear(s);
      discard(s.preview).catch(()=>{});
      s.preview=null;
    },
    async load(s,x){
      const plan=s.creating&&!x?.id&&s.data?.session?.id;
      reset(s);await refresh(s,plan?{id:plan}:x);
      if(plan&&!s.data.active&&s.data.session?.id===plan)s.creating=true;
      else if(s.data.session?.weekly)s.tab='review';
    },
    async resume(s){
      const id=s.data?.session?.id,allowResume=id&&!s.creating&&!s.trialPreview&&!s.preview;
      if(!allowResume){reset(s);await refresh(s);return;}
      s.confirm=false;
      await refresh(s,params(s));
      if(s.data.session?.id!==id)reset(s);
    },
    view:s=>warn(s.data.fault)+content(s),
    async action(s,a,v){
      const d=s.data,id=d.session?.id;
      const anchor=()=>requestAnimationFrame(()=>{
        const main=document.getElementById('main'),target=cloud.root()?.querySelector('#c50-body');
        if(target)main.scrollTop+=target.getBoundingClientRect().top-main.getBoundingClientRect().top-12;
      });
      if(a==='checkPool50'||a==='stop50'&&v==='checkPool50'){
        if(a==='stop50')await RadarUI.Work50.stop(v);
        else RadarUI.Work50.apply(await api().call('checkPool50',{batch:Number(s.draft.batch??d.defaults.batch)}));
        paintPool(s);
        return false;
      }
      if(a.startsWith('lesson'))return RadarUI.PickLesson50.action(s,a,v,cloud);
      if(a==='example'){
        s.example=await api().call('exampleReport50');s.exampleDay=1;
        s.previousY=document.getElementById('main').scrollTop;
        document.getElementById('main').scrollTop=0;return;
      }
      if(s.example){
        if(a==='leaveExample'){
          s.example=s.trace=null;
          requestAnimationFrame(()=>{
            if(!cloud.root()||s!==cloud.state())return;
            document.getElementById('main').scrollTop=s.previousY||0;
            cloud.root().querySelector('[data-do=example]')?.focus({preventScroll:true});
          });
          return;
        }
        if(a==='number'||a==='exampleDay'){
          const day=Number(v)-(a==='number'?1:0);
          if(!s.example.daily[day])return false;
          s.exampleDay=day;
          requestAnimationFrame(()=>{
            if(s!==cloud.state())return;
            const panel=cloud.root()?.querySelector('.c50-example-day');
            if(!panel)return;
            if(a==='number'||panel.getBoundingClientRect().top<40)panel.scrollIntoView({block:'start'});
            panel.querySelector('.sr-tabs button.on')?.focus({preventScroll:true});
          });
          return;
        }
        return false;
      }
      if(a==='export'){await api().call('exportCloud50',{id});return false;}
      if(a==='section'){
        if(v==='review'&&!d.session.trace)await refresh(s,{...params(s),curve:true});
        s.study=s.contrast=null;s.tab=v;s.confirm=false;s.entry=null;s.archives=false;return;
      }
      if(a==='cancel'){await discard(s.preview);s.preview=null;s.confirm=false;return;}
      if(a==='archives'){s.study=s.contrast=null;s.archives=!s.archives;s.entry=null;return;}
      if(a==='study'){
        s.study=await api().call('samePlan50',{id});
        s.pages.study=0;s.archives=true;s.entry=s.contrast=null;anchor();return;
      }
      if(a==='returnHistory'){s.study=null;anchor();return;}
      if(a==='defaults'){s.draft={};return;}
      if(a==='create'||a==='reuse'){
        const data=await api().call('cloud50',{id}),prior=data.session;
        if(data.active||!prior?.weekly)throw Error('请先检查当前实验状态');
        reset(s);s.data=data;s.creating=true;s.draft={};
        if(a==='reuse'){
          for(const k of Object.keys(data.defaults)){
            const v=prior.config[k],b=data.bounds[k];
            if(Number.isInteger(v)&&v>=b[0]&&v<=b[1])s.draft[k]=v;
          }
          s.draft.from=prior.id;
          s.draft.full=!!(data.partial&&data.fullDates.length);
        }
        document.getElementById('main').scrollTop=0;return;
      }
      if(a==='askEnd'){s.confirm=true;document.getElementById('main').scrollTop=0;return;}
      if(a==='trialAsk'||a==='trialType'){
        if(a==='trialType'&&s.trialPreview?.kind===v)return false;
        const batch=Number(s.draft.batch??d.defaults.batch),scout=a==='trialType'&&v==='scout';
        if(scout&&(!Number.isInteger(batch)||batch<d.bounds.batch[0]||batch>d.bounds.batch[1]))
          throw Error('请返回五日计划，在「调整初选批次」中填写 '+d.bounds.batch.join(' 至 ')+' 之间的整数。');
        s.trialNote='';s.readyBatch=null;
        const p=await api().call('previewTrial50',{
          ...(scout?{batch}:{priceReview:s.draft.priceReview===1,rebalance:s.draft.rebalance===1}),
          outputLimit:Number(s.draft.outputLimit??d.defaults.outputLimit)
        });
        s.trialPreview=p.preparing&&p.handle===s.readyBatch?.handle?s.readyBatch:p;
        s.readyBatch=null;
        document.getElementById('main').scrollTop=0;return;
      }
      if(a==='trialCancel'||a==='trialStop'||a==='batchSize'){
        d.trial=await api().call('stopTrial50',{});s.trialPreview=s.readyBatch=null;
        if(a==='batchSize')requestAnimationFrame(()=>{
          const input=cloud.root()?.querySelector('form[data-submit=preview] [name=batch]');
          if(input){input.closest('details').open=true;input.scrollIntoView({block:'center'});input.focus();}
        });
        s.trialNote=a==='trialStop'?'已停止等待，发出的请求可能仍会计费。':'';
        return;
      }
      if(a==='trialConfirm'){
        if(!s.trialPreview||!v.trialFee)throw Error('请核对单次请求和可能产生的费用');
        const previous=d.trial;
        const task=await api().call('trialCloud50',{check:s.trialPreview.check,confirm:true,costs:true});
        if(d.trial===previous)d.trial=task;
        s.trialPreview=null;
        return;
      }
      if(a==='preview'||a==='resume'){
        const cfg=a==='resume'?{id}:{full:v.full===true,config:{...Object.fromEntries(Object.keys(fields).map(k=>[k,Number(k==='outputLimit'&&d.settings.provider==='chatgpt'?d.defaults.outputLimit:v[k])])),strictCoverage:v.strictCoverage?1:0,priceReview:v.priceReview?1:0,rebalance:v.rebalance?1:0,liveFlow:v.liveFlow?1:0}};
        const seq=s.seq,preview=await api().call('previewCloud50',cfg);
        if(!cloud.root()||s!==cloud.state()||s.seq!==seq){await discard(preview);return false;}
        s.preview=preview;
        document.getElementById('main').scrollTop=0;return;
      }
      if(a==='consent'){
        if(!s.preview||s.preview.expired||!v.costs)throw Error('请先核对服务、发送范围和费用');
        const result=await api().call('authorizeCloud50',{check:s.preview.check,costs:v.costs,confirm:true});
        reset(s);s.data=result;s.draft={};
        document.getElementById('main').scrollTop=0;return;
      }
      if(a==='pause'||a==='end'&&s.confirm){
        const result=await api().call('controlCloud50',{id,action:a,confirm:true});
        reset(s);s.data=result;
        if(result.session.weekly)s.tab='review';
        document.getElementById('main').scrollTop=0;return;
      }
      if(a==='round'){
        const result=await api().call('cloud50',{id:Number(v)});
        reset(s);s.data=result;
        if(result.session.weekly)s.tab='review';
        document.getElementById('main').scrollTop=0;return;
      }
      if(a==='screen'){
        const row=d.contrasts.rows.find(r=>r.day===v);
        if(!row)throw Error('收盘数据已更新，请刷新本页');
        s.contrast=await api().call('screenCheck50',{id,day:v,revision:row.revision});
        anchor();return;
      }
      if(a==='backReview'){s.contrast=null;s.tab='review';anchor();return;}
      if(['event','number','snap','compare'].includes(a)){
        const key=a==='compare'?{comparison:Number(v)}:a==='number'?{number:Number(v)}:{event:a==='event'?Number(v):s.entry.event};
        if(!s.entry&&s.tab==='review'&&!s.contrast){
          const el=cloud.root();
          s.returnReview={scroll:document.getElementById('main').scrollTop,expanded:[...el.querySelectorAll('details')].map(d=>d.open)};
        }
        s.entry=await api().call('evidence50',{id,...key,page:a==='snap'?Number(v):1});
        s.archives=false;s.confirm=false;
        if(a!=='snap')anchor();
        return;
      }
      if(a==='back'){
        s.tab=s.contrast||s.tab==='review'||s.entry?.item?.choice?'review':'journal';
        if(s.tab==='review'&&!s.data.session.trace)await refresh(s,{...params(s),curve:true});
        s.entry=null;
        const r=s.returnReview;
        s.returnReview=null;
        if(!s.contrast&&s.tab==='review'&&r)requestAnimationFrame(()=>{
          if(!cloud.root()||s.entry)return;
          cloud.root().querySelectorAll('details').forEach((d,i)=>{if(r.expanded[i]!=null)d.open=r.expanded[i];});
          document.getElementById('main').scrollTop=r.scroll;
        });
        else anchor();
        return;
      }
      if(a==='history'){s.roundPage=Number(v);s.data.history=await api().call('cloudHistory50',{page:s.roundPage});return;}
      if(a==='journal'||a==='category'){
        if(a==='category')s.filter=v;
        s.at=a==='category'?1:Number(v);
        s.tab='journal';s.entry=null;s.archives=false;anchor();
      }
      await refresh(s,params(s));
    },
    receive(s,msg,draw,work,root){
      if(s.data&&msg.cloudPlan50)reschedule(s,msg.cloudPlan50);
      if(msg.cloudExpired50&&s.preview?.serial===msg.cloudExpired50){
        s.preview.expired=true;
        if(root())expirePreview(root());
      }
      if(msg.workBadge50)paintPool(s);
      if(msg.workProgress50?.checkPool50)RadarUI.Work50.progress(root,msg);
      if(msg.cloudReset50)RadarUI.PickLesson50.clear(s);
      if(s.ownLesson)return;
      if(msg.cloudReset50&&root()&&s.data){
        clearTimeout(s.debounce);
        const expired=s.preview||s.trialPreview||s.data.trial?.running;
        s.preview=s.trialPreview=s.readyBatch=null;s.confirm=false;
        s.trialNote=expired?'授权或示例已失效，请重新核对。':'';
        work(owner=>refresh(owner,params(owner)));
        return;
      }
      if(msg.cloudTrial50&&root()&&s.data){
        s.data.trial=msg.cloudTrial50;
        const p=msg.cloudSample50;
        if(p&&s.trialPreview?.preparing&&p.handle===s.trialPreview.handle){
          s.trialPreview=p;
          if(!s.busy)draw();
        }else if(p&&s.busy)s.readyBatch=p;
        else if(!s.busy&&!s.preview&&!s.trialPreview)preserve(root,draw);
        return;
      }
      if(!root()||!s.data||s.preview||s.creating||!s.data.session)return;
      const banner=root().querySelector('#progressCloud50 span');
      if(msg.cloudProgress50&&banner&&s.data.active===s.data.session.id)banner.textContent=Object.values(msg.cloudProgress50).join(' · ');
      if(!msg.reviewNote50&&(!msg.cloudChanged50||!s.data.active||s.data.active!==s.data.session.id))return;
      clearTimeout(s.debounce);
      const update=async()=>{
        if(!root()||s!==cloud.state()||s.creating||s.preview||s.ownLesson)return;
        if(s.busy){s.debounce=setTimeout(update,120);return;}
        const seq=s.seq;
        try{
          const changed=await api().call('cloud50',params(s));
          if(!root()||s!==cloud.state()||s.seq!==seq||s.busy||s.creating||s.preview||s.ownLesson)return;
          if(changed.session?.weekly&&!s.data.session?.weekly&&!s.entry&&!s.archives){s.tab='review';s.confirm=false;}
          s.data=changed;preserve(root,draw);
        }catch(err){api().toast(err.message);}
      };
      s.debounce=setTimeout(update,150);
    }
  });
  RadarUI.Trace50.connect(cloud.state);
  RadarUI.PickLesson50.connect(cloud.state);
  RadarUI.events.onPage('cloud50', 'invalid',ev=>{
    const section=ev.target.closest('#cloud50View details');
    if(section)section.open=true;
  },true);
  RadarUI.events.onPage('cloud50', 'input',ev=>{
    const el=ev.target,s=cloud.state();
    if(!el.closest('#cloud50View'))return;
    const box=el.closest('.c50-cost');
    if(box)return updateCost(box);
    if(el.closest('form[data-submit=preview]')&&Object.hasOwn(fields,el.name)){
      s.draft[el.name]=el.value;
      if(el.name==='capital')document.getElementById('capital50').textContent=el.value?fmt(Number(el.value)):'—';
    }
    if(['strictCoverage','priceReview','liveFlow','rebalance'].includes(el.name))s.draft[el.name]=el.checked?1:0;
    if(['priceReview','rebalance'].includes(el.name))RadarUI.Forms62.describe('model50',permissions62({...s.data.defaults,...s.draft}));
    if(['requests','batch','strictCoverage'].includes(el.name))paintPool(s);
    if(el.name==='full'){
      s.draft.full=el.checked;
      document.getElementById('dates50').innerHTML=startDates(s.data,el.checked);
    }
    if(el.name==='costs'||el.name==='trialFee')el.form.querySelector('[type=submit]').disabled=!el.checked;
  });
})();
