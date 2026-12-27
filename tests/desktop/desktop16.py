"""Exercise the 1.6 screens in a disposable profile, with networking disabled."""

import json
import os
import tempfile
import zipfile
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
    document.activeElement?.blur();
    await wait(250);window.capture=name;await wait(350);
  };
  const main=()=>el('main').innerText;
  try{
    const count=q=>document.querySelectorAll(q).length;
    await until('[data-a=dismissGuide41]');
    await action('dismissGuide41');
    await until('.srMarketBar');
    check(!el('.welcome41')&&RadarUI.state().mode==='demo','visible example market');
    await nav('lab16');await until('#lab16Form');
    check(count('[data-l16-strategy][aria-pressed=true]')===12,'strategies');
    await shot('lab');
    await click('[data-l16-set=source][data-value=journal]');
    check(main().includes('暂无档案'),'no archive');
    await click('[data-l16-set=source][data-value=history]');
    await click('#run16');await until('[data-a=cancel16]');
    await action('cancel16');await until('#lab16Form');
    await click('#run16');await until('#compare16Table');
    check(count('#compare16Table tbody tr')===12,'independent runs');
    check(main().includes('无达标信号')&&main().includes('数据不足'),'distinguish empty cases');
    await shot('comparison');
    await action('export16');
    await click('[data-l16-sort=maxDrawdown]');
    await click('[data-l16-sort=totalReturn]');
    await action('show16');await until('#r16Chart');
    await shot('report');
    await click('[data-r16-mode=drawdown]');
    await click('[data-r16-tab=orders]');
    await click('[data-r16-filter=rejected]');
    await click('[data-r16-filter=all]');
    await click('[data-r16-detail]');
    await until('#r16Detail[open]');await shot('fill');
    await click('[data-r16-close]');
    await click('[data-r16-tab=curve]');
    await click('[data-r16-page="1"]');
    await action('compare16');await until('#compare16Table');
    await action('reuse16');await until('#lab16Form');
    await click('[data-l16-set=split][data-value=false]');
    await click('#run16');await until('#report16View');
    check(main().includes('合并组合'),'joint portfolio');
    await action('saved16');await until('[data-l16-run]');
    await click('[data-l16-run="1"]');
    await click('[data-l16-run="2"]');
    await action('compareRuns16');await until('#compare16Table');
    check(count('#compare16Table tbody tr')===13,'compare across runs');
    await nav('paper16');await until('[data-paper-open]');
    check(el('#query').disabled,'global search hidden');
    await click('[data-paper-open]');
    await until('#paper16Open');await click('#paper16Open [type=submit]');
    await until('#paper16Order');
    const enterCode=async()=>{
      const field=el('#paper16Order [name=code]');
      field.focus();field.value='000001';field.dispatchEvent(new Event('input',{bubbles:true}));
      await click('[data-paper-symbol="000001"]');
    };
    await enterCode();
    await click('#paper16Order [type=submit]');await until('[data-paper-cancel]');
    await click('[data-paper-cancel]');
    await until(()=>!el('[data-paper-cancel]'));
    await enterCode(); await click('#paper16Order [type=submit]');
    await until('[data-paper-cancel]'); await click('[data-paper-step="1"]');
    await click('[data-paper-tab=positions]');await until('[data-paper-stock="000001"]');
    await shot('settlement');
    await click('[data-paper-stock="000001"][data-paper-side=sell]');
    await click('#paper16Order [type=submit]');await until('[data-paper-cancel]');
    await click('[data-paper-step="1"]');
    await click('[data-paper-tab=trades]');await until(()=>count('#paper16Ledger tbody tr')===2);
    await until(()=>!el('#toast').innerText);await shot('trades');
    await click('#paper16Order [data-paper-side=buy]');
    await enterCode();
    const qty=el('#paper16Order [name=qty]');
    qty.value=1000;qty.dispatchEvent(new Event('input',{bubbles:true}));
    await click('#paper16Order [type=submit]');await until('[data-paper-cancel]');
    await click('[data-paper-step="20"]');
    await click('[data-paper-tab=positions]');await until('[data-paper-stock="000001"]');
    await until(()=>!el('#toast').innerText);await shot('paper');
    await nav('multi');await until('[data-p15=evidence]');
    check(!el('#query').disabled,'restore search');
    await click('[data-p15=evidence]');
    await until('[data-p15-compare]');
    const target=el('[data-a=fromSignal16]').dataset.v;
    await action('fromSignal16');await until('#lab16Form');
    check(el('[name=codes]').value===target.split('|')[0],'prefill symbol');
    check(count('[data-l16-strategy][aria-pressed=true]')===1,'prefill strategy');
    await nav('multi');await until('[data-p15=evidence]');await click('[data-p15=evidence]');
    await action('orderFrom16');await until('#paper16Order');
    await until(()=>el('#paper16Order [name=code]').value===target.split('|')[0]);
    check(!el('#paper16Ahead').hidden,'identify later signal');
    check(!el('#paper16Order [name=strategy]').value,'no later label');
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
        patch(
            "radar.app.web_bridge.QFileDialog.getSaveFileName",
            return_value=(str(Path(folder) / "export.zip"), "ZIP (*.zip)"),
        ),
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
        QTimer.singleShot(65000, win.quit)
        app.exec()
        print(result)
        assert result == ["OK"]
        with zipfile.ZipFile(Path(folder) / "export.zip") as exported:
            assert exported.testzip() is None and "汇总.csv" in exported.namelist()
            assert len(exported.namelist()) == 61
        feed.assert_not_called()
        sector_feed.assert_not_called()
