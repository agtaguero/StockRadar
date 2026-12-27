"""Qt desktop flow for the new screens, with no internet or real account data."""

import json
import os
import tempfile
from pathlib import Path

from tests.support.desktop_kit import QApplication, QTimer, Window, start_when_ready

SCRIPT = r"""
(async()=>{
  const el=q=>document.querySelector(q);
  const check=(v,m)=>{if(!v) throw Error(m)};
  const wait=ms=>new Promise(r=>setTimeout(r,ms));
  const until=async q=>{
    for(let n=0;n<180;n++){if(el(q))return; await wait(90)}
    throw Error('timeout '+q+' '+document.querySelector('main').innerText.slice(0,400))
  };
  const click=async q=>{check(el(q),q);el(q).click();await wait(160)};
  const nav=async p=>{RadarUI.navigate(p);await wait(160);check(RadarUI.here()===p,'page '+p)};
  const action=a=>click('[data-a="'+a+'"]');
  const shot=async name=>{window.capture=name;await wait(320)};
  try{
    await until('#home471');
    if(el('[data-a=dismissGuide41]'))await action('dismissGuide41');
    await until('tr[data-code]');
    await shot('overview');
    await nav('select');
    await click('[data-v="scope|评分列表"]');
    await click('[data-v="select|波段"]');
    await click('tr[data-code="600276"][data-style="波段"]');
    check(el('#styleTab .on').innerText=='波段','incorrect selected style');
    await action('followDetail');
    check(el('[name=style]').value=='波段','selected style lost');
    await click('[name=closeOnly]');
    await click('[data-form=subscribe] .primary');
    await nav('radar');
    await click('[data-v="radar|策略提醒"]');
    check(el('table').innerText.includes('仅收盘'),'subscription period');
    await action('toggleStrategy');
    check(el('table').innerText.includes('已暂停'),'toggle');
    await action('toggleStrategy');
    await click('[data-v="radar|监测规则"]');
    const count=document.querySelectorAll('tbody tr').length;
    await action('editRule');
    el('[name=kind]').value='below';
    el('[name=value]').value='1';
    await click('[data-form=rule] .primary');
    check(document.querySelectorAll('tbody tr').length===count,'rule duplication');
    check(el('tbody tr').innerText.includes('低于'),'edit by ID');
    await nav('study');
    el('[name=code]').value='300033';
    await click('[data-form=study] .primary');
    await until('#studyResult .studyFilters');
    check(el('#studyResult [aria-pressed=true]').innerText.includes('条件满足'),'default group');
    await click('[data-a=studyStatus][data-v="等待确认"]');
    check(el('#studySamples tbody').children.length===15,'wrong waiting count');
    await shot('research');
    await nav('sweep');
    await action('sweep');
    await wait(1400);
    await action('pauseSweep');
    await until('[data-a=sweep]');
    check(el('main').innerText.includes('继续扫描'),'resume option missing');
    await action('sweep');
    await until('[data-a=reportInfo]');
    check(el('main').innerText.includes('扫描完成'),'report not confirmed');
    await shot('scan');
    await action('reportInfo');
    check(el('.modal').innerText.includes('评分依据'),'report evidence');
    await action('close');
    await action('follow');
    await click('[data-form=subscribe] .primary');
    await nav('radar');
    await click('[data-v="radar|策略提醒"]');
    await shot('rules');
    window.outcome='OK';
  }catch(e){window.outcome=e.message+' '+e.stack;}
})();
"""

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        app = QApplication([])
        win = Window(folder)
        win.resize(int(os.getenv("SR_TEST_WIDTH", "1440")), int(os.getenv("SR_TEST_HEIGHT", "960")))
        win.show()
        result = []
        page = win.view.page()

        def capture(res):
            name, out = json.loads(res or '["",""]')
            if name and os.getenv("SR_SHOTS"):
                win.grab().save(str(Path(os.environ["SR_SHOTS"]) / (name + ".png")))
            if out:
                result.append(out)
                win.quit()
                return
            QTimer.singleShot(110, poll)

        def poll():
            page.runJavaScript(
                "(()=>{const name=window.capture||'';window.capture='';return JSON.stringify([name,window.outcome||''])})()",
                capture,
            )

        start_when_ready(page, SCRIPT, poll)
        QTimer.singleShot(65000, win.quit)
        app.exec()
        print(result)
        assert result == ["OK"]
