"""Offline UI coverage for anonymous replay, trading, resume and reveal."""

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
    for(let i=0;i<100;i++){if(f())return;await wait(45)}
    throw Error('Timeout '+f)
  };
  const click=async s=>{
    await until(()=>q(s)&&!q(s).disabled);
    q(s).click();await wait(75);
    await until(()=>!q('#replay23View[inert]'));
  };
  const act=k=>click('[data-rp23="'+k+'"]');
  const input=(s,v)=>{q(s).value=v;q(s).dispatchEvent(new Event('input',{bubbles:true}))};
  const shot=async name=>{
    check(q('main').scrollWidth<=q('main').clientWidth+1,'overflow '+name);
    document.activeElement?.blur();
    await wait(200);
    window.capture=name;
    await until(()=>!window.capture);
  };
  const title=()=>q('#replay23View').innerText;
  const blind=()=>check(!/601899|紫金矿业|20\d{2}-\d\d-\d\d/.test(title()),'blind');
  const start=async()=>{
    await click('#rpSetup .primary');await until(()=>q('#rpChart'));
    check(q('#rpChart').clientHeight>=250,'chart height');
    check(q('#rpMA').innerText.includes('MA20'),'MA20');
    check(q('[data-rp23=sell]').disabled,'no shorting');
    blind();
  };
  RadarUI.navigate('replay23');await new Promise(r=>setTimeout(r,150));
  await until(()=>q('#rpSetup'));
  await shot('replay23');
  await click('[data-rp23=source][data-val=watch]');
  check(q('[data-val=watch].on')&&!q('#rpSetup .primary').disabled,'watch pool');
  await click('[data-rp23=source][data-val=random]');
  await click('[data-rp23=preset][data-val="60"]');
  check(q('#rpDays').value==='60','swing preset');
  await start();
  await act('hold');await act('finish');await act('cancel');
  check(q('#rpReason'),'cancel early finish');
  await act('finish');await act('confirm');
  check(q('.rp-curve')&&title().includes('提前结束'),'finish early');
  await act('home');
  RadarUI.navigate('replay23',{code:'601899'});
  await until(()=>q('#rpSetup [name=code]'));
  check(q('#rpSetup [name=code]').value==='601899','prefill');
  input('#rpDays',5);
  input('#rpSetup [name=start]','2025-12-16');
  await click('#rpSetup .primary');
  check(!q('#rpError').hidden&&!q('#rpChart'),'short range rejected');
  input('#rpSetup [name=start]','2025-12-11');
  await click('#rpSetup [name=fixed]');
  check(q('#rpSetup [name=start]').required,'fixed first execution day');
  await start();
  q('#rpChart').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true}));
  check(q('#rpQuote').innerText.includes('T-1'),'cursor');
  input('#rpReason','跟踪量价 <img src=x>');
  await act('buy');blind();
  check(!q('.rp-note img')&&q('.rp-note').innerText.includes('<img src=x>'),'escape reason');
  check(!q('[data-rp23=sell]').disabled,'buy filled');
  await act('home');
  check(q('.rp-history').innerText.includes('匿名标的'),'anonymous history');
  await act('open');blind();
  await click('[data-rp23=range][data-val="30"]');
  check(q('#rpQuote').innerText.includes('T+1'),'zoom preserves latest bar');
  await click('[data-rp23=range][data-val="60"]');
  await act('hold');await act('sell');
  check(q('.rp-last').innerText.includes('卖出'),'sell');
  await shot('replay23-trading');
  input('#rpQty',1);
  await act('buy');check(q('.rp-last').innerText.includes('未成交'),'reject odd lot');
  await act('hold');
  check(q('.rp-curve')&&title().includes('601899')&&title().includes('2025-12-17'),'reveal');
  check(document.querySelectorAll('.rp-log').length===5,'all decisions');
  check(!q('#rpReason'),'read only');
  await shot('replay23-review');
  await act('home');await act('open');
  check(q('.rp-curve')&&title().includes('601899'),'stored snapshot');
  check(title().includes('逐日影响与重练')&&title().includes('隔夜盈亏'),'lesson');
  await click('[data-rp23=restart][data-val="3"]');
  blind();
  check(title().includes('第 3 天重练')&&document.querySelectorAll('.rp-log').length===2,'branch prefix');
  check(!q('[data-rp23=finish]')||q('[data-rp23=finish]').disabled,'must make a new observation');
  await act('hold');await act('hold');await act('hold');
  check(q('.rp-curve')&&title().includes('与原局')&&title().includes('资产差额'),'comparison');
  q('.rp50').scrollIntoView({block:'start'});await shot('replay23-lesson');
  await click('.rp50 [data-rp23=open]');
  check(!title().includes('与原局')&&title().includes('601899'),'original unchanged');
  RadarUI.navigate('home');await new Promise(r=>setTimeout(r,150));
  document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));
  check(!q('#rpChart')&&RadarUI.here()==='home','leave');
  window.outcome='OK';
})().catch(e=>{window.capture='error23';window.outcome=e.message+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,580)+' '+document.querySelector('#toast').innerText});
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
        raw = win.bridge.core.db.bars("601899")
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
                assert raw == win.bridge.core.db.bars("601899")
                win.quit()
            else:
                QTimer.singleShot(75, poll)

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
        print("desktop_replay23 OK")
