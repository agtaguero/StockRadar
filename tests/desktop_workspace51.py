"""Two-size regression for tasks, pinned navigation, IME and assistant isolation."""

from desktop_kit import QTimer, offline_libraries, run


def configure(win):
    timer = QTimer(win)
    timer.setInterval(90)

    def exercise():
        panel = getattr(win, "assistant51", None)
        if not panel or not panel.isVisible():
            return
        if "独立窗口" not in panel.chat.toPlainText():
            panel.ask.setText("独立窗口，什么是回撤")
            panel.send_question()
        else:
            panel.go_back()
            timer.stop()

    timer.timeout.connect(exercise)
    timer.start()


run(
    "workspace51",
    r"""
const errors=[];
window.addEventListener('error',ev=>errors.push(ev.message));
window.addEventListener('unhandledrejection',ev=>errors.push(String(ev.reason)));
const width=()=>{for(const el of all('header,.s51-pane,.s51-tabs,#s51today,#s51cloud,#s51groups,.s51-actions,#s51guide,#homeHeat471 .tablewrap')){
  if(el.clientWidth)check(el.scrollWidth<=el.clientWidth+2,'width '+el.className+' '+el.id+' '+el.scrollWidth+'/'+el.clientWidth);
}};
const tab=k=>click('[data-w51="tab"][data-id="'+k+'"]');
const saveLayout=async()=>{
  await click('[data-w51=save]');
  // The editor closes only after the asynchronous preferences write succeeds.
  await until(()=>!q('#s51edit'),'layout editor still open after save');
};
const guide=key=>click('[data-g51="'+key+'"]');
const shortcut=()=>document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'i',ctrlKey:true,bubbles:true,cancelable:true}));
await until(()=>q('#s51today'));
await click('[data-a=dismissGuide41]');
await shot('home');width();
check(q('#s51launch').getBoundingClientRect().top>=q('main').getBoundingClientRect().bottom,'launcher covers stock rows');
const watch=q('#s51watch');
watch.focus();field('#s51watch','贵州');
RadarUI.render();
check(document.activeElement===watch&&watch.value==='贵州'&&q('#homeHeat471').innerText.includes('贵州'),'watch focus');
await tab('mine.position');
await tab('activity.ideas');
check(!q('[data-tab51=position]').hidden&&!q('[data-tab51=ideas]').hidden,'tabs');
await shot('tabs');
await click('[data-w51=custom]');
await click('[data-w51=preset][data-id=trade]');
await click('[data-w51=down][data-id=today]');
await click('[data-check51=indices]');
await shot('custom');
await saveLayout();
check(q('#s51indices').hidden&&q('[data-slot=mine]').style.gridRowStart==='2','hide and reorder');
await click('[data-w51=directory]');await shot('directory');width();
const items=Workspace51.groups.flatMap(g=>g.a.map(a=>a[1])).join(' ').split(' ');
const placed=Object.values(Workspace51.context).flatMap(c=>c.keys);
const titles=RadarUI.pages();
check(Workspace51.groups.length===6&&all('#s51groups button').length===12,'six by two tasks');
check(new Set([...items,...placed]).size===items.length+placed.length&&items.length>=34&&placed.length>=15,'no duplicated legacy tools');
for(const k of [...items,...placed])check(titles[k]&&Workspace51.match(titles[k])[0]===k,'missing destination '+k);
for(const [phrase,goal] of [['股价到 18 元提醒我','radar'],['交割单账本','account37'],['盲盘训练','replay23']]){
 field('#s51search',phrase);
 check(q('#s51matches button')?.dataset.v===goal,'search '+phrase);
 RadarUI.render();check(q('#s51search').value===phrase,'search preserved');
}
field('#s51search','');
await click('[data-w51=group][data-id="0.0"]');
check(all('.s51-list button').length===4,'related options');RadarUI.closeModal();
await click('#nav [data-a=home]');check(q('#s51indices').hidden,'layout across pages');
await click('[data-w51=custom]');await click('[data-w51=reset]');await saveLayout();
check(!q('#s51indices').hidden,'reset layout');
await click('[data-w51=explain]');
check(q('#s51chat').innerText.includes('本机 · 提醒记录'),'evidence');width();
const input=q('#s51ask');
field('#s51ask','什么是回撤？');
input.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,isComposing:true}));
check(input.value&&all('.s51-q').length===1,'preedit held');
await guide('ask');
check(q('#s51chat').innerText.includes('25%'),'glossary');
await guide('pin');
await open('profile50',{code:'600519'});
check(q('#s51scope').innerText.includes('固定')&&!q('#s51scope').innerText.includes('600519'),'pinned');
await guide('pin');
check(q('#s51scope').innerText.includes('600519'),'current stock follows');
field('#s51ask','这只股票的报价如何？');await guide('ask');
check(q('#s51chat').innerText.includes('600519'),'stock evidence');
await shot('floating');
await guide('pop');
await until(()=>!q('#s51guide').hidden&&q('#s51chat').innerText.includes('独立窗口'),'native answer');
field('#s51ask','涨幅大于3%');await guide('ask');await guide('draft');
await until(()=>RadarUI.here()==='language29');
await until(()=>q('main textarea')?.value==='涨幅大于3%','conditions preserved');
shortcut();await guide('hide');check(q('#s51launch').hidden,'hidden');
shortcut();check(!q('#s51guide').hidden,'hotkey restores');
RadarUI.navigate('replay23');await delay(300);
check(!q('#s51chat').innerText.includes('600519')&&q('[data-g51=cloud]').hidden,'no future stock');
field('#s51ask','600519 股价');await guide('ask');
check(q('#s51chat').innerText.includes('不读取外部'),'blind');
RadarUI.navigate('home');await guide('min');
await click('[data-a=mode]');await click('[data-a=switch][data-v=live]');
await until(()=>RadarUI.live()&&!q('#shell').inert);
check(!q('#s51launch').hidden&&!q('#s51ask').value&&!q('.s51-q'),'isolated');
check(!errors.length,errors.join(' | '));
""",
    prepare=offline_libraries,
    configure=configure,
    timeout=100000,
)
