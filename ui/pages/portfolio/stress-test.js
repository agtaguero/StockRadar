/* A stress run is a local, read-only snapshot. Edited inputs invalidate its output. */
(() => {
  'use strict';
  const ui = () => RadarUI;
  const byId = id => document.getElementById(id);
  const root = () => byId('stress24View');
  const esc = t => ui().esc(t);
  const fmt = (n, d=2) => ui().fmt(n,d);
  const pct = n => n == null ? '—' : fmt(n)+'%';
  const signed = n => (n > 0 ? '+' : '') + fmt(n);
  const tone = n => n < 0 ? 'dn' : n > 0 ? 'up' : '';
  const icon = name => ui().icon(name,17);
  const button = (op,text,cls='link',value='',attrs='') =>
    `<button type="button" class="${cls}" data-s24="${op}" data-value="${esc(value)}" ${attrs}>${text}</button>`;
  const opt = (value,name,chosen) =>
    `<option value="${esc(value)}" ${String(value)===String(chosen)?'selected':''}>${esc(name)}</option>`;
  const views = {market:'全市场',sector:'指定行业',stock:'指定持仓',custom:'自定义'};
  const blank = (account=0) => ({account,view:'market',window:60,market:'-5',rules:[],data:null,
    error:'',busy:false,dirty:false,changed:false,serial:0});
  let state;
  const resetPage = () => {state = blank();};
  resetPage();

  function targets(data, view) {
    const rows = data.positions;
    const sectors = [...new Set(rows.map(p=>p.sector).filter(Boolean))];
    return [
      ...(view==='stock'?[]:sectors.map(s=>['s'+s,'行业 · '+s])),
      ...(view==='sector'?[]:rows.map(p=>['p'+p.code,p.name+' '+p.code]))
    ];
  }

  function accountBar(data) {
    return `<div class="sx-row sx-top">
      <select id="s24Account" aria-label="选择估值账户">${data.accounts.map(a=>
        opt(a.id,(a.id?'模拟 · ':'')+a.name,data.account)).join('')}</select>
      <b>估值日　${esc(data.day||'—')}</b>
      ${ui().tag(data.account?'模拟账本':data.mode==='demo'?'演示持仓':'手动持仓',data.account||data.mode==='demo'?'wait':'')}
      <small>只读试算 · 金额为元</small><div class="grow"></div>
      ${button('plan',icon('plan19')+'计划与风控','btn')}
      ${button('refresh',icon('refresh')+'重读持仓','btn')}</div>`;
  }

  function input(label,key,value) {
    return `<label class="sx-input">${label}<span><input type="number" required step="0.01"
      min="-100" max="100" name="${key}" value="${esc(value)}" aria-label="${label}百分比"><i>%</i></span></label>`;
  }

  function form(data) {
    const {view,market,rules} = state, custom = view==='custom';
    const options = targets(data,view);
    const selections = new Set(rules.map(r=>r.key));
    const rule = (r,i) => `<div class="sx-row sx-rule">
      <select aria-label="冲击对象 ${i+1}" data-target="${i}">
        ${options.filter(([k])=>k===r.key||!selections.has(k)).map(([k,n])=>opt(k,n,r.key)).join('')}
      </select>${input('冲击','rule'+i,r.pct)}
      ${custom?button('remove',icon('close'),'dim',i,'aria-label="删除此项冲击"'):''}</div>`;
    return `<form id="s24Form" class="panel" novalidate>
      <div class="sx-row sx-options">
        <div class="seg" aria-label="冲击范围">${Object.entries(views).map(([k,label])=>
          button('view',label,k===view?'on':'',k,`aria-pressed="${k===view}" ${k==='sector'&&!targets(data,'sector').length?'disabled':''}`)).join('')}</div>
        ${view==='market'||custom?input('市场冲击','market',market):rule(rules[0],0)}
        ${custom && rules.length<options.length?button('add',icon('add')+'添加冲击'):''}
        <div class="grow"></div>
        ${button('reset','重置')}
        <button type="submit" class="primary">${icon('activity')}重新试算</button>
      </div>
      ${custom?`<div class="sx-row sx-custom">${rules.map(rule).join('')}</div>
        <small>个股优先于行业，行业优先于市场。各项均填最终涨跌幅，互不叠加。</small>`:''}
    </form>`;
  }

  function metrics(d) {
    const stat = (title,value,detail,cls='') => `<div><small>${title}</small>
      <strong class="${cls}">${value}</strong><small>${detail}</small></div>`;
    return `<section class="panel sx-metrics" aria-label="账户冲击结果">
      ${stat('情景盈亏',signed(d.pnl),'账户收益率　'+ui().pct(d.returnPct),tone(d.pnl))}
      ${stat('冲击后总资产',fmt(d.afterEquity),'原总资产　'+fmt(d.equity))}
      ${stat('冲击后市值',fmt(d.afterValue),'原市值　'+fmt(d.marketValue))}
      ${stat('冲击后仓位',pct(d.afterPct),'原仓位　'+pct(d.totalPct))}
      ${stat('现金不变',fmt(d.cash),d.account?'含冻结资金':'按总资产减市值估算')}
    </section>`;
  }

  function positions(d) {
    const rows = d.positions;
    const contribution = p => p.contributionPct==null?'—':(p.contributionPct>0?'+':'')+fmt(p.contributionPct,3)+' 个百分点';
    const row = p => `<tr>
      <td><b>${esc(p.name)}</b><small>${esc(p.code)} · ${esc(p.sector||'未分类')}</small></td>
      <td>${fmt(p.price)}<small>${fmt(p.qty,0)} 股</small></td>
      <td>${fmt(p.marketValue)}<small>${pct(p.weightPct)}</small></td>
      <td><span class="${tone(p.shockPct)}">${ui().pct(p.shockPct)}</span><small>${p.source}</small></td>
      <td><b class="${tone(p.pnl)}">${signed(p.pnl)}</b><small>${contribution(p)}</small></td>
      <td>${fmt(p.afterValue)}<small>${pct(p.afterWeightPct)}</small></td>
      <td><div class="sx-share">${p.lossSharePct==null?'':`<span><i style="width:${p.lossSharePct}%"></i></span>`}${pct(p.lossSharePct)}</div></td>
    </tr>`;
    return `<section class="panel">
      <div class="panelTop"><h2>${icon('wallet')}风险贡献</h2><small>${rows.length} 只持仓</small>
        <div class="grow"></div><small>亏损合计　${fmt(d.grossLoss)}　·　仅统计亏损项</small></div>
      <div class="tablewrap sx-holdings"><table aria-label="持仓冲击明细"><thead><tr>
      <th>股票 / 行业</th><th>估值价 / 股数</th><th>原市值 / 仓位</th><th>冲击 / 来源</th>
      <th>盈亏 / 收益贡献</th><th>新市值 / 仓位</th><th>亏损占比</th></tr></thead>
      <tbody>${rows.map(row).join('')}</tbody></table></div></section>`;
  }

  function matrix(d) {
    const m = d.correlation;
    const names = d.positions.map(p=>esc(p.name));
    const cell = (pair,i,j) => {
      const c = pair.corr, diag=i===j;
      const label = pair.reason || (diag?'自身':fmt(c,4));
      const hint = `${names[i]} × ${names[j]} · ${label} · ${pair.n} 个同步日收益`;
      const color = c==null||diag?'':`background:rgba(${c>=0?'63,139,245':'210,151,61'},${0.08+Math.abs(c)*.56})`;
      return `<td class="${diag?'sx-diag':''}" style="${color}" title="${hint}" aria-label="${hint}">
        ${c==null?'—':fmt(c,3)}<small>${pair.reason?pair.reason+' · ':''}${pair.n} 日</small></td>`;
    };
    const grid = `<div class="tablewrap sx-grid"><table aria-label="历史同步日收益相关性矩阵">
      <thead><tr><th>相关系数</th>${m.codes.map((c,i)=>`<th scope="col" title="${esc(c)}">${names[i]}</th>`).join('')}</tr></thead>
      <tbody>${m.matrix.map((row,i)=>`<tr><th scope="row">${names[i]}<small>${esc(m.codes[i])}</small></th>
        ${row.map((p,j)=>cell(p,i,j)).join('')}</tr>`).join('')}</tbody></table></div>`;
    const byCode = new Map(d.positions.map(p=>[p.code,esc(p.name)]));
    const alerts = m.high.map(p=>`<div class="sx-row"><span>${byCode.get(p.a)} × ${byCode.get(p.b)}</span>
      <b>${fmt(p.corr,3)}</b><small>${p.n} 日</small></div>`).join('');
    return `<section class="panel">
      <div class="panelTop"><h2>${icon('grid')}持仓相关性</h2>
        <small>${esc(m.start)} 至 ${esc(m.end)}　·　有效 ${m.valid} / ${m.count} 对</small>
        <div class="grow"></div><div class="seg">${[20,60,120].map(n=>
          button('window',n+' 日',n===m.window?'on':'',n,`aria-pressed="${m.window===n}"`)).join('')}</div></div>
      ${m.count?`<div class="sx-split">${grid}<div class="sx-guide">
          <b>高正相关　${m.high.length} 对</b><span>风控阈值 ≥ ${fmt(m.thresholdPct/100,4)}</span>
          ${alerts?`<div class="sx-alerts">${alerts}</div>`:
          `<p>${m.valid?'可计算的股票对均低于阈值。':'暂无可计算的股票对。'}历史相关性会随市场变化。</p>`}
          <div class="sx-scale"><i></i><small>−1　反向</small><small>0</small><small>+1　同向</small></div>
          <small>按共同交易日计算皮尔逊相关系数，至少 ${m.minimum} 个同步日收益。每格下方为样本数。</small>
        </div></div>`:'<div class="empty">持有两只及以上股票时可比较日收益相关性。</div>'}
    </section>`;
  }

  function markup() {
    const s=state,d=s.data;
    const error = s.error?`<div class="notice" role="alert">${esc(s.error)}　${button('reset','重置情景')}</div>`:'';
    if(!d)return error||'<div class="empty">正在读取本地账户…</div>';
    const head = accountBar(d)+error;
    if(!d.positions.length)return head+`<div class="panel empty">该账户尚无持仓，暂无股票风险敞口。
      ${d.cash!=null?`<div>现金　${fmt(d.cash)} 元${d.account?'（含冻结资金）':''}</div>`:''}
      ${ui().btn('nav',d.account?'查看模拟交易':'管理手动持仓','link','',d.account?'paper16':'wallet')}</div>`;
    const message = s.busy?'正在试算…':s.dirty?'参数已变更，请重新试算。':s.changed?'本地行情有更新，当前为上次试算快照。':'';
    const notes = d.notes.length?`<div class="notice">${d.notes.map(esc).join('<br>')}</div>`:'';
    return head+form(d)+`<div id="s24Status" role="status" ${message?'':'hidden'}>${message}</div>
      <div id="s24Output" ${s.busy||s.dirty||s.error?'hidden':''}>
      ${notes}${metrics(d)}${positions(d)}${matrix(d)}
      <div class="sx-foot">
      ${d.account?'按账户日终账本和内置行业分类计算，未成交委托不算持仓。':'按同日有效报价估值，总资产取自风控设置。'}
      冲击相对估值价，股数不变。忽略成交限制与费用，仅供情景研究，不会下单。
      <details><summary>查看核算口径</summary>
        收益贡献为单股情景盈亏除以原总资产，亏损占比为单股亏损占全部亏损的比重。无亏损时占比留空。
        新仓位按冲击后总资产计算。相关性使用相邻交易日已确认的不复权收盘价，剔除停牌、已标记除权或异常数据，未标记的公司行动仍可能影响结果。
      </details></div></div>`;
  }

  const pageHtml = () => `<div id="stress24View">${markup()}</div>`;
  function draw() {
    if(!root())return;
    root().innerHTML=markup();
    root().toggleAttribute('aria-busy',state.busy);
    if(state.busy)root().querySelectorAll('input,select,button').forEach(el=>el.disabled=true);
  }
  function readValues() {
    const f=byId('s24Form');
    if(!f)return;
    if(f.elements.market)state.market=f.elements.market.value;
    state.rules.forEach((r,i)=>{
      r.pct=f.elements['rule'+i].value;
      r.key=f.querySelector(`[data-target="${i}"]`).value;
    });
  }
  async function run() {
    const s=state,ticket=++s.serial;
    const scroll=byId('main')?.scrollTop||0;
    s.error='';
    const args={account:s.account,window:s.window,marketPct:Number(s.market),sectorShocks:Object.create(null),stockShocks:Object.create(null)};
    for(const r of s.rules) {
      const field=r.key.startsWith('s')?'sectorShocks':'stockShocks';
      args[field][r.key.slice(1)]=Number(r.pct);
    }
    s.busy=true;
    draw();
    try {
      const data=await ui().call('stress24',args);
      if(state!==s||ticket!==s.serial)return;
      s.data=data;
      s.dirty=s.changed=false;
    } catch(e) {
      if(state!==s||ticket!==s.serial)return;
      s.error=e.message;
    } finally {
      if(state===s&&ticket===s.serial){
        s.busy=false;
        draw();
        if(root()&&scroll&&!s.error)byId('main').scrollTop=scroll;
      }
    }
  }
  function reset(account) {
    state=blank(account);
    return run();
  }
  const openPage = ({account}={}) => reset(account??state.account);
  const onMessage = msg => {
    if(!root()||!msg.state||!state.data||state.account||state.busy||state.dirty)return;
    const quotes=new Map(msg.state.quotes.map(q=>[q.code,q]));
    if(state.data.positions.some(p=>quotes.get(p.code)?.price!==p.price)) {
      state.changed=true;
      const note=byId('s24Status');
      if(note){note.hidden=false;note.textContent='本地行情有更新，当前为上次试算快照。';}
    }
  };
  RadarUI.events.onPage('stress24', 'submit',e=>{
    if(e.target.id!=='s24Form')return;
    e.preventDefault();
    if(state.busy)return;
    readValues();
    if(!e.target.checkValidity()) {
      state.error='冲击须在 -100% 至 +100% 之间，最多两位小数。';
      draw();
      return;
    }
    run();
  });
  RadarUI.events.onPage('stress24', 'input',e=>{
    if(!e.target.closest('#s24Form')||state.busy)return;
    readValues();
    state.dirty=true;
    byId('s24Output').hidden=true;
    byId('s24Status').hidden=false;
    byId('s24Status').textContent='参数已变更，请重新试算。';
  });
  RadarUI.events.onPage('stress24', 'change',e=>{
    if(e.target.id==='s24Account')return reset(Number(e.target.value));
    if(e.target.matches('#s24Form [data-target]')) {
      readValues();
      state.dirty=true;
      draw();
    }
  });
  RadarUI.events.onPage('stress24', 'click',e=>{
    const b=e.target.closest('#stress24View [data-s24]');
    if(!b||state.busy)return;
    const s=state,{s24:op,value:v}=b.dataset;
    switch(op) {
      case 'reset':return reset(s.data?s.account:0);
      case 'refresh':return byId('s24Form')?byId('s24Form').requestSubmit():run();
      case 'plan':return ui().navigate('plan19',{account:s.account});
      case 'view':{
        s.view=v;
        s.market=v==='sector'||v==='stock'?'0':'-5';
        const options=targets(s.data,v);
        s.rules=v==='market'?[]:[{key:options[0][0],pct:'-10'}];
        return run();
      }
      case 'add':{
        readValues();
        const next=targets(s.data,s.view).find(([key])=>!s.rules.some(r=>r.key===key));
        if(next)s.rules.push({key:next[0],pct:'-10'});
        s.dirty=true;return draw();
      }
      case 'remove':readValues();s.rules.splice(Number(v),1);s.dirty=true;return draw();
      case 'window':s.window=Number(v);return run();
    }
  });

  RadarUI.Studio.register('stress24', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage
  });
})();
