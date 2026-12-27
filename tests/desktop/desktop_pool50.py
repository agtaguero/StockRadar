"""No-key coverage check, fee estimate, cancellation and stale result handling in the real desktop."""

from contextlib import ExitStack
from unittest.mock import patch

from radar.ai import transport as transport29
from radar.app import core, web_bridge
from radar.base import timing
from radar.market import data_center as center17
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from tests.support.desktop_kit import Core, run
from tests.unit.test_cloud50 import PRIVATE, SYMBOLS, at, directory, frame

T = at()


def prepare(path):
    (path / "mode").write_text("live")
    c = Core(path)
    try:
        c.db.configure(dict(auto=False, dailyBackup=False))
        center17.write(c.db.connection, "review50", dict(enabled=False, network=False))
    finally:
        c.db.close()


def fetch(catalog, token, progress):
    assert len(catalog["names"]) == len(SYMBOLS)
    progress("核对报价 · 80 / 5,214")
    if ask.call_count == 1:
        assert token.wait(16)
        return frame(T)
    if ask.call_count == 2:
        token.wait(0.68)
        return frame(T)
    if ask.call_count == 3:
        raw = frame(T)
        for c in SYMBOLS[:250]:
            raw["quotes"][c]["exRight"] = True
        return raw
    raise ValueError("公开报价未通过核对")


with ExitStack() as stack:
    for module in (web_bridge, core, feeds, timing):
        stack.enter_context(patch.object(module, "now", return_value=T))
    net = stack.enter_context(patch.object(feeds, "get_text", side_effect=AssertionError("offline")))
    chat = stack.enter_context(patch.object(transport29, "chat", side_effect=AssertionError("no model")))
    stack.enter_context(patch.object(market50, "discover", return_value=directory(T)))
    ask = stack.enter_context(patch.object(market50, "fetch", side_effect=fetch))
    run(
        "pool50",
        r"""
await until(()=>RadarUI.live());
await open('cloud50');
const box=()=>q('#poolCheck50'),info=()=>box().innerText;
const checkPool=()=>click('#poolCheck50 [data-do=checkPool50]');
check(info().includes('无需密钥'),'no key needed');
box().scrollIntoView({block:'center'});
await checkPool();await until(()=>info().includes('核对报价'));
await shot('progress');
await click('#poolCheck50 [data-do=stop50]');
await until(()=>info().includes('检查已停止'));
await delay(220);
check(!box().querySelector('details'),'late result discarded');
await checkPool();
await until(()=>q('#poolCheck50 [data-do=stop50]'));
const capital=q('input[name=capital]');capital.focus();enter('capital','125000');
await until(()=>q('#poolCheck50 details'));
check(capital.isConnected&&document.activeElement===capital&&capital.value==='125000','draft');
check(info().includes('5,210 / 5,210')&&info().includes('9 批')&&info().includes('10 次请求'),info());
q('#poolCheck50 details').open=true;
enter('requests','4');check(info().includes('超过当前每日请求上限'),'budget');
check(info().includes('盘中样本')&&info().includes('腾讯证券')&&info().includes('2026-12-14 09:31'),'time and source');
box().scrollIntoView({block:'center'});
await shot('coverage');
enter('requests','36');enter('batch','300');
check(info().includes('每批数量已更改')&&!info().includes('9 批'),'batch');
await checkPool();await until(()=>info().includes('4,960'));
check(info().includes('17 批')&&info().includes('不足 5,000'),'smaller pool');
enter('strictCoverage',true);
check(info().includes('等待 15 分钟')&&!info().includes('17 批'),'strict threshold');
q('#poolCheck50 details').open=true;
check(info().includes('除权除息 250 只'),'reason');
box().scrollIntoView({block:'center'});
await shot('threshold');
await checkPool();await until(()=>info().includes('未通过核对'));
check(!info().includes('4,960')&&!box().querySelector('details'),'old badge');
check(!RadarUI.state().workBadge50.poolCheck&&!RadarUI.state().cloudBadge50.id,'not authorized');
check(!RadarUI.state().workBadge50.scope.count,'no cache admission');
check(!visible().includes('用户私有备注')&&capital.value==='125000','no private data and draft intact');
await shot('failed');
""",
        prepare=prepare,
        configure=lambda win: win.updater.timer.stop(),
    )
    assert ask.call_count == 4
    assert PRIVATE not in str(chat.call_args_list)
    net.assert_not_called()
    chat.assert_not_called()
