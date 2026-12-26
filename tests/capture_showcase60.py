"""Capture the public README from an isolated offline desktop, without user files."""

import os
from unittest.mock import patch

from desktop_kit import offline_libraries, run

from radar import feeds, transport29

STEPS = r"""
const save=async name=>{
 check(!RadarUI.live(),'demo only');
 await delay(370);
 await shot(name);
};
await until(()=>q('#s51today')&&!RadarUI.state().jobs.length);
await save('overview');
await click('[data-w51=tab][data-id="mine.position"]');
field('#home-rule-search','平安');
field('#home-position-search','贵州');
await save('picker');
await click('[data-a=finder35]');await until(()=>q('#find35'));
await save('tools');RadarUI.closeModal();
await open('profile50',{code:'600519'});
await click('#s51launch');
field('#s51ask','这只股票的报价如何？');
await click('[data-g51=ask]');
await save('assistant');
await click('[data-g51=min]');
RadarUI.navigate('market');await until(()=>q('main [data-code]'));
await click('main [data-code]');await until(()=>q('#chart canvas'));
await save('chart');RadarUI.closeModal();
await open('ideas50');await act('horizon','long');await until(()=>q('.w50-candidate'));
await save('ideas');
await open('factor53');await submit('scan53');await until(()=>q('[data-do=why53]'));
await save('screener');
await open('cloud50');await act('example');
await until(()=>q('.c50-example-day')&&visible().includes('人工预设'));
await act('exampleDay','4');
const scene=q('.c50-example-day');scene.querySelector('details').open=true;
scene.scrollIntoView({block:'start'});await save('week');
q('[data-curve-act=trough]').click();
q('[data-path50]').closest('section').scrollIntoView({block:'center'});
await save('curve');await act('leaveExample');
RadarUI.navigate('replay23',{code:'601899'});
await click('#rpSetup .primary');await until(()=>q('#rpChart'));
await save('practice');
"""

if __name__ == "__main__":
    if not os.environ.get("SR_SHOTS"):
        raise SystemExit("请指定一个新的临时截图目录 SR_SHOTS")
    with (
        patch.object(feeds, "_get", side_effect=AssertionError("network")) as quotes,
        patch.object(transport29, "chat", side_effect=AssertionError("cloud")) as chat,
        patch("urllib.request.urlopen", side_effect=AssertionError("network")) as network,
    ):
        run(
            "demo60",
            STEPS,
            prepare=offline_libraries,
            configure=lambda w: w.updater.timer.stop(),
            timeout=95000,
        )
        assert not (quotes.called or chat.called or network.called)
