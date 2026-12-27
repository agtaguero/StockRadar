"""Catalog, source attribution, evidence and rejected rows with synthetic data."""

from tests.support.desktop_kit import run

run(
    "factors53",
    r"""
await open('factor53');
check(q('[name=strategy]').options.length>=10,'templates');
enter('strategy','rotation');check(visible().includes('跑赢同行'),'switch description');
enter('strategy','balance');await shot('form');
await submit('scan53');await until(()=>q('[data-do=why53]'),'ranked');
check(visible().includes('池内环境')&&visible().includes('权重覆盖'),'context');
await shot('result');
await click('[data-do=why53]');check(q('#overlay').innerText.includes('加分'),'breakdown');
q('#overlay details:last-of-type').open=true;
check(q('#overlay').innerText.includes('财报')&&q('#overlay').innerText.includes('合成'),'evidence');
await shot('detail');RadarUI.closeModal();
enter('filter','rejected');await submit('search52');
check(!visible().includes('超出入选名额'),'rejections');
enter('strategy','dividend');await submit('scan53');
await until(()=>visible().includes('本次没有入选'),'no comparable samples');
check(visible().includes('可比较样本'),'guidance');
await shot('dividend');
await act('page52',1);check(visible().includes('2 / 3'),'page');
enter('term','600036');await submit('search52');await click('[data-do=why53]');
check(q('#overlay').innerText.includes('排除'),'not eligible');RadarUI.closeModal();
""",
)
