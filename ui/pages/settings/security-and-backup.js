/* Passwords live exclusively in native dialogs. Never request them via JS. */
(()=>{
  'use strict';
  const {api,e,n,status,note,warn,btn,go,tabs,line,block,field,select,form,toggle,submit,stats,pageTable,table,register}=RadarUI.Studio;
  const sections={guard:'密码与锁定',backup:'备份与迁移',layout:'布局与快捷键',check:'诊断与更新'};
  const periods={0:'关闭',5:'5 分钟',10:'10 分钟',15:'15 分钟',30:'30 分钟',60:'60 分钟'};
  const types={daily:'每日备份',manual:'手动及导入',safety:'安全副本'};
  const size=x=>x>=2**30?n(x/2**30,2)+' GiB':x>=2**20?n(x/2**20,1)+' MiB':n(x/1024,0)+' KiB';
  const busy=d=>d.active?warn('独立服务正在运行。转换或恢复前请暂停重点监测与后台积累，等进程退出后再刷新。')+line(go('focus34','重点监测')+go('collector41','后台积累')):'';
  function space(d){
    const s=d.space;
    return block('本机空间',stats([['资料库合计',size(s.data),'演示与联网'],['扫描进度',size(s.scan)],['本机备份',size(s.backups)],['合计占用',size(s.total),'含目录内设置'],['磁盘可用',size(s.free)]])+
      note('以上不包含额外目录、另存的迁移包与系统缓存。'),go('center17','数据维护'));
  }
  function guard(s){
    const d=s.data;
    return block('启动密码与数据库加密',line(status(d.protected?'已加密 · SQLCipher 4':'当前数据库未加密',d.protected?'good':'wait'),
      d.protected?btn('lock41','立即锁定','primary')+btn('rotate41','更换密码')+btn('unprotect41','关闭保护'):btn('protect41','启用密码与加密','primary'))+
      note('保护演示与联网数据库、扫描文件、本机备份和私有渠道配置。已另存的文件、系统缓存和截图不受保护。转换期间会先生成临时副本，确认空间充足并避免突然断电。')+
      warn('遗忘密码无法重置。建议先导出独立密码的加密迁移包，并将密码另行保管。')+busy(d)+
      (d.protected?form('idle',select('idle','无操作后锁定',periods,String(d.idle))+submit('保存')):'')+
      note('开启保护后，锁定窗口或退出时独立进程暂停，解锁后继续。锁定保留当前会话，密码错误无法查看页面，取消解锁将退出。请同时使用系统锁屏。'),
      btn('tab','先做加密备份','link','backup'),'sr-tint')+space(d);
  }
  function backup(s){
    const d=s.data,x=d.external;
    return block('只合并部分资料',note('只想带走自选、手工持仓、布局或策略时，可加密导出并逐项处理冲突。'),
      go('runtime60','选择性同步','btn',{tab:'sync'}))+
      block('跨电脑迁移 · '+(d.mode==='live'?'联网库':'示例库'),line(btn('portable41','导出加密迁移包','primary')+btn('restore41','从迁移包恢复'))+
      note('每个 .srb 文件保存当前行情库的数据库，包括自选、计划、交割单和研究档案，不含独立服务授权、推送密钥、模型凭据或全市场扫描进度。另一台电脑先切到相同模式，再选择文件并输入迁移密码。')+
      note('恢复将替换当前库，程序先验证内容并保存原库安全副本。仅导入本人可信备份。迁移密码与启动密码分别管理。')+busy(d),'','sr-tint')+
      block('额外加密备份目录',(x.folder?'<div class="sr-text">'+e(x.folder)+'</div>'+note((x.last||'尚无副本')+'　'+(x.state||'下一次本机备份时保存'))+
        (x.lastFile?note('最近成功文件　'+x.lastFile):''):note('尚未设置。可选另一个本地目录或已挂载的外置磁盘。'))+
        line(btn('directory41',x.folder?'更换目录或密码':'选择备份目录')+(x.folder?btn('forget41','停用额外目录'):'')+
        btn('backupLocal','立即备份','btn','',api().state().jobs?.includes('backupLocal')))+
        note('本机备份始终保留。设置目录时指定独立密码，此后每次创建本机备份都会额外生成 .srb。修改密码只影响新文件。外部副本不自动删除，须自行管理空间。'),
        go('tools','每日备份开关','link',{tab:'backups'}))+
      block('当前库的本机恢复点',pageTable(s,'copies',['类型','创建时间','存储方式','大小'],d.copies,r=>[e(types[r.kind]),e(r.time),status(r.encrypted?'已加密':'普通 SQLite',r.encrypted?'good':''),size(r.size)],'暂无本机恢复点，可点击立即备份。'),go('tools','数据管理与恢复','btn'))+space(d);
  }
  function layout(){
    const p=api().state().preferences35,choices={'':'不绑定',...api().destinations()};
    return block('当前行情库的工作区',form('layout',
      '<div class="sr-grid">'+select('home','启动首页',{home:'今日 · 市场总览',cockpit35:'今日 · 时段待办（交易驾驶舱）'},p.home)+
      select('finder','查找功能',{k:'Ctrl + K',j:'Ctrl + J',g:'Ctrl + G',off:'关闭'},p.finder)+'</div>'+
      line(toggle('compact','紧凑列表',p.compact)+toggle('prioritize','今日待办优先显示风险',p.prioritize))+
      note('星标页面会显示在左侧「我的常用」。输入文字时页面快捷键不跳转。')+
      RadarUI.Forms62.fold('keys63','设置 Alt + 1 至 6 快捷键',
        '<div class="sr-grid">'+p.quick.map((key,i)=>select('quick'+i,'Alt + '+(i+1),choices,key)).join('')+'</div>')+
      line(submit('保存偏好')+btn('reset','恢复默认')),'stack'),btn('pins','管理星标','link'),'sr-tint');
  }
  function verification(r){
    if(!r)return '';
    const isPackage=['deb','zip','exe'].includes(r.artifact),win=r.platform==='windows';
    const identity=r.signed?(isPackage?'安装包签名有效':'清单签名有效 · 尚未检查安装包'):(r.verified?'摘要一致 · 未验证发布者':'未验证发布者');
    const suggestion=r.direction==='older'?'这是较旧的版本。不要用旧版直接打开新版数据库。需要回退时，请使用升级前备份。':
      r.direction==='same'?'选择的版本与当前一致，无需重复安装。':
      !isPackage?(win?'把同版本的 EXE 或 ZIP 与 Windows 签名清单放在一起，再选择该文件核验。':'下载对应的 DEB 和同名 .sig 文件，再选择 DEB 核验。'):
      r.signed?'安装前分别备份两个资料库，暂停独立服务并退出应用，再通过系统安装。':'请先取得配套签名或签名清单。';
    return '<div id="releaseResult45" class="stack">'+line(status(r.result,r.direction==='older'?'wait':'')+e(r.version),status(identity,r.signed?'good':'wait'))+
      note((win?(r.artifact==='exe'?'EXE':'ZIP'):'DEB')+' SHA-256　'+r.sha256)+(r.commit?note('提交　'+r.commit):'')+
      (r.signed?'':warn('文件缺少可信签名，不能确认发布者。请勿直接安装。'))+note(suggestion)+'</div>';
  }
  function checks(s){
    const r=s.version,w=s.data.writeWait;
    return block('本机自检',table(['检查项','状态','说明'],(s.checks||s.data.checks).map(v=>[e(v.name),status(v.ok?'正常':'待核对',v.ok?'good':'wait'),e(v.item)]))+
      line(btn('inspect41','检查数据库与备份','primary')+btn('logs41','导出脱敏诊断'),go('tools','日历与检查','link',{tab:'health'}))+
      (w?note('本次打开资料库后，写入等待最长 '+n(w.maxMs,2)+' 毫秒，超过 200 毫秒 '+w.over200+' 次，锁错误 '+w.busyErrors+' 次。含执行和磁盘耗时。'):'')+
      note('完整检查会读取当前库并核对最新本机备份。导出文件包含版本、日期、模式、自检状态、写入耗时统计、错误分类和程序代码位置，不含证券代码、持仓、个人路径、报错原文、密钥或接口地址。'))+
      block('版本检查 · 当前 '+s.data.version,line(btn('updates46','软件更新','primary')+btn('update41',s.data.windows?'选择 EXE、ZIP 或版本清单':'选择 DEB 或版本清单'))+
        note(s.data.windows?'将原名 EXE 或 ZIP 和对应的 StockRadar-版本-windows-x64.json 放在同一目录，选择 EXE 或 ZIP 核验 Ed25519 签名。只选清单无法检查已下载的文件。':'把 DEB 与同名 .deb.sig 或对应的 StockRadar-版本.json 放在同一目录，选择 DEB 核验 Ed25519 签名。仅打开清单不能验证本机安装包。')+
        form('remote',field('url','可选的 HTTPS 版本清单地址',s.url||'','url','required maxlength="512" placeholder="由可信发布方提供"')+
          toggle('consent','仅本次联网读取')+submit('检查远程版本',false,'btn'))+
        note('「软件更新」使用 GitHub 正式版，可关闭每日检查。自填清单只用于本次比对，不能改变下载来源。')+
        verification(r)+
        '<details><summary>发布公钥和升级步骤</summary><div class="sr-text">'+e('公钥指纹 SHA-256（SPKI）　'+s.data.keyFingerprint)+'</div>'+
        note('从独立可信渠道核对指纹。先备份示例库和联网库，记录当前版本，核对文件及发布签名。退出观潮后用系统安装新版。首次启动请检查自选、持仓、提醒和最近备份。')+
        note('如需回退，先另存当前资料，使用旧版软件和升级前的备份。不要用旧版覆盖新版数据。')+'</details>',btn('tab','备份与迁移','link','backup'));
  }
  async function reload(s){s.data=await api().call('vault41');}
  register('vault41',{
    initial:()=>({tab:'guard'}),
    async load(s,p){s.tab=Object.hasOwn(sections,p.tab)?p.tab:'guard';s.checks=null;await reload(s);},
    view(s){
      const d=s.data;
      return line(tabs('tab',sections,s.tab),btn('refresh','刷新','btn','',false,'refresh'))+
        line(status(d.mode==='demo'?'当前 · 示例库':'当前 · 联网库',d.mode==='demo'?'wait':'good')+note('密码保护与额外目录适用于本机两个库，布局按库保存。'))+
        ({guard,backup,layout,check:checks}[s.tab])(s);
    },
    async action(s,key,v){
      const call=api().call;
      if(key==='tab'){s.tab=v;return;}
      if(key==='updates46'){await RadarUI.updates46.open();return false;}
      if(key==='pins'){RadarUI.openFinder35();return false;}
      if(key==='layout'||key==='reset'){
        const values=key==='reset'?{home:'home',finder:'k',quick:['cockpit35','star','radar','account37','calendar38','replay32'],compact:false,prioritize:false}:
          {...v,quick:Array.from({length:6},(_,i)=>v['quick'+i])};
        const state=api().state(),prefs=await call('pref35',values);
        if(state.mode!==api().state().mode)return false;
        api().state().preferences35=prefs;api().refreshLayout();api().toast('工作区偏好已保存');return;
      }
      if(key==='backupLocal'){const r=await call(key);api().state().jobs=r.jobs||[];api().toast('正在创建本机备份');return;}
      if(key==='inspect41'){s.checks=(await call(key)).checks;return;}
      if(key==='remote'||key==='update41'){
        document.querySelector('#releaseResult45')?.remove();s.version=null;s.url=key==='remote'?v.url:'';
        const r=await call(key==='remote'?'checkUrl41':key,key==='remote'?v:{});
        if(!r.cancelled)s.version=r;
        return;
      }
      if(key==='refresh'){s.checks=null;return reload(s);}
      const result=key==='idle'?await call('idle41',{minutes:Number(v.idle)}):await call(key);
      if(result.cancelled||key==='lock41')return false;
      if(result.restored){
        api().resetTools();api().navigate('vault41',{tab:'backup'});api().toast(result.message);return false;
      }
      await reload(s);
    },
    receive(s,msg,draw,work,root){
      if(root()&&s.data&&s.tab==='backup'&&!s.busy&&msg.tool?.name==='backupLocal')work(reload);
    }
  });
})();
