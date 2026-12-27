from tests.support.desktop_kit import run

run(
    "rights33",
    r"""
await open('rights33');
check(visible().includes('600036')&&visible().includes('002475'),'demo versions');
await act('show',0);await shot('list');
await act('edit',0);
enter('cash','1.1');enter('source','测试更正');
await submit('save');
check(visible().includes('第 2 版')&&visible().includes('事后补录'),'changed version');
await act('void',0);await act('confirm');
check(visible().includes('已撤销'),'void');
await act('replay');
await ready('replay32');
check(q('[name=rights]').value==='known','known');
await click('[data-r32=run]');
await until(()=>q('#r32Detail'));
check(visible().includes('权益对照')&&visible().includes('150.00'),'dividend');
await shot('report');
await click('[data-r32=reuse]');await ready('replay32');
enter('rights','published');await click('[data-r32=run]');
await until(()=>q('#r32Detail'));
check(visible().includes('事后补录方案')&&visible().includes('120.00'),'late void');
""",
)
