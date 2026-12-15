"""Exercise the real desktop, timer, workers and web bridge using a virtual market clock."""

import json
from contextlib import ExitStack
from datetime import datetime, timedelta
from unittest.mock import patch

from desktop_kit import QTimer, offline_libraries, run
from test_cloud50 import LAST, SECRET, SYMBOLS, at, decision, directory, frame, quote

import main
from radar import (
    audit50,
    cloud50,
    core,
    feeds,
    market50,
    pilot50,
    research50,
    scout50,
    timing,
    transport29,
)

clock = at(hms="09:20:00")
calls = []


def quotes(codes, **kwargs):
    return [quote(clock, c, 10.5 if clock.day > 14 else 10) for c in codes]


def chat(address, key, payload, cancel):
    assert key == SECRET and "api.openai.com" in address
    assert SECRET not in json.dumps(payload)
    system, user = payload["messages"]
    request = json.loads(user["content"])
    calls.append(request)
    if system["content"] == pilot50.SCOUT:
        rows = request["rows"]
        picks = (
            [dict(code=LAST, why="成交活跃且报价可核实", basis=["price", "amountYi"])]
            if LAST in {r[0] for r in rows}
            else []
        )
        answer = dict(view="核对日内振幅、流动性与估值", picks=picks)
    elif request["day"] == 1:
        answer = decision(LAST)
    elif request["day"] == 2:
        answer = decision(LAST, "sell", 0)
    else:
        answer = decision(orders=[])
    return dict(
        choices=[dict(finish_reason="stop", message=dict(role="assistant", content=json.dumps(answer)))]
    )


def configure(win):
    win.updater.timer.stop()

    def advance(value):
        global clock
        if not value or win.quitting or win.bridge.core.mode != "live":
            return
        desk = win.bridge.plus.desks[cloud50]
        if desk.tasks:
            return
        session = audit50.read(desk.db)
        if not session or session["status"] != "running":
            return
        if value == "advance":
            if session["book"]["trades"] or session["status"] != "running":
                return
            clock = max(clock, at(hms="09:31:00"))
        else:
            day = session["today"]
            if day["day"] > str(clock.date()):
                clock = datetime.fromisoformat(day["day"] + " 09:31:00")
            elif day["decisions"] and not session["pending"]:
                clock = datetime.fromisoformat(day["day"] + " 15:00:00")
        clock += timedelta(seconds=15)
        if desk.auth:
            desk.auth.limits.starts.clear()  # virtual clock advances 15 seconds per poll
        desk.poll(clock)

    win.cloud_timer = QTimer(win)
    win.cloud_timer.timeout.connect(
        lambda: win.view.page().runJavaScript("window.testClock50||''", advance)
    )
    win.cloud_timer.start(90)


with ExitStack() as stack:
    for m in (main, core, feeds, timing):
        stack.enter_context(patch.object(m, "now", side_effect=lambda: clock))
    for m, name, fn in [
        (feeds, "_get", AssertionError("unexpected network")),
        (transport29, "chat", chat),
        (feeds, "fetch_quotes", quotes),
        (market50, "discover", lambda *args: directory(clock)),
        (market50, "fetch", lambda *args: frame(clock)),
        (research50, "enrich", lambda *args, **kwargs: {}),
        (scout50, "histories", lambda *args: None),
    ]:
        stack.enter_context(patch.object(m, name, side_effect=fn))
    run(
        "cloud50",
        r"""
await open('cloud50');
check(visible().includes('仅预览')&&q('main [type=submit]').disabled,'no demo network');
await shot('intro');
await click('main [data-a=mode]');await click('[data-a=switch][data-v=live]');
await until(()=>RadarUI.live()&&!q('#shell').inert);
await open('cloud50');
check(q('main [name=capital]').value==='100000','ten thousand x10');
check(q('main [type=submit]').disabled,'no cloud model');
await shot('setup');
await click('[data-do=go][data-value*=model29]');
await click('[data-m29=provider][data-id=openai]');
field('#m29-key','fixture-session-credential');
field('#m29-enabled',true);await click('[data-m29=save]');
await until(()=>q('#m29-status').innerText.includes('已保存'),'model enabled');
await click('[data-m29=back]');await ready('cloud50');
enter('capital','120000');check(q('#capital50').innerText.includes('120,000'),'preview updates');
enter('capital','100000');await submit('preview');
check(q('[name=costs]')&&!q('[name=costs]').checked,'consent not assumed');
check(q('main [type=submit]').disabled,'confirm disabled');
await shot('consent');
await act('cancel');await submit('preview');enter('costs',true);await submit('consent');
check(visible().includes('运行中'),'started');
await act('pause');check(visible().includes('已暂停'),'paused');
await act('resume');enter('costs',true);await submit('consent');
window.testClock50='advance';
await until(()=>q('main [data-do=number]')&&visible().includes('模拟甲'),'first fill');
window.testClock50='';
await shot('running');
await act('section','universe');
check(visible().includes('5,210'),'coverage');await shot('universe');
await act('category','market');await shot('market');
await act('section','account');await act('number');
check(visible().includes('日内量价可核实')&&visible().includes('留意盘中回落'),'reason and risk');
await shot('basis');
await act('back');await act('category','calls');await shot('journal');
q('.c50-journal button:nth-child(2)').click();
await until(()=>q('[data-do=snap]'),'evidence');
await act('snap','2');await shot('samples');
await act('section','account');window.testClock50='finish';
await until(()=>visible().includes('五日复盘')&&visible().includes('个股盈亏贡献'),'settlement');
window.testClock50='';const final=await RadarUI.call('cloud50');
check(final.session.daily.length===5&&final.session.trades.length===2&&!final.authorized,'five days, two fills');
check(final.session.result.pnl>0&&final.session.result.equity===10000000+final.session.result.pnl,'reconciled');
await shot('weekly');await act('archives');await shot('history');
await act('create');await submit('preview');enter('costs',true);await submit('consent');
await act('askEnd');await act('end');check(visible().includes('提前结束报告'),'early finish');
await act('archives');await act('round','1');check(visible().includes('五日复盘'),'previous week');
await shot('archive');
""",
        prepare=offline_libraries,
        configure=configure,
        timeout=110000,
    )
    assert len(calls) == 50
    assert sum(len(msg["rows"]) for msg in calls if "part" in msg) == 5 * len(SYMBOLS)
