/* Refresh only the small, visible status area. Never poll a password or redo a preview. */
(() => {
  'use strict';
  const {api,e,n,btn,go,tabs,block,status,note,warn,empty,line,select,form,toggle,field,submit,table,register}=RadarUI.Studio;
  const call=(op,x={})=>api().call(op,x);
  const title={tasks:'运行状态',sync:'选择性同步'};
  const kind={diff:'有差异',add:'可新增',conflict:'有冲突',same:'相同',selected:'已勾选',all:'全部'};
  const label=d=>d.mode==='live'?'联网库':'示例库';
  const elapsed=v=>v<1?'不足 1 秒':v<60?Math.floor(v)+' 秒':Math.floor(v/60)+' 分 '+Math.floor(v%60)+' 秒';
  const selectClass='sr-inline rt60-query';
  const start=()=>requestAnimationFrame(()=>document.getElementById('runtime60View')?.scrollIntoView({block:'start'}));
  function current(s){
    const d=s.data;
    const info=d.active.length?table(['任务','开始','已用时','状态','操作'],d.active.map(t=>[
      t.name==='researchTask662'?btn('agent662',t.title,'link'):t.page?go(t.page,t.title):e(t.title),e(t.started.slice(11)),elapsed(t.seconds),status(t.stopping?'正在停止':t.paused?'已暂停':'运行中',t.stopping||t.paused?'wait':'good'),
      (t.canPause?btn('pause60',t.paused?'继续':'暂停','link',t.id):'')+(t.canStop?btn('ask60',t.name==='sweep'?'暂停扫描':'停止','link',t.id):'')||'等待完成'
    ])):empty('现在没有运行中的任务。');
    const recent=d.history.slice(0,s.full?35:4);
    const rows=recent.length?table(['任务','最近结束','耗时','结果'],recent.map(v=>[
      v.page?go(v.page,v.title):e(v.title),e(v.at.slice(11)),elapsed(v.seconds),status(v.state+(v.n>1?' × '+v.n:''),v.state==='未完成'?'wait':'')
    ])):'';
    return block('正在运行 · '+d.active.length,info+note('只提供可以安全操作的任务。停止后，已经发出的网络请求仍可能完成或计费。'),
      line(note('更新于 '+d.now.slice(11)),btn('reload60','刷新','link')))+
      (s.ask?block('请确认',warn(s.ask.text)+line(btn('cancel60','返回')+btn('confirm60',s.ask.button,'primary')),'','rt60-confirm'):'')+
      settings(s)+
      (rows?block('最近记录',rows+note('只保留本次打开资料库后的 35 条任务。连续同类任务显示最近一次的用时和次数。已结束表示任务退出，资料是否完整请到原功能查看。'),
        d.history.length>4?btn('more60',s.full?'收起':'查看全部','link'):''):'');
  }
  function setting(name,value,detail,action){
    return `<div class="rt60-setting"><div><b>${e(name)}</b>　${status(value)}${note(detail)}</div><div class="sr-line">${action}</div></div>`;
  }
  function settings(s){
    const d=s.data,cloud=d.cloud,local=d.local,live=d.mode==='live',p=d.plan;
    const hidden=d.available&&d.tray;
    const close=hidden?'转入托盘':cloud.enabled?'先询问':'退出应用';
    const choice=hidden?'模拟和已授权的调用将继续。右击托盘图标可暂停云端操盘或退出。':
      (cloud.enabled?'云端操盘正在运行，关闭前可选择继续或暂停并退出。':'关窗退出后，窗口内的行情刷新与模拟暂停。')+
      (d.available?'':'当前桌面没有可用托盘，可最小化窗口继续。');
    let rows=setting('关闭主窗口',close,choice,
       d.available||d.tray?btn('tray60',d.tray?'关闭托盘驻留':'关窗转入托盘'):'')+
      setting('收盘复盘',live?d.scheduled?'已开启':'已关闭':'演示',
       live?[d.close?'最近复盘 '+d.close:'尚无收盘复盘',d.scheduled?(d.network?'允许联网':'使用本机资料'):'自动复盘已关闭',
             p.message,p.upcoming?'下次计划 '+p.upcoming.slice(0,16):''].filter(Boolean).join(' · '):'使用合成样本，切换到联网库后才按交易日更新。',
       go('review50','复盘设置'))+
      setting('行情更新',d.online?'已开启':live?'手动':'演示',
       (d.online?'交易时段每 '+d.seconds+' 秒刷新关注报价。':'可在行情页手动刷新。')+(d.wake?'检测到运行间隔，'+d.wake+' 已恢复检查。':''),
       go('settings','偏好设置'))+
      setting('云端 AI 操盘',cloud.enabled?'本轮已授权':cloud.label||'未运行',
       cloud.enabled?'暂停会取消尚未成交的指令，交易日期照常推进。':'仅在联网库按明确授权调用，重启不自动授权。',
       (cloud.enabled?btn('account60','暂停本轮','btn','cloud'):'')+go('cloud50','查看模拟'));
    if(local)rows+=setting('本机自动模拟',({running:'运行中',finished:'已完成',paused:'已暂停',ended:'提前结束'})[local.state]||'未运行',
      '独立虚拟账户。暂停期间不补历史订单。',(local.state==='running'?btn('account60','暂停本轮','btn','local'):'')+go('quant47','查看本机模拟'));
    const active=d.independent.collector||d.independent.monitor;
    rows+=setting('独立进程',active?'运行中':'无',
      '重点监测'+(d.independent.monitor?'正在运行':'未运行')+'，后台积累'+(d.independent.collector?'正在运行':'未运行')+'。独立进程按各自设置运行，退出窗口不等于停止全部进程。',
      go('focus34','重点监测')+go('collector41','后台积累'))+
      setting('每日备份',d.backup?'已开启':'已关闭',(d.lastBackup?'本次会话已检查 '+d.lastBackup+'。':'')+(d.protected?'本机已开启数据库加密。':'可在安全与备份中启用本机加密。'),
       go('tools','检查备份','link',{tab:'backups'}));
    return block('后台与关窗',rows,go('schedule31','收盘后自动更新'),'rt60-settings');
  }
  function transfer(s){
    const d=s.data,labels=d.labels,chosen=s.export,preview=s.preview;
    const saved=s.done;
    let body=saved?block(saved.message,note(saved.backup?'可在数据管理中查找合并前的安全副本。':'请通过你信任的介质把文件带到另一台电脑，密码分开保管。'),
      saved.backup?go('tools','数据管理'):btn('dismiss60','知道了','link')):'';
    if(preview)return body+compare(s);
    const selection=Object.entries(labels).map(([k,t])=>toggle(k,t+' · '+n(d.inventory[k],0)+' 项',!!chosen[k])).join('');
    return body+
      block('合并两台电脑的资料',note('用于自己的 Windows 和 Linux 电脑。手动交换加密文件，按需合并，不自动联网上传。两台电脑要使用相同类型的资料库。'),
        go('vault41','需要整库迁移？','link',{tab:'backup'}))+
      block('1　从这台电脑导出',form('export60',`<div class="rt60-parts">${selection}</div>`+
        line(toggle('notes','同时包含自选备注',!!chosen.notes,!chosen.watch),submit('导出加密文件',!Object.keys(labels).some(k=>chosen[k]))),'stack')+
        note('布局含快捷入口，保留目标设备的隐私开关和悬浮窗位置。策略只导出每组的最新定义。密钥、成交日志、监测授权、行情库和模拟账本不随文件传送。'))+
      block('2　在接收电脑核对差异',line(note('仅打开自己导出的 .srsync 文件。输入密码后先预览，不会直接改动本机资料。'),btn('preview60','选择文件并预览','primary'))+
        note('可以只勾选新增。遇到冲突，是否采用文件中的值由你逐项决定。同名策略另存，不接管本机已启用的任务。'))+
      note('需要换机并保留所有历史记录，可用整库迁移包 .srb，恢复会替换对应资料库。');
  }
  function itemDetail(item){
    if(!item)return '';
    const fields=t=>{
      if(!t)return [];
      if(item.group==='strategies')return RadarUI.strategyText54(t,item.fields,item.pools);
      if(item.group==='layout')return RadarUI.Workspace51.describeLayout(t);
      if(item.group==='positions')return [['数量（股）',t.qty],['每股成本（元）',t.cost]];
      return [['分组',t.group],['备注',Object.hasOwn(t,'note')?(t.note||'（空白）'):'本机备注保留']];
    };
    const old=new Map(fields(item.before));
    const text=(v,changed)=>'<span class="rt60-value'+(changed?' changed':'')+'">'+e(String(v))+'</span>';
    const data=fields(item.after).map(([label,value])=>[
      e(label),text(old.get(label)??'—',false),text(value,old.get(label)!==value)]);
    const help=item.group==='strategies'?'文件中的策略将另存。原策略和跟踪设置不受影响。':
      '仅核对这条记录。关闭对照后仍需选择并确认才会写入。';
    return block(item.title+' · 逐项核对',item.hidden?
      note('当前已隐藏持仓金额和股数。需要核对时，请先关闭预览，在首页显示金额后重新打开文件。'):
      note(help)+table(['项目','本机','文件中'],data),
      btn('closeDetail60','收起对照','link'),'rt60-detail');
  }
  function compare(s){
    const d=s.data,p=s.preview;
    const groups={all:'全部分类',...Object.fromEntries(p.groups.map(k=>[k,d.labels[k]]))};
    const pick=(v)=>v.state==='same'?'—':btn('pick60',v.checked?'已选 ✓':v.state==='add'?'选择':v.group==='strategies'?'另存':'采用文件',v.checked?'primary':'btn',v.number);
    const grid=table(['资料','名称或代码','本机','文件中','差异','选择'],p.rows.map(v=>[
      e(d.labels[v.group]),btn('detail60',v.title,'link rt60-title',v.number),e(v.before),e(v.after),status(v.label,v.state==='conflict'?'wait':''),pick(v)
    ]),'没有符合条件的记录。选择“全部”可以核对相同项目。');
    const jump=(txt,i)=>btn('page60',txt,'btn',i,i<0||i>=p.pages);
    const parts=Object.entries(p.parts).map(([k,t])=>d.labels[k]+' '+t+' 项').join('，');
    return block('核对差异 · '+label(d),
      line(status('新增 '+(p.count.add||0),'good')+status('冲突 '+(p.count.conflict||0),'wait')+status('相同 '+(p.count.same||0))+
        note('文件生成于 '+p.created+'。预览保留 10 分钟，离开或锁定时清除。'))+
      note('未选冲突保留本机。仅对勾选项写入，持仓数量按文件替换，不相加。文件中没有的记录不会被删除。'+(p.notes?'本文件含自选备注，勾选冲突会替换对应备注。':'本机备注保留。'))+
      form('filter60',select('group','资料类型',groups,p.group)+select('kind','显示',kind,p.kind)+field('term','查找',''+p.term,'search','maxlength="40" placeholder="代码或策略名"')+submit('筛选',false,'btn'),selectClass)+
      line(note('共 '+p.total+' 项 · 点击名称或代码逐项核对'),btn('adds60','勾选筛选结果中的新增 '+p.additions+' 项','btn','',!p.additions)+btn('none60','全部清空','link'))+
      grid+(p.pages>1?line(note(`第 ${p.page+1} / ${p.pages} 页`),jump('上一页',p.page-1)+jump('下一页',p.page+1)):''),
      btn('drop60','关闭预览','link'),'rt60-compare')+
      itemDetail(p.detail)+
      block('合并前确认 · 已选 '+p.selected+' 项',note((parts||'尚未勾选')+'。含冲突或同名 '+p.replace+' 项。会先保存本机安全副本，之后再核对所选项目。')+
        '<div class="rt60-wait" '+(d.active.length||d.independent.monitor||d.independent.collector?'':'hidden')+'>'+warn('请等待任务完成并暂停独立监测和后台积累后再合并。可以保留当前预览。')+'</div>'+
        line(btn('drop60','取消'),btn('apply60','确认所选项目…','primary','',!p.selected)));
  }
  let timer,epoch=0;
  function reset(s){
    clearTimeout(timer);epoch++;
    if(s.preview)call('discard60',{token:s.preview.token}).catch(()=>{});
    s.preview=null;s.ask=null;
  }
  function schedule(s,delay=5000){
    const generation=epoch;
    clearTimeout(timer);
    if((s.tab!=='tasks'&&!s.preview)||!page.root()||s!==page.state())return;
    timer=setTimeout(async()=>{
      if(generation!==epoch||s!==page.state()||!page.root())return;
      const skip=()=>s.busy||s.ask||document.hidden||document.querySelector('dialog[open]')||document.getElementById('overlay')?.firstChild;
      if(!skip()){
        const before=s.data;
        try{
          const next=await call('runtime60');
          if(generation!==epoch||s!==page.state()||!page.root())return;
          if(!skip()&&before===s.data&&s.tab==='sync'&&s.preview){
            s.data=next;
            // Never replace the filter form, caret or the user's comparison.
            const wait=page.root().querySelector('.rt60-wait');
            if(wait)wait.hidden=!next.active.length&&!next.independent.monitor&&!next.independent.collector;
          }
          if(!skip()&&before===s.data&&s.tab==='tasks'){
            const sig=d=>JSON.stringify({...d,now:null,active:d.active.map(v=>({...v,seconds:0}))});
            s.data=next;
            if(sig(next)!==sig(before)){
              const old=document.activeElement;
              const focused=page.root().contains(old)&&old.matches('button[data-do]');
              page.draw();
              if(focused){
                const twin=Array.from(page.root().querySelectorAll('button[data-do]')).find(el=>
                  el.dataset.do===old.dataset.do&&el.dataset.value===old.dataset.value);
                (twin||page.root().querySelector('[data-do=reload60]'))?.focus({preventScroll:true});
              }
            }else{
              const at=page.root().querySelector('.sr-block:first-child .sr-line:first-child .sr-hint');
              if(at)at.textContent='更新于 '+next.now.slice(11);
              const rows=page.root().querySelectorAll('.sr-block:first-child tbody tr');
              rows.forEach((r,i)=>{if(next.active[i])r.cells[2].textContent=elapsed(next.active[i].seconds);});
            }
          }
        }catch{}
      }
      if(generation===epoch)schedule(s);
    },delay);
  }
  async function load(s){
    const response=await call('runtime60');
    s.data=response;s.ask=null;
    schedule(s);
  }
  const page=register('runtime60',{
    initial:()=>({tab:'tasks',export:{watch:true},full:false,preview:null,done:null}),
    async load(s,p){
      reset(s);s.tab=p.tab==='sync'?'sync':'tasks';s.done=null;
      await load(s);
    },
    leave:reset,
    view(s){
      const d=s.data;
      return line(tabs('tab60',title,s.tab)+status(label(d),d.mode==='demo'?'wait':'good'),note('Ctrl + Shift + B　运行与换机'))+
        (s.tab==='tasks'?current(s):transfer(s));
    },
    async action(s,a,v){
      if(a==='tab60'){
        if(v===s.tab)return false;
        reset(s);s.tab=v;s.done=null;s.export={watch:true};await load(s);start();return;
      }
      if(a==='agent662'){RadarUI.Guide51.research();return false;}
      if(a==='reload60')return load(s);
      if(a==='more60'){s.full=!s.full;return;}
      if(a==='cancel60'){s.ask=null;return load(s);}
      if(a==='tray60'){s.data=await call('tray60',{tray:!s.data.tray});return;}
      if(a==='account60'){
        s.ask={op:'pauseAccount60',x:{source:v,id:s.data[v].id,confirm:true},button:'暂停本轮',
          text:v==='cloud'?'将暂停云端模拟，取消尚未成交的指令，重新开始需要授权。已发出的请求仍可能计费。':'暂停后交易日期照常推进，恢复时不会补单。'};
      }else if(a==='ask60'||a==='pause60'){
        const t=s.data.active.find(q=>q.id===v);
        if(!t)return load(s);
        if(a==='pause60'){s.data=await call('pauseTask60',{name:t.name,id:v,paused:!t.paused});return;}
        s.ask={op:'stopTask60',x:{name:t.name,id:v,confirm:true},button:t.name==='sweep'?'暂停扫描':'停止任务',
          text:'确认停止“'+t.title+'”？已保存的资料保留，未完成的结果可能无法继续。已发出的请求无法撤回。'};
      }else if(a==='confirm60'){
        const ask=s.ask;s.ask=null;
        if(ask){
          try{s.data=await call(ask.op,ask.x);}
          catch(err){await load(s);page.draw();throw err;}
        }
        return;
      }else if(a==='dismiss60'){s.done=null;return;}
      else if(a==='export60'){
        const selected=Object.keys(s.data.labels).filter(k=>v[k]);
        const r=await call('exportSync60',{selected,notes:!!(v.watch&&v.notes)});
        if(r.cancelled)return false;
        s.done={message:`已加密导出 ${r.count} 项 · ${n(r.size/1024,1)} KB`};
        s.export={watch:true};start();return;
      }else if(a==='preview60'){
        const p=await call('previewSync60');
        if(p.cancelled)return false;
        if(!page.root()||s!==page.state()){
          await call('discard60',{token:p.token});return false;
        }
        s.preview=p;s.done=null;
        await load(s);start();return;
      }else if(a==='drop60'){
        reset(s);s.done=null;await load(s);start();return;
      }else if(a==='apply60'){
        const p=s.preview;
        const r=await call('applySync60',{token:p.token,selected:p.selected,confirm:true});
        if(r.cancelled)return false;
        s.preview=null;s.done=r;s.export={watch:true};await load(s);start();return;
      }else if(s.preview){
        const p=s.preview,q={token:p.token,page:p.page,kind:p.kind,group:p.group,term:p.term};
        if(a==='detail60')q.inspect=Number(v);
        if(a==='closeDetail60'){
          const number=p.detail.number;p.detail=null;
          requestAnimationFrame(()=>page.root()?.querySelector('.rt60-title[data-value="'+number+'"]')?.focus());
          return;
        }
        if(a==='page60')q.page=Number(v);
        if(a==='filter60')Object.assign(q,v,{page:0});
        if(a==='adds60')q.action='new';
        if(a==='none60')q.action='none';
        if(a==='pick60'){
          const row=p.rows.find(o=>o.number===Number(v));
          Object.assign(q,{number:row.number,checked:!row.checked,action:'toggle'});
        }
        const updated=await call('exchangePage60',q);
        if(s.preview!==p||!page.root()||page.state()!==s)return false;
        s.preview=updated;
        if(a==='detail60')requestAnimationFrame(()=>{
          const el=page.root()?.querySelector('.rt60-detail');
          el?.scrollIntoView({block:'start'});
          el?.querySelector('button')?.focus({preventScroll:true});
        });
        if(a==='page60')start();
        return;
      }
      if(s.ask)requestAnimationFrame(()=>page.root()?.querySelector('.rt60-confirm')?.scrollIntoView({block:'nearest'}));
    },
    receive(s,msg,draw,work,root){
      if(msg.discarded60&&s.preview){
        s.preview=null;s.done={message:'预览已清除，未提交的内容没有写入。'};
        if(root())draw();return;
      }
      if(!root()||!s.data||s.busy)return;
      if(msg.jobs&&(s.tab==='tasks'||s.preview))schedule(s,550);
    }
  });
  RadarUI.events.onPage('runtime60', 'change',ev=>{
    const el=ev.target;
    if(!el.closest('#runtime60View [data-submit=export60]'))return;
    const s=page.state();
    s.export[el.name]=el.checked;
    if(!s.export.watch)s.export.notes=false;
    const f=el.form;
    f.elements.notes.checked=!!s.export.notes;
    f.elements.notes.disabled=!s.export.watch;
    f.querySelector('[type=submit]').disabled=!Object.keys(s.data.labels).some(k=>s.export[k]);
  });
})();
