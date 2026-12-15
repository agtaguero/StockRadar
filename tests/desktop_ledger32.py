"""Qt offline checks for membership, daily revisions, manual capture and cross-page links."""

import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import QApplication, QTimer, Window
from radar import timing
from radar.core import Core

SCRIPT = r"""
(async()=>{
  const q=s=>document.querySelector(s),all=s=>[...document.querySelectorAll(s)];
  const delay=ms=>new Promise(r=>setTimeout(r,ms));
  const check=(ok,why)=>{if(!ok)throw Error(why)};
  const until=async f=>{for(let n=0;n<150;n++){if(f())return;await delay(45)}throw Error('timeout '+f)};
  const click=async s=>{await until(()=>q(s)&&!q(s).disabled);q(s).click();await delay(45)};
  const act=(key,v)=>click('[data-l32="'+key+'"]'+(v==null?'':'[data-val="'+v+'"]'));
  const text=()=>q('#ledger32View')?.innerText||'';
  const ready=()=>q('#ledger32View:not([aria-busy]) #l32Results .l32-overview');
  const field=(id,v,event='change')=>{
    const el=q('#l32'+id);el.value=v;el.dispatchEvent(new Event(event,{bubbles:true}));
  };
  const submit=async()=>{
    check(!q('.l32-overview'),'stale results');
    await click('#l32Form [type=submit]');
  };
  const mode=async name=>{
    await click('[data-a=mode]');await click('[data-a=switch][data-v='+name+']');
    await until(()=>RadarUI.state().mode===name&&RadarUI.here()==='home');
  };
  const open=async params=>{RadarUI.navigate('ledger32',params);await until(ready)};
  const shot=async name=>{
    await until(ready);
    check(!/undefined|NaN|private-note/.test(text()),'unsafe content');
    for(const el of all('main,#ledger32View,#l32Results .panel,.l32-line,.l32-row,.l32-pool td,.l32-prices td')){
      check(el.scrollWidth<=el.clientWidth+1,'overflow '+el.className+' '+el.innerText.slice(0,65));
    }
    document.activeElement?.blur();q('#toast').textContent='';q('main').scrollTop=0;
    await delay(120);window.capture=name;await until(()=>!window.capture);
  };
  const row=code=>all('.l32-pool tbody tr').find(t=>t.innerText.includes(code))?.innerText||'';
  const date='2025-12-10',code='600519';

  await click('#nav [data-a=allPages41]');
  await click('aside [data-v=ledger32]');await until(ready);
  check(q('#l32Day').value==='2025-12-17'&&q('[data-l32=capture]').disabled,'demo and as-of');
  check(row('600036').includes('黑名单')&&row('688111').includes('科创板未开启'),'policy reasons');
  check(all('.l32-pool tbody tr').length===20&&text().includes('47 / 48'),'whole pool before pagination');
  await shot('ledger32');
  await act('tab','bars');await until(ready);
  check(q('#l32Code').value===code&&q('.l32-focus'),'default daily version');
  await act('tab','pool');await until(ready);
  await act('page',2);await until(ready);check(text().includes('2 / 3 页'),'paging');
  await act('filter','changed');await until(ready);
  check(all('.l32-pool tbody tr').length===4&&text().includes('仅当前可选'),'changes');
  await act('filter','excluded');await until(ready);check(row('600036').includes('黑名单'),'excluded');
  field('Pool','watch');await until(ready);
  check(row('002594').includes('已移出'),'removed member');
  field('Dates','2025-12-15');await until(ready);
  check(q('#l32Version').value==='2'&&row('600036').includes('黑名单'),'last of two');
  await shot('ledger32-watch');
  field('Version','1');await until(ready);
  check(!row('600036').includes('黑名单')&&row('600036').includes('可选'),'earlier edition');
  await act('bars','600036');await until(ready);
  await act('locate');await until(ready);
  check(q('#l32Version').value==='1'&&q('#l32Code').value==='600036','return to earlier edition');
  field('Code','','input');await submit();await until(ready);
  await act('day','2025-12-16');await until(ready);check(q('#l32Version').value==='1','next date');
  field('Pool','positions');await until(ready);check(row('002594').includes('已移出'),'earlier position');
  field('Day','2025-12-14','input');await submit();await until(ready);
  check(text().includes('未留档')&&!q('.l32-pool')&&q('.l32-metrics strong').innerText==='—','unknown date');
  await shot('ledger32-gap');
  await act('day','');await until(ready);
  await act('joint');await until(()=>q('#joint30Form [name=pool]')?.value==='positions');
  await open({tab:'pool',pool:'watch',date,code});
  check(all('.l32-pool tbody tr').length===1&&row(code),'exact member');
  await act('replay');await until(()=>q('[data-r32=pick][data-val=watch][aria-pressed=true]'));
  await open({tab:'pool',pool:'watch',date,code});
  await act('bars',code);await until(ready);
  check(q('#l32Code').value===code&&q('#l32Day').value===date,'member to bar');
  const focus=()=>q('.l32-focus').innerText;
  check(focus().includes('1,449.00')&&focus().includes('1,456.09')&&focus().includes('2025-12-11 16:10:00'),'revised close');
  check(all('.l32-change').length===2&&focus().includes('不计入当日信号'),'late evidence');
  await shot('ledger32-bars');
  await act('pick',1);
  check(!focus().includes('1,456.09')&&focus().includes('第 1 版'),'selected previous');
  await act('locate');await until(ready);
  check(q('#l32Pool').value==='watch'&&q('#l32Day').value===date&&row(code),'back to members');
  await open({tab:'bars',code,day:date,version:1});
  check(focus().includes('第 1 版')&&!focus().includes('1,456.09'),'exact version');
  await act('history');await until(()=>q('.h30-evidence'));
  check(q('#h30Day').value===date&&q('#h30Code').value===code,'to archive');
  await click('[data-h30=ledger]');await until(ready);
  await act('clear');await until(ready);check(q('.l32-pager')&&q('#l32Day').value==='','all dates');
  await act('page',2);await until(ready);check(text().includes('2 / 9 页'),'bar paging');
  await act('revised','multi');await until(ready);
  check(all('button.l32-row').length===4&&text().includes('2025-11-25'),'multiple revision dates');
  await shot('ledger32-revisions');
  field('Code','bad','input');await submit();await until(()=>q('#ledger32View [role=alert]'));
  check(!q('.l32-focus'),'error hides data');
  await act('reset');await until(ready);
  field('Day','2025-12-14','input');await submit();await until(ready);
  check(text().includes('未找到匹配的日线')&&!q('.l32-focus'),'empty bar');
  await act('clear');await until(ready);
  await act('joint');await until(()=>q('#joint30Form [name=codes]')?.value===code);

  await mode('live');await open({tab:'pool',pool:'watch'});
  check(q('#l32Day').value==='2026-12-11'&&!q('[data-l32=capture]').disabled,'capture enabled');
  check(q('#l32Version').value==='1'&&text().includes('自动留档')&&!text().includes('600519'),'initial live snapshot');
  await shot('ledger32-live');
  await act('capture');await until(ready);
  check(q('#l32Version').value==='2'&&text().includes('手动留档')&&row('600022'),'manual snapshot');
  await act('capture');await until(ready);check(q('#l32Version').value==='2','deduplicate');
  await shot('ledger32-manual');
  await until(()=>ready()&&q('#l32Version')?.value==='3');
  check(row('600021').includes('黑名单')&&text().includes('自动留档'),'automatic update');
  await open({tab:'bars',day:'2026-12-10',code:'600022'});
  check(focus().includes('删除')&&focus().includes('不再沿用')&&!q('b.injected'),'removed prices');
  check(q('.l32-bar-metrics h2').textContent==='600022','missing security name');
  await act('pick',1);check(focus().includes('11.00')&&!q('b.injected'),'escaped source');
  await shot('ledger32-deleted');
  // Polling is stopped. Two changes in the same second must each be visible.
  await RadarUI.call('settings',{growth:true});
  await RadarUI.call('settings',{growth:false});
  const intermediate=await RadarUI.call('pool32',{pool:'watch',version:4});
  const latest=await RadarUI.call('pool32',{pool:'watch'});
  check(intermediate.growth&&!latest.growth&&latest.version===5&&latest.seen===intermediate.seen,
    'quick settings changes between polls');
  await mode('demo');await open({});
  check(q('#l32Pool').value==='local'&&!text().includes('600022')&&q('#l32Day').value==='2025-12-17','mode reset');
  window.answer='OK';
})().catch(e=>{window.capture='ledger32-error';window.answer=String(e)+' '+e.stack+' '+
  document.querySelector('main').innerText.slice(0,720)+' '+document.querySelector('#toast').innerText});
"""


