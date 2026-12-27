/* Spreadsheet input stays inside this dialog. A fresh server receipt is required for every save. */
'use strict';
RadarUI.makeEntries50=({state,modal,call,esc,tag,groups,closeModal,done})=>held=>{
  const mode=state().mode,title=held?'持仓':'自选',cols=held?'证券代码\t每股成本\t股数':'证券代码\t证券名称\t备注';
  const hint=held?'600519\t1385.36\t100\n000001\t11.05\t500':'600519\n000001\n600036';
  const choices=groups().filter(g=>g!=='黑名单');
  const button=(a,label,cls='btn')=>`<button type="button" class="${cls}" data-batch50="${a}">${label}</button>`;
  modal('批量添加'+title,`<form data-form="entries50" class="stack" id="entries50" autocomplete="off">
    <div id="paste50" class="stack">
      <div class="line"><div>${tag(mode==='live'?'联网库':'示例库')}　粘贴表格或输入六位代码</div>
        ${held?'':`<label>存入　<select name="group">${choices.map(g=>`<option>${esc(g)}</option>`).join('')}</select></label>`}</div>
      <label for="rawEntries50">${held?'每行依次填写「证券代码　每股成本（元）　股数」。请核对列顺序。':'代码之间可用换行、空格或逗号分隔。带名称或备注时请包含表头。'}</label>
      <textarea id="rawEntries50" name="raw" spellcheck="false" wrap="off" rows="7" placeholder="${esc(hint)}"></textarea>
      <div class="line"><small>附表头可调整列序，支持制表符、英文逗号。最多 6000 条。</small>${button('header','插入表头','link')}</div>
      <small>仅在本机处理。请只粘贴需要的列，勿含账号、姓名等信息。已有记录和黑名单会跳过。${held?'仅登记手工持仓，不生成交易。':''}预览时会显示明细。</small>
      <div class="btns">${button('cancel','取消')}<div class="grow"></div>${button('preview','预览并核对','primary')}</div>
    </div>
    <section id="checkEntries50" class="stack" hidden></section>
    <div role="alert" class="caution" hidden></div>
  </form>`,'entries50');
  const form=document.getElementById('entries50');
  const q=s=>form.querySelector(s),raw=form.elements.raw,review=q('#checkEntries50'),input=q('#paste50'),error=q('[role=alert]');
  const control=a=>q('[data-batch50="'+a+'"]');
  const pageSize=30;
  let busy=false,preview=null,params,active='all',page=0,selected=new Set();
  const ready=()=>preview.rows.filter(r=>r.status==='ready');
  const visible=()=>preview.rows.filter(r=>active==='all'||r.status===active);
  const showError=msg=>{error.hidden=!msg;error.textContent=msg;if(msg)error.scrollIntoView({block:'nearest'});};
  const valid=()=>form.isConnected&&mode===state().mode;
  const count=()=>{
    const save=control('save');
    if(!save)return;
    save.disabled=!selected.size||!preview.token;
    save.textContent='确认添加 '+selected.size+' 只';
    const safe=ready(),checked=safe.filter(r=>selected.has(r.code)).length;
    const all=q('#chooseReady50');
    all.checked=!!safe.length&&checked===safe.length;
    all.indeterminate=checked>0&&!all.checked;
    all.disabled=!safe.length;
  };
  const draw=()=>{
    const rows=visible(),pages=Math.max(1,Math.ceil(rows.length/pageSize)),list=preview.rows;
    const filters=[['all','全部'],['ready','可添加'],['verify','需核对'],['skip','跳过']];
    const headers=['行','代码 / 名称',...(held?['每股成本','股数']:['备注']),'核对结果'];
    const label=held?'手工持仓':'分组「'+esc(params.group)+'」';
    const row=r=>{
      const skip=r.status==='skip',warn=r.status==='verify';
      const cell=skip?'':`<input type="checkbox" data-pick50="${esc(r.code)}" aria-label="${warn?'已核对':'选择'} ${esc(r.code)}" ${selected.has(r.code)?'checked':''}>`;
      const origin=r.sourceName&&r.sourceName!==r.name?`<small>表格　${esc(r.sourceName)}</small>`:'';
      const value=held?`<td>${esc(r.cost??'—')}</td><td>${esc(r.qty??'—')}</td>`:`<td>${esc(r.note||'—')}</td>`;
      return `<tr><td>${cell}</td><td>${r.line}</td><td>${esc(r.code||'—')}　${esc(r.name||'')}${origin}</td>
        ${value}<td class="${warn?'caution':skip?'dim':''}">${esc(r.reason)}</td></tr>`;
    };
    review.innerHTML=`<div class="line"><b>${tag(mode==='live'?'联网库':'示例库')}　${label}</b>
      <label><input type="checkbox" id="chooseReady50"> 全选可添加项（跨页）</label></div>
      <div class="seg">${filters.map(([k,v])=>button(k,v+' '+list.filter(r=>k==='all'||k===r.status).length,active===k?'on':'')).join('')}</div>
      <div class="batch-list50"><table><thead><tr><th></th>${headers.map(k=>`<th>${k}</th>`).join('')}</tr></thead>
        <tbody>${rows.slice(page*pageSize,(page+1)*pageSize).map(row).join('')}</tbody></table>${rows.length?'':'<div class="pad dim">没有此类记录</div>'}</div>
      ${pages>1?`<div class="line"><small>第 ${page+1} / ${pages} 页</small><div class="flex">${page?button('prev','上一页'):''}${page<pages-1?button('next','下一页'):''}</div></div>`:''}
      <small>${preview.ignored?'已忽略 '+preview.ignored+' 列。':''}${ready().length?'已识别且名称匹配的新增项可跨页选择。':''}
      ${list.some(r=>r.status==='verify')?'请逐只核对名称不符或未知的代码，勾选表示按代码添加。':''}不会覆盖旧记录。${held?'请确认填写的是每股成本和股数。':''}</small>
      <div class="btns">${button('edit','返回修改')}<div class="grow"></div>${button('cancel','取消')+button('save','确认添加','primary')}</div>`;
    count();
  };
  function edit(){
    input.hidden=false;review.hidden=true;review.innerHTML='';selected.clear();
    preview=params=null;raw.focus();
  }
  form.addEventListener('submit',e=>{e.preventDefault();e.stopPropagation();});
  form.addEventListener('change',e=>{
    if(!preview||busy)return;
    if(e.target.id==='chooseReady50'){
      ready().forEach(r=>e.target.checked?selected.add(r.code):selected.delete(r.code));
      q('.batch-list50').querySelectorAll('[data-pick50]').forEach(el=>el.checked=selected.has(el.dataset.pick50));
    }else if(e.target.matches('[data-pick50]')){
      const code=e.target.dataset.pick50;
      if(e.target.checked)selected.add(code);else selected.delete(code);
    }
    count();
  });
  form.addEventListener('click',async e=>{
    const action=e.target.closest('[data-batch50]')?.dataset.batch50;
    if(!action||busy)return;
    if(action==='cancel')return closeModal();
    if(action==='edit'){showError('');return edit();}
    if(action==='header'){
      if(!raw.value.startsWith(cols+'\n'))raw.value=cols+'\n'+raw.value;
      raw.focus();return;
    }
    if(action==='next'||action==='prev'){page+=action==='next'?1:-1;return draw();}
    if(['all','ready','verify','skip'].includes(action)){active=action;page=0;return draw();}
    busy=true;form.inert=true;showError('');
    try{
      if(action==='preview'){
        params={kind:held?'position':'watch',group:form.elements.group?.value||'',raw:raw.value};
        const data=await call('previewPersonal50',params);
        if(!valid()||data.mode!==mode)return;
        preview=data;selected=new Set(ready().map(r=>r.code));active='all';page=0;
        input.hidden=true;review.hidden=false;draw();
      }else if(action==='save'&&preview?.token&&selected.size){
        if(params.raw!==raw.value||params.group!==(form.elements.group?.value||''))throw Error('内容已变化，预览已失效，请重新预览');
        const verified=preview.rows.filter(r=>r.status==='verify'&&selected.has(r.code)).map(r=>r.code);
        const result=await call('insertPersonal50',{...params,selected:[...selected],verified,token:preview.token});
        if(mode!==state().mode||result.state.mode!==mode)return;
        if(form.isConnected)closeModal();
        done(result.state,params.group);
      }
    }catch(err){
      if(valid()){
        if(action==='save')edit();
        showError(err.message);
      }
    }finally{busy=false;form.inert=false;}
  });
  raw.focus();
};
