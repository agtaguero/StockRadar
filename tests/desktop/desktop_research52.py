"""Historical inspection, coverage, pagination and separation of modes."""

from tests.support.desktop_kit import offline_libraries, run

run(
    "research52",
    r"""
await open('coverage52');await shot('overview');
enter('warmup',10);await submit('check');
await until(()=>visible().includes('末日可用'),'coverage');
check(visible().includes('示例数据')&&visible().includes('当时可见'),'vintage');
await shot('coverage');
await act('page52',1);check(visible().includes('2 / 3'),'paged list');
enter('term','600519');await submit('search52');check(visible().includes('1 条'),'filter');
await click('[data-do=inspect]');check(q('#overlay').innerText.includes('不复权日线'),'version');RadarUI.closeModal();
enter('code','600519');enter('basis','latest');await submit('check');
await until(()=>visible().includes('区间明细')&&visible().includes('幸存者偏差'),'reconstruction');
check(all('main [data-do=inspect]').length===5,'daily evidence');
await shot('rebuild');
RadarUI.navigate('replay32');await until(()=>q('[name=scale]'));
field('[name=scale]','batch');check(visible().includes('12,000'),'size');
await click('[data-r32=run]');
await until(()=>q('[data-r32="panel"]'),'batch result');await shot('archive');
RadarUI.navigate('home');
await click('[data-a=mode]');await click('[data-a=switch][data-v=live]');
await until(()=>RadarUI.live()&&!q('#shell').inert);
await open('coverage52');check(!visible().includes('区间明细'),'isolated');
await act('supplement','next');check(visible().includes('200 只')&&!RadarUI.state().jobs.includes('studyBars50'),'explicit');
await act('supplement','');await shot('empty');
await submit('check');await until(()=>visible().includes('成员档案'),'missing');
check(!visible().includes('示例数据'),'no backfill');
enter('pool','market');await submit('check');
await until(()=>visible().includes('个交易日无成员档案'),'missing market archive');
""",
    prepare=offline_libraries,
)
