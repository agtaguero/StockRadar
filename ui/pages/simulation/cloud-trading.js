/* A model session has a separate, short-lived start ticket. Nothing in this view can reach a broker. */
(() => {
  'use strict';
  const {api,e,n,delta,status,note,warn,btn,go,line,tabs,block,field,toggle,submit,form,stats,table,pageTable,register}=RadarUI.Studio;
  const {head,fmt,pager,preserve}=RadarUI.Work50;
  const stateName={running:'运行中',paused:'已暂停',finished:'已完成',ended:'提前结束'};
  const stateTag=state=>status(stateName[state],state==='paused'?'wait':state==='ended'?'':'good');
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

  const {reasoning, example, trail, matchedDay, account, universe, journal, statement} =
    RadarUI.makeCloudReports({
      chips, detail, text, fen, pnl, summaryList, runtime, modelLine, simulation, consumption,
      pre, percent, points, practice, calculator, studyActions, help, costs
    });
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
