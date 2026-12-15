"""Exercise planning, sizing and account isolation in the desktop app using a fresh demo profile."""

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import QApplication, QTimer, Window
from radar import plan19
from radar.core import Core

SCRIPT = r"""
(async () => {
  const el = selector => document.querySelector(selector);
  const check = (condition, reason) => { if (!condition) throw Error(reason); };
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  const until = async test => {
    for (let i = 0; i < 150; ++i) {
      if (typeof test === 'string' ? el(test) : test()) return;
      await pause(70);
    }
    throw Error('timeout ' + test);
  };
  const ready = () => until(() => !el('#plan19View[aria-busy]'));
  const click = async selector => {
    await until(selector);
    const button = el(selector);
    check(!button.disabled, 'disabled ' + selector);
    button.click();
    await pause(50);
    await ready();
  };
  const set = (selector, value) => {
    const input = el(selector);
    check(input, 'missing ' + selector);
    input.value = value;
    input.dispatchEvent(new Event('input', {bubbles: true}));
    input.dispatchEvent(new Event('change', {bubbles: true}));
  };
  const nav = page => click('aside [data-v="' + page + '"]');
  const act = name => click('[data-p19="' + name + '"]');
  const input = name => el('#p19Plan [name="' + name + '"]').value;
  const number = name => Number(input(name));
  const qty = () => Number(el('#p19Size strong')?.textContent.replace(/[^0-9]/g, ''));
  const shot = async name => {
    document.activeElement?.blur();
    if (window.saveShots) await until(() => !el('#toast').textContent);
    await pause(window.saveShots ? 550 : 70);
    for (const item of document.querySelectorAll('main,.p19-bar,.p19-split,#p19Plan,#p19Settings,.p15-details,.p15-disclaimer,.p15-disclaimer .btns')) {
      check(item.scrollWidth <= item.clientWidth + 1, 'horizontal overflow ' + name + ' ' + item.className);
    }
    if (window.saveShots) {
      window.capture = 'plan19-' + name;
      await until(() => !window.capture);
    }
  };
  try {
    await click('#nav [data-a=allPages41]');
    await nav('plan19');
    await until('#p19Lookup');
    await shot('start');
    await nav('multi');
    await click('[data-p15=evidence]');
    await until('[data-p15-compare][aria-pressed=true]');
    const code = el('#p15-title small').textContent;
    const strategy = el('[data-p15-compare][aria-pressed=true]').dataset.p15Compare;
    await shot('evidence');
    await click('dialog[open] [data-a=planFrom19]');
    await until('#p19Size strong');
    check(!el('.p15-dialog[open]'), 'evidence dialog still open');
    check(el('#p19Plan').innerText.includes(code) && el('#p19Plan').innerText.includes(strategy), 'signal link');
    check(input('confirm') && input('risks') && number('days') > 0, 'draft fields');
    check(number('stop') < number('zoneLow') && number('zoneLow') <= number('entry') &&
      number('entry') <= number('zoneHigh') && number('zoneHigh') < number('target'), 'draft prices');
    const original = qty();
    check(original > 0 && original % 100 === 0, 'round lots');
    check(el('#p19Size').innerText.includes('净盈亏比') && el('#p19Size').innerText.includes('税费'), 'net results');
    await shot('draft');

    set('#p19Trial [name=riskPct]', '0.1');
    await until(() => qty() < original && qty() > 0);
    const stop = input('stop');
    set('#p19Plan [name=stop]', input('entry'));
    await click('#p19Plan [type=submit]');
    check(el('#p19PlanError').textContent && !el('#p19Size strong'), 'reject invalid stop');
    set('#p19Plan [name=stop]', stop);
    set('#p19Plan [name=days]', '8');
    set('#p19Plan [name=note]', '复核 <成交量> & 区间');
    set('#p19Plan [name=status]', '已确认');
    await click('#p19Plan [type=submit]');
    await until('#p19Plan [data-p19=delete]');
    await act('book');
    check(el('#p19Rows').innerText.includes(code) && el('#p19Rows').innerText.includes('已确认'), 'saved plan');
    set('#p19Filter', '已结束');
    check(!el('#p19Rows tr'), 'filter');
    set('#p19Filter', '');
    await act('open');
    check(input('note') === '复核 <成交量> & 区间' && input('days') === '8', 'saved text');

    await act('settings');
    check(el('#p19Settings [name=riskPct]').value === '1', 'trial did not change settings');
    set('#p19Settings [name=riskPct]', '0.5');
    set('#p19Settings [name=maxStockPct]', '12');
    await shot('settings');
    await click('#p19Settings [type=submit]');
    await until('#p19Size strong');
    check(el('#p19Trial [name=riskPct]').value === '0.5', 'refreshed sizing inputs');
    await act('risk');
    check(el('.p19-alerts').innerText.includes('单股仓位'), 'threshold alert');
    check(el('.p19-sectors .p19-meter') && el('.p19-correlations + .tablewrap td'), 'sectors and correlations');
    check(el('main').innerText.includes('移动止盈线') && el('main').innerText.includes('沪深 300'), 'exit and market');
    await shot('risk');
    await click('.p19-history summary');
    el('main').scrollTop = 170;
    const top = el('main').scrollTop;
    await window.RadarUI.call('saveRisk19', {account:0, settings:{maxStockPct:13}});
    await window.refreshRisk19();
    check(el('.p19-history').open && el('main').scrollTop === top, 'refresh retained view');
    check(el('.p19-thresholds').innerText.includes('13.00%'), 'refresh changed threshold');

    await nav('paper16');
    await click('[data-paper-open]');
    await click('#paper16Open [type=submit]');
    await until('#paper16Order');
    await nav('plan19');
    await until('#p19Account option:nth-child(2)');
    const paper = el('#p19Account option:nth-child(2)').value;
    set('#p19Account', paper);
    await ready();
    await act('book');
    check(!el('#p19Rows tr'), 'manual plans leaked to paper');
    await act('settings');
    check(el('#p19Settings [name=equity]').readOnly && el('#p19Settings [name=riskPct]').value === '1',
      'paper equity and defaults');
    await act('close');
    await act('new');
    set('#p19Lookup [name=code]', '000001');
    set('#p19Lookup [name=strategy]', '自定义');
    await click('#p19Lookup button[type=submit]');
    for (const [name,value] of Object.entries({entry:10,stop:9,target:12,zoneLow:9.9,zoneHigh:10.1,
      confirm:'收盘再确认',risks:'注意跳空'})) set('#p19Plan [name=' + name + ']', value);
    await click('#p19Plan [type=submit]');
    await until('#p19Plan [data-p19=delete]');
    await act('delete');
    await act('close');
    check(el('#p19Plan [data-p19=delete]'), 'cancel deletion');
    await act('delete');
    await act('confirm');
    await until('#p19Lookup');
    set('#p19Account', '0');
    await ready();
    await until('#p19Size strong');
    check(input('days') === '8' && input('status') === '已确认', 'plan restored');
    check(el('#p19Trial [name=riskPct]').value === '0.5', 'settings restored');
    await act('refresh');
    check(input('note') === '复核 <成交量> & 区间', 'note after refresh');
    window.outcome = 'OK';
  } catch (e) {
    window.capture = 'plan19-error';
    window.outcome = [e.message, e.stack, el('main').innerText.slice(0, 540), el('#toast').textContent].join(' ');
  }
})();
"""


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("radar.feeds.urlopen", side_effect=AssertionError("network")) as feed,
        patch("radar.sectors.urlopen", side_effect=AssertionError("network")) as sector_feed,
    ):
        os.environ.update(XDG_CONFIG_HOME=folder, XDG_DATA_HOME=folder, STOCKRADAR_HOME=folder)
        shots = os.getenv("SR_SHOTS")
        if shots:
            Path(shots).mkdir(parents=True, exist_ok=True)
        app = QApplication([])
        win = Window(folder)
        win.resize(int(os.getenv("SR_TEST_WIDTH", "1440")), int(os.getenv("SR_TEST_HEIGHT", "960")))
        win.show()
        page = win.view.page()
        results = []

        def capture(raw):
            name, outcome = json.loads(raw or '["",""]')
            if name and shots:
                assert win.grab().save(str(Path(shots) / (name + ".png")))
            if outcome:
                results.append(outcome)
                win.quit()
            else:
                QTimer.singleShot(80, poll)

        def poll():
            page.runJavaScript(
                "(()=>{const s=JSON.stringify([window.capture||'',window.outcome||'']);"
                "window.capture='';return s})()",
                capture,
            )

        script = f"window.saveShots={json.dumps(bool(shots))};" + SCRIPT
        QTimer.singleShot(800, lambda: page.runJavaScript(script))
        QTimer.singleShot(1000, poll)
        QTimer.singleShot(55000, win.quit)
        app.exec()
        assert results == ["OK"], results
        restored = Core(folder)
        try:
            manual = plan19.request(restored, "plan19", {"account": 0})
            paper_id = manual["accounts"][1]["id"]
            assert len(manual["plans"]) == 1 and manual["plans"][0]["days"] == 8
            assert manual["settings"]["riskPct"] == 0.5
            assert not plan19.request(restored, "plan19", {"account": paper_id})["plans"]
            assert not restored.db.connection.execute("SELECT 1 FROM paper16_orders").fetchone()
        finally:
            restored.db.close()
        feed.assert_not_called()
        sector_feed.assert_not_called()
        print("Desktop planning and SQLite reopen OK")
