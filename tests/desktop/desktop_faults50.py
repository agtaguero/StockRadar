"""A delayed service, a bad answer and a clean retry in one isolated cloud desk."""

import json
from contextlib import ExitStack
from datetime import timedelta
from unittest.mock import patch

from PySide6.QtCore import QTimer

from radar.ai import decision_inputs as pilot50
from radar.ai import session_controller as cloud50
from radar.ai import transport as transport29
from radar.app import core, web_bridge
from radar.base import timing
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from tests.support.desktop_kit import Core, run
from tests.unit.test_cloud50 import PRIVATE, SECRET, at, directory, frame, quote

start = now = at(hms="09:31:00")
calls = []


def prepare(folder):
    app = Core(folder)
    try:
        app.switch("live")
        app.db.configure({"auto": False, "dailyBackup": False})
    finally:
        app.db.close()


def chat(address, key, payload, cancel):
    raw = payload["messages"][1]["content"]
    data = json.loads(raw)
    assert SECRET == key and PRIVATE not in raw and SECRET not in raw
    calls.append((now, data))
    if len(calls) == 1:
        raise transport29.ServiceError(503, "模型服务返回 HTTP 503，服务暂时不可用", 215)
    body = "{" + PRIVATE if len(calls) == 2 else json.dumps({"view": "暂不入选", "picks": []})
    return dict(
        choices=[dict(finish_reason="stop", message=dict(role="assistant", content=body))],
        usage=dict(prompt_tokens=1280, completion_tokens=100, total_tokens=1380),
    )


def configure(win):
    win.updater.timer.stop()
    desk = win.bridge.plus.desks[cloud50]

    def advance(seconds):
        global now
        if win.quitting or not isinstance(seconds, (int, float)) or desk.tasks:
            return
        now = start + timedelta(seconds=seconds)
        desk.poll(now)

    win.fault_trial = QTimer(win)
    win.fault_trial.timeout.connect(lambda: win.view.page().runJavaScript("window.step50||0", advance))
    win.fault_trial.start(120)


with ExitStack() as stack:
    for m in (web_bridge, core, feeds, timing):
        stack.enter_context(patch.object(m, "now", side_effect=lambda: now))
    for module, field, replacement in [
        (feeds, "get_text", AssertionError("unexpected network")),
        (feeds, "fetch_quotes", lambda codes, **kw: [quote(now, code) for code in codes]),
        (transport29, "chat", chat),
        (market50, "discover", lambda *args: directory(now)),
        (market50, "fetch", lambda *args: frame(now)),
    ]:
        stack.enter_context(patch.object(module, field, side_effect=replacement))
    run(
        "faults50",
        r"""
check(RadarUI.live(),'active library');
await RadarUI.call('saveModel29',{purpose:'cloud50',provider:'openai',model:'gpt-6-luna',enabled:true,cloud:true,key:'TEST_SESSION'});
const preview=await RadarUI.call('previewCloud50',{});
await RadarUI.call('authorizeCloud50',{confirm:true,costs:true,check:preview.check});
await open('cloud50');
const problem=()=>q('.c50-call-failure')?.innerText||'';
const readState=async()=> (await RadarUI.call('cloud50')).session;
await until(()=>problem().includes('HTTP 503'),'unavailable');
check(visible().includes('09:34:35')&&problem().includes('今日已计 1 次'),'first delay '+problem());
q('.c50-call-failure').scrollIntoView({block:'center'});await shot('busy');
window.step50=214;
await delay(550);
let state=await readState();
check(state.today.calls===1&&state.today.frames>0&&state.pending.length===0,'keep marks during outage');
window.step50=215;
await until(()=>problem().includes('JSON'),'bad model reply');
check(!problem().includes('HTTP 503')&&problem().includes('连续失败 2 次'),'consecutive errors '+problem());
q('.c50-call-failure').scrollIntoView({block:'center'});await shot('invalid');
window.step50=305;
await until(()=>!problem()&&visible().includes('1 / 9'),'retry accepted');
state=await readState();
check(state.today.calls===3&&state.today.errors===2&&state.today.reports===2,'usage counters');
check(state.scan.index===1&&!state.pending.length&&!state.today.lastFailure,'accepted only once');
await act('pause');
await until(()=>visible().includes('恢复授权'),'manual stop');
""".replace("TEST_SESSION", SECRET),
        prepare=prepare,
        configure=configure,
    )
    assert [int((t - start).total_seconds()) for t, _ in calls] == [0, 215, 305]
    assert "formatReminder" not in calls[1][1]
    assert calls[2][1]["formatReminder"] == pilot50.REMINDERS["shape"]
    assert calls[0][1]["rows"] == calls[1][1]["rows"] == calls[2][1]["rows"]
