from tests.support.desktop_kit import offline_libraries, run

run(
    "manual41",
    r"""
const press=(key,el=document.body)=>el.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
await until(()=>q('.welcome41'));
await shot('welcome');
await click('[data-a=startGuide41]');await ready('manual41');
check(all('#guideToc button').length>=43,'chapters');check(q('#guideBody').innerText.includes('第一次打开'),'first');
await shot('cover');
const find=text=>{q('#guideSearch').focus();field('#guideSearch',text)};
find('Errno 2');
check(q('#guideBody mark')?.innerText==='Errno 2'&&document.activeElement===q('#guideSearch'),'match');
await shot('search');
find('<img src=fake>');check(!q('#guideBody img')&&visible().includes('换个关键'),'escape');
await click('#guideBody [data-clear41]');check(!q('#guideSearch').value,'clear');
find('迁移包');press('Enter',q('#guideSearch'));check(q('#guideBody mark'),'enter');
await click('[data-clear41]');
const routes=new Set();
for(const b of all('#guideToc button')){
 b.click();const section=q('#guideBody');
 check(section.querySelector('h2').innerText===b.innerText,'heading '+b.innerText);
 check(section.scrollWidth<=section.clientWidth+1,'prose overflow '+b.innerText);
 for(const el of all('#guideBody [data-guidego]'))routes.add(el.dataset.guidego);
 if(section.querySelector('pre'))await shot('data');
}
check(Object.keys(RadarUI.pages()).every(k=>k==='manual41'||routes.has(k)),'all routes');
await shot('faq');
await click('#guideBody .guide-turn button');check(q('#guideBody h2').innerText.includes('版本更新'),'previous');
await click('[data-guidego="settings"]');await until(()=>RadarUI.here()==='settings');
for(const [key,title] of [['settings','日常与偏好设置'],['quality30','数据状态和覆盖日历'],
    ['schedule31','自动更新与后台记录'],['collector41','自动更新与后台记录'],['vault41','密码、锁定与加密'],['tools','本机备份和恢复']]){
  RadarUI.navigate(key);await delay(150);press('F1');await until(()=>q('.help41'));
  check(q('.help41 article h2').innerText.includes(title),'context help '+key);
  press('Escape');check(!q('.help41'),'return from help '+key);
}
await open('cockpit35',{tab:'after'});field('#tomorrow35','保留草稿');
press('F1',q('#tomorrow35'));await until(()=>q('.help41'));
check(q('.help41 article h2').innerText.includes('交易驾驶舱'),'context title');
await shot('help');press('Escape');check(!q('.help41')&&q('#tomorrow35').value==='保留草稿','preserve');
press('F1');await until(()=>q('.help41'));await click('[data-guidefull]');await ready('manual41');
check(q('#guideBody h2').innerText.includes('交易驾驶舱'),'full article');
await click('#nav [data-v=home]');await click('[data-a=dismissGuide41]');await until(()=>!q('.welcome41'));
await click('#local [data-v=manual41]');await ready('manual41');
await click('#nav [data-v=home]');check(!q('.welcome41'),'dismissal');
await click('[data-a=mode]');await click('[data-a=switch][data-v=live]');
await until(()=>q('[data-a=lastCloseHelp41]'));await shot('empty');
await click('[data-a=lastCloseHelp41]');await ready('manual41');
check(q('#guideBody h2').innerText.includes('周末'),'last close');
""",
    welcome=True,
    prepare=offline_libraries,
)
