(() => {
  'use strict';
  const {api,e,n,status,note,warn,btn,go,tabs,line,block,empty,field,select,toggle,submit,form,stats,pageTable,register}=RadarUI.Studio;
  const tabs38={agenda:'风险清单',month:'月历',add:'补录与导入',sync:'跟踪设置'};
  const filters={all:'全部有效',near:'7 日内',held:'我的持仓',risk:'风险类',unread:'未读',unknown:'事件日待查',void:'已撤回'};
  const labels=d=>Object.fromEntries(d.categories.map(k=>[k,k]));
  const active=d=>d.rows.filter(r=>!r.void);
  const dateTag=r=>!r.event?status('日期待查'):r.near?status(r.due?'还有 '+r.due+' 日':'今天','wait'):note(r.due<0?'已过日期':'已排期');
  function table(s,rows){
    return pageTable(s,'agenda',['股票','公告标题 / 类别','披露时间','事件日期','状态','操作'],rows,r=>[
      '<b>'+e(r.code)+'</b>'+note(r.held?'持仓':r.watched?'自选':'其他'),
      '<div class="text35">'+e(r.title)+'</div>'+note(r.categories.join(' · ')),
      e(r.disclosed||'—')+note(r.at||''),e(r.event||'')+dateTag(r),
      status(r.void?'已撤回':r.seen?'已读':'未读',r.void||r.seen?'':r.high?'bad':'wait')+note('第 '+r.version+' 版'),
      btn('open','依据','link',r.id)+(!r.void?btn('read',r.seen?'标未读':'标已读','link',r.id):'')
    ],'没有符合条件的事件。请调整筛选，或在「补录与导入」登记已经核实的事项。',12);
  }
  function agenda(s){
    const d=s.data,rows=active(d);
    const f=s.filter,filtered=d.rows.filter(r=>(f.type==='void'?r.void:!r.void)&&
      (!f.code||r.code.includes(f.code))&&(!f.category||r.categories.includes(f.category))&&
      ({held:r.held,near:r.near,risk:r.high,unread:!r.seen,unknown:!r.event}[f.type]??true));
    return block('',stats([['跟踪标的',d.targets+' 只','手工及账本持仓 '+d.held+' 只'],['7 日内',rows.filter(r=>r.near).length+' 项','按事件日期'],['持仓风险',rows.filter(r=>r.high&&r.held&&!r.seen).length+' 项','风险类未读标题'],['未定日期',rows.filter(r=>!r.event).length+' 项','请查实施公告']]),'','sr-tint')+
      block('公告与事件',form('filter',select('type','范围',filters,f.type)+select('category','类别',{'':'所有类别',...labels(d)},f.category)+field('code','代码',f.code,'text','pattern="[0-9]{0,6}" placeholder="可选"')+submit('筛选')+btn('reset','清除'))+
        table(s,filtered)+note('标题分类仅做核对提醒，解除质押、撤销风险警示等也可能命中。披露时间与实际事件日期分别保存，不从标题推算执行日。'),
        d.demo?btn('example','载入演示事件'):go('events29','公告与新闻'));
  }
  function month(s){
    const selected=s.date,ym=selected.slice(0,7),[year,m]=ym.split('-').map(Number);
    const offset=(new Date(year,m-1,1).getDay()+6)%7,days=new Date(year,m,0).getDate();
    const calendar=Array.from('一二三四五六日',v=>'<small>'+v+'</small>').join('')+'<span></span>'.repeat(offset);
    const dates=active(s.data).filter(x=>x.event.startsWith(ym));
    const cells=Array.from({length:days},(_,i)=>{
      const stamp=ym+'-'+String(i+1).padStart(2,'0'),rs=dates.filter(r=>r.event===stamp),high=rs.some(r=>r.high);
      return '<button class="'+(stamp===selected?'chosen ':'')+(stamp===s.data.today?'today ':'')+'" data-do="day" data-value="'+stamp+'"><b>'+ (i+1)+'</b>'+(rs.length?status(rs.length+' 项',high?'bad':''):'')+'</button>';
    }).join('');
    return block(year+' 年 '+m+' 月　'+dates.length+' 项','<div class="month38">'+calendar+cells+'</div>'+note('只展示已有明确事件日期的记录，红色代表含风险类标题。'),btn('move','上月','btn',-1)+btn('today','今天')+btn('move','下月','btn',1))+
       block(selected,table(s,dates.filter(r=>r.event===selected)),btn('tab','补录事件','link','add'));
  }
  function editor(s){
    if(s.preview)return block('待导入 '+s.preview.items.length+' 项',pageTable(s,'pre',['证券','标题','披露日期','事件日期','来源'],s.preview.items,r=>[e(r.code),'<div class="text35">'+e(r.title)+'</div>',e(r.disclosed||'—'),e(r.event||'待查'),e(r.source)])+
      note('相同编号或同一公告修订时增加版本。原始记录保留。'),btn('cancel','取消')+btn('apply','确认导入','primary'));
    return block('登记已核实的事件',form('save','<div class="sr-grid">'+field('code','证券代码','','text','pattern="[0-9]{6}" required')+
       field('disclosed','披露日期','','date')+field('event','事件日期',s.fromMonth?s.date:'','date')+
       select('category','分类',{'':'按标题识别',...labels(s.data)},'')+field('ref','事件编号（可选）')+'</div>'+
       field('title','公告标题','','text','required maxlength="300"')+field('source','来源','','text','required maxlength="150"')+
       field('url','原文链接（巨潮或沪深交易所）','','url')+field('note','核对备注')+
       line(submit('保存事件'),note('至少保留一个已核实的日期。同证券同编号用于修订。')),'stack'))+
       block('批量导入 CSV',note('首行列名　'+s.data.columns.join('、'))+note('支持 UTF-8 或 GB18030。日期按 YYYY-MM-DD 填写，类别可留空。单次最多 2000 项。'),btn('file','选择文件'));
  }
  function sync(s){
    const d=s.data,p=d.policy;
    return block('自动跟踪',form('enable',select('hours','每只更新间隔',{2:'2 小时',6:'6 小时',12:'12 小时',24:'24 小时'},p.hours)+
      toggle('enabled','允许向巨潮资讯查询自选及持仓代码',p.enabled,d.demo)+submit('保存',d.demo))+
      note('联网库打开且桌面或托盘运行期间，轮换查询非黑名单自选、手工和账本持仓。每批至多 6 只，每只取最近 10 条标题，间隔 5 秒。失败后 10 分钟起退避，最多 6 小时。')+
      note('已知事件日提前 7、3、1 日及当天检查一次。系统通知还需要桌面通知权限。原文链接只在点击后交给系统浏览器。')+
      warn('公开接口可能限流、缺项或暂不可用。标题不是完整公告。重要事项请核对原文并补录，尤其是财报预约与股份可流通日期。'))+
      block('最近检查',pageTable(s,'check',['代码','最近检查','结果','下次计划'],d.checks,r=>[e(r.code),e(r.stamp),e(r.state),e(r.due)]));
  }
  function details(s){
    const r=s.row;
    return block(r.code+' · '+r.title,line(status(r.held?'持仓':r.watched?'自选':'其他')+status(r.categories.join(' · '),r.high?'wait':''),dateTag(r))+
      note('披露 '+(r.disclosed||'未知')+' '+r.at+'　事件日期 '+(r.event||'待核实')+'　'+r.source)+
      (r.url?'<div class="sr-text">'+e(r.url)+'</div>'+line(btn('url','系统浏览器查原文','btn'),note('请核对域名再打开。')):note('没有原文链接，可按来源编号查证。'))+
      (r.void?'':form('date',field('event','核实事件日期',r.event,'date')+'<div class="sr-wide">'+field('note','日期依据 / 更正说明',r.note,'text','required maxlength="600"')+'</div>'+submit('保存新版本')))+
      line(btn('review','本地分析标题')+(r.void?'':btn('void','撤回此事件','link')))+
      (s.analysis?block('标题分析',note(s.analysis.direction)+s.analysis.risks.map(note).join('')+s.analysis.checks.map(note).join(''),go('events29','分析完整材料','link',{code:r.code})):'' )+
      (s.void?line(warn('确认撤回后不再提醒，历史版本仍可查询。'),btn('abort','取消')+btn('remove','确认撤回','primary')):''),
      btn('close','返回'))+block('版本记录',pageTable(s,'versions',['版本','本机采集','事件日','标题 / 日期依据'],s.history,r=>[
        r.version,e(r.stamp),e(r.event||'待核实'),'<div class="text35">'+e(r.title)+note(r.void?'已撤回':r.note)+'</div>']));
  }
  const blank=()=>({code:'',category:'',type:'all'});
  register('calendar38',{
    initial:()=>({tab:'agenda',filter:blank()}),
    load:async(s,p)=>{
      s.data=await api().call('calendar38');s.row=s.preview=null;s.tab=tabs38[p.tab]?p.tab:'agenda';
      s.filter={...blank(),code:p.code||''};s.pages={};s.date=s.data.today;s.fromMonth=false;
    },
    view(s){
      if(s.row)return details(s);
      const d=s.data;
      return line(tabs('tab',tabs38,s.tab),status(d.demo?'示例数据':d.policy.enabled?'自动跟踪':'手动更新',d.policy.enabled?'good':'')+
        (d.busy?btn('stop','暂停更新'):btn('sync','轮换查公告','btn','',d.demo))+btn('reload','刷新'))+
        (s.info?note(s.info):'')+({agenda,month,add:editor,sync}[s.tab])(s);
    },
    async action(s,key,v){
      const d=s.data;
      if(key==='tab'){s.fromMonth=s.tab==='month';s.tab=v;s.preview=null;s.pages={};return;}
      if(key==='day'||key==='today'){s.date=key==='today'?d.today:v;return;}
      if(key==='move'){const date=new Date(s.date+'T12:00:00Z');date.setUTCDate(1);date.setUTCMonth(date.getUTCMonth()+Number(v));s.date=date.toISOString().slice(0,10);return;}
      if(key==='filter'||key==='reset'){s.filter=key==='reset'?blank():v;s.pages={};return;}
      if(key==='cancel'){s.preview=null;return;}
      if(key==='void'||key==='abort'){s.void=key==='void';return;}
      if(key==='open'){
        const versions=await api().call('history38',{id:Number(v)});s.history=versions.versions;s.row=d.rows.find(r=>r.id===Number(v));s.analysis=null;s.void=false;s.pages.versions=0;document.getElementById('main').scrollTop=0;return;
      }
      if(key==='url'){await api().call('source38',{id:s.row.id});return false;}
      if(key==='review'){const r=s.row;s.analysis=await api().call('eventAnalyze29',{code:r.code,title:r.title,date:r.disclosed,source:r.source,sample:d.demo});return;}
      if(key==='file'){const p=await api().call('file38');if(!p.cancelled)s.preview=p;return;}
      const calls={example:['import38',{sample:true}],apply:['import38',{token:s.preview?.token,confirm:true}],read:['read38',{id:Number(v),seen:!d.rows.find(r=>r.id===Number(v))?.seen}],date:['verify38',{...v,id:s.row?.id}],remove:['void38',{id:s.row?.id,confirm:true}],save:['save38',v],sync:['notices38',{}],enable:['enable38',v],stop:['stop38',{}]};
      s.data=await api().call(...(calls[key]||['calendar38',{}]));s.row=s.preview=null;
      if(['save','apply','example','remove','date'].includes(key)){s.tab='agenda';s.filter=blank();s.pages={};}
      if(key==='enable')s.info='已保存跟踪设置';
    },
    receive(s,msg,draw,work,root){
      if(!msg.notice38)return;
      s.info=msg.notice38;
      if(s.data)s.data.busy=false;
      if(root()&&!s.row&&!s.busy&&s.tab!=='add'&&!root().contains(document.activeElement))work(async owner=>{owner.data=await api().call('calendar38');});
    }
  });
})();
