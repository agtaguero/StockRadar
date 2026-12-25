"""Exercise the condition editor and result snapshots in an offline Qt profile."""

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import QApplication, QTimer, Window
from radar import rules21
from radar.core import Core

SCRIPT = r"""
(async () => {
  const q=s=>document.querySelector(s), count=s=>document.querySelectorAll(s).length;
  const check=(v,t)=>{if(!v)throw Error(t)};
  const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const until=async fn=>{
    for(let i=0;i<120;i++){if(fn())return;await wait(55)}
    throw Error('Timeout '+fn)
  };
  const ready=()=>until(()=>!q('#rules21View[aria-busy]'));
  const click=async selector=>{
    await until(()=>q(selector));
    check(!q(selector).disabled,'disabled '+selector);
    q(selector).click();
    await wait(35);await ready();
  };
  const set=async (selector,value)=>{
    const field=q(selector);
    check(field,'missing '+selector);
    field.value=value;
    field.dispatchEvent(new Event('input',{bubbles:true}));
    field.dispatchEvent(new Event('change',{bubbles:true}));
    await ready();
  };
  const act=(name,value)=>click('[data-r21='+name+']'+(value==null?'':'[data-val="'+value+'"]'));
  const shot=async name=>{
    document.activeElement?.blur();
    if(window.saveShots)await until(()=>!q('#toast').innerText);
    await wait(window.saveShots?260:35);
    for(const item of document.querySelectorAll('main,#q21Results,.q21-grid,.q21-editor .panel,.q21-line,.q21-toolbar,.q21-kpi,.q21-evidence,#q21Dialog[open]')){
      check(item.scrollWidth<=item.clientWidth+1,'overflow '+name+' '+item.className);
    }
    if(window.saveShots){window.capture=name;await until(()=>!window.capture)}
  };
  const rows=()=>count('.q21-result');
  const first=()=>q('.q21-stock small').textContent;
  const name=async value=>{
    await set('#q21Dialog input',value);
    await click('#q21Dialog [type=submit]');
  };
  const list=async()=> (await RadarUI.call('rules21')).rules;
  RadarUI.navigate('rules21');await new Promise(r=>setTimeout(r,150));
  await until(()=>q('.q21-result'));
  check(rows()===5&&count('.q21-result[open] .q21-check')===3,'short template');
  check(q('.q21-kpi').innerText.includes('45'),'sample');
  check(q('.q21-result[open] .q21-check').innerText.includes('2%'),'condition');
  await shot('rules21');
  await act('filter','all');
  check(rows()===24,'page 1');
  await act('sort','code');
  check(first()==='000001','code asc');
  await act('page','2');
  check(rows()===21,'page 2');
  await act('sort','code');
  check(first().startsWith('6'),'code desc');
  await set('#q21Picker','t1');
  check(rows()===12&&count('[data-line]')===4,'swing template');
  await act('new');
  await set('[name=days]','0');
  await act('run');
  check(q('#q21Error').innerText.includes('周期'),'period validation');
  await set('[name=metric]','close');
  await set('[name=value]','0');
  await act('add');
  await set('[data-line="1"] [name=metric]','change');
  await set('[data-line="1"] [name=op]','<');
  await set('[data-line="1"] [name=value]','-60');
  await act('run');
  check(rows()===0,'all');
  await act('logic','any');
  check(!q('#q21Stale').hidden,'snapshot marker');
  await act('run');
  check(rows()===24&&q('#q21Stale').hidden,'any');
  await act('add');await act('remove','2');
  check(count('[data-line]')===2,'remove');
  await act('save');
  await name('收盘 <img src=x> & "双引号"');
  check(!q('#rules21View img')&&q('#q21Picker').value.startsWith('r'),'escape');
  check((await list())[0].name==='收盘 <img src=x> & "双引号"','persist');
  await act('rename');await name('我的规则');
  check((await list())[0].name==='我的规则','rename');
  await act('copy');await name('我的规则');
  check(q('#q21Dialog [role=alert]').innerText.includes('同名'),'duplicate name');
  await name('临时副本');
  check((await list()).length===2,'save as');
  await act('delete');await act('cancel');
  check((await list()).length===2,'cancel');
  await act('delete');await click('#q21Dialog [type=submit]');
  check((await list()).length===1,'delete');
  await set('#q21Picker','r'+(await list())[0].id);
  await set('[name=value]','1');
  await act('save');
  check((await list())[0].conditions[0].value===1,'update');
  await set('#q21Pool','positions');await act('run');
  check(rows()===3,'positions');
  await set('#q21Pool','watch');await act('run');
  check(rows()===8,'watchlist');
  await set('#q21Pool','custom');await set('#q21Codes','<invalid>');
  await act('run');
  check(!q('#q21Error').hidden,'invalid codes');
  await set('#q21Codes','000001,600519');
  await set('#q21Day','2025-12-16');
  await act('run');
  check(rows()===2&&first()==='600519'&&q('#q21Results').innerText.includes('2025-12-16'),'custom');
  await shot('rules21-custom');
  await click('#q21Results [data-a=watch]');
  check(q('#overlay input[name=code]').value==='600519','watch stock');
  await click('#overlay [data-a=close]');
  await click('#q21Results [data-a=reviewFrom20]');
  await until(()=>q('.rv-stock'));
  check(q('.rv-stock').innerText.includes('600519'),'diagnose stock');
  RadarUI.navigate('rules21');await new Promise(r=>setTimeout(r,150));
  check(rows()===2&&q('#q21Codes').value==='000001,600519','restore');
  await set('#q21Day','2020-01-02');await act('run');
  await act('filter','missing');
  check(rows()===2&&q('.q21-check').innerText.includes('缺少'),'missing data');
  await act('latest');await act('run');
  await set('[name=value]','1000000');
  const navigate=RadarUI.navigate;
  await act('study');
  await until(()=>q('#study22Form [name=codes]'));
  const study=q('#study22Form').elements;
  check(study.pool.value==='custom'&&study.codes.value==='000001,600519'&&
    study.end.value==='2025-12-17'&&q('.s22-criterion b').textContent.includes('1元'),'send executed snapshot');
  await click('[data-s22=edit]');
  await ready();
  check(q('[name=value]').value==='1'&&rows()===2,'restore study rule');
  const call=RadarUI.call;
  // Delay just the response so navigation and resets exercise the real render lifecycle.
  const delayScreen=async()=>{
    let resolve;
    RadarUI.call=(op,args)=>op!=='screen21'?call(op,args):new Promise(done=>{
      call(op,args).then(data=>{resolve=()=>done(data)});
    });
    q('[data-r21=run]').click();
    await until(()=>resolve);
    RadarUI.call=call;
    return resolve;
  };
  const complete=await delayScreen();
  navigate('home');navigate('rules21');
  check(q('#rules21View').inert,'block overlapping runs');
  complete();await ready();
  check(rows()===2&&!q('#rules21View').inert,'return after delayed result');
  const previous=await delayScreen();
  navigate('home');resetRules21();navigate('rules21');await ready();
  previous();await wait(70);
  check(rows()===5&&q('#q21Pool').value==='local','ignore stale response after reset');
  window.outcome='OK';
})().catch(e=>{
  window.capture='rules21-error';
  window.outcome=[e.message,e.stack,document.querySelector('main').innerText.slice(0,850),
    document.querySelector('#toast').innerText].join(' ');
});
"""


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("radar.feeds.urlopen", side_effect=AssertionError("network")) as feed,
        patch("radar.sectors.urlopen", side_effect=AssertionError("network")) as sectors,
        patch("radar.calendar17.build_opener", side_effect=AssertionError("network")) as calendar,
    ):
        os.environ.update(XDG_CONFIG_HOME=folder, XDG_DATA_HOME=folder, XDG_CACHE_HOME=folder)
        shots = os.getenv("SR_SHOTS")
        if shots:
            Path(shots).mkdir(parents=True, exist_ok=True)
        app = QApplication([])
        win = Window(folder)
        win.resize(int(os.getenv("SR_TEST_WIDTH", "1440")), int(os.getenv("SR_TEST_HEIGHT", "960")))
        original = win.bridge.core.db.bars("600519")
        win.show()
        page = win.view.page()
        results = []

        def result(value):
            name, outcome = json.loads(value or '["",""]')
            if name and shots:
                assert win.grab().save(str(Path(shots) / (name + ".png")))
            if outcome:
                results.append(outcome)
                win.quit()
            else:
                QTimer.singleShot(70, poll)

        def poll():
            page.runJavaScript(
                "(()=>{const n=window.capture||'';window.capture='';return JSON.stringify([n,window.outcome||''])})()",
                result,
            )

        script = "window.saveShots=" + json.dumps(bool(shots)) + ";" + SCRIPT
        QTimer.singleShot(750, lambda: page.runJavaScript(script))
        QTimer.singleShot(950, poll)
        QTimer.singleShot(35000, win.quit)
        app.exec()
        assert results == ["OK"], results
        reopened = Core(folder)
        try:
            assert original == reopened.db.bars("600519")
            assert rules21.request(reopened, "rules21", {})["rules"][0]["name"] == "我的规则"
        finally:
            reopened.db.close()
        feed.assert_not_called()
        sectors.assert_not_called()
        calendar.assert_not_called()
        print("desktop_rules21 OK")
