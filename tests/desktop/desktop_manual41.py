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

// Trading settings are live-only. A guide shortcut must never switch libraries.
const trading='云端 AI 操盘与五日报告', subscription='连接 ChatGPT 订阅';
const modelLink='[data-guidego=model29]', request=RadarUI.call;
const purposes=[], unexpected=[];
function observeHelp(op,args={}){
  if(op==='model29')purposes.push(args.purpose||'ai29');
  // The tour uses only local reads, including the list of accounts on this device.
  if(!['manual41','cloud50','model29'].includes(op)&&!(op==='account662'&&args.action==='state')){
    unexpected.push(op);
    return Promise.reject(Error('unexpected operation during help '+op));
  }
  return request(op,args);
}
RadarUI.call=observeHelp;
await open('manual41',{topic:trading});
await click('#guideBody '+modelLink);
check(!RadarUI.live()&&RadarUI.here()==='manual41'&&q('#toast').innerText.includes('联网行情'),
      'trading settings need live mode');
await open('cloud50');
enter('capital','125000');
press('F1');
await click('.help41 '+modelLink);
check(q('.help41')&&!purposes.length&&!RadarUI.live(),'demo help opened a model');
press('Escape');
check(q('main [name=capital]').value==='125000','demo plan overwritten');
RadarUI.call=request;
RadarUI.navigate('home');
await click('[data-a=mode]');await click('[data-a=switch][data-v=live]');
await until(()=>q('[data-a=lastCloseHelp41]'));await shot('empty');
await click('[data-a=lastCloseHelp41]');await ready('manual41');
check(q('#guideBody h2').innerText.includes('周末'),'last close');

// Both the help dialog and the full manual must select the intended model profile.
RadarUI.call=observeHelp;
const providers='#m29-root [data-m29=provider]';
async function checkSettings(scope){
  await until(()=>q(providers+'[aria-pressed=true]'),'provider list');
  check(q('#m29-root').dataset.purpose===scope&&purposes.at(-1)===scope,'model purpose '+scope);
}
async function modelHelp(title,input){
  const before=purposes.length;
  press('F1',input);
  await until(()=>q('.help41 article h2'));
  check(q('.help41 article h2').innerText===title,'expected model help '+title);
  check(!q('.help41 '+modelLink),'self link would reload model settings');
  press('Escape');
  check(purposes.length===before&&input.isConnected,'model settings reloaded');
}
async function providerHelp(scope){
  const ids=all(providers).map(b=>b.dataset.id);
  check(ids.includes('chatgpt')&&ids.includes('openai')&&ids.includes('ollama')===(scope==='ai29'),
        'unexpected model choices '+scope);
  for(const id of ids){
    await click(providers+'[data-id="'+id+'"]');
    await until(()=>q(providers+'[aria-pressed=true]:not(:disabled)')?.dataset.id===id,'select '+id);
    const plan=id==='chatgpt', input=q(plan?'#m29-network':'#m29-model');
    if(plan)input.open=true;
    else field('#m29-model','draft-'+id);
    const before=purposes.length,editor=q('#m29-key')||input;
    if(id==='openai')field('#m29-key','temporary-editor-text');
    if(!plan)editor.focus();
    RadarUI.render();
    check(input.isConnected&&editor.isConnected&&purposes.length===before,'shell replaced '+id);
    check(q('#m29-root').dataset.purpose===scope,'lost settings context '+scope);
    if(!plan)check(editor===document.activeElement,'lost input focus '+id);
    if(id==='openai')check(editor.value==='temporary-editor-text'&&!q('#m29-root').innerHTML.includes(editor.value),
                           'private draft not confined to editor');
    await modelHelp(plan?subscription:scope==='cloud50'?trading:'本地与云端模型',input);
    check(plan?input.open:input.value==='draft-'+id,'help overwrote unsaved model settings '+id);
  }
}
for(const topic of [trading,'初选范围、复查频率','同方案对照与复用参数']){
  await open('manual41',{topic});
  await click('#guideBody '+modelLink);
  await checkSettings('cloud50');
}
await open('cloud50');
enter('capital','115000');
press('F1');
await click('.help41 '+modelLink);
await checkSettings('cloud50');
check(!q('#m29-enabled').checked,'help enabled a trading model');
await providerHelp('cloud50');
await click(providers+'[data-id="openai"]');
await until(()=>q('#m29-key'));
const departing=q('#m29-key');
field('#m29-key','discard-on-leave');
await click('[data-m29=back]');await ready('cloud50');
check(!departing.isConnected&&!departing.value,'left private draft in detached editor');
check(q('main [name=capital]').value==='115000','trading shortcut lost plan draft');
await open('manual41',{topic:subscription});
await click('#guideBody '+modelLink);
await checkSettings('ai29');
await providerHelp('ai29');
for(const from of ['lab55','arena56']){
  RadarUI.navigate('model29',{from,provider:'chatgpt'});
  await checkSettings('ai29');
  await until(()=>q('#m29-root [data-m29=plan-login]'),'subscription from '+from);
  await modelHelp(subscription,q('#m29-network'));
}
RadarUI.call=request;
check(!unexpected.length,'non-read operations from help '+unexpected);

// A successful library switch retires the detached form, even if no new editor is mounted.
await click(providers+'[data-id="openai"]');
await until(()=>q('#m29-key'));
const switching=q('#m29-key');
field('#m29-key','discard-on-switch');
await click('[data-a=mode]');await click('[data-a=switch][data-v=demo]');
await until(()=>!RadarUI.live()&&!q('#shell[aria-busy]'),'returned to demo');
check(!switching.isConnected&&!switching.value,'retired library kept a private draft');
RadarUI.call=observeHelp;
RadarUI.navigate('model29');
await checkSettings('ai29');
RadarUI.call=request;
check(!unexpected.length,'unexpected operation returning to demo '+unexpected);
await click(providers+'[data-id="openai"]');
await until(()=>q('#m29-key'));
check(!q('#m29-key').value&&!q('#m29-enabled').checked,'draft or opt-in crossed libraries');
""",
    welcome=True,
    prepare=offline_libraries,
)