def run():
    closed = datetime(2026, 12, 11, 16, 5, 1, 123456)
    with (
        tempfile.TemporaryDirectory() as folder,
        patch.object(timing, "now", return_value=closed),
        patch("main.now", return_value=closed),
        patch("radar.core.now", return_value=closed),
        patch("radar.feeds.urlopen", side_effect=AssertionError("network")) as feed,
        patch("radar.flowfeeds28.urlopen", side_effect=AssertionError("network")) as flow,
        patch("radar.statements28._read", side_effect=AssertionError("network")) as finance,
        patch("radar.calendar17.build_opener", side_effect=AssertionError("network")) as calendar,
    ):
        for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
            os.environ[key] = folder
        core = Core(folder)
        core.switch("live")
        core.mutate("settings", dict(auto=False))
        core.db.watch("600021", "自选", "private-note")
        bar = dict(date="2026-12-10", open=10, high=11, low=10, close=11, volume=120000, amount=1250000)
        core.db.save_bars("600022", [bar], source="<b class='injected'>本地导入</b>")
        with core.db.connection as db:
            db.execute("DELETE FROM bars WHERE code='600022'")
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
            if name and os.environ.get("SR_SHOTS"):
                directory = Path(os.environ["SR_SHOTS"])
                directory.mkdir(parents=True, exist_ok=True)
                assert win.grab().save(str(directory / (name + ".png")))
            if name == "ledger32-live":
                win.bridge.core.db.watch("600022", "自选")
            elif name == "ledger32-manual":
                win.bridge.core.db.watch("600021", "黑名单")
                win.bridge.capture_pool(closed)
            if answer:
                results.append(answer)
                win.quit()
            else:
                QTimer.singleShot(80, poll)

        def poll():
            page.runJavaScript(
                "(()=>{const n=window.capture||'';window.capture='';return JSON.stringify([n,window.answer||''])})()",
                result,
            )

        QTimer.singleShot(800, lambda: page.runJavaScript(SCRIPT))
        QTimer.singleShot(1000, poll)
        QTimer.singleShot(45000, win.quit)
        app.exec()
        assert results == ["OK"], results
        for source in (feed, flow, finance, calendar):
            source.assert_not_called()


if __name__ == "__main__":
    run()
    print("desktop_ledger32 OK")
