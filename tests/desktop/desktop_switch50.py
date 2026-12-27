"""A user's first switch to live during the automatic demo backup, with real completion signals."""

import json
import threading
from contextlib import ExitStack
from unittest.mock import patch

from radar.ai import transport
from radar.app import desktop_window
from radar.market import data_center, maintenance
from radar.market import quotes as feeds
from tests.support.desktop_kit import Core, run

gates = [threading.Event() for _ in range(4)]
starts = []
saved = maintenance.create_backup
console = desktop_window.LocalPage.javaScriptConsoleMessage
close_window = desktop_window.Window.closeEvent
late = []


def close_and_request(window, event):
    close_window(window, event)
    if event.isAccepted():
        # Model two queued WebChannel messages after the final window close.
        # A late read or init must never reach the detached desks or closed DB.
        for operation in ("market50", "init"):
            raw = window.bridge.request(json.dumps([operation, {}]))
            late.append((window.bridge.ready, json.loads(raw)))


def prepare(folder):
    app = Core(folder)
    try:
        app.switch("live")
        app.db.configure({"auto": False, "dailyBackup": False})
        data_center.write(app.db.connection, "review50", {"enabled": False, "network": False})
        app.switch("demo")
    finally:
        app.db.close()


def backup(home, mode, **options):
    index = len(starts)
    starts.append((mode, options["daily"]))
    assert gates[index].wait(60)
    if index == 2:
        raise OSError("isolated backup failure")
    return saved(home, mode, **options)


def release(page, level, text, *args):
    if text.startswith("allowBackup "):
        gates[int(text.split()[1])].set()
        return
    return console(page, level, text, *args)


with ExitStack() as stack:
    stack.enter_context(patch.object(desktop_window.Window, "closeEvent", close_and_request))
    stack.enter_context(patch.object(desktop_window.LocalPage, "javaScriptConsoleMessage", release))
    stack.enter_context(patch.object(maintenance, "create_backup", backup))
    net = stack.enter_context(patch.object(feeds, "get_text", side_effect=AssertionError("network")))
    model = stack.enter_context(patch.object(transport, "chat", side_effect=AssertionError("model")))
    try:
        run(
            "switch50",
            r"""
const busy=()=>RadarUI.state().jobs.includes('backupLocal');
const here=mode=>RadarUI.state().mode===mode&&!q('#shell').inert;
const notice=s=>q('#toast').textContent.includes(s);
const dialog=()=>q('#waitDemo50[open]');
const change=async mode=>{
 await click('#tools [data-a=mode]');
 await click('[data-a=switch][data-v='+mode+']');
};
const start=async()=>{
 await until(busy,'automatic backup');
 await click('#tools [data-a=mode]');await click('[data-a=switch][data-v=live]');
 await until(dialog,'backup explanation');
 check(q('#shell').inert&&!RadarUI.live()&&dialog().innerText.includes('取消切换'),'pending demo only');
};
const release=async n=>{
 console.info('allowBackup '+n);
 await until(()=>!busy(),'write completion '+n);
};
await until(busy,'first demo backup');
for(const x of [{mode:'live'},{mode:'demo',waitDemo50:true}]){
 let refused=false;
 try{await RadarUI.call('mode',x);}catch(e){refused=e.message.includes('请等待备份');}
 check(refused&&here('demo'),'no queue without explicit demo-to-live UI request');
}
await start();
await shot('waiting');
await click('#waitDemo50 button');
await until(()=>here('demo')&&!dialog()&&notice('已取消'),'cancel');
check(busy()&&q('#home471'),'backup retained');
await start();
dialog().dispatchEvent(new Event('cancel',{cancelable:true}));
await until(()=>here('demo')&&!dialog(),'escape');
await start();
await until(()=>here('demo')&&!dialog()&&notice('等待备份超时'),'bounded wait');
await release(0);
await delay(260);
check(here('demo')&&q('#home471'),'no switch after expiry');
await RadarUI.call('backupLocal');
await until(busy,'manual backup');
// A writer guard rejects the request before the model session is reset.
RadarUI.navigate('model29');
await click('#m29-root [data-m29=provider][data-id=openai]');
await until(()=>q('#m29-key'),'model draft before backup');
const privateInput=q('#m29-key');
field('#m29-key','unchanged-test-draft');
await change('live');
await until(()=>notice('请等待备份')&&here('demo'),'manual stays protected');
check(q('#m29-key')===privateInput&&privateInput.value==='unchanged-test-draft','early refusal cleared draft');
RadarUI.navigate('home');
check(!privateInput.value,'left private draft behind');
check(!dialog(),'no wait for manual backup');
await release(1);
check(here('demo'),'manual write never restarts switch');
const cycle=async()=>{
 await change('live');await until(()=>here('live'),'live');
 await change('demo');await until(()=>here('demo')&&busy(),'demo backup');
};
await cycle();
await start();
await release(2);
await until(()=>here('demo')&&!dialog()&&notice('备份未成功'),'failed backup');
check(q('main #home471'),'restored home');
await cycle();
await open('cloud50');
enter('capital','125000');
await click('main [data-a=switchDesk50]');
await until(dialog,'same page');
await release(3);
await until(()=>here('live')&&!dialog()&&q('main [name=capital]')?.value==='100000','live defaults');
check(RadarUI.here()==='cloud50'&&!RadarUI.state().cloudBadge50.id,'only destination, no authority');
await shot('ready');
""",
            prepare=prepare,
            configure=lambda win: win.updater.timer.stop(),
            timeout=93000,
        )
    finally:
        for gate in gates:
            gate.set()
    assert starts == [("demo", True), ("demo", False), ("demo", True), ("demo", True)], starts
    assert late == [(False, {"error": "程序正在退出，已停止接收请求"})] * 2, late
    net.assert_not_called()
    model.assert_not_called()
