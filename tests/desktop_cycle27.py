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
  const button=(k,v='')=>'[data-c27="'+k+'"]'+(v?'[data-val="'+v+'"]':'');
  const shot=async name=>{
    check(q('main').scrollWidth<=q('main').clientWidth+1,'overflow '+name);
    check([...document.querySelectorAll('#cycle27View .panel')].every(p=>p.scrollWidth<=p.clientWidth+1),'panel overflow '+name);
    document.activeElement?.blur();
    await wait(300);
    window.capture=name;
    await until(()=>!window.capture);
  };
  await click('#nav [data-a=allPages41]');
  await click('aside [data-v=cycle27]');
  await until(()=>q('.c27-hero'));
  check(q('.c27-hero').innerText.includes('启动期'),'phase');
  check(q('.c27-decision').innerText.includes('MA20 回踩'),'strategies');
  check(document.querySelectorAll('.c27-hit').length===20,'plot');
  await shot('cycle27');
  await click(button('tab','history'));
  check(document.querySelectorAll('#cycle27View tbody tr').length===20,'history');
  await shot('cycle27-history');
  await click(button('day','2025-12-10'));
  await until(()=>q('.c27-hero'));
  check(q('#c27-date').value==='2025-12-10','day');
  await click(button('latest'));
  await until(()=>q('.c27-hero')&&q('#c27-date').value==='2025-12-17');
  await click(button('tab','ladder'));
  check(q('.c27-tiers').innerText.includes('没有收盘涨停股'),'demo empty');
  await click(button('example'));
  await until(()=>q('.c27-tier'));
  check(q('.c27-stats').innerText.includes('60.0%'),'promotion');
  check(q('#c27-rows').innerText.includes('09:47'),'earliest');
  check(q('#c27-rows').innerText.includes('未观测'),'missing');
  await shot('cycle27-ladder');
  await click(button('tier','4-0'));
  check(document.querySelectorAll('#c27-rows tbody tr').length===1,'height filter');
  await click(button('pool','brokenPool'));
  check(document.querySelectorAll('#c27-rows tbody tr').length===2,'broken');
  await click(button('pool','yesterdayPool'));
  check(document.querySelectorAll('#c27-rows tbody tr').length===5,'yesterday');
  const box=q('#c27-search');
  box.value='600900';box.dispatchEvent(new Event('input',{bubbles:true}));
  check(document.querySelectorAll('#c27-rows tbody tr').length===1,'search');
  await click(button('tab','sector'));
  check(q('#cycle27View tbody').innerText.includes('光电样本4'),'catch-up');
  await shot('cycle27-sector');
  await click(button('hot','hot'));
  check(document.querySelectorAll('#cycle27View tbody tr').length===2,'hot');
  await click(button('example'));
  await until(()=>q('.c27-hero'));
  check(q('.c27-source').innerText.includes('模拟库'),'back');
  window.outcome='OK';
})().catch(e=>{window.capture='error27';window.outcome=e.message+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,380)});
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
        print("desktop_cycle27 OK")
