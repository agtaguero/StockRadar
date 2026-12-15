"""Offline desktop exercise of daily flows, history and ETF units."""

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
  const fits=()=>check(q('main').scrollWidth<=q('main').clientWidth+1,'window overflow');

  await click('#nav [data-a=allPages41]');
  await click('aside [data-v=funds28]');
  await until(()=>q('#f28-chart'));
  const page=()=>q('#funds28View').innerText;
  check(page().includes('本地合成示例')&&page().includes('4 日'),'sample');
  fits();await shot('funds28');
  await click('[data-funds=field][data-fv=super]');
  check(page().includes('超大单净流入走势'),'metric');
  await click('[data-funds=period][data-fv="60"]');
  check(document.querySelectorAll('#f28-chart rect').length===60,'period');
  q('#f28-day').value='2025-12-10';q('#f28-form').requestSubmit();
  await until(()=>q('.f28-hero').innerText.includes('2025-12-10'));
  await click('[data-funds=latest]');
  await click('[data-funds=csv]');
  check(q('#f28-text').value.includes('超大单净流入元')&&q('#f28-text').readOnly,'CSV template');
  for(const [tab,label] of Object.entries({amount:'成交额倍数',sector:'板块资金迁移',dragon:'上榜原因',margin:'融券余额变化',etf:'二级市场',shares:'估算净申购'})){
    await click('[data-funds=tab][data-fv='+tab+']');
    await until(()=>page().includes(label));fits();
    if(tab==='sector'){
      check(document.querySelectorAll('[data-funds=board]').length===6,'board count');
      await shot('funds28-sector');
      await click('[data-funds=board][data-fv=BK0428]');
      await until(()=>q('#f28-code').value==='BK0428');
    }
  }
  check(q('#f28-code').value==='510300'&&page().includes('份额变化'),'ETF');
  await click('[data-funds=tab][data-fv=stock]');
  q('#f28-code').value='000001';q('#f28-form').requestSubmit();
  await until(()=>page().includes('平安银行'));fits();
  window.outcome='OK';
})().catch(e=>{window.capture='funds28-error';window.outcome=e.message+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,380)+' '+document.querySelector('#toast').innerText});
"""


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("radar.flowfeeds28.urlopen", side_effect=AssertionError("network")) as exchange,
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
        QTimer.singleShot(45000, win.quit)
        app.exec()
        assert results == ["OK"], results
        exchange.assert_not_called()
        feed.assert_not_called()
        sector.assert_not_called()
        calendar.assert_not_called()
        print("desktop_funds28 OK")
