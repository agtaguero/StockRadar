"""The quote expires between the rendered check and the repair click."""

from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from radar.app.core import Core
from radar.base import timing
from radar.market import quotes as feeds
from radar.market import watchlist_quality, watchlist_refresh
from tests.support.desktop_kit import run
from tests.unit.test_refresh30 import CODE, quote

start = datetime(2026, 12, 25, 10)
clock = Mock(return_value=start)
scan = watchlist_quality.snapshot


def prepare(folder):
    c = Core(folder)
    try:
        c.switch("live")
        c.db.configure(dict(auto=False, dailyBackup=False))
        c.db.watch(CODE, "自选")
        c.accept([quote(time=str(start - timedelta(seconds=115)))], evaluate=False)
    finally:
        c.db.close()


def inspect(*args, **kwargs):
    result = scan(*args, **kwargs)
    clock.return_value = start + timedelta(seconds=10)
    return result


with (
    patch.object(timing, "now", clock),
    patch("radar.app.core.now", clock),
    patch("radar.app.web_bridge.now", clock),
    patch.object(watchlist_quality, "snapshot", side_effect=inspect),
    patch.object(watchlist_refresh, "INTERVAL", 0),
    patch.object(watchlist_refresh, "_fetch", return_value=[]) as provider,
    patch.object(feeds, "urlopen", side_effect=AssertionError("unexpected network")) as network,
):
    run(
        "intraday631",
        r"""
const summary=()=>q('#quality30View:not([aria-busy]) .summary63 h2')?.innerText;
RadarUI.navigate('quality30');
await until(()=>summary()==='有 4 项需要处理','rendered before expiry');
await click('[data-q30=repair]');
await until(()=>summary()==='有 5 项需要处理'||q('#quality30View [role=alert]'),'repair result');
check(!visible().includes('待修复的项目已变化'),'expiry alone cannot invalidate the scope');
check(summary()==='有 5 项需要处理','stale quote added to the four gaps');
await shot('expired');
""",
        prepare=prepare,
    )
    network.assert_not_called()
    assert [item.args[1] for item in provider.call_args_list] == [
        "quote",
        "bars",
        "stock",
        "value",
        "report",
    ]
