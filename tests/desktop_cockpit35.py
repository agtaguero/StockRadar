from desktop_kit import run

run(
    "cockpit35",
    r"""
await open('cockpit35',{tab:'before'});
check(visible().includes('短线候选')&&visible().includes('波段候选'),'candidates');
await shot('before');
await act('tab','during');await shot('during');
await act('tab','after');
enter('body','明日观察 <样例>');
await submit('memo');
await act('home');
check(visible().includes('恢复总览首页'),'home');
document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'k',ctrlKey:true,bubbles:true}));
await until(()=>q('#find35'));
field('#find35','分红');await click('[data-pin35=rights33]');
await until(()=>q('[data-pin35=rights33].chosen'));await shot('finder');
q('#find35').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
await ready('rights33');
await open('cockpit35');
check(q('#tomorrow35').value==='明日观察 <样例>','note kept');
check(visible().includes('分红与送转'),'pinned');
await shot('after');
await click('main [data-a=inbox]');await until(()=>RadarUI.here()==='radar');
await click('#local [data-a=finder35]');await until(()=>q('#find35'));
await click('[data-find35=cockpit35]');await ready('cockpit35');
await act('home');
check(RadarUI.state().preferences35.home==='home','restore');
""",
)
