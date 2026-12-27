"""Real WebEngine edits in a large temporary demo library. No network or real positions."""

from PySide6.QtGui import QInputMethodEvent

from tests.support.desktop_kit import QApplication, QTimer, offline_libraries, run


def configure(win):
    bridge = win.bridge
    snapshot = bridge.core.state
    page = win.view.page()
    # Only the UI sees synthetic symbols. Submit tests use real demo codes.
    extra = [
        dict(
            code=str(603700 + i),
            name="同名样本" if i < 2 else f"测试股份{i}",
            initials="CSGF",
            price=10,
            prev=10,
            amount=0,
            volume=0,
            time="",
        )
        for i in range(5900)
    ]

    def market(*args, **kwargs):
        data = snapshot(*args, **kwargs)
        if data["mode"] == "demo":
            data["quotes"] = [*data["quotes"], *extra]
        return data

    bridge.core.state = market
    timer = QTimer(win)
    timer.setInterval(95)

    def process(action):
        if not action or not timer.isActive():
            return
        if action in ("preedit", "commit"):
            target = QApplication.focusObject()
            if target is None or not win.view.hasFocus():
                # The test window can briefly have no input target on startup or
                # after another desktop takes focus. Retry the same request on
                # the next poll. Never acknowledge it without a real Qt event.
                if win.isVisible():
                    win.activateWindow()
                    win.view.setFocus()
                page.runJavaScript("window.probeBusy471=false")
                return
            event = QInputMethodEvent("guizhou", []) if action == "preedit" else QInputMethodEvent()
            if action == "commit":
                event.setCommitString("贵州")
            QApplication.sendEvent(target, event)
        elif action == "stop":
            timer.stop()
        else:
            if action == "delist":
                extra.pop()
            data = bridge.snapshot()
            if action == "empty":
                data.update(positions=[], alerts=[])
            if action == "history":
                data["alerts"] += [
                    dict(code="600519", time="2026-12-14 14:10:05", message=f"筛选样本第{i}条")
                    for i in range(7)
                ]
            if action == "changed":
                for p in data["positions"]:
                    if p["code"] == "000001":
                        p["qty"] = 900
            if action == "unquoted":
                data["positions"].append(dict(code="603999", cost=12, qty=200))
                data["quotes"] = [q for q in data["quotes"] if q["code"] != "603999"]
            bridge.send(state=dict(data, probe471=action))
        page.runJavaScript("window.probe471='';window.probeBusy471=false")

    # A software renderer can queue multiple timer polls before a large
    # snapshot reaches the page. Claim the request atomically in the renderer.
    take = """(()=>{
      if(!window.probe471 || window.probeBusy471)return '';
      window.probeBusy471=true;
      return window.probe471;
    })()"""
    timer.timeout.connect(lambda: page.runJavaScript(take, process))
    timer.start()
    win.activateWindow()
    win.view.setFocus()


