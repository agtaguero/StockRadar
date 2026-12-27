"""Periodic rankings preserve the user's draft and choices, even when rows rotate."""

from contextlib import ExitStack
from datetime import timedelta
from unittest.mock import patch

from radar.app import core, desktop_window, web_bridge
from radar.app import market_desk as work50
from radar.base import timing
from radar.market import data_center as center17
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from tests.support.desktop_kit import Core, run
from tests.unit.test_cloud50 import at, directory, frame, quote

CLOCK = at(hms="10:10:00")
BRIDGE = []
TOKENS = []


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
    BRIDGE.append(win.bridge)


original = desktop_window.LocalPage.javaScriptConsoleMessage


def event(page, level, message, *args):
    global CLOCK
    if message != "cycle50":
        return original(page, level, message, *args)
    CLOCK += timedelta(minutes=5)
    BRIDGE[0].plus.desks[work50].poll(CLOCK)


def fetch(catalog, token, progress):
    TOKENS.append(token)
    if len(TOKENS) > 2:
        progress("定时核对中")
        token.wait(15)
        market50.check(token)
    data = frame(CLOCK)
    if len(TOKENS) == 2:
        data["quotes"]["000002"]["amount"] += 1000
        data["quotes"]["000080"].update(volume=0, amount=0)
    return data


with ExitStack() as stack:
    for mod in (web_bridge, core, feeds, timing):
        stack.enter_context(patch.object(mod, "now", side_effect=lambda: CLOCK))
    stack.enter_context(patch.object(feeds, "get_text", side_effect=AssertionError("offline test")))
    stack.enter_context(
        patch.object(
            feeds, "fetch_quotes", side_effect=lambda codes, **_: [quote(CLOCK, c) for c in codes]
        )
    )
    stack.enter_context(patch.object(market50, "discover", side_effect=lambda *_: directory(CLOCK)))
    stack.enter_context(patch.object(market50, "fetch", side_effect=fetch))
    stack.enter_context(patch.object(desktop_window.LocalPage, "javaScriptConsoleMessage", event))
    run(
        "board50",
        r"""
await open('market50');
const rate=()=>q('.w50-ranking')?.innerText||'',active=()=>RadarUI.state().workBadge50.ranking;
const next=()=>console.log('cycle50');
const step=async()=>{
  next();await until(()=>q('[data-progress50=boardCycle50]')?.innerText.includes('定时核对中'));
};
check(rate().includes('手动')&&!active().minutes,'manual default');
await click('.w50-ranking');
await until(()=>document.activeElement?.dataset?.v==='ranking.0','ranking focus');
await shot('settings');
await click('#overlay [data-v="ranking.5"]');
await until(()=>rate().includes('自动刷新已关'));
await click('#overlay [data-v="auto.yes"]');
await until(()=>rate().includes('5 分钟')&&!rate().includes('已关'));
await click('#overlay [data-a=close]');
next();
const first=()=>q('#marketRows50 tbody tr [data-compare50]')?.dataset.compare50;
await until(()=>first()==='000001','initial quotes');
const search=q('[name=search50]');
search.focus();enter('search50','模拟');
await delay(350);
const table=()=>q('#marketRows50 .tablewrap');
await click('[data-compare50="000001"]');
const to=q('#jump50 input');
to.focus();enter('to','36');
table().scrollTop=112;table().scrollLeft=32;
const y=table().scrollTop,x=table().scrollLeft;
next();await until(()=>first()==='000002','rank changed while typing');
check(to.isConnected&&to.value==='36'&&to===document.activeElement,'page draft and focus');
check(search.isConnected&&search.value==='模拟','filter');
check(q('[data-compare50="000001"]').checked,'selected by code');
check(table().scrollTop===y&&table().scrollLeft===x,'saved scroll');
table().scrollTop=0;table().scrollLeft=0;
await shot('ranked');
await step();
await shot('active');
await open('ideas50');await until(()=>!RadarUI.state().jobs.includes('boardCycle50'),'cancel on leave');
check(active().minutes===5,'preference survives leaving');
await open('market50');
await step();
await act('stop50','boardCycle50');
await until(()=>rate().includes('手动')&&!active().minutes,'stop and disable');
next();await delay(250);
check(!active().running,'cannot start again while disabled');
""",
        prepare=prepare,
        configure=configure,
    )

    assert len(TOKENS) == 4, len(TOKENS)
    assert all(token.is_set() for token in TOKENS[2:])
