/* Read-only local history. Do not request market or model endpoints when opening this tab. */
(()=>{
  'use strict';
  const {api,e,n,note,warn,status,btn,go,tabs,line,block,field,form,submit,stats,table,pageTable}=RadarUI.Studio;
  const rate=r=>r==null?'—':n(r,1)+'%';
  const count=r=>n(r||0,0);
  const parts={days:'按交易日',sources:'按行情源',codes:'按股票',alerts:'提醒与到期'};
  const labels={accepted:'平台已接收',queued:'等待发送',sending:'正在发送',unknown:'回执不明',retry:'等待重试',failed:'明确失败',expired:'已过期',cancelled:'已取消'};
  async function load(s,day=''){
    const r=await api().call('report44',{day});
    s.report=r;s.measuring=r.busy;s.pages={};s.part=s.part||'days';
  }
  function timeline(s,r){
    return block('交易日覆盖',pageTable(s,'days44',['交易日','采样分钟 / 240','报价有效率','断报 / 整体中断','收盘不符',''],r.days,d=>[
      e(d.day)+note(d.status),count(d.minutes)+note(count(d.rounds)+' 轮'),rate(d.rate)+note(count(d.valid)+' / '+count(d.asked)),
      d.incidents+' / '+d.outages,d.mismatch?status(d.mismatch+' 只','wait'):d.matched?'0':'—',btn('date44','查看当日','link',d.day)
    ],'当前日历没有可核验的交易日。',10)+note('每分钟至少实际轮询一次才计入覆盖。240 分钟均有采样仍可能缺报。仅查询收盘、停牌或无请求的时段不算盘中采样。'));
  }
  function providers(r){
    return block('来源可靠性',table(['来源','请求成功率','有效报价 / 请求股票','平均耗时','95% 耗时上界','最慢','接口异常'],r.providers.map(x=>[
      e(x.name)+note(x.days+' 日 · '+count(x.calls)+' 次请求'),rate(x.success)+note('整轮无效 '+count(x.failed)),
      rate(x.rate)+note(count(x.valid)+' / '+count(x.asked)),count(x.avg)+' ms',e(x.p95)+' ms',count(x.peak)+' ms',count(x.faults)
    ]),'没有盘中来源记录。')+note('请求返回至少一条有效报价算成功。补查只请求缺报股票，样本难度和数量因来源而异。耗时按请求统计，第 95 百分位取分组上界。接口异常包含限流和网络错误。'),go('center17','来源诊断'));
  }
  function symbols(s,r){
    const rows=r.codes.filter(x=>!s.symbol||x.code.includes(s.symbol));
    return block('逐股核对',form('symbol44',field('code','股票代码',s.symbol||'','text','maxlength="6" pattern="[0-9]{0,6}" placeholder="全部"')+submit('筛选')+btn('reset44','全部股票'))+
      pageTable(s,'codes44',['股票 / 日期','有效报价','报价平均 / 最慢','最长连续缺报','断报 / 恢复','收盘 / 日线','核对结果'],rows,x=>[
        e(x.code)+note(x.day),rate(x.rate)+note(count(x.valid)+' / '+count(x.asked)),x.valid?n(x.avg,1)+' / '+x.oldest+' 秒'+note(x.source):'—',
        (x.asked?x.gap+' 秒':'—')+(x.reason?note(x.reason+' · '+x.skipped+' 轮'):''),
        x.incidents+' / '+x.recoveries,n(x.price)+' / '+n(x.daily)+note(x.closing),status(x.check,x.check==='一致'?'good':'wait')
      ],s.symbol?'未找到对应股票。':'这个时段没有逐股记录。',10)+
      note('报价时延按收到有效数据时与行情时间的差值计算。连续缺报从首次缺失算起。收盘只对照监测进程取得的当日快照和本地已确认的不复权日线，两者可能同源。'),
      go('ledger32','日线版本'));
  }
  function signals(s,r){
    const result=s.maturity;
    return block('投递与异常',line(status('价格提醒 '+count(r.totals.prices))+status('同刻报价差异 '+count(r.totals.conflicts)))+
      table(['手机状态','条数'],Object.entries(r.receipts).map(([k,v])=>[e(labels[k]||k),count(v)]),'没有手机投递记录。')+
      note('价格提醒和同刻报价差异含本机前台记录，推送按提醒产生日期及最近回执归类。'),btn('tab','查看送达记录','link','delivery'))+
      block('到期推荐 · 整个 20 日窗口',note('按首次发布的真实锁定样本，核对 1、3、5、10、20 日各自到期的结果。同一入选可在多个周期计数。未成交与资料待核分开，不用模拟或旧版补录代替。')+
        (s.measuring?note('正在本机检查日线、权益与成交约束…'):result?.fault?warn(result.fault):result?note('截至 '+result.cutoff+' · 核验于 '+result.observed)+
          table(['来源','周期','到期','有效','未买入','待核'],result.rows.map(x=>[e(x.origin),x.h+' 日',x.due,x.valid,x.unfilled,x.missing]),'窗口内没有到期的锁定推荐。'):''),
        (s.measuring?btn('stop44','停止核验'):btn('measure44','核验到期样本','btn','',r.demo||!r.verified))+go('forward36','查看推荐跟踪'));
  }
  function view(s){
    const r=s.report;
    if(!r)return block('20 日质量',note('请刷新读取监测历史。'));
    const z=r.totals;
    return block('最近 20 个交易日',stats([
      ['盘中有记录',r.count+' / 20 日','每分钟均采样 '+r.complete+' 日'],['报价有效率',rate(r.rate),count(z.valid)+' / '+count(z.asked)+' 股次'],
      ['单股断报',z.asked?count(z.incidents)+' 次':'—','整体中断 '+count(z.outages)+' 次'],['收盘不符',z.mismatch||z.matched?count(z.mismatch)+' 股次':'—','可对照 '+count((z.mismatch||0)+(z.matched||0))+' 股次']
    ])+(!r.verified?warn('当前年份待核验，仅列出可确认的历史交易日。'):'')+
       (!r.count?note(r.demo?'示例库不采集真实监测记录。':'尚无盘中记录。请启用重点监测，交易时段会自动积累。'):'')+
       note('仅统计实际监测。盘中有效报价须有成交且不超过 45 秒。无采样时段、停牌及收盘不进入有效率。统计截至 '+r.observed),
      r.selected?status(r.selected)+btn('all44','取消日期筛选','link'):status('全部日期'),'sr-tint')+
      line(tabs('part44',parts,s.part),note(s.part==='days'?'显示整个窗口':r.selected||'全部日期'))+
      (s.part==='days'?timeline(s,r):s.part==='sources'?providers(r):s.part==='codes'?symbols(s,r):signals(s,r));
  }
  async function action(s,k,v){
    if(k==='part44'){s.part=v;if(v==='days'&&s.report.selected)await load(s);return;}
    if(k==='date44'){await load(s,v);s.part='codes';s.symbol='';return;}
    if(k==='all44'){await load(s);return;}
    if(k==='symbol44'||k==='reset44'){s.symbol=k==='reset44'?'':v.code;s.pages.codes44=0;return;}
    if(k==='measure44'){s.measuring=true;s.maturity=null;try{await api().call('outcomes44');}catch(err){s.measuring=false;throw err;}return;}
    if(k==='stop44')await api().call('stop44');
  }
  RadarUI.Quality44={load,view,action};
})();
