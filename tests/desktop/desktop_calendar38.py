from tests.support.desktop_kit import run

run(
    "calendar38",
    r"""
await open('calendar38');
check(q('[data-do=sync]').disabled,'no external sample');
await act('example');
check(visible().includes('减持计划')&&visible().includes('限售股份'),'agenda');
await shot('agenda');
await act('tab','month');await shot('month');
await act('day','2025-12-19');
check(visible().includes('600036'),'event date');
await click('main [data-do=open]');await act('review');
check(visible().includes('仅有标题'),'limited title');
enter('event','2025-12-22');enter('note','核对合成材料');
await submit('date');
await click('main [data-do=open]');await shot('detail');
await act('close');
await act('tab','add');
enter('code','600036');enter('title','【虚构】公司股份质押');enter('source','合成报表');
enter('disclosed','2025-12-17');
await submit('save');enter('type','unknown');await submit('filter');
check(visible().includes('公司股份质押')&&!visible().includes('限售股份'),'unknown date');
await click('main [data-do=read]');
await act('tab','sync');await shot('settings');
await open('cockpit35');check(visible().includes('7 日内'),'cockpit');
""",
)
