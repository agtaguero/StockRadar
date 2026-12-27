"""Check the offline protocol demo, per-call evidence, history and model boundary."""

from tests.support.desktop_kit import offline_libraries, run

run(
    "lab55",
    r"""
await open('lab55');await shot('entry');
await act('kind55','cloud');
check(visible().includes('示例库只支持')&&!q('input[type=password]'),'cloud off');
await act('kind55','sample');await submit('prepare55');
await until(()=>q('[data-submit=start55]'),'sample preview');
check(visible().includes('留在这台电脑')&&visible().includes('第一个完整'),'privacy');
await shot('preview');
await submit('start55');
await until(()=>q('[data-do=audit55]'),'offline ledger');
await shot('ledger');await act('audit55',0);check(visible().includes('临时编号')||visible().includes('编号对照'),'local mapping');
await shot('audit');
await act('audit55',1);check(visible().includes('请求 #2'),'next');
await act('new55');await act('kind55','fixed');await submit('prepare55');await until(()=>visible().includes('核对本机规则'),'fixed preview');
check(!visible().includes('调用上限'),'offline');await submit('start55');await until(()=>q('[data-do=new55]'),'fixed done');
await act('p55','history');check(visible().includes('离线演练')&&visible().includes('本机回放'),'separate modes');
await shot('history');await act('report55',1);await act('ledgerTab','curve');await shot('curve');
RadarUI.navigate('home');await click('[data-a=mode]');await click('[data-a=switch][data-v=live]');
await until(()=>RadarUI.live()&&!q('#shell').inert);
await open('lab55');await act('kind55','cloud');await shot('cloud');
check(q('input[type=password]')&&q('[data-submit=prepare55] button[type=submit]').disabled,'consent');
enter('key','fake-unit-test-55');enter('consent',true);await submit('profile55');
check(visible().includes('已配置')&&!q('input[type=password]').value&&!visible().includes('fake-unit'),'session cleared');
await act('forget55');check(!visible().includes('已配置'),'revoked');
await act('p55','history');check(visible().includes('尚未运行实验'),'isolated');
""",
    prepare=offline_libraries,
)
