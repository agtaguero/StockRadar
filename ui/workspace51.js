/* Daily workflow, task directory and a preference editor. Keep inputs mounted on ticks. */
(() => {
  'use strict';
  const api=()=>window.RadarUI, state=()=>api().state(), $=id=>document.getElementById(id);
  const e=v=>api().esc(v), icon=(...args)=>api().icon(...args);
  const groups=[
 {
  "g": "看懂市场",
  "ic": "market50",
  "c": "#7db9ff",
  "p": "#183455",
  "a": [
   [
    "看板块和资金",
    "sector mood cycle27 funds28"
   ],
   [
    "看盘中异动",
    "minute18"
   ]
  ]
 },
 {
  "g": "挑选股票",
  "ic": "search",
  "c": "#5ad9c4",
  "p": "#123a3e",
  "a": [
   [
    "按条件找股票",
    "rules21 language29 select sweep"
   ],
   [
    "设计选股策略",
    "factor53 strategy54 learn57 multi formula26"
   ]
  ]
 },
 {
  "g": "研究公司",
  "ic": "facts41",
  "c": "#b7a2ff",
  "p": "#2b2747",
  "a": [
   [
    "比较财务和估值",
    "finance28"
   ],
   [
    "查公告、分红和风险",
    "events29 calendar38 rights33"
   ]
  ]
 },
 {
  "g": "持仓与提醒",
  "ic": "bell",
  "c": "#f8bb71",
  "p": "#382d20",
  "a": [
   [
    "设置盯盘提醒",
    "radar focus34"
   ],
   [
    "做计划，试算风险",
    "plan19 stress24"
   ]
  ]
 },
 {
  "g": "模拟与复盘",
  "ic": "replay23",
  "c": "#7fbdff",
  "p": "#18304c",
  "a": [
   [
    "用虚拟资金练买卖",
    "challenge59 paper16 quant47"
   ],
   [
    "用历史行情测策略",
    "lab55 arena56 lab16 lab39 joint30 replay32 study22 study"
   ]
  ]
 },
 {
  "g": "数据维护",
  "ic": "database",
  "c": "#86cbdc",
  "p": "#173442",
  "a": [
   [
    "检查和补齐资料",
    "coverage52 center17 quality30 calendar31 ledger32 data25"
   ],
   [
    "安排自动更新",
    "schedule31 collector41"
   ]
  ]
 }
];
  const destinations=[
 [
  "市场总览",
  "cockpit35",
  "今日待办按需展开，保留盘前、盘中、盘后任务。"
 ],
 [
  "沪深行情",
  "market assets25",
  "保留本地列表与扩展品种。基金、北交所另选范围。"
 ],
 [
  "个股资料",
  "facts41 history30",
  "核对证券变更、披露时间和当时可见的版本。"
 ],
 [
  "持仓管理",
  "account37",
  "单独打开券商成交账本，和手动持仓分开。"
 ],
 [
  "收盘复盘",
  "habits59 review20 diary20 profile40",
  "在当日复盘里看个股诊断、交易笔记和行为分析。"
 ],
 [
  "每日推荐",
  "forward36 record archive",
  "按来源查首发、旧版入选记录与完整扫描结果。"
 ],
 [
  "全局 AI 助手",
  "ai29",
  "侧栏问当前页面，长报告与已保存的研究仍可全屏打开。"
 ],
 [
  "系统设置",
  "runtime60 tools vault41",
  "把导入、备份、加密迁移和诊断放在同一处。"
 ]
];
  const within=['home','market50','profile50','wallet','review50','ideas50','assistant','settings'];
  const context=Object.fromEntries(destinations.map(([,keys,desc],i)=>[within[i],{keys:keys.split(' '),desc}]));
  const hints={
    runtime60:'查看运行中的任务、关窗行为，或在两台电脑间选择性同步',
    arena56:'让多个云模型和固定策略使用相同的虚拟账户条件对比',
    habits59:'分开看交割单、日志或虚拟成交，核对费用、计划和习惯',
    challenge59:'从已完成的实验重新决策，交卷后对照原有账户',
    learn57:'用过去的数据学习排序，比较固定和随市场调整的组合',
    lab55:'用虚拟账户逐日验证，预览脱敏请求或只回放本机规则',
    strategy54:'修改因子和买卖规则、保存版本、历史验证与跟踪',
    factor53:'按投资思路选股，查看每只股票的加分、风险和落选原因',
    coverage52:'检查每个交易日能用多少只股票，查缺口与补资料',
    cockpit35:'看今天的待办和未完成计划',market:'查本机跟踪的股票',assets25:'另看基金和北交所',
    facts41:'核对名称和上市状态的变化',history30:'找当时已披露的资料',account37:'导入券商交割单，和手工记录分开',
    review20:'检查单只股票',diary20:'记录自己的买卖理由',profile40:'查看操作习惯',
    forward36:'按首次入选日跟踪表现',record:'查经典策略当时的名单',archive:'查历次扫描记录',
    ai29:'生成、保存和阅读长报告',tools:'导入导出及备份',vault41:'加密、迁移、快捷键和诊断',
    sector:'看行业强弱',mood:'看涨跌家数',cycle27:'看情绪所处阶段',funds28:'核对资金来源与方向',
    minute18:'浏览盘中变化',rules21:'用表单设置条件',language29:'说出条件，在本机解析',
    select:'经典版信号，保留原算法',sweep:'在收盘后扫描股票',multi:'多策略版评分及解释',formula26:'定义技术买卖条件',
    finance28:'比较财报与估值',events29:'查公司消息和原文',calendar38:'按日期查风险',rights33:'核对除权与分红',
    radar:'设置股价或涨跌幅提醒',focus34:'重点观察与通知',plan19:'安排仓位和退出条件',stress24:'试算极端下跌的影响',
    paper16:'自己下虚拟订单',quant47:'本机学习模型，一周模拟',lab16:'按日线比较买卖结果',lab39:'细看日内成交',
    joint30:'联合财务、资金和技术条件',replay32:'按历史成分和当时记录回放',study22:'检验信号后续表现',
    study:'比较持有期限',center17:'检查报价来源、下载日线',quality30:'识别资料冲突',calendar31:'哪些日期有数据',
    ledger32:'查历史成员和修订',data25:'补充本机数据',schedule31:'安排采集时间',collector41:'在后台积累资料'
  };
  const aliases=[
    [/对照|比较模型|多模型|擂台|竞赛|多轮/,'arena56'],
    [/环境自适应|机器学习|滚动验证|保留期|岭回归/,'learn57'],
    [/历史操盘|云端回测|AI.*(复盘|回测|历史)|历史模拟|逐日操盘/i,'lab55'],
    [/数据体检|历史数据|资料缺口|当时可见|可用范围/,'coverage52'],
    [/提醒|盯着|盯盘|预警|跌到|涨到|通知我|到.{1,9}元/,'radar focus34'],
    [/多因子|低估值|高股息|强势突破|龙头回调|行业轮动|趋势跟随|超跌反弹/,'factor53'],
    [/自己写|自定义|指标权重|设计策略|定制|进出场|版本对比|自己做策略/,'strategy54 formula26 multi'],
    [/选股|筛选|找股票|挑股票|选股票/,'language29 rules21 select multi'],
    [/盈亏|挣了|赚了|亏了|我的股票/,'wallet account37 review50'],
    [/怎么看盘|实时|行情在哪|行情报价/,'market50'],
    [/后台任务|运行情况|任务管理|选择性同步|换机|同步文件|托盘|关窗/,"runtime60"],
    [/交易行为|执行偏差|亏损后|复盘习惯|对账|反事实/,'habits59'],
    [/实验练习|同场练习|实验对照|训练|重练/,'challenge59'],
    [/试买|练习|练手|盲盘|学炒股/,'replay23 paper16'],
    [/云端|大模型|自动买卖|十万|10万|ai操盘/i,'cloud50 quant47'],
    [/复盘|收盘总结/,'review50 review20'],
    [/收益|测策略|回测|历史验证/,'lab16 replay32 joint30'],
    [/换电脑|搬家|密码|迁移|加密/,'vault41'],
    [/修复|报错|收盘价|补齐|没数据|下载|行情源/,'center17 quality30'],
    [/便宜|市盈率|市净率|估值|净资产|公司财报|roe|pe|pb/i,'finance28 profile50'],
    [/推荐|明天看什么|短线|长线|波段/,'ideas50'],[/资金流|主力/,'funds28'],
    [/新闻|公告|消息/,'events29'],[/日志|笔记/,'diary20'],[/使用说明|怎么用|新手/,'manual41']
  ];
  function match(raw,labels=api().pages()){
    const norm=s=>s.toLowerCase().replace(/\s+/g,'');
    const query=norm(raw);
    if(!query)return [];
    const result=[], add=k=>{if(Object.hasOwn(labels,k)&&!result.includes(k))result.push(k);};
    Object.keys(labels).filter(k=>norm(labels[k])===query).forEach(add);
    for(const [rx,keys] of aliases)if(rx.test(query))keys.split(' ').forEach(add);
    Object.keys(labels).filter(k=>norm(labels[k]+' '+k+' '+(hints[k]||'')).includes(query)||
      (norm(labels[k]).length>1&&query.includes(norm(labels[k])))).forEach(add);
    for(const g of groups)for(const [label,keys] of g.a)if((label+g.g).includes(query))keys.split(' ').forEach(add);
    return result;
  }
  const link=(k,label)=>api().btn('nav',e(label||api().pages()[k]),'link','',k);
  const tile=k=>`<button data-a="nav" data-v="${k}" class="s51-option">
    <span><b>${e(api().pages()[k])}</b><small>${e(hints[k]||'打开页面')}</small></span>${icon('right',14)}</button>`;
  function chooser(title,keys,desc){
    api().modal(title,`<div class="s51-list">${desc?`<small>${e(desc)}</small>`:''}${keys.map(tile).join('')}</div>`,'s51-dialog');
  }
  function related(k){
    const d=context[k];if(d)chooser((api().pages()[k]||'AI 助手')+' · 相关工具',d.keys,d.desc);
  }
  function directory(){
    if($('tools51'))return;
    const hot=state().preferences35.finder;
    $('main').innerHTML=`<section id="tools51">
      <div class="line"><h2>今天想做什么？</h2><button class="link" data-a="finder35">${icon('grid',15)} 按原功能名查找</button></div>
      <div class="s51-find">${icon('search',21)}<input id="s51search" aria-label="搜索功能" placeholder="试试「股价到 18 元提醒我」或「多因子选股」" autocomplete="off">
      ${hot==='off'?'':`<kbd>Ctrl + ${e((hot||'k').toUpperCase())}</kbd>`}</div><div id="s51matches" hidden></div>
      <div id="s51groups">${groups.map(({g,ic,c,p,a},i)=>`<section class="panel">
        <h3><span style="color:${c};background:${p}">${icon(ic,20)}</span>${g}</h3>
        ${a.map(([label],j)=>`<button data-w51="group" data-id="${i}.${j}">${label}${icon('right',15)}</button>`).join('')}</section>`).join('')}</div>
      <div class="s51-pins" id="s51pins"></div>
      <details class="s51-more"><summary>原来的功能现在在哪里？</summary>
        ${Object.entries(context).map(([key,d])=>`<div><b>${e(api().pages()[key]||'AI 助手')}</b>${d.keys.map(k=>link(k)).join('')}</div>`).join('')}
      </details></section>`;
    refreshPins();
    $('s51search').addEventListener('input',search);
    $('s51search').addEventListener('keydown',ev=>{
      if(ev.isComposing)return;
      if(ev.key==='Enter')$('s51matches').querySelector('button')?.click();
      if(ev.key==='Escape'){$('s51search').value='';search();}
    });
    $('s51search').focus();
  }
  function refreshPins(){
    if(!$('s51pins'))return;
    const items=(state().preferences35.pins||[]).filter(k=>Object.hasOwn(api().pages(),k));
    $('s51pins').innerHTML=icon('star',16)+items.map(k=>link(k)).join('')+`<button class="more" data-a="finder35">管理常用</button>`;
  }
  function search(){
    const q=$('s51search').value.trim(),m=$('s51matches');
    $('s51groups').hidden=!!q;
    m.hidden=!q;
    m.innerHTML=q?(match(q).map(tile).join('')||`<p>暂时没有匹配的工具。可以搜「提醒」「数据」或输入原功能名。</p>`):'';
  }
  const labels={indices:'指数和涨跌分布',today:'今日关注',mine:'自选与持仓',activity:'监测动态与每日推荐',cloud:'AI 模拟进度',strategy:'我的策略',practice:'盲盘训练',links:'快捷入口'};
  const layouts={
    daily:['日常', ['indices','today','mine','activity','cloud','links']],
    trade:['短线盯盘',['today','mine','activity','indices','links']],
    pilot:['AI 操盘',['cloud','today','indices','mine','activity','links']],
    research:['量化研究',['strategy','practice','today','indices','activity','mine','cloud']]
  };
  const preset=(key='daily')=>{
    const shown=layouts[key][1],hidden=Object.keys(labels).filter(k=>!shown.includes(k));
    return {layout:key,order:[...shown,...hidden],hidden,tabs:{},auto:true,assistant:true,showPins:true};
  };
  const preferences=()=>({...preset(),...state().preferences35?.workspace51});
  let draft=null,pins=[],dragging,epoch=0;
  async function save(options,extra={}){
    const token=epoch;
    const prefs=await api().call('pref35',{...extra,workspace51:options});
    if(token!==epoch)return false;
    state().preferences35=prefs;
    api().shell();
    if($('home471'))arrange();
    return true;
  }
  function check(k,label,value){
    return `<label><input type="checkbox" data-check51="${k}" ${value?'checked':''}>${label}</label>`;
  }
  function customize(){
    draft=structuredClone(preferences());
    pins=state().preferences35.pins.slice();
    api().modal('定制工作台','<div id="s51edit"></div>','s51-wide');
    editor();
  }
  function editor(){
    const pages=api().pages(),sel=draft.layout,root=$('s51edit');
    root.innerHTML=`<div class="s51-presets">${Object.entries(layouts).map(([k,[name]])=>
      `<button class="${k===sel?'primary':'btn'}" data-w51="preset" data-id="${k}">${name}</button>`).join('')}
      <small>${sel==='custom'?'已自定义':'可拖动排序或用上下箭头调整'}</small></div>
      <div class="s51-editgrid"><div id="s51order">${draft.order.map((k,i)=>`<div draggable="true" data-move51="${k}">
        <span>⠿</span>${check(k,labels[k],!draft.hidden.includes(k))}
        <button aria-label="上移${labels[k]}" data-w51="up" data-id="${k}" ${!i?'disabled':''}>↑</button>
        <button aria-label="下移${labels[k]}" data-w51="down" data-id="${k}" ${i===draft.order.length-1?'disabled':''}>↓</button>
        </div>`).join('')}</div>
        <div class="s51-side">${check('showPins','左栏显示我的常用',draft.showPins)}
          <div>${pins.map(k=>pages[k]?`<button data-w51="unpin" data-id="${k}" class="btn" title="取消固定">${e(pages[k])} ×</button>`:'').join('')}</div>
          <select id="s51add" aria-label="添加常用入口" ${pins.length>=8?'disabled':''}><option value="">添加常用入口（${pins.length}/8）</option>
            ${Object.entries(pages).filter(([k])=>!pins.includes(k)).map(([k,v])=>`<option value="${k}">${e(v)}</option>`).join('')}</select>
          ${check('auto','根据交易时段调整内容',draft.auto)}
          <small>手动选择的标签优先。重选布局可以恢复按时段切换。</small>
          ${check('assistant','显示 AI 助手悬浮按钮',draft.assistant)}
          <small>Ctrl + I 随时唤起，默认只在本机解答。</small>
        </div></div>
      <div class="line"><button class="link" data-w51="reset">恢复默认布局</button>
      <div class="btns"><button class="btn" data-a="close">取消</button><button class="primary" data-w51="save">保存布局</button></div></div>`;
    root.onchange=ev=>{
      if(ev.target.id==='s51add'){if(ev.target.value)pins.push(ev.target.value);return editor();}
      const k=ev.target.dataset.check51,on=ev.target.checked;
      if(k in labels){
        draft.hidden=on?draft.hidden.filter(i=>i!==k):[...draft.hidden,k];
        draft.layout='custom';
        root.querySelectorAll('.s51-presets button').forEach(b=>b.className='btn');
      }else if(k==='auto'||k==='assistant'||k==='showPins')draft[k]=on;
    };
    root.ondragstart=ev=>{dragging=ev.target.closest('[data-move51]')?.dataset.move51;if(dragging)ev.dataTransfer.setData('text/plain',labels[dragging]);};
    root.ondragover=ev=>{if(dragging)ev.preventDefault();};
    root.ondrop=ev=>{
      const k=ev.target.closest('[data-move51]')?.dataset.move51;
      if(k&&dragging){ev.preventDefault();move(dragging,draft.order.indexOf(k));}
    };
    root.ondragend=()=>{dragging=null;};
  }
  function move(k,index){
    const at=draft.order.indexOf(k);if(at===-1||index<0||index>=draft.order.length)return;
    draft.order.splice(at,1);draft.order.splice(index,0,k);draft.layout='custom';dragging=null;editor();
  }
  function part(slot,key,title,body){
    return `<div data-tab51="${key}" class="s51-pane">${body}</div>`;
  }
  const tabs=(slot,titles)=>`<div class="s51-tabs" role="group" aria-label="${labels[slot]}">${Object.entries(titles).map(([key,title])=>
    `<button data-w51="tab" data-id="${slot}.${key}">${title}</button>`).join('')}</div>`;
  function homeShell(mode,rule,position){
    return `<div id="home471" data-mode="${e(mode)}">
      <div id="homeIntro471" class="stack"></div>
      <div id="s51indices" data-slot="indices" class="stack"></div>
      <section id="s51today" data-slot="today"></section>
      <section class="panel s51-mine" data-slot="mine">
        ${tabs('mine',{watch:'我的自选',position:'持仓概览'})}
        ${part('mine','watch','我的自选',`<div class="s51-watchfilter">${icon('search',15)}
         <input id="s51watch" type="search" maxlength="48" autocomplete="off" placeholder="搜索自选名称或代码" aria-label="搜索自选名称或代码"></div><div id="homeHeat471"></div>`)}
        ${part('mine','position','持仓概览',position)}
      </section>
      <section data-slot="activity" class="panel s51-activity">
        ${tabs('activity',{rule:'监测动态',ideas:'每日推荐'})}
        ${part('activity','rule','监测动态',rule)}
        ${part('activity','ideas','每日推荐','<section class="picks" id="homePicks471"></section>')}
      </section>
      <section id="s51cloud" data-slot="cloud" class="panel"></section>
      <section id="s51strategy" data-slot="strategy" class="panel s51-row">
        <b>我的策略</b><span class="dim">比较选股依据，检验历史表现。</span>
        ${link('strategy54','编辑与验证')+link('factor53','多因子策略库')+link('lab16','回测')}</section>
      <section id="s51practice" data-slot="practice" class="panel s51-row">
        <b>盲盘训练</b><span class="dim">逐日决策，完成后再看股票与时间。</span>${link('replay23','打开训练记录')}</section>
      <div id="workbench50" data-slot="links" class="w50"></div></div>`;
  }
  function update(el,html){
    if(el&&el._s51!==html){el.innerHTML=html;el._s51=html;}
  }
  function phase(){
    const d=state();
    if(!api().live())return '演示';
    if(!d.calendar.session)return '休市';
    if(d.opening||d.phase==='上次收盘')return '盘前';
    return d.phase==='收盘快照'?'盘后':'盘中';
  }
  function arrange(){
    const root=$('home471');if(!root)return;
    const cfg=preferences(),order=cfg.order.filter(k=>!cfg.hidden.includes(k));
    const narrow=window.innerWidth<985, auto=cfg.auto?phase():'';
    const tab={
      mine:cfg.tabs.mine||'watch',
      activity:cfg.tabs.activity||((auto==='盘后'||auto==='休市')&&state().workBadge50?.close?.n?'ideas':'rule')
    };
    for(const el of root.querySelectorAll('[data-slot]')){
      const k=el.dataset.slot;
      el.hidden=!order.includes(k);
      if(!tab[k])continue;
      const editing=el.querySelector('[data-tab51]:not([hidden]) .home-editing');
      if(!cfg.tabs[k]&&(editing||el.contains(document.activeElement)))continue;
      for(const btn of el.querySelectorAll('[data-w51=tab]'))
        btn.setAttribute('aria-pressed',btn.dataset.id===k+'.'+tab[k]?'true':'false');
      for(const pane of el.querySelectorAll('[data-tab51]'))pane.hidden=pane.dataset.tab51!==tab[k];
    }
    // The wide layout pairs the list with two cards. Reflow via CSS only, never
    // reparent live form elements (Chromium would cancel an ongoing IME session).
    let row=2;
    for(let i=0;i<order.length;i++){
      const k=order[i],el=root.querySelector('[data-slot="'+k+'"]');
      if(!narrow&&k==='mine'&&order[i+1]==='activity'){
        const cloud=order[i+2]==='cloud';
        el.style.gridArea=row+' / 1 / span '+(cloud?2:1)+' / 2';
        root.querySelector('[data-slot=activity]').style.gridArea=row+' / 2 / auto / 3';
        if(cloud)$('s51cloud').style.gridArea=(row+1)+' / 2 / auto / 3';
        i+=cloud?2:1;row+=cloud?2:1;
      }else el.style.gridArea=(row++)+' / 1 / auto / -1';
    }
    $('homeIntro471').hidden=!$('homeIntro471').childElementCount;
    $('s51indices').hidden=!order.includes('indices')||!$('s51indices').childElementCount;
  }
  function pulse(){
    if(!$('s51cloud'))return;
    const d=state(),cloud=api().live()?d.cloudBadge50||{}:{},data=cloud.overview;
    const value=text=>api().hideBalance()?'••••':text;
    const result=data?`<div class="s51-amounts"><div>虚拟总资产<b>${value(api().fmt(data.equity)+' 元')}</b></div>
      <div>本轮收益<b class="${!api().hideBalance()?(data.rate<0?'dn':data.rate>0?'up':''):''}">${value(api().pct(data.rate))}</b></div>
      <div>持仓<b>${value(data.size+' 只')}</b></div></div>
      <small>${data.decision?e(data.decision)+' · '+(data.orders?'提出 '+data.orders+' 笔委托':'未提出委托'):'尚无判断'}${data.mark?' · 估值 '+e(data.mark):''}</small>`:'';
    update($('s51cloud'),`<div class="line"><b>${icon('cloud50',18)} AI 模拟操盘</b>
      ${api().tag(cloud.label?cloud.label+' · 已结 '+cloud.days+'/5 日':'独立虚拟账户','good')}</div>${result}
      <div class="line"><small>${e(cloud.issue||cloud.task||(!data?(api().live()?'10 万元 · 5 个交易日 · 需单独授权':'演示库不调用云端模型'):'只供模拟验证'))}</small>
      ${link('cloud50',data?'查看判断依据':'了解实验')}</div>`);
  }
  function focus(){
    if(!$('s51today'))return;
    const d=state(),p=phase(),r=d.workBadge50?.close,watch=d.watch.filter(w=>w.group!=='黑名单');
    const quotes=watch.map(w=>api().quote51(w.code)).filter(q=>q&&q.price>0&&q.prev>0&&q.time&&
      !q.suspended&&!q.priceConflict&&!['已过期','日期未知'].includes(q.quality));
    const unread=d.alerts.filter(a=>!a.read).length,up=quotes.filter(q=>q.price>q.prev).length;
    let text=quotes.length?`${watch.length} 只自选中 ${quotes.length} 只有可用报价，${up} 只上涨。`:
      watch.length?'自选报价待更新。':'添加自选后可在这里查看涨跌。';
    let tools=unread?`<button class="link" data-w51="explain">解释最近提醒</button>`:link('radar','设置提醒');
    if(p==='盘前'){
      text='核对今日计划和公告风险，盘前参考价可能变化。';
      tools=link('plan19','看计划')+link('calendar38','风险日历');
    }else if(p==='盘后'||p==='休市'){
      text=r?.n?`${r.day} 已复盘 ${r.n} 只，${r.trend||'可查看候选与风险'}。`:
        p==='盘后'?'收盘复盘尚未生成，可检查数据与自动设置。':'可以补充历史资料或进行盲盘训练。';
      tools=link('review50','查看复盘')+link(p==='休市'?'replay23':'ideas50',p==='休市'?'盲盘训练':'每日推荐');
    }
    update($('s51today'),`<b>${icon('activity',18)} 今日关注</b><span>${p} · ${e(text)}${unread?' '+unread+' 条提醒未读。':''}</span>${tools} ${link('cockpit35','待办')}`);
  }
  document.addEventListener('click',async ev=>{
    const btn=ev.target.closest('[data-w51]');if(!btn||$('shell').inert)return;
    const {w51:op,id:k}=btn.dataset;
    try{
      if(op==='directory')return api().navigate('tools51');
      if(op==='favorite')return api().navigate(k);
      if(op==='related')return related(k);
      if(op==='group'){
        const [i,j]=k.split('.'),[title,ids]=groups[i].a[j],keys=ids.split(' ');
        if(keys.length===1)return api().navigate(keys[0]);
        return chooser(title,keys);
      }
      if(op==='custom')return customize();
      if(op==='explain')return window.Guide51.open('为什么最近一条提醒会触发？');
      if(op==='tab'){
        const [slot,target]=k.split('.');
        const next={...preferences().tabs,[slot]:target};
        await save({tabs:next});
        return;
      }
      if(!$('s51edit'))return;
      if(op==='unpin'){pins=pins.filter(i=>i!==k);return editor();}
      if(op==='preset'){draft={...draft,...preset(k),assistant:draft.assistant,showPins:draft.showPins};return editor();}
      if(op==='reset'){draft={...preset(),box:[0,0,0,0]};return editor();}
      if(op==='up'||op==='down'){
        move(k,draft.order.indexOf(k)+(op==='up'?-1:1));
        $('s51edit').querySelector(`button[data-id="${k}"]:not(:disabled)`)?.focus();return;
      }
      if(op==='save'){
        btn.disabled=true;
        if(await save(draft,{pins})){
          if(btn.isConnected)api().closeModal();
          window.Guide51.apply();
          api().toast('工作台布局已保存');
        }
      }
    }catch(err){api().toast(err.message);}finally{if(op==='save')btn.disabled=false;}
  });
  const reset=()=>{epoch++;draft=dragging=null;pins=[];window.Guide51?.reset();};
  window.addEventListener('resize',arrange);
  const describeLayout=p=>{
    const w={...preset(),...p.workspace51},pages=api().pages();
    const list=ids=>ids.map(k=>!k?'空':Object.hasOwn(pages,k)?pages[k]:k).join('、')||'无';
    const option={watch:'我的自选',position:'持仓概览',rule:'监测动态',ideas:'每日推荐'};
    const active=w.order.filter(k=>!w.hidden.includes(k)).map(k=>labels[k]).join('、');
    return [
      ['首页',pages[p.home]],['布局',layouts[w.layout]?.[0]||'自定义'],['显示顺序',active],
      ['按时段切换',w.auto?'开':'关'],['自选与持仓',option[w.tabs?.mine]||'默认'],
      ['监测与推荐',option[w.tabs?.activity]||'默认'],['助手入口',w.assistant?'开':'关'],
      ['显示常用',w.showPins?'是':'否'],['我的常用',list(p.pins)],['快捷入口',list(p.quick)],
      ['查找快捷键',p.finder==='off'?'关':'Ctrl + '+p.finder.toUpperCase()],
      ['导航',{daily:'工作台',pinned:'常用',all:'全部功能'}[p.nav]],
      ['紧凑显示',p.compact?'开':'关'],['常用优先',p.prioritize?'是':'否']
    ];
  };
  window.Workspace51={match,groups,context,preferences,save,directory,refreshPins,related,describeLayout,
    homeShell,arrange,pulse,focus,reset,customize,update,hints,link};
})();
