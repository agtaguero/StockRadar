/* Shared button and form commands. Page-local editors handle their own events. */
'use strict';
RadarUI.bindCommands = ({
  model, controls, board, stockDialog, desk, multi, lab, batchEntries, call, navigate, render,
  popup, search, update, shell, setData, toast, security50, changeLibrary, toggleBalance, stopUpdates
}) => {
  const {$, esc, btn, tag, fixed, starred, live} = controls;
  const {home, homeCards, selectStudyStatus, historyTable, follow, follow18} = board;
  const {detail, editor, modal, closeModal, signalInfo} = stockDialog;
  async function handle(a, v, el) {
    switch (a) {
      case 'op461Filter':
      case 'op461Prev':
      case 'op461Next': return RadarUI.opening461.move(a,v);
      case 'op461Detail': return RadarUI.opening461.detail(v);
      case 'op461Chart': return detail(v,false);
      case 'op461Update':
        stockDialog.pending(v);
        return call('load',{code:v});
      case 'loadNames50':
      case 'stopNames50':
        if(document.activeElement===$('query'))search();else $('query').focus();
        await RadarUI.DeskPrefs50.wide(a==='stopNames50',true);
        if(document.activeElement===$('query')&&$('popup').firstElementChild)search();
        return;
      case 'cached50':
        $('query').value='';$('query').blur();
        return navigate('profile50',{code:v});
      case 'homeSwitch50':
        model.tabs[['watch','heat'].includes(v)?'homeHeat':'homeIdeas']=v;
        return home();
      case 'homeIdea50':{
        const r=model.data.workBadge50?.close;
        return navigate('ideas50',{horizon:v,day:r?.day,revision:r?.revision});
      }
      case 'profile50':return navigate('profile50',{code:v});
      case 'direct50':return security50(el.dataset.op,v);
      case 'detail':return detail(v,true,el.dataset.style);
      case 'studyStatus': return selectStudyStatus(v);
      case 'sweep':
      case 'restartSweep':
      case 'pauseSweep':
        await call(a==='pauseSweep'?a:'sweep',{restart:a==='restartSweep'});
        return;
      case 'scanFailures':
        return modal('待重试代码', `<div class="stack"><p class="help">部分标的未取得完整日线或有效收盘价，补扫将跳过已完成标的。</p><div class="textselect num">${esc(model.data.scan.failedCodes.join('　'))}</div></div>`, 'md');
      case 'follow':return follow(v);
      case 'followDetail':return follow(stockDialog.code+'|'+(model.tabs.detail||'短线'));
      case 'toggleStrategy':
        return update(await call(a,{id:Number(v),enabled:!model.data.subscriptions.find(s=>s.id===Number(v)).enabled}),'策略提醒已更新');
      case 'removeStrategy':
        return modal('移除策略提醒',`<div class="stack"><p>移除后将停止跟踪，已保存的触发记录会保留。</p><div class="line">${btn('close','取消')}${btn('deleteSubscription','确认移除','danger','',v)}</div></div>`);
      case 'deleteSubscription':
        closeModal();return update(await call('removeStrategy',{id:Number(v)}),'已移除');
      case 'reportInfo':{
        const item=model.data.report.picks[Number(v)];
        return modal('收盘快照 · '+esc(item.name),`<div class="stack"><small>${model.data.report.date} · ${fixed(item.price)} 元</small>${signalInfo(item)}</div>`,'md');
      }
      case 'evidence':{
        const alert=model.data.alerts.find(a=>a.id===Number(v)),ev=alert.evidence;
        return modal('触发快照 · '+esc(model.quotes[alert.code].name),`<div class="stack"><div class="line"><small>${esc(alert.time)}　${ev.final?'收盘确认':'盘中观察'}</small>${tag(ev.event)}</div>
          <div class="notice">${esc(ev.reason)}<br>价格 ${fixed(ev.price)} 元　成交量 ${fixed(ev.volume/10000)} 万股　锁定的失效参考 ${fixed(ev.stop)} 元</div>${signalInfo(ev.signal)}</div>`,'md');
      }
      case 'fundsFrom28':return navigate('funds28',{code:v});
      case 'financeFrom28':return navigate('finance28',{code:v});
      case 'stockFrom29':return navigate('ai29',{kind:'stock',code:v});
      case 'eventsFrom29':return navigate('events29',{code:v});
      case 'qualityFrom30':return navigate('quality30',{scope:v});
      case 'riskFrom29':return navigate('ai29',{kind:'risk'});
      case 'diaryFrom29':return navigate('ai29',{kind:'diary'});
      case 'replayFrom23':return navigate('replay23',{code:v});
      case 'stressFrom24':return navigate('stress24',{account:Number(v)});
      case 'reviewFrom20':return navigate('review20',{code:v});
      case 'diaryFrom20':{
        const [account,planId,code]=v.split('|');
        return navigate('diary20',{account:Number(account),planId:planId?Number(planId):undefined,code:code||''});
      }
      case 'planFrom19':{
        const [code,strategy='']=v.split('|');
        return navigate('plan19',{code,strategy});
      }
      case 'minuteFrom18':return navigate('minute18',{code:v});
      case 'subscribe18':return follow18(v);
      case 'toggle18':{
        const s=model.data.multiWatch[Number(v)];
        return update(await call('watch18',{code:s.code,strategy:s.strategy,enabled:!s.enabled}),'多策略提醒已更新');
      }
      case 'remove18':return modal('移除多策略提醒',`<div class="stack"><p>停止跟踪该股票的这项策略，保留此前的触发记录。</p><div class="line">${btn('close','取消')}${btn('removeConfirmed18','确认移除','danger','',v)}</div></div>`);
      case 'removeConfirmed18':{
        const [code,strategy]=v.split('|');
        closeModal();return update(await call('watch18',{code,strategy,remove:true}),'已移除');
      }
      case 'check17':
        navigate('tools',{tab:'health'});
        if(!model.data.jobs.includes('quality'))await desk.action('runQuality');
        return;
      case 'backList50':return RadarUI.DeskReturn50.go();
      case 'transfer63':return v==='vault41'?navigate('vault41',{tab:'backup'}):navigate('runtime60',{tab:'sync'});
      case 'finder35':return RadarUI.openFinder35();
      case 'startMarket50':return RadarUI.DeskPrefs50.wide(false);
      case 'stopMarket50':return RadarUI.DeskPrefs50.wide(true);
      case 'dailySettings50':return RadarUI.DeskPrefs50.show(v);
      case 'dailyChange50':return RadarUI.DeskPrefs50.change(v,el,setData);
      case 'sectionMore':{
        {const body=RadarUI.Menu61.menu(v,model.page),wide=(body.match(/m61-item/g)||[]).length>6;
          popup(el.getBoundingClientRect(),`<div class="m61-menu ${wide?'wide':''}">${body}</div>`,wide?560:300);}
        $('popup').querySelector('button')?.focus({preventScroll:true});
        return;
      }
      case 'startGuide41':
        return navigate('manual41',{chapter:0});
      case 'lastCloseHelp41':
        return navigate('manual41',{topic:'周末和节假日'});
      case 'firstLive61': {
        const current=model.data.mode,prefs=await call('pref35',{guide41:true});
        if(model.data.mode!==current)return;
        model.data.preferences35=prefs;
        // A cancelled or failed switch leaves the example home, not the question again.
        try{return await handle('switch','live',el);}
        finally{if(model.data.mode===current&&model.page==='home')render();}
      }
      case 'dismissGuide41': {
        const current=model.data.mode,prefs=await call('pref35',{guide41:true});
        if(model.data.mode===current){model.data.preferences35=prefs;if(model.page==='home')render();}
        return;
      }
      case 'nav':
        return navigate(v);
      case 'home':
        return navigate('home');
      case 'mode':
        return popup(el.getBoundingClientRect(), ['demo', 'live'].map(k => btn('switch', (k === 'demo' ?
          '示例数据 · 离线' : '联网行情 · 沪深') + (k === model.data.mode ? '　✓' : ''), '', '', k)).join(''), 202);
      case 'cloudSettings50':if(live())return navigate('model29',{from:'cloud50'});return;
      case 'switchDesk50':
        if(live()||!el.closest('main')||!['market50','profile50','ideas50','review50','cloud50'].includes(model.page))return;
        return handle('switch','live',el);
      case 'switchLive50':return handle('switch','live',el);
      case 'switch': return changeLibrary(v, el);
      case 'clock606':
        if(model.data.clock606?.label)modal(esc(model.data.clock606.label),`<div class="stack"><p>${esc(model.data.clock606.text)}</p>
          <p>请在操作系统的「日期和时间」设置中开启自动校时。校准后，这条提示会在下次更新行情时消失。</p>
          <p class="help">观潮只比对行情服务器返回的时间，不会修改系统时间或行情时间。</p>
          <div class="line">${btn('close','知道了','primary')}</div></div>`);
        break;
      case 'inbox':
        model.tabs.radar = '触发记录';
        return navigate('radar');
      case 'sector':
        board.sector(v);
        return navigate('market');
      case 'sort':
        board.sortBy(v);
        return render();
      case 'prev':
      case 'next':
        board.step(a);
        render();
        $('main').scrollTop = 0;
        return;
      case 'tab': {
        const [k, val] = v.split('|');
        model.tabs[k] = val;
        board.firstPage();
        if (k === 'detail') return stockDialog.selectStyle(val);
        return render();
      }
      case 'snapshot': {
        const r = model.data.records[Number(v)];
        return modal('入选快照 · ' + esc(r.name), '<div class="stack"><div class="dim">' + r.date + '　基准价 ' +
          fixed(r.price) + ' 元</div>' + signalInfo(r.signal) + '</div>', 'md');
      }
      case 'close':
        return closeModal();
      case 'hide': return toggleBalance();
      case 'refresh':
      case 'market':
      case 'scan':
      case 'load':
        await call(a, {
          code: v
        });
        return;
      case 'stop': return stopUpdates();
      case 'backup':
        await call('backup');
        return;
      case 'import':
        update(await call('import'));
        return;
      case 'bulkPersonal50': return batchEntries(model.page==='wallet');
      case 'watch':
      case 'position':
      case 'rule':
        return editor(a, v);
      case 'editRule': {
        const rule = model.data.rules.find(r => r.id === Number(v));
        return editor('rule', rule.code, rule);
      }
      case 'star':
        if (starred(v)?.note) return editor('watch', v);
        update(await call('watch', {
          code: v,
          group: starred(v) ? '' : '自选'
        }), starred(v) ? '已从自选移除' : '已加入自选');
        return;
      case 'read':
        update(await call('read'), '已全部标为已读');
        return;
      case 'toggle':
        update(await call('toggle', {
          id: v,
          enabled: !model.data.rules.find(r => r.id === Number(v)).enabled
        }));
        return;
      case 'remove':
      case 'clearPos':
      case 'clearWatch':
        return modal('确认移除',
          `<div class="stack"><p>${a==='remove'?'删除这条监测规则？已触发的记录会保留。':a==='clearPos'?'移除本地持仓记录？这不会发生证券交易。':'从自选移除这只股票及其笔记？'}</p><div class="line">${btn('close','取消')}${btn('confirm','确认移除','danger','',a+'|'+v)}</div></div>`
          );
      case 'confirm': {
        const [key, c] = v.split('|');
        const result = key === 'remove' ? await call('delete', {
          id: c
        }) : key === 'clearPos' ? await call('position', {
          code: c,
          cost: 1,
          qty: 0
        }) : await call('watch', {
          code: c,
          group: ''
        });
        closeModal();
        update(result, '已移除');
        return;
      }
      default: return a.endsWith('16')?lab.action(a,v):a.endsWith('15')?multi.action(a,v):desk.action(a,v);
    }
  }

  RadarUI.events.on('click', async e => {
    const el = e.target.closest('[data-a],[data-code]');
    if (!e.target.closest('#search')) $('popup').innerHTML = '';
    if (e.target === $('overlay')) return closeModal();
    if (!el) return;
    try {
      if (el.dataset.code) {
        $('query').value = '';
        $('query').blur();
        await detail(el.dataset.code,true,el.dataset.style);
      } else {
        if (el.closest('form')) e.preventDefault();
        await handle(el.dataset.a, el.dataset.v, el);
      }
    } catch (err) {
      toast(err.message)
    }
  });
  RadarUI.events.on('submit', async e => {
    e.preventDefault();
    if (!e.target.dataset.form) return;
    const f = e.target,
      op = f.dataset.form,
      params = Object.fromEntries(new FormData(f));
    if (f.hasAttribute('data-inline-home')) return homeCards.save(f,params);
    const selected=f.querySelector('[data-stock-input]')?.dataset.manualCode50;
    if(selected&&selected===params.code)params.manualCode50=selected;
    try {
      if(op==='rule'&&params.id)params.id=Number(params.id);
      if(op==='rule'&&f.hasAttribute('data-idea-price'))params.createOnly=true;
      if(op==='watch18') {
        params.enabled=true;params.closeOnly=f.elements.closeOnly.checked;
        const result=await call(op,params);
        closeModal();setData(result);model.tabs.radar='多策略提醒';navigate('radar');toast('已保存多策略提醒');return;
      }
      if(op==='subscribe') params.closeOnly=f.elements.closeOnly.checked;
      if (op === 'settings') f.querySelectorAll('[type=checkbox]').forEach(i => params[i.name] = i
      .checked);
      if (op === 'study') {
        model.tabs.studyCode = params.code;
        model.tabs.studyStyle = params.style;
        const rows = await call(op, params);
        $('studyResult').innerHTML =
          `<h2>${esc(model.quotes[params.code].name)} · ${params.style} · ≥ ${Number(params.minScore)} 分</h2>` +
          historyTable(rows.reverse(), true);
        return;
      }
      const res = await call(op, params);
      if(op==='rule'&&params.createOnly){
        if(res.mode!==model.data.mode)return;
        if(f.isConnected)closeModal();
        setData(res);shell();toast('已保存股价提醒，可在「监测雷达」管理');return;
      }
      closeModal();
      update(res,params.manualCode50&&!res.quotes.some(q=>q.code===params.code)?'已记录，待补行情':'已保存');
    } catch (err) {
      toast(err.message)
    }
  });
};
