(() => {
  'use strict';
  const {api,e,n,status,note,warn,btn,go,tabs,line,block,field,select,toggle,submit,form,stats,table,pageTable,register}=RadarUI.Studio;
  const choices={board:'监测状态',quality:'20 日质量',config:'范围与频率',phone:'手机推送',quote:'授权行情',delivery:'送达记录',log:'运行记录'};
  const providers={wechat:'企业微信群机器人',telegram:'Telegram 机器人'};
  function gap(q){
    const g=q.gap;
    if(g.skip)return status(g.skip,'wait');
    if(g.notified)return status('单股断报 '+g.seconds+' 秒','wait');
    if(g.misses)return note('连续缺报 '+g.misses+' 轮');
    return '';
  }
  function receipts(s){
    return block('最近 100 条推送',note('仅记录已授权的监测提醒。平台接收不代表手机收到或用户已读。回执不明时请核对手机，系统不会自动补发。')+
      pageTable(s,'receipts',['产生时间','类型','渠道','尝试次数','最近尝试','状态'],s.data.receipts,r=>[
        e(r.created),e(r.kind)+note(r.code),e(providers[r.channel]||'—'),r.attempts,e(r.last||'—'),
        status(r.label,r.state==='accepted'?'good':'wait')+note(r.due?'下次 '+r.due:'')
      ],'暂无推送。未授权时只保留本机提醒。'),btn('tab','设置手机推送','link','phone'));
  }
  function viewBoard(d){
    const current=d.quotes.filter(q=>q.label==='盘中');
    return block('行情时效',stats([
      ['重点范围',n(d.quotes.length,0)+' 只',d.demo?'示例库':d.phase],
      ['盘中有效',d.phase==='盘中'&&!d.demo?n(current.length,0)+' 只':'—','45 秒内且有成交'],
      ['轮询间隔',d.cfg.interval+' 秒','连续失败时延长'],
      ['独立进程',d.running?'运行中':'未运行',d.beat?'心跳 '+d.beat:'等待启用']
    ])+warn(d.manualNotice)+warn(d.fault)+(d.skipped?warn('超过 30 只，另有 '+d.skipped+' 只未监测。请调整范围。'):'')+
      table(['证券','价格','报价时间 · 北京','距今','状态','来源'],d.quotes.map(q=>[
        e(q.name)+note(q.code),n(q.price),e(q.stamp||'—'),q.age==null||q.age<0?'—':q.age>=3600?n(q.age/3600,1)+' 小时':n(q.age,0)+' 秒',
        status(q.label,/过期|超出|未知/.test(q.label)?'wait':'good')+gap(q),e(RadarUI.sourceLabel(q.source))]),'尚无重点股票。先到「范围与频率」填写代码，或将自选分组改为「重点关注」。'),
      go('radar','设置价格规则')+go('star','管理自选'),'sr-tint')+
    block('来源健康度',table(['来源','评分 / 100','延迟','有效 / 请求','上次检查','状态'],d.metrics.map(r=>[
      e(r.name),n(r.score,0),r.latency+' ms',r.coverage+' / '+r.expected,e(r.time),e(r.error||'正常')+note(r.retry?'重试 '+r.retry.slice(11):'')]),'启用后在交易时段采样。休市不反复访问行情接口。')+
      note('评分考虑有效覆盖与请求耗时，优先健康来源，缺报时逐只补查。免费源可能延迟、限流或中断。')+
      note('最近检查 '+(d.checked||'—')+'　下轮预计 '+(d.running&&d.next||'—')+'　推送 '+(d.delivery||'—')),go('center17','来源诊断'));
  }
  function config(d){
    const a=d.cfg;
    return block('重点范围',form('save',field('codes','指定代码 · 用逗号或空格分隔',a.codes.join(', '),'text','style="width:min(530px,68vw)" placeholder="600036, 000001"')+
        line(toggle('positions','包含手工持仓',a.positions)+toggle('ledger','包含交割单未清仓股票',a.ledger,d.demo)+toggle('watch','包含重点关注组',a.watch))+
        note('按指定代码、手工持仓、交割单未清仓股票、重点关注组的顺序，去重并排除黑名单后取前 30 只。交割单仅使用证券代码。变更持仓后自动更新。')+
        line(select('interval','连续交易时轮询',{3:'3 秒',5:'5 秒',10:'10 秒',15:'15 秒',30:'30 秒'},a.interval)+
        toggle('authorizedFirst','已授权接口优先',a.authorizedFirst,!d.channel.quote))+
        line(toggle('enabled','启用重点监测',a.enabled)+toggle('background',d.protected?'已加密，锁定或退出时暂停':'退出软件后继续运行',a.background&&!d.protected,d.protected))+
        warn('启用后会向行情源发送所选证券代码。单独进程只负责价格规则和连接提醒。切换到示例库时暂停，回到联网库时恢复。电脑关机或注销可能中断，重开软件后自动恢复。')+
        line(submit('保存监测设置',d.demo)+btn('tab','返回状态','btn','board')),'stack'),go('radar','查看价格规则'))+
      block('交易时段',note('连续交易按设定间隔检查，午间及收盘边界放慢至 30 秒。休市待机，连续失败时延长间隔，最长 150 秒。连续交易时两轮以上且持续至少 60 秒单股缺报时提醒一次，恢复后再提示。已知停牌、午休不累计。全体断报统一提醒。陈旧价格不触发新提醒。普通行情更新与重点监测开关相互独立。'));
  }
  function channel(s,phone){
    const d=s.data,c=d.channel,on=phone?c.phone:c.quote;
    const summary=on?status('已授权 · '+(phone?providers[c.phone]:'HTTPS 报价'),'good'):status('默认关闭');
    const inside=phone?
      select('kind','渠道',providers,c.phone||'wechat')+
      field('token','企业微信群 webhook 或 Telegram 令牌','','password','required autocomplete="new-password"')+
      field('dest','Telegram 会话 ID · 企业微信留空','','text','inputmode="numeric"')+
      toggle('detail','允许包含证券名称、价格和触发内容',false):
      field('url','兼容接口 HTTPS 地址','','url','placeholder="https://example.org/quotes" required')+
      field('token','Bearer 授权令牌','','password','required autocomplete="new-password"');
    const tools=on?line(btn('remove','撤销并删除凭据','btn',phone?'phone':'quote',d.demo)+(phone?btn('preview','测试推送','btn','',s.pending):'')):'';
    return block(phone?'手机推送':'授权行情接口',tools+
       (s.preview&&phone?line(warn('将向已配置的会话发送一条不含行情的测试消息。'),btn('cancel','取消')+btn('send','确认发送','primary')):'')+
       (s.result&&phone?note(s.result):'')+
       (phone?note('只推送重点范围的提醒及连接中断、恢复消息。默认只发通用提示。'+(on?(c.detail?'当前允许发送明细。':'当前只发通用提示。'):'')+'明确失败后间隔 10、30 秒各重试一次，限本交易时段内 120 秒。回执不明不重发。详情见送达记录。'):
       note('优先使用免费源。可接入您有权使用的兼容接口。HTTPS POST JSON 请求字段 codes 为六位代码数组，返回 quotes 数组。每项需提供 code、name、price、prev、open、high、low、volume（股）、amount（元）、time（北京时间 YYYY-MM-DD HH:mm:ss）。'))+
       warn('凭据保存在仅限本人读取的本机文件中，未加密时为明文，不写入行情库或普通备份。请勿在共享账号下配置。')+
       form(phone?'phone':'quote',inside+toggle('consent',phone?'允许将提醒发送至此会话':'允许向此接口发送重点股票代码')+line(submit(on?'替换授权':'保存并授权',d.demo)),'stack'),summary);
  }
  register('focus34',{
    initial:()=>({tab:'board'}),
    load:async(s,p)=>{s.tab=p.tab&&choices[p.tab]?p.tab:'board';s.data=await api().call('focus34');s.preview=false;if(s.tab==='quality')await RadarUI.Quality44.load(s);},
    view(s){
      const d=s.data;
      return line(tabs('tab',choices,s.tab),status(d.status,d.running?'good':'')+btn('refresh','刷新','btn','',false,'refresh')+
      (d.cfg.enabled?btn('pause','暂停监测'):s.tab!=='config'?btn('tab','设置监测','primary','config'):'') )+
        (d.demo?note('当前为示例数据。切换到联网行情后才可启用后台监测、授权行情及推送。'):'')+
        (s.tab==='board'?viewBoard(d):s.tab==='quality'?RadarUI.Quality44.view(s):s.tab==='config'?config(d):s.tab==='delivery'?receipts(s):s.tab==='log'?block('最近 100 条运行记录',pageTable(s,'logs',['时间','类型','内容'],d.logs,r=>[e(r.time),e(r.kind),e(r.message)],'尚无连接变更或提醒。')):channel(s,s.tab==='phone'));
    },
    async action(s,key,v){
      s.preview=false;s.result='';
      if(key==='tab'){if(v==='quality')await RadarUI.Quality44.load(s);s.tab=v;return;}
      if(key.endsWith('44'))return RadarUI.Quality44.action(s,key,v);
      if(key==='refresh'&&s.tab==='quality')await RadarUI.Quality44.load(s,s.report?.selected);
      if(key==='preview'){s.preview=true;return;}
      if(key==='cancel')return;
      if(key==='send'){s.pending=true;s.result='平台正在处理…';try{await api().call('tryChannel34',{confirm:true});}catch(err){s.pending=false;throw err;}return;}
      if(key==='phone'||key==='quote'||key==='remove'){
        try{s.data=await api().call('channel34',key==='remove'?{remove:true,type:v}:{type:key,...v});}
        finally{const p=document.querySelector('#focus34View input[type=password]');if(p)p.value='';}
        return;
      }
      if(key==='save'){s.data=await api().call('saveFocus34',v);s.tab='board';api().toast('已保存监测设置');}
      else s.data=await api().call(key==='pause'?'pauseFocus34':'focus34');
    },
    receive(s,msg,draw,work,root){
      if(msg.outcomes44){s.measuring=false;s.maturity=msg.outcomes44;if(root()&&s.tab==='quality')draw();}
      if(msg.testChannel34){s.result=msg.testChannel34;s.pending=false;if(root()&&s.tab==='phone')draw();}
      if(root()&&msg.focusTick34&&!s.busy&&['board','log','delivery'].includes(s.tab))work(async owner=>{owner.data=await api().call('focus34');});
    }
  });
})();
