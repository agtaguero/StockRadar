"""Offline navigation, simulation, optimization, report and round-trip strategy tests."""

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import QApplication, QTimer, Window
from radar import core, tester26

SCRIPT = r"""
(async () => {
  const q=s=>document.querySelector(s), wait=ms=>new Promise(r=>setTimeout(r,ms));
  const check=(x,t)=>{if(!x)throw Error(t)};
  const until=async f=>{
    for(let i=0;i<150;i++){if(f())return;await wait(55)}
    throw Error('Timeout '+f)
  };
  const click=async s=>{await until(()=>q(s));q(s).click();await wait(110)};
  const shot=async name=>{
    check(q('main').scrollWidth<=q('main').clientWidth+1,'window overflow');
    document.activeElement?.blur();
    await wait(220);
    window.capture=name;
    await until(()=>!window.capture);
  };
  const action=(name,v='')=>'[data-t26="'+name+'"]'+(v?'[data-val="'+v+'"]':'');
  await click('#nav [data-a=allPages41]');
  await click('aside [data-v=formula26]');
  await until(()=>q('#f26Picker')&&!q('#formula26View[aria-busy]'));
  await click('[data-f26=tester]');
  await until(()=>q('#tester26Form'));
  check(q('#tester26Form').innerText.includes('量比'),'template handoff');
  await shot('tester26-setup');
  await click('[form=tester26Form]');
  await until(()=>q('#t26Chart'));
  check(q('#t26Details').innerText.includes('卖出条件'),'trade');
  await shot('tester26-report');
  await click(action('detail','orders'));
  check(q('#t26Details').innerText.includes('滑点成本'),'orders');
  await click(action('page','1'));
  await click(action('repeat'));
  await click(action('mode','grid'));
  await click(action('add'));
  await shot('tester26-grid');
  await click('[form=tester26Form]');
  await until(()=>q('#t26Sensitivity'));
  check(q('#t26Ranking tbody').rows.length===9,'grid');
  check(q('.t26-summary').innerText.includes('样本外验证'),'segment');
  await shot('tester26-verification');
  await click(action('segment','training'));
  check(q('.t26-summary').innerText.includes('训练段 ·'),'training');
  await click(action('grid'));
  await shot('tester26-sensitivity');
  const select=q('#t26Axis');
  select.value='1';select.dispatchEvent(new Event('change',{bubbles:true}));
  check(q('#t26Axis').value==='1','sensitivity');
  await click(action('view','history'));
  await click(action('open','2'));
  await until(()=>q('#t26Ranking'));
  await click(action('apply'));
  await until(()=>q('#f26Picker'));
  check(q('#f26Picker').selectedOptions[0].innerText.includes('放量突破'),'back to editor');
  window.outcome='OK';
})().catch(e=>{
  window.capture='tester26-error';
  window.outcome=e.message+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,500)+' '+document.querySelector('#toast').innerText;
});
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
                QTimer.singleShot(90, poll)

        def poll():
            page.runJavaScript(
                "(()=>{const n=window.capture||'';window.capture='';return JSON.stringify([n,window.outcome||''])})()",
                result,
            )

        QTimer.singleShot(900, lambda: page.runJavaScript(SCRIPT))
        QTimer.singleShot(1100, poll)
        QTimer.singleShot(30000, win.quit)
        app.exec()
        assert results == ["OK"], results
        feed.assert_not_called()
        sector.assert_not_called()
        calendar.assert_not_called()
        c = core.Core(folder)
        try:
            r = tester26.report(c.db.connection, 2)
            assert r["training"]["end"] < r["run"]["start"]
            assert len(r["rows"]) == 9
        finally:
            c.db.close()
        print("desktop_tester26 OK")
