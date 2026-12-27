"""Exercise the 1.5 screens in a disposable profile, with networking disabled."""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from tests.support.desktop_kit import QApplication, QTimer, Window, start_when_ready

SCRIPT = r"""
(async()=>{
  const el=q=>document.querySelector(q);
  const check=(v,m)=>{if(!v) throw Error(m)};
  const wait=ms=>new Promise(r=>setTimeout(r,ms));
  const until=async test=>{
    for(let n=0;n<125;n++){if(typeof test==='string'?el(test):test())return; await wait(100)}
    throw Error('timeout '+test)
  };
  const click=async q=>{check(el(q),q);el(q).click();await wait(170)};
  const nav=p=>{RadarUI.navigate(p);return new Promise(r=>setTimeout(r,120))};
  const action=a=>click('[data-a="'+a+'"]');
  const shot=async name=>{
    check(el('main').scrollWidth <= el('main').clientWidth+1,'overflow '+name);
    window.capture=name;await wait(350);
  };
  const main=()=>el('main').innerText;
  try{
    await until('[data-a=dismissGuide41]');
    await action('mode');
    await click('[data-a=switch][data-v=demo]');
    await until('.srMarketBar');
    check(!el('.welcome41')&&RadarUI.state().mode==='demo','visible example market');
    await nav('multi');await until('[data-p15-row]');
    check(el('#title').textContent==='多策略选股','title');
    const count=q=>document.querySelectorAll(q).length;
    check(count('[data-p15=strategy]')===12 && count('[data-p15-row]')===10,'12 strategies and demo picks');
    await shot('picks');
    await click('[data-p15=scope][data-value=""]');
    await until('[data-p15=next]:enabled');
    await click('[data-p15=next]');
    check(el('[data-p15-page]').value==='2','page');
    await click('[data-p15=reset]');
    await click('[data-p15=strategy][data-value="竞价异动"]');
    check(main().includes('数据不足'),'missing auctions');
    await click('[data-p15=reset]');
    const code=el('#p15-filters [name=code]');
    code.value='300308';
    await click('#p15-filters [type=submit]');
    await until('[data-p15=evidence]');
    await click('[data-p15=evidence]');
    await until('[data-p15-compare]');
    check(count('[data-p15-compare]')===12,'comparison');
    await click('[data-p15-compare="竞价异动"]');
    check(el('.p15-details').innerText.includes('竞价'),'auction explanation');
    await click('[data-p15-compare="放量突破"]');
    await shot('evidence');
    await action('research15');
    await until('#history15View');
    check(main().includes('放量突破')&&main().includes('中际旭创'),'history stock');
    await shot('history');
    await click('[data-h15-state="全部"]');
    await click('[data-h15-period="10"]');
    await click('[data-h15-show]');
    await until('#history15Evidence[open]');
    await click('[data-h15-close]');
    await nav('multi');
    await until('#p15-filters');
    check(el('#p15-filters [name=code]').value==='300308','preserve filters');
    await click('[data-p15=reset]');
    await action('tune15');
    await until('#weights15');
    const input=(key,v)=>{let f=el('#weights15 [name="'+key+'"]');f.value=v;f.dispatchEvent(new Event('input',{bubbles:true}))};
    input('技术形态',32);
    check(el('#weights15 [type=submit]').disabled,'invalid total');
    input('趋势强度',18);
    check(!el('#weights15 [type=submit]').disabled,'valid total');
    await shot('weights');
    await click('#weights15 [type=submit]');
    await until('[data-p15-row]');
    await action('tune15');
    check(el('#weights15 [name=技术形态]').value==='32','saved weights');
    await click('#defaults15');
    check(el('#weights15 [name=技术形态]').value==='28','defaults');
    await click('#weights15 [type=submit]');
    await until('[data-p15-row]');
    await click('[data-v=multiArchive]');
    await until('#journal15View');
    check(main().includes('尚无多策略档案'),'empty journal');
    await nav('sweep'); await action('sweep');
    await until('[data-a=reportInfo]');
    await nav('multi');
    await click('[data-v=multiArchive]');
    await until('[data-j15-evidence]');
    await shot('journal');
    const prefix=el('[data-j15-filter=code]');
    prefix.focus();prefix.value='600';prefix.dispatchEvent(new Event('input',{bubbles:true}));
    prefix.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,cancelable:true,key:'Enter'}));
    await until(()=>!prefix.isConnected);
    check(el('[data-j15-filter=code]').value==='600','prefix must not expand into the first code');
    await click('[data-j15-action=reset]');
    await until('[data-j15-evidence]');
    await click('[data-j15-evidence]');
    await until('dialog[open] .p15-details');
    check(!el('.p15-compare'),'archive does not join new quotes');
    await click('[data-p15-close]');
    await nav('select');
    check(main().includes('策略精选'),'classic picks');
    await nav('multi');
    await until('[data-p15=evidence]');
    await click('.p15-stock');await until('#chart canvas');
    await action('compare15');await until('[data-p15-row]');
    check(count('[data-p15-row]')===12,'detail to signals for one code');
    window.outcome='OK';
  }catch(e){
    window.capture='problem';
    window.outcome=e.message+' '+e.stack+' '+el('main').innerText.slice(0,520)+' '+el('#toast').innerText;
  }
})();
"""

if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("radar.market.quotes.urlopen", side_effect=AssertionError("network")) as feed,
        patch(
            "radar.market.sector_rotation.urlopen", side_effect=AssertionError("network")
        ) as sector_feed,
    ):
        os.environ["XDG_CONFIG_HOME"] = folder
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
            QTimer.singleShot(100, poll)

        def poll():
            page.runJavaScript(
                "(()=>{const name=window.capture||'';window.capture='';return JSON.stringify([name,window.outcome||''])})()",
                capture,
            )

        start_when_ready(page, SCRIPT, poll)
        QTimer.singleShot(52000, win.quit)
        app.exec()
        print(result)
        assert result == ["OK"]
        feed.assert_not_called()
        sector_feed.assert_not_called()
