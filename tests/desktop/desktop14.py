"""Exercise the 1.4 screens in a disposable profile, with networking disabled."""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from radar.app.services import DesktopServices
from radar.market import demo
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
    await action('dismissGuide41');
    await until('.srMarketBar');
    check(!el('.welcome41')&&RadarUI.state().mode==='demo','visible example market');
    await shot('overview');
    await nav('mood');await until('.mood-results');
    check(main().includes('48 / 48'),'demo count');
    await shot('mood');
    await click('[data-mood=limitUp]');
    check(main().includes('没有符合'),'empty filter');
    await click('[data-mood=all]');
    await click('.mood-results [data-a=detail]');
    await until('#chart canvas');
    check(el('.modal').innerText.includes('行业与概念'),'no concepts');
    await action('close');
    await nav('tools');await until('[data-v=health]');await click('[data-v=health]');await until('[data-a=runQuality]');
    await action('runQuality');await until('[data-a=confirmRepair]');
    check(main().includes('600519'),'no missing item');
    await shot('quality');
    await action('confirmRepair');await action('doRepair');
    await until(()=>main().includes('修复完成'));
    check(main().includes('修复 1 根') && main().includes('0 只待核对'),'repair readback');
    await click('[data-v=backups]');
    // Both backup labels also appear in the static help above the table.
    const backup=type=>[...document.querySelectorAll('main [data-a=askRestore]')]
      .find(button=>button.closest('tr').innerText.includes(type));
    await action('localBackup');
    await until(()=>backup('手动备份')&&!RadarUI.state().jobs.includes('backupLocal'));
    await nav('settings');
    el('[name=minScore]').value=82;
    await click('[data-form=settings] .primary');
    await until(()=>RadarUI.state().config.minScore===82);
    await nav('tools');await until(()=>backup('手动备份'));
    backup('手动备份').click();await until('[data-a=restoreBackup]');
    await action('restoreBackup');
    await until(()=>backup('恢复前副本')&&RadarUI.state().config.minScore===75);
    await nav('settings');
    check(el('[name=minScore]').value==='75','restore did not revert config');
    await nav('archive');await until('#archiveView');
    check(main().includes('前往盘后扫描'),'archive initially empty');
    await nav('sweep');await action('sweep');
    await until('[data-a=reportInfo]');
    await nav('archive');await until('[data-archive-evidence]');
    await shot('archive');
    await click('[data-archive-evidence]');await until('dialog[open]');
    check(el('dialog').innerText.includes('评分依据'),'evidence');
    await click('[data-archive-action=close]');
    const ticker=el('[data-archive-filter=code]');
    ticker.focus();ticker.value='贵州';ticker.dispatchEvent(new Event('input',{bubbles:true}));
    await click('.stock-menu [role=option]');
    check(ticker.value==='600519','pick archive code by name');
    await click('[data-archive-action=search]');
    check(el('#archiveView tbody')?.children.length===2,'archived both styles');
    await nav('sector');
    await until(()=>main().includes('行业') && !el('#srSnapshotProgress'));
    await shot('sectors');
    await click('[data-sec=kind][data-value=themes]');
    await click('[data-sec=period][data-value="20"]');
    check(el('[data-value="20"]').getAttribute('aria-pressed')==='true','rotation window');
    await click('.sc-stock');
    await until('#chart canvas');
    await action('close');
    await nav('tools');
    await click('[data-v=health]');
    // windows_payload45 isolates registry checks under a temporary key.
    if(RadarUI.state().platform!=='Windows'){
      for(const next of ['off','on']){
        await action('startLogin');
        await until('[data-a=startLogin][data-v="'+next+'"]');
        check(el('[data-a=startLogin]').dataset.v===next,'temporary XDG startup '+next);
      }
    }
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
        login_states = []
        # Restoring the backup above replaces the instance before the login test.
        request = DesktopServices.request

        def observe(service, op, data):
            response = request(service, op, data)
            if op == "startLogin":
                entry = Path(folder) / "autostart" / "stockradar.desktop"
                login_states.append((data["enabled"], entry.is_file(), response["autostart"]))
            return response

        db = win.bridge.core.db.connection
        with db:
            db.execute(
                "DELETE FROM bars WHERE code='600519' AND date=?", (demo.history("600519")[-11]["date"],)
            )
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
        with patch.object(DesktopServices, "request", observe):
            app.exec()
        print(result)
        assert result == ["OK"]
        if os.name != "nt":
            assert login_states == [(True, True, True), (False, False, False)], login_states
        feed.assert_not_called()
        sector_feed.assert_not_called()
