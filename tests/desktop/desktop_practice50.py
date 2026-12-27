"""Qt checks for a cold training library, cancellation, hidden future and offline resumption."""

from contextlib import ExitStack
from datetime import datetime
from unittest.mock import patch

from radar.app import core, web_bridge
from radar.base import timing
from radar.market import data_center as center17
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from tests.support.desktop_kit import Core, run
from tests.unit.test_cloud50 import directory
from tests.unit.test_daily50 import quote
from tests.unit.test_replay23 import CODE, DAYS, series

NOW = datetime.fromisoformat("2026-12-14 12:55:00")
loaded = []
refreshes = []
instances = []


def prepare(path):
    (path / "mode").write_text("live")
    c = Core(path)
    try:
        c.db.configure(dict(auto=False, dailyBackup=False))
        center17.write(c.db.connection, "review50", dict(enabled=False, network=False))
    finally:
        c.db.close()


def configure(win):
    win.updater.timer.stop()
    instances.append(win)


def directory_data(previous, local, token, progress):
    refreshes.append(1)
    return directory(NOW)


def candles(code, start, end, *, cancel, include_source):
    assert include_source
    loaded.append((code, start, end, cancel))
    if len(loaded) == 1:
        # A late packet after explicit cancellation must not open a training session.
        cancel.wait(12)
    return [dict(b, code=code, source="新浪财经") for b in series() if start <= b["date"] <= end]


with ExitStack() as stack:
    for mod in (web_bridge, core, feeds, timing):
        stack.enter_context(patch.object(mod, "now", return_value=NOW))
    for mod, key, f in (
        (feeds, "get_text", lambda *_: (_ for _ in ()).throw(AssertionError("offline"))),
        (feeds, "fetch_history_range", candles),
        (feeds, "fetch_quotes", lambda codes, **kw: [quote(c, t=NOW, name="训练示例") for c in codes]),
        (market50, "discover", directory_data),
    ):
        stack.enter_context(patch.object(mod, key, side_effect=f))
    run(
        "practice50",
        r"""
const rp=async k=>{await click('[data-rp23="'+k+'"]');await until(()=>!q('#replay23View[inert]'));};
const blind=()=>{
  check(!/600000|模拟甲|训练示例|新浪财经|20\d\d-\d\d-\d\d/.test(visible()),'training must conceal security and dates');
  check(q('#rpChart')?.clientHeight>=240,'visible candles');
};
await open('replay23');await until(()=>q('#rpSetup'));
check(q('#rpSetup [type=submit]').disabled&&q('[data-rp23=online]'),'online entry while empty');
await shot('start');
enter('days',5);check(q('#rpNeed50').innerText==='65','required sessions');
await rp('online');await until(()=>q('#rpStatus50')?.innerText.includes('第 1 只'),'waiting for data');
check(!visible().includes('训练示例'),'anonymous progress');
await shot('preparing');await rp('stop');
check(q('#rpDays')?.value==='5','cancel preserves inputs');await delay(200);
check(!(await RadarUI.call('replayHome',{})).history.length,'nothing saved after cancel');
await click('[data-rp23=source][data-val=stock]');
field('#rpSetup [name=code]','６０００００');field('#rpSetup [name=start]','2025-12-11');enter('fixed',true);
check(q('#rpSetup button[type=submit]').disabled&&q('#rpCoverage50').innerText.includes('没有匹配'),'insufficient local');
check(q('#rpSetup [name=code]').value==='600000','preserved normalized code');
await rp('online');await until(()=>q('#rpChart'),'start after download');
blind();check(visible().includes('历史快照'),'snapshot label');
await shot('blind');
field('#rpReason','训练开盘成交、记录费用');await rp('buy');blind();
await rp('home');check(visible().includes('匿名标的')&&visible().includes('结算后揭晓'),'hidden history');
await rp('open');blind();await rp('sell');
for(let i=0;i<3;i++)await rp('hold');
check(visible().includes('模拟甲')&&visible().includes('600000')&&visible().includes('历史快照 · 新浪财经'),'reveal data source');
check(visible().includes('2025-12-11')&&visible().includes('2025-12-17'),'fixed date');
q('.rp-proof50').scrollIntoView({block:'center'});await shot('source');
await rp('restart');blind();
await rp('home');
check(!(await RadarUI.call('replayHome',{})).stocks.length,'does not alter shared bars');
await click('[data-rp23=source][data-val=random]');enter('fixed',false);field('#rpSetup [name=start]','');
await rp('online');await until(()=>q('#rpChart'),'random session');blind();
await rp('hold');await rp('finish');await rp('confirm');
check(visible().includes('幸存者偏差'),'selection scope');
await shot('result');
""",
        prepare=prepare,
        configure=configure,
    )
assert len(loaded) == 3 and loaded[0][3].is_set()
assert loaded[1][:3] == (CODE, DAYS[0], DAYS[-1])
assert len(refreshes) == 1
