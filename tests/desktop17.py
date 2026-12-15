"""Offline Qt smoke test for the data center and individual stock K charts."""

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
  await click('#nav [data-a=allPages41]');
  await click('aside [data-v=center17]');
  await until(()=>q('#center17View'));
  check(q('.c17head').innerText.includes('模拟库'),'demo');
  check(q('[data-c17=history17]').disabled && q('[data-c17=calendar17]').disabled,'offline controls');
  check(document.querySelectorAll('.c17feeds>div').length===3,'sources');
  check(q('main').scrollWidth<=q('main').clientWidth+1,'data center overflow');
  await shot('center17');
  const count=q('.c17cards div:nth-child(2) b').textContent;
  q('#c17limit').value='320';q('#c17limit').dispatchEvent(new Event('change',{bubbles:true}));
  await click('[data-c17=clearCache17]');await click('[data-c17=reload]');
  check(q('#c17limit').value==='320'&&q('.c17cards div:nth-child(2) b').textContent===count,'reload');
  await click('[data-c17=compact17]');
  await click('#overlay [data-a=close]');
  q('#query').value='600519';q('#query').dispatchEvent(new Event('input'));
  await click('#popup [data-code="600519"]');await click('[data-aj=show]');
  check(!q('[data-aj=sync]'),'no online factors in demo');
  await click('.aj-edit summary');
  const fields=q('.aj-edit form').elements;
  fields.date.value='2025-11-12';fields.cash.value='60';fields.source.value='离线模拟示例';
  await click('.aj-edit [type=submit]');
  await click('[data-aj=edit]');
  check(fields.cash.value==='60','edit saved dividend');
  await click('.aj-edit summary');await click('[data-aj=show]');
  // Change both controls and start an adjustment without yielding to a paint frame.
  q('[data-sr-chart=week]').click(); q('[data-sr-chart=macd]').click();
  check(q('[data-sr-chart=week][aria-pressed=true]')&&q('[data-sr-chart=macd][aria-pressed=true]'),'immediate controls');
  await click('[data-adjust=qfq]'); await until(()=>q('[data-adjust=qfq][aria-pressed=true]'));
  check(q('[data-sr-chart=week][aria-pressed=true]')&&q('[data-sr-chart=macd][aria-pressed=true]'),'week');
  await click('[data-sr-chart=minute]');
  check(q('[data-adjust=hfq]').disabled,'unadjusted minutes');
  await click('[data-sr-chart=day]');await click('[data-adjust=hfq]');
  await until(()=>q('[data-adjust=hfq][aria-pressed=true]'));
  check(q('.aj-note').innerText.includes('推算 1 次'),'manual factor');
  check(q('.modal').scrollWidth<=q('.modal').clientWidth+1,'detail overflow');
  await shot('adjust17');
  await click('[data-adjust=raw]');await until(()=>q('[data-adjust=raw][aria-pressed=true]'));
  await click('[data-aj=show]');await click('[data-aj=delete]');await click('[data-aj=confirm]');
  await until(()=>!q('[data-aj=edit]'));
  window.outcome='OK';
})().catch(e=>window.outcome=String(e)+' '+e.stack+' '+document.querySelector('#toast')?.innerText)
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
        print("desktop17 OK")
