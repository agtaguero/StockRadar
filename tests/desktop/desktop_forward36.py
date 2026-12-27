from tests.support.desktop_kit import run

run(
    "forward36",
    r"""
await open('forward36');
await until(()=>visible().includes('正收益占比'));
check(visible().includes('1 日估值')&&visible().includes('20 日'),'horizons');await shot('summary');
await act('tab','groups');await shot('groups');
await act('group',0);await click('main [data-do=detail]');await shot('evidence');
check(visible().includes('原始条件'),'detail');
await act('back');await act('all');
await act('tab','days');check(visible().includes('2025-12-17'),'publications');
enter('h','1');enter('until','2025-12-12');await submit('run');
await until(()=>visible().includes('平均估值变化'));check(visible().includes('截至 2025-12-12'),'cutoff');
await act('tab','rows');await shot('rows');
""",
)
