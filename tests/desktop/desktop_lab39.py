from tests.support.desktop_kit import run

run(
    "lab39",
    r"""
await open('lab39');
await shot('setup');
enter('period','15');await act('inspect');
await until(()=>visible().includes('原始分钟'));
check(visible().includes('缺 0 分钟'),'coverage');await shot('coverage');
enter('period','5');await submit('run');
await until(()=>visible().includes('日末权益'));
await shot('report');
await act('section','signals');await act('signal',1);
check(visible().includes('的委托'),'joined');
await act('clear');await shot('orders');
await act('section','params');check(visible().includes('SHA-256'),'evidence');
await act('reuse');
enter('period','1');enter('rule','volume');
await submit('run');await until(()=>visible().includes('日末权益'));
await act('tabs','history');await act('report',1);
check(visible().includes('早盘突破')&&visible().includes('5 分钟'),'frozen report');
await act('reuse');enter('participation','90');await submit('run');
check(q('.sr-alert').innerText.includes('30'),'limit');
""",
)
