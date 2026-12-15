"""Keep the marked prices separate from the ordered recommendation list and exercise a frozen edition."""

from contextlib import ExitStack
from datetime import datetime
from threading import Event
from unittest.mock import patch

from desktop_kit import Core, run
from test_daily50 import P, S, quote, snapshot
from test_practice50 import DAYS, raw

import main
from radar import center17, core, daily50, feeds, timing, work50

NOW = datetime(2026, 12, 14, 10, 12, 20)
read = []
calls = []


def prepare(path):
    c = Core(path)
    try:
        c.switch("live")
        c.db.configure({"auto": False, "dailyBackup": False})
        db = c.db.connection
        center17.write(db, "review50", dict(enabled=False, network=False))
        for day in (DAYS[59], "2026-12-11"):
            t = datetime.fromisoformat(day + " 15:05:00")
            prices = [
                quote(code, 10, t, name=name, low=9.77, high=10.01, open=9.83, prev=9.8)
                for code, name in ((S, "合成甲"), (P, "合成乙"))
            ]
            report, quotes, _ = daily50.calculate(
                path / "live.sqlite3",
                snapshot(*prices),
                c.config,
                t,
                False,
                False,
                Event(),
                lambda _: None,
            )
            report["created"] = str(t)
            assert len(report["groups"]["short"]["picks"]) == 2
            daily50.record(db, report, quotes)
        for code in (S, P):
            c.save_bars(code, raw(code))
    finally:
        c.db.close()


def configure(win):
    win.updater.timer.stop()
    d = win.bridge.plus.desks[work50]
    d.prices = {S: quote(S, 10.21, NOW), P: quote(P, 9.91, NOW)}
    previous = d.request

    def inspect(op, x):
        if op == "watchQuotes50":
            read.append(tuple(x["codes"]))
        if op == "ideaTape50":
            calls.append(dict(x))
            if len(calls) > 1:
                d.prices[P] = quote(P, 9.90, NOW)
        return previous(op, x)

    d.request = inspect


with ExitStack() as stack:
    for m in (main, core, feeds, timing):
        stack.enter_context(patch.object(m, "now", return_value=NOW))
    network = stack.enter_context(patch.object(feeds, "_get", side_effect=AssertionError("offline")))
    run(
        "ideas50",
        r"""
await open('ideas50');
const latest=()=>q('#ideaTape50')?.innerText||'';
await until(()=>latest().includes('可比 2 / 2'), 'Friday selections on Monday');
check(latest().includes('10.21')&&latest().includes('10:12:20'),'price and timestamp');
check(q('.w50-candidate .w50-entry strong').innerText==='10.00','original entry price');
q('#ideaTape50').scrollIntoView();
await shot('intraday');
const grade=q('.w50-candidate details');
grade.open=true;
window.ideas50_receive({viewportChanged50:true});
await until(()=>latest().includes('9.90'),'independent price refresh');
check(grade.isConnected&&grade.open,'evidence remains open');
await act('horizon','long');check(!q('#ideaTape50'),'no watch list after leaving short');
await act('horizon','short');await until(()=>latest().includes('10.21'));
enter('day50','2025-12-10');await until(()=>latest().includes('用本组练习'),'link after five sessions');
check(!latest().includes('10.21'),'no price from unrelated session');
await shot('older');
const oldCard=q('.w50-candidate details');
oldCard.open=true;q('.w50-candidate').scrollIntoView();
const previousY=q('#main').scrollTop;
await click('.w50-candidate .w50-name');await ready('profile50');
await click('.w50-back');await ready('ideas50');
check(q('[name=day50]').value==='2025-12-10'&&q('.w50-candidate details')?.open,'same dated recommendation');
check(Math.abs(previousY-q('#main').scrollTop)<3,'back to candidate '+previousY+' / '+q('#main').scrollTop);
await click('#ideaTape50 [data-do=go]');await until(()=>q('#rpSetup .rp-origin50'),'prefill exercise');
check(q('#rpDays').value==='5'&&q('#rpSetup [name=start]').value==='2025-12-11','next trading day');
check(q('.rp-origin50').innerText.includes('600519')&&q('.rp-origin50').innerText.includes('000001'),'both stocks');
await shot('exercise');
await click('#rpSetup [type=submit]');await until(()=>q('#rpAdvance50'),'open frozen basket');
check(!/600519|000001|20\d\d-\d\d-\d\d/.test(q('#replay23View').innerText),'hide original');
await click('#rpAdvance50');await click('[data-rp23=finish]');await click('[data-rp23=confirm]');
await until(()=>q('[data-rp23=origin]'));
await shot('revealed');
await click('[data-rp23=origin]');
await until(()=>latest().includes('用本组练习'),'full circle');
check(q('[name=day50]').value==='2025-12-10'&&q('[name=version50]').value==='1','correct original');
await click('#ideaTape50 [data-do=go]');await until(()=>q('#rpSetup .rp-origin50'));
await click('[data-rp23=detachCue]');
check(q('#rpSetup [name=pick1]')&&!q('.rp-origin50'),'detached in editable form');
""",
        prepare=prepare,
        configure=configure,
    )
    assert read and set(read[0]) == {P, S} and read[-1] == (), read
    network.assert_not_called()
