"""Offline Qt smoke test for screen-to-study navigation, horizon selection and CSV."""

import csv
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
  const button = (name,value='')=>'[data-s22="'+name+'"]'+(value?'[data-val="'+value+'"]':'');
  const fits=()=>check(q('main').scrollWidth<=q('main').clientWidth+1,'window overflow');
  await click('#nav [data-a=allPages41]');
  await click('aside [data-v=rules21]');
  await click('[data-r21=study]');
  await until(()=>q('#study22Form'));
  check(q('#study22Form [name=rule]').selectedOptions[0].innerText.includes('短线放量突破'),'rule transfer');
  fits();await shot('study22-setup');
  await click('[form=study22Form]');
  await until(()=>q('.s22-metrics'));
  check(q('.s22-metrics').innerText.includes('78 条'),'dedupe');
  check(q('.s22-horizons .on').innerText.includes('5 日'),'selected');
  fits();await shot('study22-report');
  await click(button('period','4'));
  check(q('.s22-metrics').innerText.includes('未到期 18'),'20-day pending');
  await click(button('month','2025-12'));
  check(q('#s22-signals').innerText.includes('2025-12'),'month');
  await click(button('month'));
  const box=q('#s22-query'), code=q('#s22-rows tbody tr td small').innerText.trim();
  box.value=code;box.dispatchEvent(new Event('input',{bubbles:true}));
  check([...document.querySelectorAll('#s22-rows tr td:first-child small')].every(el=>el.innerText===code),'filter');
  await click(button('detail'));
  check(q('.s22-detail').innerText.includes('量比'),'evidence');
  await shot('study22-detail');
  await click(button('export'));
  await click(button('day'));
  await until(()=>q('[data-r21=study]'));
  check(q('#rules21View').innerText.includes('条件'),'review day');
  await click('aside [data-v=study22]');
  await click(button('tab','history'));
  await click(button('open'));
  await until(()=>q('.s22-metrics'));
  await click(button('repeat'));
  await until(()=>q('#study22Form'));
  await click('aside [data-v=group-home]');
  check(!q('aside [data-v=home]')&&q('aside [data-v=rules21]'),'collapse only overview');
  await click('aside [data-v=group-home]');
  check(q('aside [data-v=home]'),'expand overview');
  await click('aside [data-v=group-multi]');
  check(!q('aside [data-v=rules21]')&&q('aside [data-v=home]'),'collapse only selection');
  await click('aside [data-v=group-multi]');
  check(q('aside [data-v=rules21]'),'expand');
  // Above 250 codes Qt returns an acknowledgement and delivers the result later.
  const codes=Array.from({length:300},(_,i)=>String(i+1).padStart(6,'0'));
  const rule={name:'异步',logic:'all',conditions:[{metric:'close',days:0,op:'>',value:0}]};
  const args={pool:'custom',codes,rule,filter:'all',sort:'code',desc:false};
  const screened=await RadarUI.call('screen21',args);
  check(screened.pages>=12&&screened.rows.length===24,'background reply');
  const second=await RadarUI.call('screen21',{...args,page:2});
  check(second.page===2&&second.rows[0].code!==screened.rows[0].code,'cached pagination');
  window.outcome='OK';
})().catch(e=>{window.capture='error22';window.outcome=e.message+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,380)+' '+document.querySelector('#toast').innerText});
"""


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        tempfile.TemporaryDirectory() as exported,
        patch(
            "main.QFileDialog.getSaveFileName",
            return_value=(str(Path(exported) / "report.csv"), "CSV"),
        ),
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
        with (Path(exported) / "report.csv").open(encoding="utf-8-sig") as file:
            rows = list(csv.reader(file))
        assert len(rows) == 79, len(rows)
        from radar import study22
        from radar.core import Core

        c = Core(folder)
        try:
            assert study22.report(c.db.connection, 1)["info"]["signalCount"] == 78
        finally:
            c.db.close()
        print("desktop_study22 OK")
