/* Security history, selected by public and machine-visible time. */
(()=>{
  'use strict';
  const {api,e,n,note,warn,status,btn,go,tabs,line,block,field,select,form,toggle,submit,stats,pageTable,register,values}=RadarUI.Studio;
  const scopes={watch:'当前自选',positions:'当前手工持仓',local:'本地股票',archive:'已有档案'};
  const methods={known:'当时已知',published:'事后重建'};
  const labels={look:'按日核查',input:'补充档案'};
  const missing=v=>v?e(v):status('缺项','wait');
  const name=(d,k)=>e(d.kinds[k.kind])+(k.slot?note(k.slot):'');
  function search(d){
    return form('find',field('code','指定证券优先',d.code,'text','placeholder="如 600036" maxlength="6"')+
      select('scope','核查范围',scopes,d.scope)+field('day','核查日',d.day,'date','required max="'+d.today+'"')+
      select('method','时间口径',methods,d.method)+submit('查询')+(d.code?btn('list','返回范围'):''))+
      (d.method==='published'?warn('按披露时间重建，含当时未录入的资料。仅用于事后核对。'):note('只采用当日已生效、已披露且已入库的资料。仅填披露日期的资料从次日零时起可用。'));
  }
  function list(s){
    const d=s.data;
    const rows=d.rows.filter(r=>!s.gap||!r.complete);
    const summary=stats([['核查证券',n(d.count,0)+' 只'],['关键状态齐全',n(d.complete,0)+' 只'],['七类字段覆盖',d.count?n(d.fields*100/(7*d.count),1)+'%':'—'],['用到后补资料',n(d.later,0)+' 只']]);
    return block('时点覆盖',search(d)+summary+note('关键状态指上市、风险标记、交易状态。覆盖率按每只证券的七类字段计数，概念有进出记录即计一项。完整性不代表来源可靠，须核对出处。范围采用当前名单。'),go('replay32','历史池回测','btn'),'sr-tint')+
      block('证券状态 · '+d.day,pageTable(s,'items',['证券','核对依据','上市 / 风险','交易','行业','概念成分','最近披露',''],rows,r=>[
        e(r.name||'简称未录')+note(r.code),status(r.basis,r.complete&&r.passed&&!r.later?'good':'wait')+note(r.why),
        missing(r.listed)+' / '+missing(r.st),missing(r.trade),missing(r.industry),r.hasTheme?(r.themes.map(e).join('、')||'已移出'):missing(),missing(r.reportDay)+note(r.report||''),btn('read','沿革','link',r.code)
      ],s.gap?'没有关键状态缺项':'还没有记录。可更换范围、输入证券代码或补充档案。'),
      btn('gap',s.gap?'显示全部':'只看关键缺项','btn')+btn('tab','补充档案','link','input'));
  }
  function detail(s){
    const d=s.data,r=d.rows[0],ask=s.ask&&r.details.find(k=>k.id===s.ask);
    return block('核查证券',search(d)+line(status(r.code)+e(r.name||'简称未录')+status(r.basis,r.complete?'good':'wait'),btn('add','补充变更','btn'))+
      stats([['上市状态',missing(r.listed)],['风险标记',missing(r.st)],['交易状态',missing(r.trade)],['行业',missing(r.industry)]])+
      note('有效概念 · '+(r.hasTheme?(r.themes.join('、')||'已移出'):'暂无记录')+'　最近财报 · '+(r.report||'暂无记录')+' '+(r.reportDay||''))+
      note(r.why),go('history30','查财务版本','link',{code:r.code}),'sr-tint')+
      block('全部变更与版本',
        (ask?warn('确认撤销 '+ask.day+' 的「'+d.kinds[ask.kind]+' · '+ask.value+'」第 '+ask.version+' 版？将追加撤销记录，原记录保留。')+line(btn('void','确认撤销','primary',ask.id)+btn('cancel','取消')):'')+
        pageTable(s,'record',['生效 / 期末','事项','内容','本次采用','披露 / 首见','来源 / 版本',''],r.details,k=>[
          e(k.day),name(d,k),e(k.value),status(k.status,k.status==='已采用'?'good':'')+(k.strictAt>d.day+' 23:59:59.999999'&&k.status==='已采用'?note('事后补录'):''),
          e(k.published)+note(k.seen),note(k.source)+(k.id?'第 '+k.version+' 版':'关联档案'),
          k.id&&!k.void&&!r.details.some(x=>x.kind===k.kind&&x.slot===k.slot&&x.day===k.day&&x.id>k.id)?btn('ask','撤销','link',k.id):'—'
        ],'尚无变更。可补录资料或从行情增强带入旧的状态记录。')+
        note('表中包含核查日之后的记录供审阅。仅标有「已采用」的行用于上方结论。财报生效列为所属期末，实际可用时间另查披露与首见。'),btn('legacy','带入旧状态'));
  }
  function input(s){
    const d=s.data,r=s.draft,choices=d.choices[r.kind],report=r.kind==='report';
    return block('录入一项变更',form('stage',
      field('code','证券代码',r.code,'text','required pattern="[0-9]{6}" placeholder="600036"')+
      select('kind','变更类型',d.kinds,r.kind)+field('day',report?'所属期末':'生效日',r.day,'date','required')+
      (r.kind==='theme'?field('slot','概念名称',r.slot||'','text','required maxlength="40"'):'')+
      (choices?select('value','内容',Object.fromEntries(choices.map(x=>[x,x])),r.value):field('value',report?'报告名称':d.kinds[r.kind],r.value||'','text','required maxlength="60"'))+
      field('published','实际披露日或时间',r.published||'','text','required placeholder="YYYY-MM-DD HH:MM"')+
      field('source','来源与出处',r.source||'','text','required maxlength="180" placeholder="公告标题或归档编号"')+submit('预览变更'),'sr-grid')+
      note('生效日相同、类型相同的记录可追加更正版本。概念按名称区分。请填写真实披露时间，未知时分可只填日期。旧状态转入以核对当日代替未知的披露日期。'))+
      block('批量补充',line(btn('file','预览 CSV','btn'),note('UTF-8 或 GB18030 · 上限 5 MiB、5,000 行'))+
        note('请按以下顺序填写表头，非概念变更保留空的概念名称列。')+
        '<code class="sr-hint">'+e(d.header.join(','))+'</code>'+note('示例行　600036,2025-12-10,概念,纳入,演示观察组,2025-12-09 18:00,合成示例')+
        note('可选内容　'+Object.entries(d.choices).map(([k,v])=>d.kinds[k]+'（'+v.join('、')+'）').join('　')));
  }
  function preview(s){
    const d=s.data,r=s.preview;
    return block('核对版本 · '+r.rows.length+' 条',
      pageTable(s,'preview',['证券','生效日','变更类型','内容','披露','来源','版本'],r.rows,k=>[e(k.code),e(k.day),name(d,k),e(k.value),e(k.published),note(k.source),k.base?'修订为第 '+(k.base+1)+' 版':'新增'])+
      note('已略过 '+r.skipped+' 条重复资料。入库时间由本机记录。')+
      form('confirm',toggle('confirm','我已核实上述记录和时间')+submit('写入档案')+btn('cancel','取消')));
  }
  const read=async(s,x)=>{s.data=await api().call('facts41',x);s.preview=s.ask=null;s.tab='look';s.pages={};s.gap=false;};
  const request=d=>({day:d.day,method:d.method,scope:d.scope,code:d.code});
  const editor=register('facts41',{
    initial:()=>({tab:'look'}),
    async load(s,p){await read(s,p);},
    view(s){
      const d=s.data;
      return line(status(d.demo?'示例库 · 合成沿革':'联网库 · 本机沿革',d.demo?'wait':'good')+note('北京时间 · 本库日期 '+d.today),s.preview?'':tabs('tab',labels,s.tab))+
        (s.preview?preview(s):s.tab==='input'?input(s):d.code?detail(s):list(s));
    },
    async action(s,key,v){
      const d=s.data,call=api().call;
      if(key==='tab'||key==='add'){
        s.tab=key==='add'?'input':v;s.draft={code:d.code,kind:'listed',day:d.day};s.ask=null;
      }else if(key==='find')await read(s,v);
      else if(key==='read'||key==='list')await read(s,{...request(d),code:key==='read'?v:''});
      else if(key==='gap'){s.gap=!s.gap;s.pages.items=0;}
      else if(key==='stage'){s.draft=v;s.preview=await call('stageFacts41',v);}
      else if(key==='legacy')s.preview=await call('legacyFacts41',{code:d.code});
      else if(key==='file'){const a=await call('fileFacts41');if(a.cancelled)return false;s.preview=a;}
      else if(key==='cancel'){s.preview=s.ask=null;}
      else if(key==='ask')s.ask=Number(v);
      else if(key==='void'){await call('voidFacts41',{id:Number(v),confirm:true});await read(s,request(d));}
      else if(key==='confirm'){
        await call('writeFacts41',{token:s.preview.token,confirm:v.confirm});
        await read(s,{...request(d),code:s.preview.rows.length===1?s.preview.rows[0].code:'',scope:'archive'});
      }
      document.getElementById('main').scrollTop=0;
    }
  });
  RadarUI.events.onPage('facts41', 'change',ev=>{
    if(!ev.target.matches('#facts41View select[name=kind]'))return;
    const t=editor;
    t.state().draft={...values(ev.target.form),value:''};t.draw();
    document.querySelector('#facts41View select[name=kind]')?.focus();
  });
})();
