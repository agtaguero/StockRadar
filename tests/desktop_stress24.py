"""Offline end-to-end test of stress runs and account switching in Qt WebEngine."""

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import QApplication, QTimer, Window
from radar import paper16

SCRIPT = r"""
(async () => {
  const q = selector => document.querySelector(selector);
  const wait = ms => new Promise(resolve=>setTimeout(resolve,ms));
  const check = (value,text) => {if (!value) throw Error(text)};
  const until = async f => {
    for(let i=0;i<100;i++){if(f())return;await wait(60)}
    throw Error('Timeout '+f);
  };
  const ready = () => until(()=>!q('#stress24View[aria-busy]'));
  const click = async selector => {
    await until(()=>q(selector)&&!q(selector).disabled);
    q(selector).click();
    await wait(60);
    await ready();
  };
  const change = (selector,value) => {
    const input=q(selector);
    input.value=value;
    input.dispatchEvent(new Event('input',{bubbles:true}));
    input.dispatchEvent(new Event('change',{bubbles:true}));
  };
  const header = () => q('.sx-metrics strong')?.textContent;
  const shot = async name => {
    document.activeElement?.blur();
    await wait(window.saveShots?400:80);
    for(const item of document.querySelectorAll('main,#s24Form,.sx-options,.sx-holdings,.sx-top,.sx-grid')) {
      check(item.scrollWidth<=item.clientWidth+1,name+' overflow '+item.className);
    }
    if(window.saveShots){
      window.capture=name;
      await until(()=>!window.capture);
    }
  };
  RadarUI.navigate('stress24');await new Promise(r=>setTimeout(r,150));
  await until(()=>q('.sx-metrics'));
  check(header()==='-11,678.25','market pnl');
  check(document.querySelectorAll('.sx-grid td').length===9,'matrix size');
  check(q('.sx-grid td small').innerText==='60 日','60 paired observations');
  await shot('stress24');
  await click('[data-s24=window][data-value="120"]');
  check(q('.sx-grid td small').innerText==='120 日','window');
  await click('[data-s24=view][data-value=sector]');
  check(header()==='-14,362.50','single sector');
  change('[data-target="0"]','s银行');
  await click('#s24Form [type=submit]');
  check(header()==='-5,214.00','switch sector');
  await click('[data-s24=view][data-value=stock]');
  change('[data-target="0"]','p002463');
  change('[name=rule0]','5');
  await click('#s24Form [type=submit]');
  check(header()==='+1,890.00','single stock');
  await click('[data-s24=view][data-value=custom]');
  await click('[data-s24=add]');
  change('[data-target="1"]','p600036');
  change('[name=rule1]','5');
  check(q('#s24Output').hidden,'old output hidden');
  await click('#s24Form [type=submit]');
  check(header()==='-13,645.50','custom scenario');
  await shot('stress24-custom');
  await click('[data-s24=remove][data-value="0"]');
  change('[name=market]','-101');
  await click('#s24Form [type=submit]');
  check(q('#stress24View [role=alert]')&&q('#s24Output').hidden,'bad input');
  await click('[data-s24=reset]');
  check(header()==='-11,678.25','reset');
  change('#s24Account','1');
  await ready();
  check(q('.sx-top').innerText.includes('2025-12-12'),'account day');
  check(!q('#stress24View img'),'escaped account name');
  check(document.querySelectorAll('.sx-holdings tbody tr').length===1,'paper isolation');
  check(q('#s24Output').innerText.includes('两只'),'insufficient positions');
  await click('[data-s24=refresh]');
  await click('[data-s24=plan]');
  await until(()=>q('#p19Account')?.value==='1');
  await click('[data-a=stressFrom24]');
  check(q('#s24Account').value==='1','plan entry');
  RadarUI.navigate('wallet');await new Promise(r=>setTimeout(r,150));
  await click('[data-a=stressFrom24]');
  check(q('#s24Account').value==='0'&&header()==='-11,678.25','manual entry');
  window.outcome='OK';
})().catch(e=>{
  window.capture='stress24-error';
  window.outcome=e.message+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,850);
});
"""


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("radar.feeds.urlopen", side_effect=AssertionError("network")) as feed,
        patch("radar.sectors.urlopen", side_effect=AssertionError("network")) as sector,
    ):
        os.environ.update(XDG_CONFIG_HOME=folder, XDG_CACHE_HOME=folder, XDG_DATA_HOME=folder)
        app = QApplication([])
        win = Window(folder)
        win.resize(int(os.getenv("SR_TEST_WIDTH", "1440")), int(os.getenv("SR_TEST_HEIGHT", "960")))
        db = win.bridge.core.db.connection

        def paper(op, **x):
            return paper16.request(db, "demo", op, x, today="2025-12-17")

        paper("openPaper16", name="练习 <img src=x>", start="2025-12-11", capital=100000)
        paper("orderPaper16", account=1, code="000001", qty=100, side="buy")
        paper("stepPaper16", account=1, days=1)
        win.show()
        page = win.view.page()
        results = []
        shots = os.getenv("SR_SHOTS")

        def capture(raw):
            name, answer = json.loads(raw or '["",""]')
            if name and shots:
                target = Path(shots)
                target.mkdir(parents=True, exist_ok=True)
                assert win.grab().save(str(target / (name + ".png")))
            if answer:
                results.append(answer)
                assert db.execute("SELECT count(*) FROM paper16_orders").fetchone()[0] == 1
                win.quit()
            else:
                QTimer.singleShot(80, poll)

        def poll():
            page.runJavaScript(
                "(()=>{const n=window.capture||'';window.capture='';return JSON.stringify([n,window.outcome||''])})()",
                capture,
            )

        script = f"window.saveShots={json.dumps(bool(shots))};" + SCRIPT
        QTimer.singleShot(800, lambda: page.runJavaScript(script))
        QTimer.singleShot(1000, poll)
        QTimer.singleShot(30000, win.quit)
        app.exec()
        assert results == ["OK"], results
        feed.assert_not_called()
        sector.assert_not_called()
        print("desktop_stress24 OK")
