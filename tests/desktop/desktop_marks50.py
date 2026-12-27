"""Actual Qt price overlay, manual cost, filters, expiry and recovery after lost updates."""

import json
import os
from contextlib import ExitStack
from datetime import timedelta
from unittest.mock import patch

from radar.app import core, desktop_window, market_desk, web_bridge
from radar.base import timing
from radar.market import data_center
from radar.market import quotes as feeds
from radar.market.snapshots import dump
from tests.support.desktop_kit import Core, run
from tests.unit.test_cloud50 import SYMBOLS
from tests.unit.test_daily50 import D, quote, snapshot

N = int(os.getenv("SR_MARK_ROWS", "630"))
assert 550 <= N <= len(SYMBOLS)
codes = SYMBOLS[:N]
first, last = codes[0], codes[-1]
CLOCK = [D.replace(hour=10, minute=0)]
bridge = []
pushes = []


def prepare(path):
    (path / "mode").write_text("live")
    app = Core(path)
    try:
        app.db.configure(dict(auto=False, dailyBackup=False))
        db = app.db.connection
        data_center.write(db, "review50", dict(enabled=False, network=False))
        with db:
            db.executemany(
                "INSERT INTO quotes VALUES(?,?,?)",
                (
                    (c, q["time"], dump(q))
                    for c in codes
                    for q in [quote(c, 10.1, t=CLOCK[0] - timedelta(minutes=6), name="示例" + c)]
                ),
            )
            db.executemany("INSERT INTO watch VALUES(?, '自选', '')", [(c,) for c in codes])
        app.db.position(first, 10, 200)
        app.db.position(last, 10.2201, 333, stamp="2026-12-14 09:50:00")
    finally:
        app.db.close()


def configure(window):
    window.updater.timer.stop()
    b = window.bridge
    bridge.append(b)

    def size(raw):
        if '"personalDelta50":' in raw:
            p = json.loads(raw)["personalDelta50"]
            pushes.append((len(p["updates"]), len(p["drop"]), p["base"], len(raw.encode())))

    b.changed.connect(size)


original = desktop_window.LocalPage.javaScriptConsoleMessage


def event(page, level, message, *args):
    if not message.startswith("personalTest "):
        return original(page, level, message, *args)
    op = message.split(" ")[1]
    b = bridge[0]
    desk = b.plus.desks[market_desk]
    if op == "frame":
        desk.frame = snapshot(*(quote(c, 10.25, t=CLOCK[0], name="示例" + c) for c in codes))
    elif op == "visible":
        CLOCK[0] += timedelta(seconds=1)
        desk.cache_prices({last: quote(last, 10.4, t=CLOCK[0], name="示例" + last)})
        desk.send(viewportChanged50=True)
        return
    elif op == "restore":
        # The frame is still based on the last state, not the standalone viewport packet.
        desk.prices.clear()
    elif op == "lost":
        CLOCK[0] += timedelta(seconds=1)
        b.core.accept([quote(first, 10.2, t=CLOCK[0], name="示例" + first)], evaluate=False)
        b.frames.pack({"state": b.snapshot()})
        CLOCK[0] += timedelta(seconds=1)
        desk.cache_prices({last: quote(last, 10.50, t=CLOCK[0], name="示例" + last)})
        desk.send(viewportChanged50=True)
        return
    elif op == "expire":
        CLOCK[0] += timedelta(seconds=121)
    b.send(state=b.snapshot())


