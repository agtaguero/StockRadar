"""Check the two live-library opt-ins and all quality screens offline."""

from unittest.mock import patch

from tests.support.desktop_kit import run
from tests.support.sample44 import END, prepare

with (
    patch("radar.base.timing.now", return_value=END),
    patch("radar.workers.monitor_worker.start"),
):
    run(
        "quality44",
        r"""
await open('focus34',{tab:'quality'});
check(visible().includes('19 / 20 日'),'missing sample');
await shot('history');
const help=async expected=>{
 document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'F1',bubbles:true,cancelable:true}));
 await until(()=>q('.help41 article h2'));check(q('.help41 article h2').textContent.includes(expected),'context help '+expected);
 await click('.help41 [data-a=close]');
};
await help('20 日质量');
await act('part44','sources');
check(visible().includes('行情源 A')&&visible().includes('行情源 B'),'providers');
await shot('source');
await act('part44','days');
await act('date44','2026-12-11');
check(visible().includes('000001'),'missing code');
enter('code','600036');await submit('symbol44');
check(!visible().includes('000001')&&visible().includes('600036'),'code filter');
await shot('code');
await act('part44','alerts');await act('measure44');
await until(()=>visible().includes('没有到期'));
await shot('maturity');
await act('tab','delivery');
check(visible().includes('回执不明'),'delivery');
await shot('delivery');await help('单股断报');
await open('account37');
check(visible().includes('未纳入'),'ledger scope');
await shot('ledger');
q('[data-do="go"][data-value*="focus34"]').click();await ready('focus34');
check(!q('input[name=ledger]').checked,'must opt in');
enter('ledger',true);await submit('save');
check(visible().includes('600036'),'ledger scope saved');
await open('account37');
q('[data-do="go"][data-value*="schedule31"]').click();
await until(()=>q('#schedule31View:not([aria-busy]) #s31Editor'));
check(!q('input[name=ledger]').checked,'post close must opt in separately');
await shot('collector');
RadarUI.navigate('center17');await click('[data-c17=quality44]');await ready('focus34');
check(visible().includes('最近 20 个交易日'),'jump from data center');
""",
        prepare,
    )
