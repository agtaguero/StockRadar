from tests.support.desktop_kit import run

run(
    "facts41",
    r"""
await open('facts41');check(visible().includes('100.0%'),'demo coverage');await shot('coverage');
enter('code','600036');enter('day','2025-12-07');await submit('find');
check(visible().includes('演示旧称')&&visible().includes('未生效'),'timeline');await shot('timeline');
await act('add');enter('kind','industry');enter('value','跟踪行业');enter('published','2025-12-01 10:30');enter('source','测试资料');await shot('edit');
await submit('stage');await submit('confirm');check(visible().includes('确认'),'explicit review');enter('confirm',true);await submit('confirm');
check(visible().includes('当时未入库'),'late');
enter('method','published');await submit('find');check(visible().includes('事后补录'),'reconstruction');await shot('rebuild');
await act('ask');await act('void');check(visible().includes('已撤销'),'void');
await act('list');await act('gap');await act('gap');
await open('replay32');await until(()=>q('select[name=facts]'));
enter('facts','strict');enter('scale','wide');await shot('settings');
await click('[data-r32=run]');await until(()=>visible().includes('关键状态齐全'),'report');await shot('report');
await click('[data-r32=reuse]');await until(()=>q('select[name=scale]'));
check(q('select[name=scale]').value==='wide'&&q('select[name=facts]').value==='strict','saved params');
""",
)
