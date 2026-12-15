"""Qt WebEngine integration for the monthly calendar, archive links and daily coverage."""

import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import QApplication, QTimer, Window
from radar import calendar31, timing
from radar.core import Core

SCRIPT = r"""
(async()=>{
  const q=s=>document.querySelector(s),all=s=>[...document.querySelectorAll(s)];
  const delay=ms=>new Promise(r=>setTimeout(r,ms));
  const check=(ok,why)=>{if(!ok)throw Error(why)};
  const until=async f=>{for(let n=0;n<150;n++){if(f())return;await delay(50)}throw Error('timeout '+f)};
  const click=async selector=>{await until(()=>q(selector)&&!q(selector).disabled);q(selector).click();await delay(60)};
  const act=(key,v='')=>click('[data-c31="'+key+'"]'+(v?'[data-val="'+v+'"]':''));
  const nav=page=>click('aside [data-v="'+page+'"]');
  const body=()=>q('#calendar31View')?.innerText||'';
  const ready=()=>q('#calendar31View:not([aria-busy]) #c31Details')&&!q('#c31Details [role=status]');
  const change=(id,v)=>{const el=q(id);el.value=v;el.dispatchEvent(new Event('change',{bubbles:true}))};
  const shot=async name=>{
    await until(ready);
    for(const el of all('main,#calendar31View .panel,.c31-line,.c31-track,.c31-cell,.c31-table td')){
      check(el.scrollWidth<=el.clientWidth+1,'overflow '+el.className+' '+el.id+' '+el.innerText.slice(0,50));
    }
    check(!/undefined|NaN|fixture-private/.test(body()),'unsafe content');
    document.activeElement?.blur();q('main').scrollTop=0;await delay(130);
    window.capture=name;
    await until(()=>!window.capture);
  };
  const mode=async name=>{
    await click('[data-a=mode]');await click('[data-a=switch][data-v='+name+']');
    await until(()=>RadarUI.state().mode===name&&RadarUI.here()==='home');
    await click('#nav [data-a=allPages41]');
  };
  await click('#nav [data-a=allPages41]');
  await nav('calendar31');await until(ready);
  check(q('#c31Month').value==='2025-12'&&body().includes('104 / 104'),'default monthly summary');
  check(all('.c31-cell').length===31&&all('.c31-cell:enabled').length===13,'session count');
  check(q('[data-val="2025-12-18"]').disabled&&q('[data-val="2025-12-13"]').disabled,'future and weekend');
  check(q('[data-val="2025-12-17"]').getAttribute('aria-pressed')==='true','last session selected');
  check(all('.c31-track polyline').length===5&&q('#c31Value-complete').textContent==='100.0%','trend');
  await shot('calendar31');
  const spark=q('.c31-spark'),box=spark.getBoundingClientRect();
  spark.dispatchEvent(new PointerEvent('pointermove',{bubbles:true,clientX:box.left+box.width/2}));
  check(q('#c31Point').innerText.startsWith('2025-12-0'),'trend pointer');
  await act('day','2025-12-08');await until(ready);
  check(q('.c31-heading').innerText.includes('2025-12-08'),'date detail');
  await act('filter','missing');await until(()=>body().includes('没有缺项'));
  await act('filter','all');await until(ready);
  await act('history','600519|report');
  await until(()=>q('#h30Day')?.value==='2025-12-08'&&q('[data-h30=kind].selected')?.dataset.value==='report');
  check(q('#h30Code').value==='600519','archive code');
  await nav('calendar31');await until(ready);
  await act('joint','600519');await until(()=>q('#joint30Form [name=codes]')?.value==='600519');
  await nav('calendar31');await until(ready);
  await act('go','schedule31');await until(()=>q('#schedule31View'));
  await nav('calendar31');await until(ready);
  await act('scope','watch');await until(ready);
  await act('scope','positions');await until(ready);
  await act('scope','single');await until(ready);
  check(q('#c31Code').value==='600519','single stock');
  await act('month','-1');await until(ready);
  check(q('#c31Month').value==='2025-11','previous month');
  await act('month','1');await until(ready);
  change('#c31Month','2025-10');await until(()=>ready()&&q('[data-val="2025-10-01"]'));
  check(q('[data-val="2025-10-01"]').disabled&&q('[data-val="2025-10-09"]').disabled===false,'holiday');
  await act('window','120');await until(ready);
  const chart=q('#c31Chart');
  check(chart.getAttribute('aria-valuemax')==='119','window');
  const key=k=>chart.dispatchEvent(new KeyboardEvent('keydown',{key:k,bubbles:true}));
  key('Home');key('ArrowRight');
  check(chart.getAttribute('aria-valuenow')==='1','trend keyboard');
  const start=q('#c31Point').textContent;
  await act('locate');await until(()=>ready()&&q('.c31-heading').innerText.includes(start));
  check(q('#c31Month').value===start.slice(0,7),'cross-month lookup');
  change('#c31Month','2025-04');await until(()=>ready()&&q('[data-val="2025-04-01"]'));
  check(q('.c31-cell.c31-none')&&q('.c31-cell.c31-full'),'months with gaps');
  check(body().includes('5 / 21 个样本齐全')&&body().includes('21 / 21'),'different denominators');
  await act('day',q('.c31-cell.c31-none').dataset.val);await until(ready);
  check(q('.c31-no')&&body().includes('当时无可用'),'reason');
  await shot('calendar31-gaps');
  change('#c31Year','2024');await until(()=>ready()&&q('[data-val="2024-04-01"]'));
  check(q('#c31Year').value==='2024'&&q('#c31Month').value==='2024-04','year selection');
  await act('latest');await until(ready);
  check(q('#c31Month').value==='2025-12','latest month');
  await mode('live');await nav('calendar31');await until(ready);
  check(body().includes('没有股票')&&!q('#c31Chart')&&!body().includes('100.0%'),'empty live pool');
  check(q('.c31-summary strong').innerText==='—','empty denominator');
  await shot('calendar31-empty');
  await click('#c31Form [type=submit]');await until(()=>ready()&&q('.c31-pager'));
  check(body().includes('21 只')&&!body().includes('600036')&&q('.c31-summary strong').innerText==='0.0%','real zero');
  check(all('.c31-table tbody tr').length===20&&q('.c31-table .c31-no'),'missing daily page');
  await act('page','2');await until(()=>ready()&&all('.c31-table tbody tr').length===1);
  check(body().includes('600021'),'second page');
  await shot('calendar31-missing');
  await act('scope','single');await until(ready);
  change('#c31Code','600036');await click('#c31Form [type=submit]');
  await until(()=>q('#calendar31View [role=alert]')&&body().includes('黑名单'));
  change('#c31Code','600022');await click('#c31Form [type=submit]');
  await until(()=>q('#c31Progress'));await nav('home');await nav('calendar31');
  await act('stop');await until(()=>body().includes('已取消'));
  await act('reset');await until(ready);
  await mode('demo');await nav('calendar31');await until(ready);
  check(body().includes('104 / 104')&&!body().includes('600021'),'mode reset');
  RadarUI.navigate('calendar31',{code:'600519',day:'2025-09-11',window:60});
  await until(()=>ready()&&q('.c31-heading').innerText.includes('2025-09-11'));
  check(q('#c31Code').value==='600519'&&q('#c31Chart').getAttribute('aria-valuemax')==='59','deep link');
  window.answer='OK';
})().catch(e=>{window.capture='calendar31-error';window.answer=String(e)+' '+e.stack+' '+
    document.querySelector('main').innerText.slice(0,750)+' '+document.querySelector('#toast').innerText});
"""


