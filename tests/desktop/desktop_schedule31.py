"""Offline Qt acceptance of scheduled updates, reminders and journal links."""

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from threading import Event
from unittest.mock import patch

from radar.app.core import Core
from radar.base import timing
from radar.market import quotes as feeds
from radar.market import watchlist_refresh
from tests.support.desktop_kit import QApplication, QTimer, Window, start_when_ready

SCRIPT = r"""
(async()=>{
  const q=selector=>document.querySelector(selector), sleep=ms=>new Promise(done=>setTimeout(done,ms));
  const check=(ok,label)=>{if(!ok)throw Error(label)};
  const until=async f=>{for(let i=0;i<160;i++){if(f())return;await sleep(40)}throw Error('Timeout '+f)};
  const click=async selector=>{await until(()=>q(selector)&&!q(selector).disabled);q(selector).click();await sleep(60)};
  const nav=page=>{RadarUI.navigate(page);return new Promise(r=>setTimeout(r,120))};
  const act=(key,id='')=>click('[data-s31="'+key+'"]'+(id?'[data-id="'+id+'"]':''));
  const mode=async key=>{
    await click('[data-a=mode]');await click('[data-a=switch][data-v='+key+']');
    await until(()=>RadarUI.state().mode===key&&!q('#shell').inert);
  };
  const ready=()=>q('#schedule31View:not([aria-busy]) #s31Editor');
  const text=()=>q('#schedule31View')?.innerText||'';
  const set=(id,value)=>{
    const el=q('#s31'+id);el.value=value;el.dispatchEvent(new Event('change',{bubbles:true}));
  };
  const step=async name=>{window.capture=name;await until(()=>!window.capture)};
  const shot=async name=>{
    await until(()=>ready());
    for(const el of document.querySelectorAll('main,#schedule31View,#schedule31View .panel,.s31-row,.s31-stats')){
      check(el.scrollWidth<=el.clientWidth+1,'overflow '+el.id+' '+el.className);
    }
    check(!/undefined|NaN|fixture-private/.test(text()),'unexpected content');
    document.activeElement?.blur();
    await sleep(100);await step('schedule31-'+name);
  };
  const calls=[],request=RadarUI.call;
  RadarUI.call=(op,args={})=>{
    if(['saveSchedule31','saveUpdates63','retrySchedule31','dismissSchedule31','stopRefresh30','refresh30'].includes(op))
      calls.push([op,args]);
    return request(op,args);
  };
  await nav('schedule31');
  await until(()=>ready());
  check(q('#s31Enabled').disabled&&q('[data-s31=save]').disabled&&text().includes('示例数据'),'demo');
  q('#s31Enabled').click();q('[data-s31=save]').click();
  await shot('demo');
  await mode('live');await nav('schedule31');
  await until(()=>ready());
  check(!q('#s31Enabled').checked&&!q('#s31Retry').checked&&q('#s31Retry').disabled,'defaults');
  check(q('#s31Hour').value==='16'&&q('#s31Minute').value==='30'&&q('#s31Total').innerText==='0 只','empty');
  check(q('#s31Hour').options.length===9&&q('#s31Minute').options.length===60,'post-close choices');
  await shot('empty');
  await step('seed');await act('reload');await until(()=>ready());
  check(q('#s31Total').innerText==='2 只','deduplicate and exclude blocked symbols');
  await act('scope','positions');
  check(q('#s31Total').innerText==='2 只','manual positions');
  await click('#s31Enabled');await click('#s31Retry');await act('undo');
  check(q('[data-s31=scope].on').dataset.id==='all'&&!q('#s31Enabled').checked,'undo');
  await act('scope','watch');
  check(q('#s31Total').innerText==='1 只','watch list');
  await click('#s31Enabled');await click('#s31Retry');
  set('Minute','31');
  await act('reload');await until(()=>ready());
  check(!calls.length&&q('#s31Minute').value==='31'&&q('#s31Retry').checked,'unsaved draft');
  await act('save');await until(()=>ready()&&q('#s31Runtime').innerText.includes('16:31'));
  await shot('saved');
  await step('due');
  await until(()=>q('#s31Progress')?.innerText.includes('1 / 5'));
  await shot('running');
  set('Hour','19');
  await step('finish');
  await until(()=>ready()&&q('.s31-alert [data-id="1"]'));
  check(q('#s31Hour').value==='19'&&q('#s31Runtime').innerText.includes('16:31'),'draft survives finish');
  await act('undo');
  check(text().includes('17:01')&&text().includes('失败 1')&&text().includes('缺项 3'),'retry notice');
  check(q('#local [data-section=setup] small')?.innerText==='1','sidebar alert');
  await shot('failed');
  await click('[data-a=inbox]');
  check(q('main').innerText.includes('自动更新提醒'),'reminder center');
  await click('main [data-a=nav][data-v=schedule31]');await until(()=>ready());
  await click('.s31-alert [data-s31=log]');
  await until(()=>q('#q30Run')?.value==='1');
  check(q('#q30Rows').innerText.includes('HTTP 503')&&!q('main').innerText.includes('fixture-private'),'journal');
  await nav('schedule31');await until(()=>ready());
  await step('later');
  await until(()=>ready()&&q('.s31-alert [data-id="2"]')&&!q('#s31Progress'));
  check(text().includes('共 4 项')&&q('.s31-alert').innerText.includes('自动重试'),'one automatic retry');
  await shot('retried');
  await step('block');
  await act('retry','2');await until(()=>q('#s31Progress')?.innerText.includes('1 / 4'));
  await act('stop');
  await until(()=>ready()&&q('.s31-alert [data-id="3"]')&&text().includes('已停止'));
  check(text().includes('跳过 4')&&text().includes('手动重试'),'stop');
  await shot('stopped');
  await act('dismiss','3');await until(()=>ready()&&!q('.s31-alert'));
  check(!q('#local [data-section=setup] small')&&text().includes('最近批次 #3'),'dismiss preserves history');
  await act('calendar');
  await until(()=>q('#calendar31View [data-c31=scope].on')?.dataset.val==='watch');
  await until(()=>q('.c31-overview'));
  await nav('schedule31');await until(()=>ready());
  await mode('demo');await nav('schedule31');await until(()=>ready());
  check(!q('.s31-last')&&q('#s31Enabled').disabled&&!q('#s31Retry').checked,'isolated database');
  await mode('live');await nav('schedule31');await until(()=>ready());
  check(q('#s31Enabled').checked&&q('#s31Retry').checked&&q('#s31Minute').value==='31','restored settings');
  await click('#s31Enabled');
  check(!q('#s31Retry').checked&&q('#s31Retry').disabled,'opt-out');
  await act('save');await until(()=>ready()&&text().includes('未启用'));
  const writes=calls.map(([op,x])=>{
    if(op!=='saveUpdates63')return [op,x];
    check(!x.consent&&x.revision&&!x.selection.background&&!x.selection.ledger&&!x.selection.minutes,'window only');
    const {enabled,scope,time,autoRetry}=x.selection;
    return [op,{enabled,scope,time,autoRetry}];
  });
  check(JSON.stringify(writes)===JSON.stringify([
    ['saveUpdates63',{enabled:true,scope:'watch',time:'16:31',autoRetry:true}],
    ['retrySchedule31',{id:2}],['stopRefresh30',{id:3}],['dismissSchedule31',{id:3}],
    ['saveUpdates63',{enabled:false,scope:'watch',time:'16:31',autoRetry:false}]
  ]),'unexpected writes '+JSON.stringify(calls));
  window.outcome='OK';
})().catch(e=>{window.capture='schedule31-error';window.outcome=String(e)+' '+e.stack+' '+
  document.querySelector('main').innerText.slice(0,850)+' '+document.querySelector('#toast').innerText});
"""


