"""Same-window comparison, all accounts, grouped runs and separate profile slots."""

from tests.support.desktop_kit import run

run(
    "arena56",
    r"""
await open('arena56');await shot('entry');
enter('rounds','2');enter('sample',true);enter('slippageBps',9);await submit('prepare56');
await until(()=>q('[data-submit=start56]'),'preview');
check(visible().includes('共同数据摘要')&&visible().includes('不联网')&&visible().includes('滑点 9 基点'),'preview labels');
await shot('preview');await submit('start56');
await until(()=>visible().includes('可比 2 / 2 轮'),'paired results');
check(visible().includes('同池等权')&&visible().includes('轮间波动'),'results');
await shot('results');await act('round56','1');
await act('p56','history');check(visible().includes('历次对照'),'history');await act('report56',1);
await act('p56','models');await act('slot55','B');check(visible().includes('历史模型 · B'),'other slot');
await act('p56','setup');enter('base','built-trend');await submit('prepare56');
check(visible().includes('重复参试'),'reject duplicate');await act('dismiss');
await act('p56','history');await act('report56',1);await click('#arena56View [data-do=go][data-value*="id"]');
await ready('lab55');await until(()=>visible().includes('期末虚拟资产'),'drilldown');
await shot('account');
""",
)
