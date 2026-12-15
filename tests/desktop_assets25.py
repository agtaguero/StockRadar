"""Offline Qt test for the isolated price list, chart, code aliases and favorites."""

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import QApplication, QTimer, Window
from radar import assets25
from radar.core import Core

SCRIPT = r"""
(async () => {
  const q=s=>document.querySelector(s),wait=ms=>new Promise(r=>setTimeout(r,ms));
  const check=(ok,label)=>{if(!ok)throw Error(label)};
  const until=async f=>{for(let i=0;i<120;i++){if(f())return;await wait(60)}throw Error('Timeout '+f)};
  const click=async s=>{await until(()=>q(s));q(s).click();await wait(140)};
  const act=(k,v='')=>click('[data-as25="'+k+'"]'+(v?'[data-val="'+v+'"]':''));
  const shot=async name=>{
    check(q('main').scrollWidth<=q('main').clientWidth+1,'horizontal overflow');
    check(q('.a25-detail').scrollHeight<=q('.a25-detail').clientHeight+1,'clipped details');
    document.activeElement?.blur();await wait(220);
    window.capture=name;await until(()=>!window.capture);
  };
  await click('#nav [data-a=allPages41]');
  await click('aside [data-v=assets25]');
  await until(()=>q('#a25-candles'));
  check(q('.a25-source').innerText.includes('本地合成'),'source');
  check(q('.a25-name').innerText.includes('510300'),'first ETF');
  check(/\d+\.\d{3}/.test(q('.a25-price').innerText),'ETF price tick');
  await shot('assets25-etf');
  await act('select','159915');
  check(q('.a25-name').innerText.includes('深市'),'SZ ETF');
  await act('add');
  await act('period','20');
  check(q('.a25-caption').innerText.includes('20 根'),'range');
  const before=q('#a25-values').innerText;
  q('#a25-candles').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true}));
  check(q('#a25-values').innerText!==before,'chart keyboard');
  await act('tab','bj');
  await act('period','60');
  await shot('assets25-bj');
  const search=q('#a25-query');
  search.value='430047';search.dispatchEvent(new Event('input',{bubbles:true}));
  await until(()=>q('.a25-name')?.innerText.includes('920047'));
  check(q('.a25-name').innerText.includes('诺思兰德'),'old alias');
  await act('add');
  await act('tab','watch');
  check(document.querySelectorAll('#a25-scroll button').length===2,'favorites');
  await act('select','920047');await act('remove');
  await until(()=>document.querySelectorAll('#a25-scroll button').length===1);
  check(q('.a25-name').innerText.includes('159915'),'remaining');
  window.outcome='OK';
})().catch(e=>{window.capture='error25';window.outcome=String(e)+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,350)});
"""

if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("radar.feeds.urlopen", side_effect=AssertionError("network")) as http,
    ):
        for key in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"):
            os.environ[key] = folder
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
        c = Core(folder)
        try:
            view = assets25.request(c, "assets25", {"tab": "watch"})
            assert [r["code"] for r in view["rows"]] == ["159915"]
        finally:
            c.db.close()
        print("desktop_assets25 OK")