def fetch(code, kind, target, token):
    if kind == "quote":
        while not gate.wait(0.05):
            if token.is_set():
                return []
    if kind == "stock":
        raise feeds.FeedError("HTTP 503 fixture-private")
    if kind == "value":
        return [
            dict(
                code=code,
                kind=kind,
                name="离线样本",
                period=target,
                observed=timing.now().isoformat(" ", timespec="seconds"),
                notice=None,
                source="测试",
                pe=18.5,
                pb=3,
            )
        ]
    return []


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch.object(watchlist_refresh, "_fetch", side_effect=fetch) as provider,
        patch.object(watchlist_refresh, "INTERVAL", 0),
        patch.object(timing, "now", return_value=datetime(2026, 12, 11, 16, 29)) as clock,
        patch("radar.app.web_bridge.now", clock),
        patch("radar.app.core.now", clock),
        patch("radar.market.quotes.urlopen", side_effect=AssertionError("network")) as network,
    ):
        for key in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"):
            os.environ[key] = folder
        gate = Event()
        core = Core(folder)
        core.switch("live")
        core.mutate("settings", dict(auto=False))
        core.switch("demo")
        core.db.close()
        app = QApplication([])
        win = Window(folder)
        win.bridge.timer.stop()
        win.resize(int(os.getenv("SR_TEST_WIDTH", "1440")), int(os.getenv("SR_TEST_HEIGHT", "960")))
        win.show()
        page = win.view.page()
        results = []

        def result(raw):
            name, answer = json.loads(raw or '["",""]')
            if name == "seed":
                db = win.bridge.core.db
                db.watch("600519", "自选", "fixture-private")
                db.position("600519", 10, 100)
                db.position("000001", 11, 200)
                db.watch("600036", "黑名单")
                db.position("600036", 12, 300)
            elif name in ("due", "later"):
                hour, minute = (16, 31) if name == "due" else (17, 1)
                clock.return_value = datetime(2026, 12, 11, hour, minute)
                win.bridge.plus.desks[watchlist_refresh].poll(clock())
            elif name == "finish":
                gate.set()
            elif name == "block":
                gate.clear()
            elif name and os.environ.get("SR_SHOTS"):
                target = Path(os.environ["SR_SHOTS"])
                target.mkdir(parents=True, exist_ok=True)
                assert win.grab().save(str(target / (name + ".png")))
            if answer:
                results.append(answer)
                win.quit()
            else:
                QTimer.singleShot(60, poll)

        def poll():
            page.runJavaScript(
                "(()=>{const n=window.capture||'';window.capture='';return JSON.stringify([n,window.outcome||''])})()",
                result,
            )

        start_when_ready(page, SCRIPT, poll)
        QTimer.singleShot(40000, win.quit)
        app.exec()
        gate.set()
        assert results == ["OK"], results
        network.assert_not_called()
        calls = [c.args[:2] for c in provider.call_args_list]
        assert {code for code, _ in calls} == {"600519"}
        assert [kind for _, kind in calls] == [
            "quote",
            "bars",
            "stock",
            "value",
            "report",
            "quote",
            "bars",
            "stock",
            "report",
            "quote",
        ]
        print("desktop_schedule31 OK")
