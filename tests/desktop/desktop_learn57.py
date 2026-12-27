"""Walk-forward validation and saved ledger, from the strategy catalogue."""

from tests.support.desktop_kit import run

run(
    "learn57",
    r"""
await open('factor53');
await click('main button[data-do=go][data-value*="adaptive"]');await ready('learn57');
check(q('[name=style]').value==='adaptive','preselected strategy');
await shot('form');
await submit('fit57');
await until(()=>q('[data-do=tab57]'),'profile');
check(visible().includes('简单基准')&&visible().includes('采用模型的日期'),'compare');
await shot('result');
await act('tab57','roll');
check(visible().includes('训练及标签')&&visible().includes('最后留出'),'validation');
await shot('validation');
await act('tab57','daily');check(visible().includes('池内环境'),'daily');
await act('tab57','ranks');await act('why57',0);
check(q('#overlay').innerText.includes('原始贡献'),'weights');await shot('weights');RadarUI.closeModal();
enter('term','600036');await submit('search52');check(visible().includes('600036'),'filter');
await act('tab57','books');await act('book57','base');await act('ledgerTab','curve');
check(visible().includes('股票市值'),'book');await shot('book');
enter('pack','broad');enter('style','ridge');enter('holdout','5');
await submit('fit57');
await until(()=>visible().includes('第 2 次验证'),'broad');
check(visible().includes('量价、资金与基本面'),'parameters');
await act('restore57',1);check(visible().includes('第 1 次验证')&&q('[name=pack]').value==='price','saved');
""",
)
