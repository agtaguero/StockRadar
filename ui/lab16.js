(() => {
  'use strict';
  RadarUI.makeLab16 = ({state,here,render,navigate,call,toast,btn,live,esc,empty,fixed,pct,icon}) => {
    const {step,fold,describe}=RadarUI.Forms62;
    const pages={lab16:'策略回测',compare16:'策略对比',report16:'回测报告',paper16:'模拟交易'};
    const parent=k=>pages[k] && k!=='paper16' ? 'lab16' : k;
    const byId=id=>document.getElementById(id);
    const costLabels={commissionBps:'佣金（基点）',minCommission:'最低佣金（元）',stampBps:'卖出印花税（基点）',transferBps:'过户费（基点）',slippageBps:'单边滑点（基点）'};
    const clone=obj=>JSON.parse(JSON.stringify(obj));
    let generation=0, serial=0, data, draft, screen, progress, busy, error, batch, report, paper, prefill,
      paperError, orderBy, descending, papers=0, fromPick, selectedRuns, pending;
    function clear(){
      generation++;serial++;papers++;
      data=draft=batch=report=paper=prefill=fromPick=null;
      error=progress=paperError=''; screen='config';busy=pending=false;
      orderBy='totalReturn';descending=true;
      selectedRuns=new Set();
    }
    clear();
    const link=(a,title,i='',value='')=>btn(a,title,'btn',i,value);
    const danger=s=>`<div class="notice l16-note" role="alert">${esc(s)}</div>`;
    const hint=s=>`<small class="l16-hint">${s}</small>`;
    const tag=(text,cls='')=>`<span class="tag ${cls}">${esc(text)}</span>`;
    const tone=value=>value>0?'up':value<0?'dn':'dim';
    const ret=(value,points=false)=>`<span class="num ${tone(value)}">${points ? (value>0?'+':'')+fixed(value) : pct(value)}</span>`;
    const sourceName=source=>source==='history'?'历史重算':'档案回放';
    const modeTag=()=>tag(live()?'联网库':'示例数据',live()?'good':'wait');
    const format=(n,d=0)=>fixed(n,d);
    const choice=(key,items,active)=>`<div class="seg l16-choices">${items.map(([value,title])=>
      `<button type="button" data-l16-set="${key}" data-value="${value}" aria-pressed="${String(active)===String(value)}"
      class="${String(active)===String(value)?'on':''}">${title}</button>`).join('')}</div>`;
    const heading=(i,title,extra='')=>`<div class="l16-heading"><h2>${icon(i,17)}${title}</h2>${extra}</div>`;
    function number(k,label,lo,hi,step=1,unit='',cost=false) {
      const value=cost?draft.costs[k]:draft[k];
      return `<label class="l16-field">${esc(label)}<span><input type="number" name="${k}" required min="${lo}" max="${hi}" step="${step}" value="${esc(value)}">${unit?`<i>${unit}</i>`:''}</span></label>`;
    }
    function read(){
      const form=byId('lab16Form');
      if(!form||!draft) return;
      for(const input of form.querySelectorAll('input[name]')){
        const k=input.name;
        if(k==='codes'){draft.codes=input.value;continue;}
        const value=input.type==='number'?(input.value===''?'':Number(input.value)):input.value;
        if(k in costLabels) draft.costs[k]=value;
        else draft[k]=value;
      }
      const pool=form.elements.pool;
      if(pool)draft.pool=pool.value;
      describe('lab16',summary());
    }
    function summary(){
      const d=draft,c=d.costs;
      return `最多 ${d.maxPositions} 只 · 持有 ${d.holdingDays} 日 · 最低 ${d.minScore} 分 · 止损 ${d.stopLoss}% / 止盈 ${d.takeProfit}% · 佣金 ${c.commissionBps}、滑点 ${c.slippageBps} 基点`;
    }
    function bar(){
      return `<div class="l16-bar">
        ${choice('screen',[['config','新建回测'],['saved','历史报告']],screen)}
        ${modeTag()}<div class="grow"></div>${btn('nav','样本外验证','link','validation20','validation20')}
        ${screen==='config'&&!busy?btn('reset16','恢复默认','link','undo'):''}
        ${screen==='saved'?link('compareRuns16',selectedRuns.size?'对比已选（'+selectedRuns.size+'）':'对比已选','grid'):''}
      </div>`;
    }
    function scope(){
      const a=data.archive, journal=draft.source==='journal', custom=draft.pool==='custom';
      const pool=journal?[['archive','全部归档股票']]:[['local','本地股票 · '+data.poolCounts.local+' 只'],['watch','自选股票 · '+data.poolCounts.watch+' 只']];
      pool.push(['custom','指定股票']);
      const ranges=['start','end'].map((k,i)=>`<label class="l16-field">${i?'结束日期':'开始日期'}<input name="${k}" type="date" required min="${data.first}" max="${data.last}" value="${esc(draft[k])}"></label>`).join('');
      return `<section class="panel l16-panel scope62">
        <h2>${step(2,'选股票和时间')}</h2>
        <div class="l16-heading">信号来源${choice('source',[['history','历史重算'],['journal','档案回放']],draft.source)}</div>
        <div class="l16-row two"><label class="l16-field">股票池<select name="pool">${pool.map(([v,s])=>`<option value="${v}" ${draft.pool===v?'selected':''}>${s}</option>`).join('')}</select></label>
        ${number('capital','初始资金',100,100000000,0.01,'元')}${ranges}</div>
        ${custom?`<input name="codes" aria-label="六位股票代码" required autocomplete="off" placeholder="六位股票代码，用空格或逗号分隔" value="${esc(Array.isArray(draft.codes)?draft.codes.join(' '):draft.codes)}">`:''}
        ${journal?`<div class="l16-heading">${choice('pickedOnly',[[true,'仅原入选'],[false,'全部条件满足']],draft.pickedOnly)}
          ${a.count?hint('已有 '+a.count+' 个收盘日归档'):btn('nav','前往盘后扫描','link','activity','sweep')}</div>
          ${hint(a.count&&a.first>=data.last?'最早的档案还没有后续已收盘日线，暂时无法验证成交。':a.count?`从 ${esc(a.first)} 至 ${esc(a.last)}，仅使用有档案日期的原始信号，之后的成交需有已确认日线。`:'暂无档案。请先完成盘后扫描并更新后续日线。')}`:
          hint(`已收盘日线 ${esc(data.first||'—')} 至 ${esc(data.last||'—')}。${custom?'指定代码可跨板块，排除 ST 与黑名单。':'按当前板块设置和名单筛选。'}需预留 59 个交易日。`)}
        ${!data.last?btn('nav','请先刷新或导入历史日线','link','database','settings'):''}
      </section>`;
    }
    function strategyGrid(){
      const names=data.allStrategies;
      const group=(title,n)=>`<div class="l16-strategy-row">
        <button type="button" data-l16-group="${n}" class="l16-style">${icon(n?'activity':'bolt',15)}${title}</button>
        <div>${names.slice(n,n+6).map(s=>{
          const yes=draft.strategies.includes(s);
          return `<button type="button" data-l16-strategy="${esc(s)}" aria-pressed="${yes}">${esc(s)}${yes?icon('check',14):''}</button>`;
        }).join('')}</div></div>`;
      return `<section class="panel l16-panel">
        <div class="l16-heading"><h2>${step(1,'选策略')}</h2><div class="btns"><small>已选 ${draft.strategies.length} / 12</small>
        <button class="link" type="button" data-l16-group="all">${draft.strategies.length===12?'清空':'全选'}</button></div></div>
        ${group('短线',0)}${group('波段',6)}
        <div class="l16-heading l16-split">${choice('split',[[true,'独立对比'],[false,'合并组合']],draft.split)}
        ${hint(draft.split?'各策略分别使用同一笔初始资金':'共享资金和仓位，同股信号取最高分')}</div>
        ${draft.source==='history'?hint('按当前五维权重 '+Object.values(data.weights).join(' / ')+' 重算。行业与情绪仅代表所选股票池，当前成分和分类可能造成偏差。'):hint('沿用各收盘日的归档权重、规则和股票范围，不用现有配置改写信号。')}
      </section>`;
    }
    function advanced(){
      return fold('lab16','高级 · 持仓、退出、费用与滑点',`<section class="l16-column">
          ${heading('wallet','持仓与退出规则')}
          <div class="l16-row two">
          ${number('maxPositions','最多持仓',1,50,1,'只')}
          ${number('holdingDays','持有期限',1,650,1,'交易日')}
          ${number('minScore','信号最低分',75,100,1,'分')}
          ${number('stopLoss','止损幅度',0,100,0.01,'%')}
          ${number('takeProfit','止盈幅度',0,1000,0.01,'%')}
          </div>
          ${hint('收盘判断，下一交易日开盘撮合。等额分仓，先卖后买，遵守 T+1。止盈或止损填 0 可关闭该项。')}
        </section>
        <section class="l16-column">
          ${heading('settings','交易成本',hint('1 基点 = 0.01%'))}
          <div class="l16-row two">${Object.entries(costLabels).map(([k,v])=>number(k,v,0,k==='minCommission'?1000000:10000,0.01,'',true)).join('')}</div>
        </section>`,summary());
    }
    const resultsTitle=()=>`<span class="result62">${step(3,'看结果')}</span>`;
    function config(){
      return `<form id="lab16Form">
        ${strategyGrid()}${scope()}
        <section class="panel finish62">
          ${advanced()}
          <div class="l16-bar">${resultsTitle()}${hint('使用本地数据，运行后自动保存报告。')}
          <div class="grow"></div>
          <button type="submit" class="primary" id="run16"${!data.last?' disabled':''}>${icon('activity',17)}开始回测</button>
          </div>
        </section></form>`;
    }
    function loading(){
      return `<section class="panel empty l16-loading"><h2>${icon('activity',21)} 回测运行中</h2>
        <div id="lab16Progress" role="status">${esc(progress||'读取本地日线')}</div>
        <progress></progress>${hint('可以切换页面。完成后将自动保存本次全部报告。')}
        ${link('cancel16','取消回测','close')}</section>`;
    }
    function saved(){
      if(!data.runs.length)return empty('暂无回测报告。完成首次回测后会保存在当前行情库。',link('new16','新建回测','lab16'));
      return `<section class="panel l16-list"><div class="panelTop"><h2>${icon('archive',18)}已保存的回测</h2>
        <div class="grow"></div><small>可选 2 至 4 次回测进行对比</small></div><div class="tablewrap"><table>
        <thead><tr><th class="left">对比</th><th class="left">回测名称</th><th>信号来源</th><th>回测区间</th><th>初始资金</th><th>生成时间</th><th></th></tr></thead>
        <tbody>${data.runs.map(r=>`<tr>
          <td class="left"><input type="checkbox" aria-label="选择回测 ${r.id}" data-l16-run="${r.id}" ${selectedRuns.has(r.id)?'checked':''}></td>
          <td class="left">${btn('batch16','#'+r.id+'　'+esc(r.title),'link','',r.id)}</td><td>${sourceName(r.source)}</td>
          <td class="num">${esc(r.start)} 至 ${esc(r.end)}</td><td class="num">${format(r.capital,2)}</td>
          <td class="num">${esc(r.created)}</td><td>${btn('batch16','查看','link','right',r.id)}</td></tr>`).join('')}</tbody></table>
        </div>${data.runs.length%25===0&&!data.finished?btn('moreRuns16','加载更早报告','btn'):''}</section>`;
    }
    function spark(line){
      const low=Math.min(...line,0), high=Math.max(...line,0), span=high-low||1;
      const y=x=>(2+(high-x)/span*26).toFixed(2);
      const points=line.map((v,i)=>((i*118)/(line.length-1||1)+1).toFixed(2)+','+y(v)).join(' ');
      return `<svg viewBox="0 0 120 30" aria-hidden="true" class="l16-spark ${tone(line.at(-1))}"><path d="M0 ${y(0)}h120" stroke="#374a67" stroke-dasharray="3 3"/><polyline fill="none" points="${points}" stroke="currentColor" stroke-width="1.5"/></svg>`;
    }
    function table16(items,grouped){
      const columns=[['策略',''],['净值走势',''],['累计收益','totalReturn'],['超额（百分点）','excessReturn'],['最大回撤','maxDrawdown'],['平仓胜率','winRate'],['已平仓','trades'],['费用（元）','fees'],['','']];
      const rows=items.slice().sort((a,b)=>{
        const active=t=>!t.filled?0:1;
        const diff=active(b)-active(a); if(diff)return diff;
        const v=a.metrics[orderBy],w=b.metrics[orderBy];
        if(v==null||w==null)return Number(v==null)-Number(w==null);
        return (v-w)*(descending?-1:1);
      });
      return `<div class="tablewrap"><table id="compare16Table">
        <thead><tr>${columns.map(([title,key],i)=>`<th class="${i<2?'left':''}">${key?
          `<button data-l16-sort="${key}" class="${orderBy===key?'blue':''}">${title}${orderBy===key?(descending?' ↓':' ↑'):''}</button>`:title}</th>`).join('')}</tr></thead>
        <tbody>${rows.map(r=>{
          const m=r.metrics;
          const note=r.available===0?'数据不足':!r.signalCount?'无达标信号':!r.filled?'未成交':null;
          return `<tr><td class="left">${btn('show16',esc((grouped?'#'+r.run+'　':'')+r.title),'link','',r.id)}
              <small>${r.signalCount} 条信号 · ${r.rejects} 笔拒单</small></td>
            <td class="left">${note?tag(note,'wait'):spark(r.line)}</td>
            <td>${r.filled?ret(m.totalReturn):'—'}</td><td>${r.filled&&m.excessReturn!=null?ret(m.excessReturn,true):'—'}</td>
            <td class="num">${r.filled?fixed(m.maxDrawdown)+'%':'—'}</td>
            <td class="num">${m.winRate==null?'—':fixed(m.winRate,1)+'%'}</td>
            <td class="num">${format(m.trades)}</td><td class="num">${fixed(m.fees)}</td>
            <td>${btn('show16','报告','link','right',r.id)}</td></tr>`;
        }).join('')}</tbody></table></div>`;
    }
    function compare(){
      const grouped=batch.groups.length>1;
      return `<div class="l16-bar">${resultsTitle()}${link('new16','回测设置','undo')}${link('saved16','历史报告','archive')}${modeTag()}
        <div class="grow"></div>${link('export16','导出对比','save')}</div>
        <section class="panel l16-summary">${batch.groups.map(b=>{
          const p=b.params;
          return `<div><strong>#${b.id}　${esc(b.title)}</strong><span>${sourceName(p.source)} · ${esc(p.poolName)}${p.codes.length?' '+p.codes.length+' 只':''}</span>
           <span>${esc(p.start)} 至 ${esc(p.end)}</span><span>${format(p.capital,2)} 元 · 最多 ${p.maxPositions} 只 · ${p.holdingDays} 日</span>
           ${btn('reuse16','沿用参数','link','',b.id)}</div>`;
        }).join('')}${hint(grouped?'跨次对比请先核对区间、样本、权重和成本。各曲线按自身范围缩放。':'每项策略独立运行，按初始资金计算收益。无成交时不参与排名。走势按各自区间缩放。')}</section>
        <section class="panel l16-list">${table16(batch.items,grouped)}</section>`;
    }
    function view(k){
      if(k==='paper16')return paperError?danger(paperError)+link('reloadPaper16','重新读取','refresh'):paper?RadarUI.paper16Page(paper):empty('正在读取模拟账户…');
      if(k==='compare16'&&batch)return compare();
      if(k==='report16'&&report)return `<div class="l16-bar">
        ${resultsTitle()}${batch?.items.length>1?link('compare16','策略对比','undo'):link('saved16','历史报告','archive')}
        <strong>${esc(report.title)}</strong>${modeTag()}<span class="l16-range">${esc(report.params.start)} 至 ${esc(report.params.end)}</span>
        <div class="grow"></div>${link('reuse16','沿用参数','settings',report.run)}${link('export16','导出报告','save')}</div>`+RadarUI.report16Page(report);
      if(!data)return error?danger(error)+link('new16','重试','refresh'):empty('正在读取回测范围…');
      return bar()+(error?danger(error):'')+(screen==='saved'?saved():busy?loading():config());
    }


    async function loadPaper(op='paper16',params={}){
      const id=++papers;
      const result=await call(op,params);
      if(id!==papers)return;
      paperError='';
      paper={...result,prefill};
      if(here()==='paper16')render();
      if(result.message)toast(result.message);
      return result;
    }
    function paperStamp(){
      return paper?.account? (live()?'账户结算日　':'演练日期　')+paper.clock.day : '仅模拟资金';
    }
    async function load(){
      const id=++serial;
      try{
        const config=await call('lab16');
        if(id!==serial)return;
        if(data&&draft?.source==='history'&&draft.end===data.defaults.end&&draft.start===data.defaults.start){
          draft.end=config.defaults.end;draft.start=config.defaults.start;
        }
        data=config;
        if(!draft?.end||!draft?.start)draft=clone(config.defaults);
        if(fromPick){
          draft={...clone(config.defaults),pool:'custom',codes:[fromPick.code],strategies:[fromPick.strategy]};
          fromPick=null;
        }
        busy=data.busy;progress=data.progress;
        if(here()==='lab16')render();
      }catch(e){
        if(id===serial){error=e.message;if(here()==='lab16')render();}
      }
    }
    function enter(k){
      if(k==='lab16')load();
      if(k==='paper16'){
        const gen=generation;
        loadPaper('paper16',paper?.account?{account:paper.account.id}:{}).catch(e=>{
          if(gen===generation){paperError=e.message;if(here()==='paper16')render();}
        });
      }
    }
    async function show(id){
      const gen=generation;
      const next=await call('report16',{id:Number(id)});
      if(gen!==generation)return;
      report=next;
      navigate('report16');
    }
    async function openRuns(ids){
      const gen=generation;
      const groups=await Promise.all(ids.map(id=>call('batch16',{id:Number(id)})));
      if(gen!==generation)return;
      orderBy='totalReturn';descending=true;
      batch={groups,items:groups.flatMap(b=>b.items.map(row=>({...row,run:b.id})))};
      if(batch.items.length===1)return show(batch.items[0].id);
      navigate('compare16');
    }
    async function action(a,v){
      switch(a){
        case 'fromSignal16':
        case 'orderFrom16':{
          const [code,strategy,day]=v.split('|');
          if(a==='fromSignal16'){
            fromPick={code,strategy};screen='config';error='';data=null;
            return navigate('lab16');
          }
          prefill={code,strategy,day};
          return navigate('paper16');
        }
        case 'reloadPaper16':return loadPaper();
        case 'cancel16':return call('cancel16');
        case 'show16':return show(v);
        case 'batch16':return openRuns([v]);
        case 'compare16':return navigate('compare16');
        case 'export16':{
          const ids=here()==='report16'?[report.id]:batch.items.map(r=>r.id);
          const out=await call('export16',{ids});toast(out.message);return;
        }
        case 'compareRuns16':
          if(selectedRuns.size<2)return toast('请选择 2 至 4 次回测');
          return openRuns([...selectedRuns]);
        case 'moreRuns16':{
          const prev=data;
          const result=await call('runs16',{before:data.runs.at(-1).id});
          if(data===prev){
            data.runs.push(...result.runs);data.finished=result.runs.length<25;
            if(here()==='lab16')render();
          }
          return;
        }
        case 'reuse16':{
          const p=here()==='report16'?report.params:batch.groups.find(b=>b.id===Number(v)).params;
          draft=clone(p);
          // Reuse the actual tested universe. Historical scores are recomputed with today's weights.
          if(p.codes.length)draft.pool='custom';
          screen='config';error='';navigate('lab16');
          toast('已带入原参数和股票范围，历史重算使用当前数据及权重');
          return;
        }
        case 'reset16':draft=clone(data.defaults);error='';return render();
        case 'new16':screen='config';error='';return navigate('lab16');
        case 'saved16':screen='saved';error='';selectedRuns.clear();return navigate('lab16');
      }
    }
    function receive(msg){
      if('labProgress' in msg){
        busy=true;progress=msg.labProgress;
        const node=byId('lab16Progress');if(node)node.textContent=progress;
      }
      if(msg.labReady||msg.labCancelled||msg.labError){
        busy=false;progress='';error=msg.labError||'';
        if(here()!=='lab16')return;
        if(msg.labReady && screen==='config'){
          openRuns([msg.labReady]).catch(e=>{error=e.message;render();});
        }else load();
      }
    }
    function setChoice(key,value){
      read();
      if(key==='screen'){
        screen=value;error='';
        if(value==='saved'){selectedRuns.clear();load();}
      }else if(key==='source'){
        if(value===draft.source)return;
        draft.source=value;
        draft.pool=value==='history'?data.defaults.pool:'archive';
        draft.start=value==='journal'&&data.archive.first&&data.archive.first<data.last?data.archive.first:data.defaults.start;
        draft.end=data.last;draft.pickedOnly=true;
      }else draft[key]=value==='true';
      render();
    }
    RadarUI.events.onPage(['lab16','compare16'], 'click',e=>{
      const el=e.target.closest('[data-l16-set],[data-l16-strategy],[data-l16-group],[data-l16-sort]');
      if(!el)return;
      const {l16Set,l16Strategy,l16Group,l16Sort,value}=el.dataset;
      if(l16Set)return setChoice(l16Set,value);
      if(l16Sort){
        descending=orderBy===l16Sort?!descending:l16Sort!=='maxDrawdown';
        orderBy=l16Sort;render();return;
      }
      read();
      const list=l16Strategy?[l16Strategy]:l16Group==='all'?data.allStrategies:
        data.allStrategies.slice(+l16Group,+l16Group+6);
      const remove=list.every(s=>draft.strategies.includes(s));
      draft.strategies=data.allStrategies.filter(s=>list.includes(s)?!remove:draft.strategies.includes(s));
      render();
    });
    RadarUI.events.onPage(['lab16','compare16'], 'input',e=>{if(e.target.closest('#lab16Form'))read();});
    RadarUI.events.onPage(['lab16','compare16'], 'change',e=>{
      if(e.target.matches('#lab16Form select[name=pool]')){read();render();}
      if(e.target.matches('[data-l16-run]')){
        const id=Number(e.target.dataset.l16Run);
        if(e.target.checked&&selectedRuns.size>=4){e.target.checked=false;toast('一次最多对比 4 组');return;}
        if(e.target.checked)selectedRuns.add(id);else selectedRuns.delete(id);
        render();
      }
    });
    RadarUI.events.onPage(['lab16','compare16'], 'submit',async e=>{
      if(e.target.id!=='lab16Form')return;
      e.preventDefault();
      if(e.submitter&&e.submitter.id!=='run16')return;
      if(pending||busy)return;
      const gen=generation;
      read();error='';pending=true;
      try{
        if(!draft.strategies.length)throw Error('请先选择策略');
        const p={...draft,codes:draft.pool==='custom'?draft.codes:[]};
        await call('run16',p);
        if(gen!==generation||here()!=='lab16')return;
        busy=true;render();
        byId('main').scrollTop=0;
      }catch(ex){
        if(gen===generation&&here()==='lab16'){
          busy=false;error=ex.message;render();byId('main').scrollTop=0;
        }
      }finally{pending=false;}
    });
    return {pages,parent,view,enter,clear,action,receive,loadPaper,paperStamp};
  };
})();
