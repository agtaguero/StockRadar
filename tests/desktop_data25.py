"""Offline Qt smoke test for data maintenance, strategy alerts and background screens."""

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
  const q=s=>document.querySelector(s), wait=ms=>new Promise(r=>setTimeout(r,ms));
  const check=(x,t)=>{if(!x) throw Error(t)};
  const until=async f=>{
    for(let i=0;i<120;i++){if(f())return;await wait(65)}
    throw Error('Timeout '+f)
  };
  const click=async s=>{await until(()=>q(s));q(s).click();await wait(140)};
  const shot=async name=>{
    await until(()=>!q('#toast').innerText);
    document.activeElement?.blur();
    await wait(500);
    window.capture=name;
    await until(()=>!window.capture);
  };
  const fits=()=>check(q('main').scrollWidth<=q('main').clientWidth+1,'window overflow');
  window.confirm=()=>true;
  RadarUI.navigate('data25');await new Promise(r=>setTimeout(r,150));
  await until(()=>q('.d25-stats'));
  check(q('#data25View').innerText.includes('160'),'daily coverage');fits();await shot('data25');
  await click('[data-d25=view][data-v=minutes]');
  await until(()=>q('.d25-chart'));
  await click('[data-d25=period][data-v="15"]');
  await until(()=>document.querySelectorAll('.d25-list tbody tr').length===16);
  check(document.querySelectorAll('.d25-list tbody tr').length===16,'15m bars');fits();await shot('data25-minute');
  await click('[data-d25=view][data-v=actions]');
  await until(()=>q('#d25Event [name=source]'));
  q('#d25Event [name=source]').value='样例停牌';
  await click('#d25Event button');
  await until(()=>q('[data-d25=remove]'));
  check(q('#data25View').innerText.includes('样例停牌'),'record');
  await click('[data-d25=remove]');
  await until(()=>!q('[data-d25=remove]'));
  await click('[data-d25=view][data-v=auto]');
  await until(()=>q('#d25Auto button'));
  check(q('#d25Auto button').disabled,'demo auto must be disabled');fits();
  RadarUI.navigate('formula26');await new Promise(r=>setTimeout(r,150));
  await until(()=>q('#formula26View:not([aria-busy]) #f26Picker'));
  await click('[data-f26=alerts]');
  await until(()=>q('#n26Form'));
  check(q('#n26Rule').selectedOptions[0].textContent.includes('工坊草稿'),'rule transfer');
  await click('#n26Form button');
  await until(()=>q('.n26-rule'));
  check(q('.n26-rule').textContent.includes('2025-12-17'),'baseline');
  fits();await shot('alerts26');
  await click('[data-n26=toggle]');
  await until(()=>q('.n26-rule').innerText.includes('已暂停'));
  await click('[data-n26=toggle]');
  await until(()=>!q('.n26-rule').innerText.includes('已暂停'));
  await click('[data-n26=remove]');
  await until(()=>!q('.n26-rule'));
  await click('[data-n26=back]');
  await until(()=>q('#formula26View:not([aria-busy]) #f26Picker'));
  const codes=Array.from({length:300},(_,i)=>String(i+1).padStart(6,'0'));
  const rule=(await RadarUI.call('formula26')).templates[0];
  const args={pool:'custom',codes,rule,filter:'all',sort:'code',desc:false};
  const screened=await RadarUI.call('screen26',args);
  check(screened.pages>=12&&screened.rows.length===24,'background reply');
  const second=await RadarUI.call('screen26',{...args,page:2});
  check(second.page===2&&second.rows[0].code!==screened.rows[0].code,'cached pagination');
  window.outcome='OK';
})().catch(e=>{window.capture='error25';window.outcome=e.message+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,380)+' '+document.querySelector('#toast').innerText});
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
        QTimer.singleShot(45000, win.quit)
        app.exec()
        assert results == ["OK"], results
        feed.assert_not_called()
        sector.assert_not_called()
        calendar.assert_not_called()
        print("desktop_data25 OK")
