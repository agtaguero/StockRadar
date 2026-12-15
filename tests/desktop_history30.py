"""Offline Qt smoke test for as-of revisions and cross-page strategy handoffs."""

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
    q('#toast').textContent='';
    document.activeElement?.blur();
    await wait(500);
    window.capture=name;
    await until(()=>!window.capture);
  };
  const fits=()=>check(q('main').scrollWidth<=q('main').clientWidth+1,'window overflow');

  function metricValues(){
    return [...document.querySelectorAll('.j30-factor [name=metric]')].map(t=>t.value).join(',');
  }
  const act=(k,v)=>click('[data-h30='+k+']'+(v==null?'':'[data-value="'+v+'"]'));
  const input=(id,text)=>{const t=q('#'+id);t.value=text;t.dispatchEvent(new Event('input',{bubbles:true}));};
  const date=async day=>{
    input('h30Day',day);
    check(!q('.h30-tr'),'stale rows');
    await click('#h30Form button.primary');
    await until(()=>q('.h30-evidence'));
  };
  const go=async key=>click('aside [data-v='+key+']');
  const checkFit=()=>{
    fits();
    for (const el of document.querySelectorAll('#history30View .panel,#history30View .h30-tr')){
      check(el.scrollWidth<=el.clientWidth+1,'overflow '+el.className);
    }
  };
  await click('#nav [data-a=allPages41]');
  await go('funds28');await click('[data-funds=history]');
  await until(()=>q('.h30-evidence'));checkFit();
  check(q('#h30Code').value==='600519'&&q('.h30-evidence').innerText.includes('主力净流入'),'code from funds');
  await shot('history30-funds');await act('page','15');
  await until(()=>q('.h30-pager')?.innerText.includes('16'));
  await act('kind','report');
  await date('2025-08-25');await act('filter','active');
  await until(()=>q('.h30-evidence')?.innerText.includes('2025-06-30'));
  check(q('.h30-evidence').innerText.includes('第 1 版'),'before revision');
  checkFit();await date('2025-09-11');
  check(q('.h30-evidence').innerText.includes('第 2 版'),'after revision');
  await act('filter','all');
  await until(()=>q('.h30-ledger')?.innerText.includes('已被修订'));
  await act('pick',1);
  check(q('.h30-evidence').innerText.includes('第 2 版'),'selection');
  checkFit();await shot('history30');
  await act('source');await click('[data-f28=history]');await until(()=>q('.h30-evidence'));
  check(q('.h30-metrics').innerText.includes('财报'),'finance to ledger');
  await act('kind','shares');await until(()=>q('#h30Code').value==='510300');
  checkFit();await act('kind','sector');await until(()=>q('#h30Code').value==='BK0420');
  await act('kind','stock');await until(()=>q('.h30-evidence'));
  input('h30Code','xyz');await click('#h30Form button.primary');
  await until(()=>q('#history30View [role=alert]'));check(!q('.h30-evidence'),'stale evidence');
  input('h30Code','600519');await click('#h30Form button.primary');await until(()=>q('.h30-evidence'));
  await act('joint');await until(()=>q('#joint30View:not([aria-busy]) #joint30Form'));fits();
  check(q('#joint30Form textarea')?.value.includes('600519')||q('#joint30Form [name=codes]')?.value.includes('600519'),'custom pool');
  await go('star');await click('[data-a=qualityFrom30]');
  await until(()=>q('[data-q30=scope][data-val=watch].on'));
  await go('wallet');await click('[data-a=qualityFrom30]');
  await until(()=>q('[data-q30=scope][data-val=positions].on'));
  await go('language29');
  await click('[data-l29=example][data-val="5"]');
  await until(()=>q('[data-l29=joint]'));
  await click('[data-l29=joint]');
  await until(()=>q('#joint30View:not([aria-busy]) #joint30Form'));
  check(metricValues()==='main,roe','extra conditions '+metricValues());
  check([...document.querySelectorAll('.j30-factor [name=value]')].every(t=>Number(t.value)===0),'thresholds');
  await shot('language-joint30');fits();
  await go('formula26');await until(()=>q('#formula26View:not([aria-busy]) #f26Picker'));await click('[data-f26=joint]');
  await until(()=>q('#joint30View:not([aria-busy]) #joint30Form'));fits();
  check(q('#joint30Form').innerText.includes('已带入技术策略'),'workshop');
  window.outcome='OK';
})().catch(e=>{window.capture='error-history30';window.outcome=e.message+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,380)+' '+document.querySelector('#toast').innerText});
"""


def run_offline(script):
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("radar.feeds.urlopen", side_effect=AssertionError("network")) as feed,
        patch("radar.sectors.urlopen", side_effect=AssertionError("network")) as sector,
        patch("radar.calendar17.build_opener", side_effect=AssertionError("network")) as calendar,
        patch("radar.flowfeeds28.urlopen", side_effect=AssertionError("network")) as flow,
        patch("radar.statements28._read", side_effect=AssertionError("network")) as finance,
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

        QTimer.singleShot(800, lambda: page.runJavaScript(script))
        QTimer.singleShot(1000, poll)
        QTimer.singleShot(45000, win.quit)
        app.exec()
        assert results == ["OK"], results
        feed.assert_not_called()
        sector.assert_not_called()
        calendar.assert_not_called()
        flow.assert_not_called()
        finance.assert_not_called()


if __name__ == "__main__":
    run_offline(SCRIPT)
    print("desktop_history30 OK")
