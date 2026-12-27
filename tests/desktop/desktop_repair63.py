"""The displayed scope must still match when a user asks to repair missing data."""

from unittest.mock import patch

from radar.app.core import Core
from radar.base import timing
from radar.market import quotes as feeds
from radar.market import watchlist_refresh
from tests.support.desktop_kit import run
from tests.unit.test_refresh30 import CODE, NOW, sample


def prepare(folder):
    c = Core(folder)
    try:
        c.switch("live")
        c.db.configure(dict(auto=False, dailyBackup=False))
        for code in (CODE, "000001"):
            c.db.watch(code, "自选")
    finally:
        c.db.close()


def provide(code, kind, target, token):
    if kind == "stock" and provider.call_count <= 5:
        return []
    return sample(code, kind, target, token)


with (
    patch.object(timing, "now", return_value=NOW),
    patch("radar.app.core.now", return_value=NOW),
    patch("radar.market.quotes.now", return_value=NOW),
    patch("radar.app.web_bridge.now", return_value=NOW),
    patch.object(watchlist_refresh, "INTERVAL", 0),
    patch.object(watchlist_refresh, "_fetch", side_effect=provide) as provider,
    patch.object(feeds, "urlopen", side_effect=AssertionError("unexpected network")) as network,
):
    run(
        "repair63",
        r"""
const repair='[data-q30=repair]';
const title=()=>q('#quality30View:not([aria-busy]) .summary63 h2')?.innerText;
const done=msg=>until(()=>title()===msg&&!q('#q30Progress'),msg);
RadarUI.navigate('quality30');
await done('有 10 项需要处理');
await RadarUI.call('watch',{code:'000002',manualCode50:'000002',group:'自选'});
await click(repair);
await until(()=>q('#quality30View [role=alert]')?.innerText.includes('已变化'),'stale list');
await click('[data-q30=reload]');
await done('有 15 项需要处理');
await RadarUI.call('watch',{code:'000001',group:''});
await RadarUI.call('watch',{code:'000002',manualCode50:'000002',group:'黑名单'});
await click(repair);
await done('有 1 项需要处理');
check(q('#checks63').hidden&&q(repair),'partial repair is visible without details');
await shot('remaining');
await click(repair);
await done('正常');
check(!q(repair)&&q('#checks63').hidden,'no repair action for healthy data');
await shot('healthy');
await click('[data-q30=details]');
await until(()=>q('#quality30View:not([aria-busy]) .q30-matrix'),'details loaded');
check(visible().includes('5 / 5 项正常'),'item counts after repair');
await click('[data-q30=schedule]');
await until(()=>q('#schedule31View:not([aria-busy]) #s31Enabled'),'open automatic updates');
check(!q('#s31Enabled').checked,'manual repair does not enable recurring jobs');
""",
        prepare=prepare,
    )
    network.assert_not_called()
    assert provider.call_count == 6
    assert all(call.args[0] == CODE for call in provider.call_args_list)
    assert provider.call_args.args[1] == "stock"
