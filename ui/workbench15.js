(() => {
  'use strict';
  RadarUI.makeWorkbench = ({state, here, render, navigate, call, toast, modal, closeModal, btn, live, esc, empty}) => {
    const pages = {multi:'多策略选股', multiArchive:'多策略档案', history15:'历史同类表现'};
    const busyJobs = ['sweep','rank15','refresh','market','scan','quality','panoramaWide'];
    let draft, picks, journal, study, researchKey, loading, error, progress, query, journalQuery, generation = 0, pageRequest = 0;
    function clear(){
      generation++; pageRequest++;
      draft = picks = journal = study = researchKey = loading = null;
      query = {}; journalQuery = {};
      progress = error = '';
    }
    clear();

    function rememberDraft(){
      const form=document.getElementById('p15-filters');
      if(!form) return;
      const active=document.activeElement;
      draft={code:form.elements.code.value, minScore:form.elements.minScore.value,
        focus:active.form===form ? active.name : '',offset:active.selectionStart,
        scroll:document.querySelector('.p15-table')?.scrollTop||0};
    }
    function restoreDraft(){
      const form=document.getElementById('p15-filters');
      if(!draft || !form) return;
      form.elements.code.value=draft.code;
      form.elements.minScore.value=draft.minScore;
      const input=form.elements[draft.focus];
      if(input){
        input.focus({preventScroll:true});
        if(draft.offset!=null) input.setSelectionRange(draft.offset,draft.offset);
      }
      const list=document.querySelector('.p15-table');
      if(list) list.scrollTop=draft.scroll;
      draft=null;
    }
    async function loadPicks(params = query, recalc = false, auto = false) {
      if(!auto) draft=null;
      const id = ++pageRequest;
      query = {...params};
      try {
        const data = await call('picks15', {...query, recalc});
        if (id !== pageRequest) return;
        if (data.busy) {
          loading = true;
          progress = data.progress;
          picks = null;
        } else {
          loading = false;
          query = data.filters;
          picks = data;
        }
      } catch (e) {
        if(id !== pageRequest) return;
        loading = false;
        picks = {error:e.message};
      }
      if(here()==='multi') {
        if(auto) rememberDraft();
        render();
        if(auto && !loading) restoreDraft();
      }
    }
    async function loadJournal(params = journalQuery) {
      const id = ++pageRequest;
      try {
        const data = await call('journal15', params);
        if(id !== pageRequest) return;
        journalQuery = data.filters || {};
        journal = data;
      } catch (e) {
        if(id !== pageRequest) return;
        journal = {error:e.message};
      }
      if(here()==='multiArchive') render();
    }
    function enter(k) {
      if(k==='multi') loadPicks();
      if(k==='multiArchive') loadJournal();
    }
    function view(k) {
      const back=btn('nav','返回选股','btn','select','multi');
      if(k==='history15') {
        if (error) return empty(esc(error),back);
        return study ? RadarUI.history15Page(study) : empty('正在逐日重算历史信号…',back);
      }
      if(k==='multiArchive') return `<div class="p15-tools">${back}<div class="grow"></div>${btn('nav','盘后扫描','btn','activity','sweep')}</div>`+RadarUI.journal15Page(journal);
      const threshold=Math.max(state().config.minScore,75);
      const tools=`<div class="p15-tools">
        <span class="srHint">入选须条件满足且 ≥ <b>${threshold}</b> 分　短线、波段各取前 5 只</span>
        <div class="grow"></div>
        ${btn('nav','回测','btn','lab16','lab16')}
        ${btn('nav','条件选股','btn','rules21','rules21')}${btn('tune15','评分设置','btn','settings')}
        ${btn('nav','多策略档案','btn','archive','multiArchive')}
        ${btn('nav','盘后扫描','btn','activity','sweep')}
        ${live()?btn('scan','活跃股扫描','btn','select'):''}
        ${btn('recalc15','重算本地','primary','refresh')}
      </div>`;
      return tools+(loading ? `<div class="panel empty"><span id="rank15-progress" role="status">${esc(progress)}…</span></div>` : RadarUI.picksPage(picks));
    }
    function receive(msg) {
      if(msg.studyReady && researchKey===msg.studyReady.code+'|'+msg.studyReady.strategy) {
        study=msg.studyReady;
        if(here()==='history15') render();
      }
      if(msg.multiError) {
        const {job,message}=msg.multiError;
        if(job==='study15') error=message;
        if(job==='rank15') {loading=false; picks={error:message};}
        if(pages[here()]) render();
        return;
      }
      if(msg.journalReady){journalQuery={}; journal=null; if(here()==='multiArchive') loadJournal();}
      if(here()!=='multi') return;
      if(msg.rankProgress) {
        progress=msg.rankProgress;
        const label=document.getElementById('rank15-progress');
        if(label) label.textContent=progress+'…';
      }
      const blocked=state().jobs.some(job=>busyJobs.includes(job));
      if(msg.rankReady || (msg.state && !blocked) || (msg.jobs && !blocked && loading)) loadPicks(query,false,true);
      else if(blocked && !loading && (msg.jobs || msg.state)) {
        rememberDraft(); loading=true; progress='等待行情或策略计算完成'; render();
      }
    }

    async function configure(){
      const config=await call('config15');
      const rows=Object.entries(config.weights).map(([name,value])=>`<label>
        <span>${esc(name)}</span><input type="range" min="0" max="100" value="${value}" aria-label="${esc(name)}滑块">
        <input type="number" required min="0" max="100" name="${esc(name)}" value="${value}" aria-label="${esc(name)}权重"> %
      </label>`).join('');
      modal('评分设置',`<form id="weights15">
        <div class="line"><h3>五维权重</h3><output aria-live="polite"></output></div>
        <div class="weights15-fields">${rows}</div>
        <small>合计须为 100%，前三项至少一项大于 0。板块或情绪数据不足时按可用权重折算。依赖缺失数据的策略不评分。</small>
        ${live()?`<div class="weights15-auction">
          <label class="check"><input name="auctionAuto" type="checkbox" ${config.auctionAuto?'checked':''}>自动刷新时采集集合竞价</label>
          <small>交易日 09:25 至 09:29 每分钟尝试一次，依次查询持仓、自选和内置股票，最多 80 只。只保存带时间的有效竞价成交。</small>
          <div class="line"><code class="textselect">code,date,time,price,volume</code>${btn('importAuction15','导入竞价 CSV','link','add')}</div>
          <small>UTF-8，日期 YYYY-MM-DD，时间 HH:MM:SS，价格为元，成交量为股。</small>
        </div>`:'<small>模拟模式未提供竞价成交。联网后可启用采集或导入竞价 CSV。</small>'}
        <div class="line"><button type="button" class="link" id="defaults15">恢复默认权重</button>
          <div class="btns">${btn('nav','范围与门槛','btn','settings','settings')}<button type="submit" class="primary">保存并重算</button></div>
        </div></form>`,'md');
      const form=document.getElementById('weights15');
      const names=Object.keys(config.weights);
      function sync(){
        const values=names.map(k=>form.elements[k].valueAsNumber);
        const sum=values.reduce((a,b)=>a+b,0);
        const valid = sum===100 && values.slice(0,3).some(v=>v>0) && values.every(Number.isInteger);
        form.querySelector('output').textContent='合计 '+(Number.isFinite(sum)?sum:'—')+'%';
        form.querySelector('output').className=valid?'blue':'gold';
        form.querySelector('[type=submit]').disabled=!valid;
      }
      form.oninput=({target})=>{
        if (target.type==='number'||target.type==='range') {
          const other=target.type==='range'?'number':'range';
          target.parentElement.querySelector(`[type=${other}]`).value=target.value;
          sync();
        }
      };
      form.querySelector('#defaults15').onclick=()=>{
        for(const k of names){
          const field=form.elements[k];
          field.value=config.defaults[k];
          field.dispatchEvent(new Event('input',{bubbles:true}));
        }
      };
      sync();
      form.onsubmit=async e=>{
        e.preventDefault();
        const weights=Object.fromEntries(names.map(k=>[k,form.elements[k].valueAsNumber]));
        try{
          const result=await call('tune15',{weights,auctionAuto:!!form.elements.auctionAuto?.checked});
          closeModal(); toast(result.message); loadPicks({...query,page:1});
        }catch(err){toast(err.message);}
      };
    }
    async function action(a,v){
      if(a==='recalc15') return loadPicks(query,true);
      if(a==='tune15') return configure();
      if(a==='importAuction15'){
        const result=await call(a);
        toast(result.message);
        if(result.imported) loadPicks({...query,page:1});
        return;
      }
      if(a==='compare15'){
        query={code:v,picked:'',page:1};
        picks=null;
        return navigate('multi');
      }
      if(a==='research15'){
        const [code,strategy]=v.split('|');
        const id=generation;
        study=null; error=''; researchKey=v;
        navigate('history15');
        try{await call(a,{code,strategy});}
        catch(e){if(id===generation){error=e.message; if(here()==='history15')render();}}
      }
    }
    return {pages,view,enter,action,clear,receive,loadPicks,loadJournal};
  };
})();
