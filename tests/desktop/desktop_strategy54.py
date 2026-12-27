"""Round trip from plain language to immutable version, screen and ledger."""

from tests.support.desktop_kit import run

run(
    "strategy54",
    r"""
await open('strategy54');await shot('start');
await click('[data-fold62=weights54] summary');
enter('name','稳健与强势');enter('factors.0.weight',19);
await act('check54');check(visible().includes('之和'),'weight check');await act('dismiss');
enter('factors.0.weight',20);
q('[data-s54=custom]').open=true;await act('add54','custom');
enter('custom.0.expr','ret20 - ret5 if roe > 0 else 0');
enter('factors.2.key','user1');
await act('check54');check(visible().includes('规则检查通过'),'expression');
await act('save54');check(visible().includes('已保存 · v1'),'first version');
await shot('version');
await open('language29');
field('#l29Text','涨幅大于0%，主力净流入大于0元，ROE大于0%，跌破10日均线卖出，止损6%');
await click('[data-l29=strategy54]');await ready('strategy54');
check(visible().includes('穿越 10 日均线')&&visible().includes('主力净流入'),'preserved conditions');
await shot('mapped');
await act('save54');check(visible().includes('请先应用'),'cannot ignore language');await act('dismiss');
await act('apply54');check(q('[name="exits.0.key"]').value==='cross10','cross');await act('save54');
check(visible().includes('已保存 · v2'),'new version');
await act('tab54','run');await act('launch54','custom');await until(()=>q('[data-do=why53]'),'custom results');
await shot('selection');await click('[data-do=why53]');check(q('#overlay').innerText.includes('额外条件'),'criteria');RadarUI.closeModal();
await act('launch54','validate');await until(()=>visible().includes('虚拟资产'),'portfolio');
await shot('ledger');await act('ledgerTab','decisions');check(visible().includes('决定'),'ledger tabs');
await act('tab54','history');await act('diff54');check(visible().includes('退出条件'),'version changes');
await shot('history');await act('openRun54');await act('ledgerTab','curve');await shot('curve');
await act('tab54','edit');q('[data-s54=text]').open=true;enter('input54','涨幅大于0%，神奇公式');await act('parse54');
check(visible().includes('未识别')&&!q('[data-do=apply54]'),'unrecognized text');
await act('clear54');await act('tab54','run');check(q('[data-do=follow54]').disabled,'no forward in demo');
""",
)
