from tests.support.desktop_kit import run

run(
    "profile40",
    r"""
await open('profile40');check(visible().includes('尚无买入'),'empty');
await act('go');await until(()=>q('[data-do=sample]'));
await act('sample');enter('confirm',true);await submit('confirm');
await click('main [data-do=go][data-value*=profile40]');
await until(()=>visible().includes('优先复查'));
check(visible().includes('591.42')&&visible().includes('样本较少'),'totals');await shot('review');
check(visible().includes('含持仓中 1 轮')&&visible().includes('其中偏离 2 轮'),'scope');
await act('flag','drift');check(visible().includes('清除筛选'),'filtered');
await act('round');check(visible().includes('交割单依据'),'actions');
await act('back');await act('tab','group');
for(const k of ['length','regime','industry','strategy']){await act('dim',k);check(visible().includes('平均收益率'),k)}
await act('group',0);await act('tab','pairs');await shot('pairs');
await act('round',1);check(visible().includes('演示-')&&visible().includes('退出价格'),'scenario');
await shot('detail');await act('back');await act('tab','rounds');await act('round',0);
check(visible().includes('尚未清仓'),'unrealized');
""",
)