with ExitStack() as stack:
    for module in (core, timing, feeds, web_bridge):
        stack.enter_context(patch.object(module, "now", side_effect=lambda: CLOCK[0]))
    stack.enter_context(patch.object(desktop_window.LocalPage, "javaScriptConsoleMessage", event))
    stack.enter_context(patch.object(feeds, "get_text", side_effect=AssertionError("network")))
    run(
        "marks50",
        r"""
const mark=()=>RadarUI.state().personal50;
const first=RadarUI.state().quotes[0].code;
const last=RadarUI.state().quotes.at(-1).code;
const body=()=>q('#personalRows50').innerText;
const foot=()=>q('#footer').innerText;
const untilPrice=async p=>until(()=>mark().quotes[last]?.price===p&&body().includes(p.toFixed(2)),'mark '+p);
RadarUI.navigate('wallet');
check(body().includes('已过期')&&!body().includes('2,020.00'),'initial stale');
check(foot().includes('已估值 0/2')&&foot().includes('暂无可用报价'),'no usable clock yet');
console.info('personalTest frame');
await untilPrice(10.25);
check(foot().includes('已估值 2/2')&&foot().includes('10:00:00')&&!foot().includes('09:54'),'wallet clock from actual valuations');
check(body().includes('5,463.25')&&body().includes('当日可比 1 只')&&body().includes('+50.00'),'subtotal and same-day change');
field('#sortPersonal50','dailyGain');
check(q('#personalRows50 tbody tr').dataset.code===first,'valid first even with smaller position');
await shot('wallet');
RadarUI.navigate('star');
const search=q('#termPersonal50');
search.focus();field('#termPersonal50',last);
console.info('personalTest visible');
await untilPrice(10.4);
const n=RadarUI.state().watch.length;
check(foot().includes('自选 · 盘中 '+n+'/'+n)&&foot().includes('10:00:00–10:00:01'),'unfiltered scope and price times');
check(RadarUI.state().quotes.at(-1).price===10.1,'watch prices do not replay alerts');
console.info('personalTest restore');
await untilPrice(10.25);
check(foot().includes('10:00:00')&&!foot().includes('10:00:01'),'viewport time removed');
console.info('personalTest lost');
await untilPrice(10.50);
check(!mark().quotes[first]&&mark().positions[first].value===2040,'full refresh after loss');
check(search===document.activeElement&&search.value===last,'watch search retained');
await shot('filtered');
RadarUI.navigate('wallet');
await click('#personalRows50 [data-a=hide]');
check(foot().includes('已估值 2/2')&&foot().includes('10:00:02–10:00:03')&&!foot().includes('333'),'hidden view times only');
check(!body().includes('333')&&!body().includes('2,040.00'),'mask all amounts');
RadarUI.navigate('home');
check(foot().includes('本地报价')&&foot().includes('10:00:02'),'home identifies local data');
const showBalance=async()=>{
  await click('[data-w51=tab][data-id="mine.position"]');
  await until(()=>q('.balance')?.getClientRects().length,'visible position card');
};
await showBalance();
check(!q('.balance .scalebar')&&q('.balance').innerText.includes('••••'),'no proportions in hidden mode');
await click('#tools [data-a=mode]');await click('[data-a=switch][data-v=demo]');
await until(()=>!RadarUI.live()&&!q('#shell').inert);
check(!q('.welcome41')&&q('.srMarketBar')?.getClientRects().length,'menu choice must enter the demo home');
await showBalance();
check(!mark().quotes[last]&&!q('.balance').innerText.includes('••••'),'no cross-library marks/masks');
const chosen=RadarUI.state();
await RadarUI.call('restoreFrame50');
await until(()=>RadarUI.state()!==chosen,'read saved demo preferences');
check(RadarUI.state().preferences35.guide41&&!q('.welcome41'),'lost demo selection after refresh');
await click('#tools [data-a=mode]');await click('[data-a=switch][data-v=live]');
await until(()=>RadarUI.live()&&!q('#shell').inert);
RadarUI.navigate('wallet');
check(body().includes('显示金额'),'remember private view');
await click('#personalRows50 [data-a=hide]');
console.info('personalTest frame');
await untilPrice(10.25);
console.info('personalTest expire');
await until(()=>!Object.keys(mark().quotes).some(c=>mark().quotes[c].price)&&body().includes('已过期'),'all overlays expire');
check(body().includes('已估值 0 / 2 只'),'no stale market value');
check(foot().includes('已估值 0/2')&&foot().includes('暂无可用报价')&&!foot().includes('10:00:'),'clock expires with marks');
await shot('expired');
""",
        prepare=prepare,
        configure=configure,
        timeout=90000,
    )
print("marks", N, "patches", pushes)
assert any(n == 1 and size < 4000 for n, _, _, size in pushes)
