(() => {
  'use strict';
  const {api,e,n,delta,status,note,warn,btn,go,tabs,line,block,empty,field,select,toggle,submit,form,stats,table,pageTable,chart,register}=Studio;
  const sections={summary:'账户概览',flow:'逐笔流水',daily:'净值报表',import:'导入与登记',plans:'事前计划',batches:'导入历史'};
  const frequency={daily:'按日',month:'按月',quarter:'按季',year:'按年'};
  const position=p=>e(p.name||p.code||'资金')+note(p.code);
  const time=r=>e(r.date)+note(r.hasTime?r.time:'时间未提供');
  const costs=r=>r.unknown?status('暂估 0','wait'):n(r.fee/100);
  function summary(d){
    const z=d.summary;
    if(!z.count)return block('从一笔期初资金开始',
      note('单独记录本人沪深 A 股现金账户。保留存量账户的期初资金与持仓，后续可按批次导入交割单。现有手工持仓、日志和模拟账户均不受影响。')+
      line(btn('tab','导入或手工登记','primary','import')+(d.demo?btn('sample','预览演示账单'):'')+btn('template','导出样例 CSV'))+
      note('请先预览确认，再入账。无任何券商下单功能。'),'','sr-tint');
    return block('账户权益 · '+z.day,stats([
      ['总权益',n(z.equity),'现金 '+n(z.cash)],['净入金',n(z.flow),'含期初持仓成本'],['累计盈亏',delta(z.pnl,' 元'),'已实现 '+n(z.realized)],
      ['累计净值变化',delta(z.net),'费用合计 '+n(z.fees)],['最大回撤',z.drawdown==null?'—':n(z.drawdown)+'%','有效估值日']
    ])+d.alerts.map(warn).join('')+chart(d.curve,'net','%','资金流调整后累计收益'),go('profile40','查看交易画像','btn')+btn('tab','净值明细','link','daily'),'sr-tint')+
    block('账本当前持仓',table(['证券','数量','移动成本','收盘价','市值','权益占比','浮动盈亏','收益率'],d.positions.map(p=>[
      position(p),n(p.qty,0),n(p.cost,4),n(p.price)+note(p.priceDay),n(p.value),p.weight==null?'—':n(p.weight)+'%',delta(p.pnl,' 元'),delta(p.pct)]),'已清仓或尚无持仓。')+
      note('期末按本地已确认收盘价，非交易日使用上次收盘。仓位预警沿用手工账户设定的阈值，两个账户不合并。'),go('plan19','风险设置')+go('center17','更新日线'))+
    (d.coverage.length?block('持仓监测范围',table(['未清仓代码','重点监测','后台积累'],d.coverage.map(r=>[e(r.code),e(r.focus),e(r.daily)]))+
      note('两项联动分别授权，默认关闭。已通过自选或手工持仓纳入的股票仍会保留。此处显示设置范围，运行状态请到对应页面查看。'),
      go('focus34','设置重点监测','link',{tab:'config'})+go('collector41','设置后台积累','link',{tab:'settings'})):'');
  }
  function entry(d,r){
    const b={commission:'佣金',stamp:'印花税',transfer:'过户费',other:'其他费',implied:'收付反推'};
    const p=r.plan;
    return block('流水 #'+r.id+' · '+d.sides[r.side],
      line(status(r.date+' '+(r.hasTime?r.time:'未提供时间'))+e(r.code)+' '+e(r.name),note('批次 #'+r.batch+' · 原第 '+r.line+' 行 · 编号 '+(r.ref||'未提供')))+
      stats([['成交 / 业务金额',n(r.amount),'单价 '+n(r.price||null,4)],['费用',costs(r),Object.entries(r.breakdown).map(([k,v])=>b[k]+' '+n(v)).join('　')],
        ['现金变化',delta(r.change,' 元'),'余额 '+n(r.balance)],['持股变化',r.code?e(r.before+' → '+r.after):'—','移动成本 '+n(r.cost,4)]])+
      (p?line(status('原计划 #'+p.lockId)+e(p.strategy),note('事前锁定 '+p.locked.slice(0,19)))+
       note('区间 '+n(p.zoneLow)+' – '+n(p.zoneHigh)+'　计划价 '+n(p.entry)+'　失效 '+n(p.stop)+'　目标 '+n(p.target))+
       note('确认条件　'+p.confirm)+note('原始风险　'+p.risks)+
       (r.side==='buy'?line(status(r.price>p.zoneHigh?'高于区间':r.price<p.zoneLow?'低于区间':'在计划范围内',r.price>p.zoneHigh||r.price<p.zoneLow?'wait':'good'),note('相对计划价 '+n(100*(r.price/p.entry-1))+'%')):note('卖出对照时请同时查原买入批次的计划。')):
       note('无可核实的成交前锁定计划。登记时不使用未来补写的计划。')),btn('detail','收起','link',''));
  }
  function flow(s){
    const d=s.data,r=d.entries[s.detail];
    return (r?entry(d,r):'')+ block('逐笔流水',pageTable(s,'flow',['日期','业务 / 名称','股数','单价','费用','现金变化','已实现盈亏','计划',''],d.entries,(r,i)=>[
      time(r),e(d.sides[r.side])+note(r.code+' '+r.name),n(r.qty||null,0),n(r.price||null,4),costs(r),delta(r.change,' 元'),delta(r.pnl,' 元'),r.plan?'#'+r.plan.lockId:'—',btn('detail','查看','link',i)
    ]),'共 '+d.entries.length+' 笔');
  }
  function reports(s){
    const d=s.data,k=s.period;
    return block('收益与资金流',k==='daily'?pageTable(s,'daily',['日期','现金','总权益','净流入','净值','当日','回撤','缺价'],d.curve.slice().reverse(),r=>[
      e(r.day),n(r.cash),n(r.equity),n(r.flow),n(r.nav,5),delta(r.daily),delta(r.drawdown),note(r.missing.join(' ')||'—')]):
      pageTable(s,k,['区间','期初','期末','净流入','盈亏','收益率','交易 / 费用','缺口'],d.reports[k],r=>[
         e(r.label),n(r.start),n(r.end),n(r.flow),delta(r.pnl,' 元'),delta(r.returnPct),r.turns+' 笔 / '+n(r.fees),r.gaps+' 日']),
         tabs('period',frequency,k))+note('入金及期初持仓按日初流入，出金按日末流出。逐日连乘计算净值。缺价期间不显示日收益。缺价期间有出入金时从下一可估值日重新定基。');
  }
  function imports(s){
    const d=s.data;
    return block('本地文件',line(btn('file','选择交割单','primary')+btn('template','导出样例 CSV')+(d.demo?btn('sample','预览演示账单'):''))+
      note('支持 CSV（UTF-8、GB18030）、XLS、XLSX，单表最多 1 万条。字段自动识别，导入前可核对。请先补齐期初现金与持仓，现金账户不支持融资负余额。')+
      note('时间可用 09:30、0930、09:30:00 或 093000。三至四位数字按时分，五至六位按时分秒。无时间的记录按文件顺序，同日无时间的期初余额、入金优先，出金最后。当前每个行情库使用一个账本，请勿混入其他账户。'))+
      block('手工登记',form('manual','<div class="sr-grid">'+
      select('side','业务类型',d.sides,s.manual?.side||'deposit')+
      field('date','日期',s.manual?.date||d.today,'date','required max="'+d.today+'"')+
      field('time','时间（可选）',s.manual?.time,'time','step=1')+
      field('amount','资金业务金额（元）',s.manual?.amount,'number','min=0 step=0.01')+
      field('code','证券代码',s.manual?.code,'text','pattern="[0-9]{6}" placeholder="股票相关业务"')+
      field('name','证券简称',s.manual?.name)+field('qty','股数',s.manual?.qty,'number','min=0 step=1')+
      field('price','成交价 / 期初成本',s.manual?.price,'number','min=0 step=0.0001')+
      field('fee','实际总费用',s.manual?.fee,'number','min=0 step=0.01')+field('ref','成交编号',s.manual?.ref)+
      field('strategy','策略（可选）',s.manual?.strategy)+'</div>'+
      note('入金、出金、分红、税款等填正数金额。买卖和期初持仓填代码、数量、价格，金额留空。送转按实际可用日登记新增股数。')+
      line(submit('预览登记')),'stack'));
  }
  function preview(s){
    const d=s.data,p=s.preview,valid=!p.errors.length&&p.rows.length;
    return block('入账前核对 · '+p.kind,stats([['读取',p.total+' 条'],['待入账',p.rows.length+' 条'],['重复跳过',p.ignored.length+' 条'],['预计现金',n(p.summary.cash)]])+
      (Object.keys(p.mapping).length?'<details><summary>查看列名匹配</summary>'+note(Object.entries(p.mapping).map(([k,v])=>v+' → '+k).join('　'))+'</details>':'')+
      (p.errors.length?warn('存在 '+p.errors.length+' 处错误，本批次未写入。修正后请重新预览。')+pageTable(s,'errors',['位置','原因'],p.errors,r=>[e(r.line),'<div class="text35">'+e(r.reason)+'</div>']):'')+
      (p.ignored.length?note('跳过原行 '+p.ignored.slice(0,40).join('、')+(p.ignored.length>40?' 等':'')):'')+
      (p.noRef?note(p.noRef+' 笔没有成交编号。按同日、时间、业务、证券、数量、金额和费用及相同记录出现次序识别。分批导入相同成交时请先核对编号。'):'')+
      pageTable(s,'pre',['原行','日期','业务','证券','数量','单价','金额','费用','计划'],p.rows,r=>[
        e(r.line),time(r),e(d.sides[r.side]),position(r),n(r.qty||null,0),n(r.price||null,4),n(r.gross/100),costs(r),r.plan?'#'+r.plan.lockId:'—'
      ],'没有可写入的新记录。',10)+
      (valid?form('confirm',(p.unknown?toggle('acceptUnknown','有 '+p.unknown+' 笔费用缺失，暂按零估算'):'')+toggle('confirm','已核对以上记录，确认写入当前账本')+submit('确认入账')):''),
      btn('cancel','取消预览'));
  }
  function plans(s){
    const d=s.data,p=d.plans.find(p=>p.id===s.seal);
    return (p?block('确认锁定 · '+p.code+' '+p.strategy,note('计划价 '+n(p.entry)+'　失效 '+n(p.stop)+'　目标 '+n(p.target))+note(p.confirm)+note(p.risks)+warn('锁定后只匹配之后的成交，同股旧版本到此截止。关闭锁定不会删除已有证据。'),btn('abort','取消')+btn('seal','确认锁定','primary',p.id)):'')+
       block('可锁定的手工计划',note('需要在实际交易前锁定。没有成交时间时只匹配前一日及更早的锁定。导入后的计划修改不会追溯改变流水。')+
       table(['证券','策略','区间','失效 / 目标',''],d.plans.map(p=>[position(p),e(p.strategy),n(p.zoneLow)+' – '+n(p.zoneHigh),n(p.stop)+' / '+n(p.target),btn('ask','核对并锁定','link',p.id)]),'请先到「计划与风控」保存一份手工计划。'),go('plan19','制定计划'))+
       block('锁定版本',pageTable(s,'plans',['版本','证券','策略','锁定时间','结束时间',''],d.locks,p=>[p.lockId,position(p),e(p.strategy),e(p.locked.slice(0,19)),e(p.ended.slice(0,19)||'有效'),p.ended?'—':btn('release','结束匹配','link',p.lockId)]));
  }
  function batches(s){
    const d=s.data;
    return (s.undo?block('撤回最近批次 #'+s.undo,warn('撤回后将重新计算账户。保留批次记录，后续可重新导入。'),btn('abort','取消')+btn('undo','确认撤回','primary')):'')+
      block('导入历史',pageTable(s,'batch',['批次','类型','入账时间','条数','状态','操作'],d.batches,r=>[r.id,e(r.kind),e(r.added),r.count,r.undone?'已撤回 '+e(r.undone):status('有效','good'),r.id===d.undo?btn('remove','撤回最近批次','link',r.id):'—']));
  }
  register('account37',{
    initial:()=>({tab:'summary',period:'month'}),
    load:async(s,p)=>{
      s.data=await api().call('account37');s.preview=s.undo=s.detail=s.seal=null;s.pages={};s.tab=sections[p.tab]?p.tab:'summary';
    },
    view(s){
      const d=s.data;
      return line(status(d.demo?'示例库 · 独立演示账本':'联网库 · 个人交割单',d.demo?'wait':'good'),note('不改变手工持仓及模拟账户，不发送委托'))+(s.preview?preview(s):line(tabs('tab',sections,s.tab),btn('refresh','刷新','btn','',false,'refresh'))+
        ({summary:()=>summary(d),flow,daily:reports,import:imports,plans,batches}[s.tab])(s));
    },
    async action(s,key,v){
      const call=api().call;
      if(key==='tab'){s.tab=v;s.detail=s.undo=s.seal=null;return;}
      if(key==='period'){s.period=v;return;}
      if(key==='detail'){s.detail=v===''?null:Number(v);document.getElementById('main').scrollTop=0;return;}
      if(key==='remove'){s.undo=Number(v);return;}
      if(key==='ask'){s.seal=Number(v);return;}
      if(key==='abort'){s.undo=s.seal=null;return;}
      if(key==='template'){const out=await call('template37');if(out.saved)api().toast('已导出演示 CSV');return false;}
      if(['sample','file','manual'].includes(key)){
        if(key==='manual')s.manual=v;
        const r=await call(key+'37',key==='manual'?v:{});if(r.cancelled)return false;
        s.preview=r;s.pages={};document.getElementById('main').scrollTop=0;return;
      }
      if(key==='cancel'){s.preview=null;return;}
      if(key==='confirm'){
        s.data=await call('commit37',{...v,token:s.preview.token});
        s.preview=s.manual=null;s.tab='summary';api().toast('账本已更新');
      }else if(key==='undo'){
        s.data=await call('undo37',{confirm:true,id:s.undo});s.undo=null;
      }else if(key==='seal'){
        const p=s.data.plans.find(p=>p.id===Number(v));s.data=await call('lock37',{id:p.id,digest:p.digest});s.seal=null;
      }else if(key==='release')s.data=await call('release37',{id:Number(v)});
      else s.data=await call('account37');
      s.pages={};
    }
  });
})();
