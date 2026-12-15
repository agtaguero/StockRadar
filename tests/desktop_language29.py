"""Qt WebChannel test. Uses a fresh simulated database and forbids network access."""

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import QApplication, QTimer, Window

SCRIPT = r"""
(async () => {
  const q=s=>document.querySelector(s),wait=ms=>new Promise(r=>setTimeout(r,ms));
  const check=(ok,t)=>{if(!ok)throw Error(t)};
  const until=async f=>{
    for(let i=0;i<120;i++){if(f())return;await wait(65)}
    throw Error('Timeout '+f)
  };
  const click=async s=>{await until(()=>q(s));q(s).click();await wait(70)};
  const ready=()=>until(()=>q('#language29View:not([aria-busy]) #l29Text'));
  async function action(key,v){
    await click('[data-l29="'+key+'"]'+(v==null?'':'[data-val="'+v+'"]'));
    await ready();
  }
  function input(text){
    const el=q('#l29Text');
    el.value=text;el.dispatchEvent(new Event('input',{bubbles:true}));
  }
  async function shot(name){
    for(const p of document.querySelectorAll('main,#language29View .panel,.l29-grid,.l29-row')){
      check(p.scrollWidth<=p.clientWidth+1,'overflow '+p.className+' '+p.scrollWidth);
    }
    await wait(180);window.capture=name;await until(()=>!window.capture);
  }
  await click('#nav .w50-nav-options [data-a=allPages41]');
  await click('aside [data-v=language29]');await ready();
  await shot('language29-start');
  check(!q('.l29-stock')&&q('.l29-term')&&q('[data-l29=run]'),'manual confirmation');
  await action('run');
  check(q('.l29-stock')&&q('.l29-check').innerText.includes('实测'),'local results');
  await shot('language29');
  await action('filter','all');await action('page',2);
  check(document.querySelectorAll('.l29-stock').length===21,'all stocks');
  await action('run','sell');check(q('#l29Results h2').innerText.includes('卖出'),'sell');
  for(let i=1;i<5;i++){
    await action('example',i);check(q('[data-l29=run]'),'valid example '+i);
    if(i>=3){
      check(!q('[data-l29=test]')&&!q('[data-l29=edit]'),'snapshots locked');
      await action('run');
      check(q('.l29-stock')&&q('.l29-check'),'snapshot');
    }
  }
  await shot('language29-funds');
  await action('example',5);
  let sent=false;
  window.requestModel29=async()=>{sent=true;throw Error('unexpected model request')};
  await action('model');
  check(!sent&&!q('[role=alert]')&&q('[data-l29=joint]')&&q('[data-l29=run]'),'local mixed conditions');
  const draft=q('.l29-plan').innerText;
  check(['跌破10日均线','主力净流入','净资产收益率','未发送给模型','止损 6%'].every(t=>draft.includes(t)),'complete plan');
  check(document.querySelectorAll('.l29-plan .l29-term').length===4,'all terms');
  await action('run');check(q('#l29Results')&&!sent,'mixed results');await shot('language29-mixed');
  input('涨幅>0%，主力净流入很高');await action('model');
  check(!sent&&q('[role=alert]')&&!q('[data-l29=run]'),'no silent omission');
  input('涨幅>0%，不要放量');check(!q('#l29Results')&&!q('[data-l29=run]'),'drop stale');
  await action('parse');check(q('[role=alert]').innerText.includes('否定')&&!q('[data-l29=run]'),'negative');
  input('涨幅>0%');
  window.requestModel29=async()=>'<img src=x onerror="alert(1)">';
  await action('model');check(q('[role=alert]')&&!q('#language29View img')&&!q('[data-l29=run]'),'strict JSON');
  window.requestModel29=async()=>JSON.stringify({name:'<img src=x>',buy:{logic:'all',conditions:[{metric:'change',days:1,op:'>',value:0}]},sell:null,stopLoss:8,takeProfit:12});
  await action('model');
  check(q('#l29Confirm')&&q('[data-l29=run]').disabled&&!q('#language29View img'),'model opt-in');
  await click('#l29Confirm');await action('run');
  check(q('.l29-stock'),'model results');await shot('language29-model');
  await click('[data-l29=test]');await until(()=>q('#tester26Form [name=stopLoss]'));
  check(q('#tester26Form [name=stopLoss]').value==='8','risk in tester');
  RadarUI.navigate('language29',{text:'量比超过1.5，止损5%'});await ready();
  check(q('#l29Text').value.includes('量比'),'navigation');
  await click('[data-l29=edit]');await until(()=>q('#formula26View [name=stopLoss]'));
  check(q('#formula26View [name=stopLoss]').value==='5','risk in workshop');
  window.outcome='OK';
})().catch(e=>{window.capture='error29';window.outcome=e.message+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,800)});
"""
if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("radar.feeds.urlopen", side_effect=AssertionError("network")) as feed,
        patch("radar.sectors.urlopen", side_effect=AssertionError("network")) as sector,
        patch("radar.calendar17.build_opener", side_effect=AssertionError("network")) as calendar,
    ):
        for key in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"):
            os.environ[key] = folder
        app = QApplication([])
        win = Window(folder)
        win.resize(int(os.getenv("SR_TEST_WIDTH", "1440")), int(os.getenv("SR_TEST_HEIGHT", "960")))
        raw = win.bridge.core.db.bars("600519")
        win.show()
        page = win.view.page()
        results = []

        def result(value):
            name, answer = json.loads(value or '["",""]')
            if name and os.environ.get("SR_SHOTS"):
                target = Path(os.environ["SR_SHOTS"])
                target.mkdir(parents=True, exist_ok=True)
                assert win.grab().save(str(target / (name + ".png")))
            if answer:
                results.append(answer)
                assert raw == win.bridge.core.db.bars("600519")
                win.quit()
            else:
                QTimer.singleShot(100, poll)

        def poll():
            page.runJavaScript(
                "(()=>{const n=window.capture||'';window.capture='';return JSON.stringify([n,window.outcome||''])})()",
                result,
            )

        QTimer.singleShot(800, lambda: page.runJavaScript(SCRIPT))
        QTimer.singleShot(1000, poll)
        QTimer.singleShot(30000, win.quit)
        app.exec()
        assert results == ["OK"], results
        feed.assert_not_called()
        sector.assert_not_called()
        calendar.assert_not_called()
        print("desktop_language29 OK")
