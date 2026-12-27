/* A provisional year is separate from official verification. Confirm only a server-checked draft. */
(()=>{
  'use strict';
  const api=()=>RadarUI;
  const esc=x=>api().esc(x);
  const notice='手动录入，未经官网核验';
  const names=['元旦','春节','清明节','劳动节','端午节','中秋节','国庆节'];
  const both=['中秋节、国庆节','国庆节、中秋节'];
  function summary(data,busy){
    if(!data)return '';
    const years=data.choices.map(row=>{
      const edit=row.periods.length>0;
      const label=edit?notice+' · '+(row.workers?'可供已授权的独立监测与积累使用':'仅供查看'):
        '官网公告无法识别时，可对照交易所原文录入全年休市日期。';
      return `<div class="line"><small>${esc(label)}</small><button class="btn" data-year66="${row.year}" ${busy?'disabled':''}>
        ${edit?'核对':'录入'} ${row.year} 年</button></div>`;
    }).join('');
    const diff=data.comparisons.map(({year,changes})=>`<details class="differences66 pad">
      <summary>${year} 年官方日历已替换手动录入 · ${changes.length?changes.length+' 段不同':'休市区间一致'}</summary>
      ${changes.length?changes.map(v=>'<p>'+esc(v)+'</p>').join(''):'<p>以官方日历为准，无需再录入。</p>'}</details>`).join('');
    return years+diff||`<small class="notice66">已核验年份无需补录。若后续公告无法识别，可在 ${data.first-1} 年起补录 ${data.first} 年。</small>`;
  }
  function grid(choice){
    const combined=choice.periods.find(p=>both.includes(p.name))?.name||'';
    const rows=names.map((name,i)=>{
      const current=choice.periods.find(p=>p.name===(i===6&&combined?combined:name));
      const input=(field,label)=>`<input type="text" name="${field}" placeholder="月-日" maxlength="24" autocomplete="off"
        aria-label="${name}${label}" value="${esc(current?.[field]||'')}">`;
      return `<div data-interval="${i}"><b>${name}</b>${input('start','开始日期')}${input('end','结束日期')}</div>`;
    }).join('');
    return `<fieldset id="fields66">
      <div class="line"><span>按交易所原文填写，包含起止日。单日休市两栏填同一天。</span>
      <select name="combined" aria-label="中秋和国庆的安排"><option value="">中秋国庆分别填写</option>
        ${both.map(k=>`<option value="${k}" ${k===combined?'selected':''}>${k}合并</option>`).join('')}</select></div>
      <div class="days66"><div><span>节日</span><span>开始日</span><span>结束日</span></div>${rows}</div>
      <small>例如 01-01 或 01-01 星期${"日一二三四五六"[new Date(Date.UTC(choice.year,0,1)).getUTCDay()]}。星期将按年份核对，周末调休也休市。</small>
      <label class="line worker66"><input type="checkbox" name="workers">允许已授权的独立监测与积累按这份日历运行</label>
      <small>${choice.workers?'当前已允许。修改后如需继续，请重新勾选。':'默认仅用于日期和收盘判断。'}不会启用新服务或放宽云端操盘限制。</small>
      <div class="actions66">${choice.removable?'<button type="button" class="link" id="remove66">撤回本年录入</button>':''}
        <span class="grow"></span><button type="button" class="btn" data-a="close">取消</button>
        <button type="submit" id="preview66" class="primary">校验日期</button></div>
    </fieldset>`;
  }
  function review(preview){
    const {periods,withdraw,workers}=preview;
    const label=withdraw?'撤回后该年暂按工作日推算，独立监测与积累暂停。':
      workers?'已授权的独立监测与积累将采用这些日期。':'仅供本地判断，独立监测与积累仍暂停。';
    return `<p>${withdraw?'撤回前请核对本年记录。':'请对照交易所通知逐项核对星期和复市日。'}</p>
      <div class="days66 review66"><div><span>节日</span><span>开始日</span><span>结束日</span><span>复市日</span></div>
        ${periods.map(r=>'<div>'+[r.name,r.start,r.end,r.reopen].map(v=>'<span>'+esc(v)+'</span>').join('')+'</div>').join('')}</div>
      <p>${label}</p><small>仍将按已有的联网设置继续核验，成功后以官方日历为准。</small>
      <div class="actions66"><button type="button" id="edit66" class="btn">返回修改</button>
      <button type="button" class="primary" id="apply66">${withdraw?'确认撤回':'确认保存'}</button></div>`;
  }
  function open(choice){
    if(!choice||!api().live()||api().here()!=='center17')return;
    const {year}=choice;
    api().modal(year+' 年交易日历',
      `<form id="dates66"><strong class="gold">${notice}</strong>
        <div id="error66" role="alert"></div>${grid(choice)}<div id="review66" hidden></div></form>`,'calendar66');
    const form=document.getElementById('dates66');
    const fields=form.querySelector('#fields66'),reviewBox=form.querySelector('#review66');
    const error=form.querySelector('#error66'),mode=fields.querySelector('select');
    const intervals=[...fields.querySelectorAll('[data-interval]')];
    let pending=null;
    function configure(){
      intervals[5].hidden=!!mode.value;
      intervals[6].querySelector('b').textContent=mode.value||names[6];
      for(const input of intervals[6].querySelectorAll('input')){
        input.setAttribute('aria-label',(mode.value||names[6])+(input.name==='start'?'开始日期':'结束日期'));
      }
    }
    fields.addEventListener('input',()=>{error.textContent='';});
    mode.addEventListener('change',configure);
    configure();
    const edit=()=>{
      pending=null;reviewBox.hidden=true;reviewBox.replaceChildren();fields.hidden=false;error.textContent='';
      fields.querySelector('input')?.focus();
    };
    function fail(ex){
      if(!form.isConnected)return;
      error.textContent=ex.message;
      error.scrollIntoView({block:'nearest'});
    }
    async function check(withdraw){
      if(fields.disabled||pending||fields.hidden)return;
      const periods=intervals.filter(el=>!el.hidden).map(el=>({
        name:el.querySelector('b').textContent,
        start:el.querySelector('[name=start]').value.trim(),
        end:el.querySelector('[name=end]').value.trim()
      }));
      const workers=fields.querySelector('[name=workers]').checked;
      fields.disabled=true;error.textContent='';
      try{
        const value=await api().call('previewCalendar66',{year,withdraw,workers,periods});
        if(!form.isConnected)return;
        pending=value.token;
        fields.hidden=true;
        reviewBox.innerHTML=review(value);
        reviewBox.hidden=false;
        reviewBox.querySelector('#edit66').onclick=edit;
        reviewBox.querySelector('#apply66').onclick=save;
        reviewBox.querySelector('#edit66').focus();
      }catch(ex){fail(ex);}finally{fields.disabled=false;}
    }
    async function save(){
      if(!pending||!form.isConnected||form.hasAttribute('aria-busy'))return;
      const controls=reviewBox.querySelectorAll('button');
      form.setAttribute('aria-busy','true');
      controls.forEach(el=>el.disabled=true);
      try{
        await api().call('confirmCalendar66',{token:pending});
        // Qt can deliver the new calendar before the centre's data has been
        // read. Do one read after confirmation and keep stale controls covered.
        if(api().here()==='center17')await RadarUI.Studio.pages.center17.enter();
        if(form.isConnected)api().closeModal();
      }catch(ex){fail(ex);}finally{
        form.removeAttribute('aria-busy');
        controls.forEach(el=>el.disabled=false);
      }
    }
    form.addEventListener('submit',ev=>{ev.preventDefault();check(false);});
    form.querySelector('#remove66')?.addEventListener('click',()=>check(true));
    edit();
  }
  RadarUI.Calendar66={summary,open};
})();
