"""Offline Qt smoke test for the daily digest, local diagnosis and snapshot history."""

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
  const submit=async text=>{
    const box=q('#r20Search input');
    box.value=text;
    box.dispatchEvent(new Event('input',{bubbles:true}));
    q('#r20Search').requestSubmit();await wait(240);
  };
  const amount=s=>document.querySelectorAll(s).length;
  await click('#nav [data-a=allPages41]');
  await click('aside [data-v="review20"]');
  await until(()=>q('#rv-picks .rv-signal'));
  check(amount('#rv-picks .rv-signal')===5,'five picks');
  check(q('.rv-rise').innerText.includes('26'),'breadth');
  check(q('main').clientWidth>=q('main').scrollWidth-1,'daily overflow');
  await shot('review20');
  await click('[data-r20=style][data-val=swing]');
  await click('#rv-picks summary');
  check(q('#rv-picks details[open] .rv-evidence'),'candidate evidence');
  await click('[data-r20=note]');
  q('#r20Note').value='我的计划 <img src=x> 需要核验';
  q('#r20Note').dispatchEvent(new Event('input',{bubbles:true}));
  await click('#r20Dialog [data-r20=save]');
  await until(()=>!q('#r20Note'));
  await click('[data-r20=export]');
  await submit('601899');
  await until(()=>q('.rv-stock'));
  check(amount('.rv-matrix summary')===12,'twelve strategies');
  await shot('diagnosis20');
  await submit('贵州茅台和000001');
  await until(()=>amount('.rv-stock')===2);
  check(q('main').clientWidth>=q('main').scrollWidth-1,'compare overflow');
  await shot('compare20');
  await click('[data-r20=local]');
  await click('[data-r20=models]');
  await until(()=>q('#r20Models'));
  await click('[data-r20=ask]');
  await until(()=>q('.rv-model').innerText.includes('本机解读示例'));
  check(!q('.rv-model b'),'escape model');
  await click('#r20Dialog [data-r20=close]');
  await submit('601899、000001、600519');
  check(q('#r20Error').innerText.includes('最多'),'invalid input');
  await click('[data-r20=tab][data-val=history]');
  await click('[data-r20=open]');
  await until(()=>q('#rv-picks'));
  check(!q('#review20View .notice img')&&q('#review20View .notice').innerText.includes('<img src=x>'),'private note');
  check(!q('#rv-picks [data-a=subscribe18]'),'history controls');
  await click('[data-r20=history]');
  await click('[data-r20=remove]');
  await click('[data-r20=confirmRemove]');
  await until(()=>!q('[data-r20=open]'));
  await click('[data-r20=tab][data-val=stocks]');
  await click('[data-r20=diagnose]');
  await click('[data-a=planFrom19]');
  await until(()=>q('#p19Plan'));
  window.outcome='OK';
})().catch(e=>{window.capture='error20';window.outcome=e.message+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,380)+' '+document.querySelector('#toast').innerText});
"""


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        tempfile.TemporaryDirectory() as exported,
        patch(
            "main.QFileDialog.getSaveFileName",
            return_value=(str(Path(exported) / "report.md"), "Markdown"),
        ),
        patch("radar.local20.models", return_value=["demo"]) as lookup,
        patch("radar.local20.explain", return_value="<b>本机解读示例</b>") as ask,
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
        lookup.assert_called_once()
        ask.assert_called_once()
        assert "我的计划" not in ask.call_args.args[2]
        assert "我的计划" in (Path(exported) / "report.md").read_text()
        print("desktop20 OK")
