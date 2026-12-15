"""Offline WebEngine exercise for the financial analysis page."""

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import QApplication, QTimer, Window
from radar import feeds
from radar.core import Core

SCRIPT = r"""
(async () => {
  const q=s=>document.querySelector(s),wait=ms=>new Promise(r=>setTimeout(r,ms));
  const check=(ok,label)=>{if(!ok)throw Error(label)};
  const until=async f=>{for(let i=0;i<100;i++){if(f())return;await wait(50)}throw Error('Timeout '+f)};
  const click=async s=>{await until(()=>q(s));q(s).click();await wait(120)};
  const act=(k,v='')=>click('[data-f28="'+k+'"]'+(v?'[data-val="'+v+'"]':''));
  await click('#nav [data-a=allPages41]');
  await click('aside [data-v=finance28]');
  await until(()=>q('.f28-overview'));
  const body=()=>q('#finance28View').innerText;
  check(body().includes('本地合成')&&body().includes('贵州茅台'),'demo');
  check(body().includes('毛利率')&&body().includes('3.30')&&body().includes('股东人数'),'metrics');
  check(q('main').scrollWidth<=q('main').clientWidth+1,'overflow');
  window.capture='finance28';await until(()=>!window.capture);
  await act('jump','holders');
  check(q('.f28-table').innerText.includes('323,831'),'holders');
  await act('tab','institution');
  check(q('.f28-table').innerText.includes('58.92%'),'institutions');
  await act('peer','000858');
  check(body().includes('五粮液'),'peer');
  q('#f28-code').value='300750';q('#f28-query').requestSubmit();
  await until(()=>body().includes('宁德时代'));
  await act('ai');
  await until(()=>q('#a29Code')?.value==='300750'&&q('#ai29View').innerText.includes('宁德时代'));
  await click('[data-a=mode]');
  await click('[data-a=switch][data-v=live]');
  await until(()=>RadarUI.live()&&!q('#shell').inert);
  await click('#nav [data-a=allPages41]');
  await click('aside [data-v=finance28]');
  await until(()=>q('.f28-empty'));
  check(!body().includes('本地合成'),'isolated cache');
  await act('import');
  const setCSV=val=>{
    const node=q('#f28-csv');
    node.value=node.value.split('\n')[0]+'\n'+val;
    node.dispatchEvent(new Event('input',{bubbles:true}));
  };
  setCSV('600519,样本,2023-09-30,2023-10-30,测试,NaN,,,,,');
  await act('save');
  check(body().includes('第 2 行')&&q('#f28-csv').value.includes('NaN'),'invalid CSV');
  setCSV('600519,样本,2023-09-30,2023-10-30,测试,12.76,0,11,56,100000000,45');
  await act('save');
  await until(()=>q('.f28-overview'));
  check(body().includes('12.76%')&&body().includes('CSV · 测试'),'valid CSV');
  check(!body().includes('NaN')&&!body().includes('undefined'),'missing groups');
  await act('refresh');
  await until(()=>q('#f28-status')?.innerText.includes('保留缓存'));
  check(body().includes('12.76%'),'refresh failure');
  window.outcome='OK';
})().catch(e=>{window.capture='finance28-error';window.outcome=String(e)+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,350)});
"""
if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("radar.statements28._read", side_effect=feeds.FeedError("HTTP 429")) as limited,
        patch("radar.feeds.urlopen", side_effect=AssertionError("network")) as http,
    ):
        for key in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"):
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

        def result(value):
            name, outcome = json.loads(value or '["",""]')
            if name and os.environ.get("SR_SHOTS"):
                target = Path(os.environ["SR_SHOTS"])
                target.mkdir(parents=True, exist_ok=True)
                assert win.grab().save(str(target / (name + ".png")))
            if outcome:
                results.append(outcome)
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
        QTimer.singleShot(22000, win.quit)
        app.exec()
        assert results == ["OK"], results
        http.assert_not_called()
        limited.assert_called_once()
        print("desktop_finance28 OK")