SCRIPT = r"""
const errors=[];
window.addEventListener('error',ev=>errors.push(ev.message));
window.addEventListener('unhandledrejection',ev=>errors.push(String(ev.reason)));
const probe=async name=>{
  window.probe471=name;
  await until(()=>!window.probe471,name+' acknowledgement');
  if(!['preedit','commit','stop'].includes(name))await until(()=>RadarUI.state().probe471===name,name+' snapshot');
};
const row=()=>q('.stock-menu [role=option]');
const edit=(el,value,ime=false)=>{
  el.value=value;
  el.dispatchEvent(new InputEvent('input',{bubbles:true,isComposing:ime}));
};
const key=(el,key,extra={})=>el.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,cancelable:true,key,...extra}));
const compose=(el,phase,data='')=>el.dispatchEvent(new CompositionEvent('composition'+phase,{bubbles:true,data}));
const save=async()=>{await click('#overlay form .primary');await until(()=>!q('#overlay form'),'save '+q('#toast').textContent)};
const add=async (op)=>{
  await click('main [data-a="'+op+'"][data-v=""]');
  const el=q('#overlay [role=combobox]');
  check(el && el.tagName==='INPUT','can type in '+op);
  if(['watch','position','rule'].includes(op))check(document.activeElement===el,'focus '+op);
  el.focus();el.click();
  return el;
};
const assertList=()=>{
  const menu=q('.stock-menu'),box=menu?.getBoundingClientRect();
  check(menu&&box.width>0&&box.height>0&&box.left>=0&&box.top>=0&&box.right<=innerWidth&&box.bottom<=innerHeight,'menu fit');
  check(all('.stock-menu [role=option]').length<=12&&all('#overlay option').length<40,'bounded options');
  check(document.elementFromPoint(box.left+24,box.top+18)?.closest('[role=option]'),'menu above overlay');
};
const top=q('#query');
top.focus();
let commits=0;
top.addEventListener('input',()=>++commits);
await probe('preedit');
await until(()=>top.value==='guizhou','Qt preedit '+top.value);
check(!commits,'preedit triggered search');
await probe('commit');
await until(()=>top.value==='贵州'&&q('#popup [data-code="600519"]'),'Qt IME commit '+top.value);
check(commits===1,'one committed input '+commits);
key(top,'Escape',{keyCode:229});
check(document.activeElement===top && q('#popup button'),'Qt process key');
key(top,'Escape');
check(!q('#popup button'),'normal Escape');
top.focus();edit(top,'６００５１９');
check(q('#popup [data-code="600519"]'),'full-width digits in search');
key(top,'Escape');
await probe('empty');
check(q('#home-position-search') && q('#home-rule-search'),'empty cards ready for input');
let input=await add('position'), form=input.form;
check(!input.value,'add needs explicit selection');
assertList();
q('.stock-menu [data-step="1"]').click();
check(row().getAttribute('aria-posinset')==='13','next page');
key(input,'ArrowDown');key(input,'ArrowUp');
check(row().getAttribute('aria-posinset')==='1','previous page');
edit(input,'同名样本');
check(all('.stock-menu [role=option]').length===2,'homonyms');
key(input,'ArrowDown');key(input,'ArrowDown');key(input,'Enter');
check(input.value==='603701'&&form.elements.cost.value==='10','selected the right code');
edit(input,'GzMt');
check(row().innerText.includes('贵州茅台'),'initials');key(input,'Enter');
check(input.value==='600519'&&form.elements.qty.value==='100','position selected');
form.elements.cost.value='90.01';form.elements.qty.value='800';
edit(input,'招商');
check(!form.elements.cost.value&&!form.elements.qty.value,'stale position');
edit(input,'600519');
check(form.elements.cost.value==='90.01'&&form.elements.qty.value==='800','same stock draft');
edit(input,'无此股票');form.requestSubmit();await delay(80);
check(!form.checkValidity()&&input.isConnected,'unmatched value saved');
const oldMain=q('main').firstChild;
compose(input,'start');edit(input,'pingan',true);
key(input,'Escape',{isComposing:true});key(input,'Enter',{keyCode:229});key(input,' ',{isComposing:true});
check(!row()&&document.activeElement===input,'candidate selection or modal closed');
await probe('tick');
check(document.activeElement===input&&input.value==='pingan'&&q('main').firstChild===oldMain,'refresh interrupted edit');
edit(input,'平安银行',true);compose(input,'end','平安银行');
await until(()=>row()?.innerText.includes('000001'),'compositionend');
assertList();
await shotInput('candidates');
key(input,'Enter');
check(input.value==='000001'&&form.elements.cost.valueAsNumber>0&&input.isConnected,'Enter must only choose');
form.elements.cost.value='10.31';form.elements.qty.value='200';
await save();
check(RadarUI.state().positions.some(p=>p.code==='000001'&&p.cost===10.31&&p.qty===200),'position not saved');
input=await add('rule');form=input.form;
edit(input,'６００５１９');
check(input.value==='600519'&&form.elements.value.valueAsNumber>0,'exact code and price');
check(!key(input,'Enter')&&input.isConnected&&input.value==='600519','Enter must not submit a typed code');
field('form[data-form=rule] [name=kind]','gain');
check(form.elements.value.value==='3','percentage');
edit(input,'300750');form.elements.value.value='4.5';await save();
check(RadarUI.state().rules.some(r=>r.code==='300750'&&r.kind==='gain'&&r.value===4.5),'rule not saved');
input=await add('position');
edit(input,'609599');
check(input.validity.valid,'last stock');
await probe('delist');input.form.requestSubmit();await delay(100);
check(input.isConnected&&!input.validity.valid,'removed stock cannot be saved');
edit(input,'平安');key(input,'Escape');
check(!row()&&input.isConnected,'Esc list only');key(input,'Escape');await delay(70);
check(!input.isConnected&&!q('.stock-menu'),'Esc modal');
RadarUI.navigate('star');input=await add('watch');
edit(input,'600036');
check(input.form.elements.group.value==='重点关注','existing watch group');
edit(input,'000001');
const note=input.form.elements.note;
note.focus();compose(note,'start');
edit(note,'zhongwen',true);key(note,'Escape');key(note,'Enter',{keyCode:229});
check(note.isConnected && document.activeElement===note,'note preedit');
edit(note,'中文自选备注',true);compose(note,'end','中文自选备注');await delay(20);
await save();
check(RadarUI.state().watch.some(w=>w.code==='000001'&&w.note==='中文自选备注'),'Chinese note not saved');
const notesFilter=q('#termPersonal50');notesFilter.focus();
compose(notesFilter,'start');edit(notesFilter,'zhong',true);await probe('watch-tick');
check(notesFilter===document.activeElement&&notesFilter.value==='zhong','interrupted watch composition');
edit(notesFilter,'中文自选',true);compose(notesFilter,'end','中文自选');
await until(()=>all('#personalRows50 tbody tr').length===1,'filter by notes');
check(q('#personalRows50 [data-code="000001"]'),'right match');
await shot('watch-search');
RadarUI.navigate('radar');
for (const [tab,op] of [['策略提醒','follow'],['多策略提醒','subscribe18']]){
  await click('main [data-v="radar|'+tab+'"]');
  input=await add(op);edit(input,'招商');row().click();
  check(input.form.elements.code.value==='600036',op);
  RadarUI.closeModal();
}
RadarUI.navigate('study');
input=q('[data-form=study] [name=code]');input.focus();edit(input,'贵州');row().click();
check(input.value==='600519','study');
await click('[data-form=study] .primary');
await until(()=>q('#studyResult h2')?.innerText.includes('贵州'),'study loaded');
RadarUI.navigate('alerts26');
await until(()=>q('#n26Code'),'alerts26');
input=q('#n26Code');input.focus();edit(input,'PAYH');row().click();
check(input.value==='000001','custom alert');
input.focus();edit(input,'测试股份5899');check(!row(),'custom alert stock exclusions');
field('#n26Rule','0');
input=q('#n26Code');input.form.requestSubmit();await delay(80);
check(input.value==='测试股份5899'&&!input.validity.valid,'changing strategy must not restore an earlier symbol');
RadarUI.navigate('manual41');
await until(()=>q('#guideSearch')&&!q('.stock-menu'),'manual');
const guide=q('#guideSearch');guide.focus();compose(guide,'start');edit(guide,'chicang',true);
key(guide,'F1',{isComposing:true});
edit(guide,'持仓',true);compose(guide,'end','持仓');await delay(90);
check(!q('#overlay .modal')&&guide===document.activeElement&&visible().includes('持仓'),'manual IME');
RadarUI.openFinder35();
const finder=q('#find35');compose(finder,'start');edit(finder,'chicang',true);key(finder,'Enter',{keyCode:229});
check(finder.isConnected,'finder committed early');
edit(finder,'持仓',true);compose(finder,'end','持仓');await until(()=>q('[data-find35=wallet]'));
key(finder,'Enter');
await until(()=>RadarUI.here()==='wallet','finder');
const filter=q('#termPersonal50');filter.focus();const total=q('#personalRows50 .stats').innerText;
edit(filter,'６００５１９');await probe('wallet-tick');
check(filter===document.activeElement&&q('#personalRows50 .stats').innerText===total,'stable portfolio totals');
check(all('#personalRows50 tbody tr').length===1&&q('#personalRows50 [data-code="600519"]'),'filter holdings');
edit(filter,'');field('#sortPersonal50','down');await click('#personalRows50 [data-a=hide]');
check(q('#personalRows50 .stats').innerText.includes('••••')&&!q('.personal-label50'),'private totals');
await probe('unquoted');check(visible().includes('待补行情')&&q('main [data-a=clearPos]'),'missing position');
await shot('hidden-account');
await click('#personalRows50 [data-a=hide]');await probe('wallet-restored');await shot('wallet');
RadarUI.navigate('home');
const search=op=>q('#home-'+op+'-search');
const ruleCard=q('[data-home-card=rule]'), posCard=q('[data-home-card=position]');
const monitor=search('rule'), account=search('position');
monitor.focus();
await probe('preedit');
await until(()=>monitor.value==='guizhou','card preedit');
await probe('card-tick');
check(search('rule')===monitor&&document.activeElement===monitor&&monitor.value==='guizhou','preedit lost on tick');
check(!ruleCard.querySelector('[role=option]'),'uncommitted syllables filtered results');
await probe('commit');
await until(()=>ruleCard.querySelector('[data-choose-home="600519"]'),'Qt commit on card');
check(monitor.value==='贵州','Chinese card input');
edit(monitor,'筛选样本');
await probe('history');
check(ruleCard.querySelectorAll('.alert').length===5&&ruleCard.innerText.includes('7 条匹配动态'),'filter entire alert history');
ruleCard.querySelector('[data-home-step="1"]').click();
check(ruleCard.querySelectorAll('.alert').length===2&&ruleCard.innerText.includes('第6条'),'matching page');
edit(monitor,'股价');
check(ruleCard.querySelector('.alert')?.innerText.includes('股价'),'message search');
await click('[data-w51=tab][data-id="mine.position"]');
edit(account,'PAYH');
check(posCard.innerText.includes('1 只匹配持仓')&&posCard.innerText.includes('匹配持仓市值'),'filter holdings');
check(monitor.value==='股价','independent filters');
posCard.querySelector('[data-a="hide"]').click();
await until(()=>posCard.innerText.includes('••••'),'privacy after filter');
check(!posCard.querySelector('.balance .up,.balance .dn'),'amount leak');
posCard.querySelector('[data-a="hide"]').click();
account.focus();edit(account,'平安');key(account,'Enter');
check(!posCard.querySelector('form'),'ambiguous match must require confirmation');
key(account,'ArrowDown');key(account,'Enter');
const cardForm=card=>card.querySelector('form[data-inline-home]');
let inline=cardForm(posCard);
check(inline?.elements.code.value==='000001'&&inline.elements.cost.value==='10.31','prefilled holding');
inline.elements.cost.value='12.55';inline.elements.qty.value='500';
key(inline.elements.qty,'Enter');
await probe('position-tick');
check(cardForm(posCard)===inline&&inline.elements.qty.value==='500','preserve edited quantity');
check(RadarUI.state().positions.find(p=>p.code==='000001').qty===200,'typed edit must not save');
await probe('changed');
inline.querySelector('.primary').click();await delay(100);
check(cardForm(posCard)===inline&&q('#toast').innerText.includes('已更新'),'block conflicting edit');
key(inline.elements.qty,'Escape');
check(!cardForm(posCard)&&document.activeElement===account&&account.value==='平安','cancel keeps query');
await probe('restore');
edit(account,'０００００１');
posCard.querySelector('[data-choose-home="000001"]').click();inline=cardForm(posCard);
inline.elements.cost.value='12.55';inline.elements.qty.value='500';
edit(monitor,'600519');
ruleCard.querySelector('[data-choose-home="600519"]').click();
const ruleEntry=cardForm(ruleCard);
field('[data-home-card=rule] [name=kind]','loss');
check(ruleEntry.elements.value.value==='3','inline rule units');
ruleEntry.elements.value.value='6.5';
inline.querySelector('.primary').click();
await until(()=>!cardForm(posCard)&&RadarUI.state().positions.some(p=>p.code==='000001'&&p.qty===500&&p.cost===12.55),'inline save holding');
check(!account.value && ruleEntry.isConnected && ruleEntry.elements.value.value==='6.5','independent drafts');
ruleEntry.querySelector('.primary').click();
await until(()=>!cardForm(ruleCard)&&RadarUI.state().rules.some(r=>r.code==='600519'&&r.kind==='loss'&&r.value===6.5),'inline save rule');
monitor.focus();edit(monitor,'测试股份5898');
check(ruleCard.querySelector('[data-choose-home="609598"]'),'large list last security');
key(monitor,'Enter');await probe('delist');
cardForm(ruleCard).querySelector('.primary').click();await delay(70);
check(q('#toast').textContent.includes('当前行情')&&cardForm(ruleCard),'removed stock not submitted');
ruleCard.querySelector('[data-cancel-home]').click();
edit(monitor,'没有匹配的股票');
check(ruleCard.innerText.includes('0 条匹配动态')&&!ruleCard.querySelector('[role=option]'),'no match');
key(monitor,'Escape');check(!monitor.value&&ruleCard.querySelector('.alert'),'restore alerts');
edit(account,'平安');posCard.querySelector('[data-clear-home]').click();
check(!account.value&&!posCard.innerText.includes('匹配持仓市值'),'restore total');
const beforeMissing=posCard.querySelector('.balance .value').innerText;
await probe('unquoted');
check(posCard.innerText.includes('另有 1 只待补行情')&&posCard.querySelector('.balance .value').innerText===beforeMissing,
  'exclude only the unquoted holding and label the subtotal');
edit(monitor,'筛选');RadarUI.navigate('wallet');RadarUI.navigate('home');
check(!search('rule').value&&!search('position').value,'discard local queries after navigation');
edit(search('rule'),'平安银行');
q('[data-home-card=rule] [data-choose-home]').click();
await click('[data-a=mode]');await click('[data-a=switch][data-v=live]');
await until(()=>RadarUI.live() && !q('#shell').inert && search('rule'),'live cards');
check(!search('rule').value&&!q('form[data-inline-home]')&&!q('[data-choose-home]'),'no carry-over into live');
edit(search('position'),'６００５１９');
check(q('[data-home-card=position] [data-a=load][data-v="600519"]')&&!RadarUI.state().jobs.length,'unloaded stock requires explicit lookup');
edit(search('position'),'999999');
check(!q('[data-home-card=position] [data-a=load]'),'exclude unsupported market');
await click('[data-a=mode]');await click('[data-a=switch][data-v=demo]');
await until(()=>!RadarUI.live()&&!q('#shell').inert&&search('position'),'back to demo');
check(!search('position').value&&!q('form[data-inline-home]'),'clear state across modes');
check(errors.length===0,errors.join(' / '));
await probe('stop');
async function shotInput(name){
  await delay(350);window.capture=name;await until(()=>!window.capture);
}
"""

if __name__ == "__main__":
    run("input471", SCRIPT, prepare=offline_libraries, configure=configure, timeout=100000)
