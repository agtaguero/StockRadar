"""Use the real Qt bridge/timer and a reproducible, offline opening-bell transition."""

from contextlib import ExitStack
from unittest.mock import patch

from radar.app import core, web_bridge
from radar.base import timing
from radar.market import quotes as feeds
from tests.support.desktop_kit import Core, QTimer, run
from tests.support.opening_samples461 import at, bar, wire

clock = at("00:01:00")
requests = []
history = []


def prepare(home):
    (home / "mode").write_text("live")
    store = Core(home)
    try:
        store.db.configure({"auto": False, "dailyBackup": False})
    finally:
        store.db.close()


def load(url):
    requests.append(url)
    assert url.startswith(feeds._QUOTES[0]), url
    batch = url.split("=")[-1].split(",")
    return "".join(wire(s, clock.strftime("%H:%M:%S"), matched=clock.minute >= 25) for s in batch)


def daily(code, **kw):
    history.append(code)
    if clock == at("09:30:09") and code == "600519":
        raise feeds.FeedError("模拟单只证券日线接口超时")
    return [bar(), bar("2026-12-14", 10.30)]


def setup(win):
    def advance(value):
        global clock
        if not value:
            return
        b = win.bridge
        clock = at(value)
        b.core.config["auto"] = clock >= at("09:25:00")
        # The clock steps here model normal five-second polls, not a computer resuming from sleep.
        b.services.last_seen = clock
        b.poll()

    win.bell_timer = QTimer(win)
    win.bell_timer.timeout.connect(
        lambda: win.view.page().runJavaScript(
            "(()=>{let t=window.bellTime;window.bellTime='';return t||''})()", advance
        )
    )
    win.bell_timer.start(100)


with ExitStack() as stack:
    for module in (web_bridge, core, feeds, timing):
        stack.enter_context(patch.object(module, "now", side_effect=lambda: clock))
    stack.enter_context(patch.object(feeds, "get_text", side_effect=load))
    stack.enter_context(patch.object(feeds, "fetch_history", side_effect=daily))
    stack.enter_context(patch.object(feeds, "fetch_intraday", return_value=[]))
    stack.enter_context(patch.object(feeds, "urlopen", side_effect=AssertionError("unexpected HTTP")))
    run(
        "opening461",
        r"""
const {state,navigate}=RadarUI;
const compare=()=>RadarUI.opening461.comparison({references:{tencent:state().opening.rows.find(r=>r.code==='600519')}},'tencent');
check(state().opening.label==='盘前'&&q('#firstWide50')&&q('.w50-intro [data-a=lastCloseHelp41]'),'new day before open');
await click('.w50-intro [data-a=lastCloseHelp41]');await ready('manual41');
check(q('#guideBody h2').innerText.includes('上次收盘'),'help from empty');
navigate('home');await until(()=>q('.op461')&&q('#firstWide50'));
window.bellTime='09:19:30';
await until(()=>state().opening?.label==='开盘集合竞价');
check(RadarUI.live()&&!state().config.auto&&!!q('.op461'),'live pre-open');
check(!visible().includes('休市期间')&&visible().includes('开盘集合竞价'),'trade day');
check(visible().includes('手动刷新')&&!state().quotes.length&&!state().opening.rows.some(r=>r.prev),'no automatic download');
check(q('.w50-intro [data-a=lastCloseHelp41]')&&q('#firstWide50 [data-a=startMarket50]'),'first use before auction');
check(!q('.op461 table')&&all('main [data-a=refresh]').length===1,'one choice, no blank table');
await shot('first');await click('main [data-a=refresh]');
await until(()=>state().opening.rows.some(r=>r.indicative));
await click('main [data-a=stop]');
await until(()=>!state().jobs.length);
check(visible().includes('竞价参考')&&visible().includes('10.30')&&visible().includes('10.20'),'preview');
check(compare().includes('竞价参考 10.30')&&compare().includes('09:19:30'),'dual source indication');
check(!state().quotes.length&&!state().picks.length,'no signals');
check(!q('.w50-intro')&&q('.op461 table'),'real reference takes over');
await delay(460); await shot('auction');
await click('[data-a=op461Next]');
check(q('.op461-foot span').innerText.includes('2 /'),'paging');
await click('[data-a=op461Filter][data-v=indices]');
check(all('.op461 tbody tr').length===4&&!q('.op461 tbody').innerText.includes('10.30'),'index reference');
await click('[data-a=op461Filter][data-v=stocks]');
await click('[data-a=op461Detail][data-v="600519"]');
check(q('[data-op461]').innerText.includes('腾讯证券')&&q('[data-op461]').innerText.includes('09:19:30'),'source');
await delay(360); await shot('evidence');
await click('#overlay [data-a=close]');
navigate('market');check(!!q('.op461'),'market view');
window.bellTime='09:25:06';
await until(()=>state().opening?.rows.some(r=>r.matched),'opening fills');
check(!state().quotes.length&&!state().picks.length&&!visible().includes('已过期'),'not a live tick');
check(!state().opening.rows.some(r=>r.indicative)&&visible().includes('开盘成交'),'matched transition');
check(compare().includes('开盘成交')&&compare().includes('09:25:06'),'dual source match');
await delay(360); await shot('match');
window.bellTime='09:30:09';
await until(()=>state().quotes.length===22&&!state().jobs.length,'auto repair');
check(!state().opening&&!q('.op461')&&state().phase==='盘中','live transition');
check(state().quotes.every(r=>r.time.endsWith('09:30:09')&&r.quality==='盘中'),'new ticks');
check(state().status.includes('补查 1 项'),'only one pending');
window.bellTime='09:31:14';
await until(()=>state().status.includes('开盘补查')&&!state().jobs.length,'only missing code retried');
check((await RadarUI.call('detail',{code:'600519'})).bars.length===2,'daily history repaired');
await shot('live');
""",
        prepare=prepare,
        configure=setup,
    )
    assert len(set(history)) == 22, history
    assert history[-1] == "600519", history
    assert len(requests) == 4 and requests[-1] == feeds._QUOTES[0] + "sh600519", requests