if __name__ == "__main__":
    compute = calendar31.compute

    def timed_compute(path, params, cancel, progress):
        if params["code"] == "600022":
            cancel.wait(12)
        return compute(path, params, cancel, progress)

    with (
        tempfile.TemporaryDirectory() as folder,
        patch.object(calendar31, "compute", side_effect=timed_compute),
        patch.object(timing, "now", return_value=datetime(2026, 12, 13, 12)),
        patch("radar.feeds.urlopen", side_effect=AssertionError("network")) as network,
    ):
        for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
            os.environ[key] = folder
        core = Core(folder)
        core.switch("live")
        core.mutate("settings", dict(auto=False))
        core.switch("demo")
        core.db.close()
        app = QApplication([])
        win = Window(folder)
        win.resize(int(os.getenv("SR_TEST_WIDTH", "1440")), int(os.getenv("SR_TEST_HEIGHT", "960")))
        win.show()
        page = win.view.page()
        results = []

        def result(raw):
            name, answer = json.loads(raw or '["",""]')
            if name and os.environ.get("SR_SHOTS"):
                directory = Path(os.environ["SR_SHOTS"])
                directory.mkdir(parents=True, exist_ok=True)
                assert win.grab().save(str(directory / (name + ".png")))
            if name == "calendar31-empty":
                db = win.bridge.core.db
                for i in range(1, 22):
                    db.watch(f"6000{i:02}", "自选", "fixture-private")
                db.position("600001", 15, 100)
                db.watch("600036", "黑名单")
                db.position("600036", 15, 100)
            if answer:
                results.append(answer)
                win.quit()
            else:
                QTimer.singleShot(90, poll)

        def poll():
            page.runJavaScript(
                "(()=>{const n=window.capture||'';window.capture='';return JSON.stringify([n,window.answer||''])})()",
                result,
            )

        QTimer.singleShot(800, lambda: page.runJavaScript(SCRIPT))
        QTimer.singleShot(1000, poll)
        QTimer.singleShot(40000, win.quit)
        app.exec()
        assert results == ["OK"], results
        network.assert_not_called()
        print("desktop_calendar31 OK")
