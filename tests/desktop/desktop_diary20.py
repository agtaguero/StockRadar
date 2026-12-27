"""Drive the diary in a fresh offline Qt profile, including plan links and real paper fills."""

import csv
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from radar.app.core import Core
from radar.portfolio import journal
from tests.support.desktop_kit import QApplication, QTimer, Window, start_when_ready

SCRIPT = r"""
(async () => {
  const el = selector => document.querySelector(selector);
  const count = selector => document.querySelectorAll(selector).length;
  const check = (ok, message) => { if (!ok) throw Error(message); };
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const until = async test => {
    for (let n = 0; n < 130; ++n) {
      if (typeof test === 'string' ? el(test) : test()) return;
      await wait(75);
    }
    throw Error('timeout ' + test);
  };
  const ready = () => until(() => !el('#diary20View[aria-busy],#plan19View[aria-busy]'));
  const click = async selector => {
    await until(selector);
    const node = el(selector);
    check(!node.disabled, 'disabled ' + selector);
    node.click();
    await wait(75);
    await ready();
  };
  const set = (selector, value) => {
    const node = el(selector);
    check(node, 'missing ' + selector);
    node.value = value;
    node.dispatchEvent(new Event('input', {bubbles:true}));
    node.dispatchEvent(new Event('change', {bubbles:true}));
  };
  const shot = async name => {
    document.activeElement?.blur();
    if (window.saveShots) await until(() => !el('#toast').textContent);
    await wait(window.saveShots ? 380 : 60);
    for (const item of document.querySelectorAll('main,#d20Filters,.d20-grid,.d20-attribution,#d20Ledger,#d20Dialog[open],#d20Entry')) {
      check(item.scrollWidth <= item.clientWidth + 1, 'overflow ' + name + ' ' + item.id + ' ' + item.className);
    }
    if (window.saveShots) {
      window.capture = 'diary20-' + name;
      await until(() => !window.capture);
    }
  };
  const action = name => click('[data-d20="' + name + '"]');
  const nav=page=>{RadarUI.navigate(page);return new Promise(r=>setTimeout(r,120))};
  const fields = values => {
    for (const [key, value] of Object.entries(values)) set('#d20Entry [name=' + key + ']', value);
  };
  const submit = () => click('#d20Entry [type=submit]');
  const rows = () => count('#d20Ledger tbody tr');
  const kpi = () => el('.d20-metrics strong').textContent;
  const group = key => click('[data-d20=group][data-value=' + key + ']');
  try {
    await nav('diary20');
    await until('#d20Filters');
    check(el('.d20-start') && el('[data-d20=export]').disabled, 'empty');
    await shot('start');
    const call = window.RadarUI.call;
    await call('savePlan19', {account:0, plan:{code:'000001', strategy:'自定义', entry:10, target:12,
      stop:9, zoneLow:9.9, zoneHigh:10.1, confirm:'回落后企稳', risks:'注意跳空', days:8, status:'已确认'}});
    await action('plans');
    await click('#plan19View [data-a=diaryFrom20]');
    await until('#d20Dialog[open] #d20Entry');
    const f = el('#d20Entry').elements;
    check(f.code.value === '000001' && f.code.readOnly && f.planId.value && f.strategy.value === '自定义', 'plan');
    fields({qty:300, buyPrice:10, sellPrice:11, buyDate:'2025-12-10', sellDate:'2025-12-10',
      buyFees:5, sellFees:7, deviation:'按计划执行', tags:'回踩，缩量', note:'复查 <成交量> & 支撑位'});
    await submit();
    check(el('#d20Error').textContent.includes('晚于'), 'T+1');
    fields({sellDate:'2025-12-12'});
    check(el('#d20Preview').textContent.includes('+288.00'), 'preview');
    await shot('entry');
    await submit();
    check(rows() === 1 && kpi() === '+288.00', 'manual P&L');
    await action('edit');
    check(el('#d20Entry').elements.note.value === '复查 <成交量> & 支撑位', 'escaping');
    check(el('#d20Plan').textContent.includes('回落后企稳'), 'snapshot');
    fields({strategy:'回踩确认', sellFees:8});
    await submit();
    check(kpi() === '+287.00', 'fees');

    await action('new');
    fields({code:'600036', strategy:'趋势跟随', qty:500, buyPrice:40, sellPrice:39.2,
      buyDate:'2025-11-12', sellDate:'2025-11-18', buyFees:6, sellFees:15,
      deviation:'止损不及时', tags:'放量', note:'回看跌破均线的时间'});
    await submit();
    check(rows() === 2 && kpi() === '-134.00', 'net result');
    for (const [code, strategy, buyDate, sellDate, buyPrice, sellPrice, qty, deviation] of [
      ['601899','趋势跟随','2025-10-15','2025-10-27',21,23.3,500,'按计划执行'],
      ['002463','放量突破','2025-11-03','2025-11-04',45,43.9,300,'追涨'],
      ['600900','回踩确认','2025-12-01','2025-12-03',26,25.9,400,'过早卖出'],
      ['600030','区间反弹','2025-09-11','2025-09-12',28,28.59,200,'']
    ]) {
      const name = window.RadarUI.state().quotes.find(q => q.code === code)?.name || code;
      await call('saveDiary20', {account:0, entry:{code,name,strategy,buyDate,sellDate,buyPrice,sellPrice,qty,
        buyFees:5,sellFees:8,deviation}});
    }
    await action('refresh');
    check(rows() === 6 && count('button.d20-attribution') === 4 && count('.d20-mistake') === 3, 'groups');
    await shot('manual');
    await click('[data-key=planId]');
    check(rows() === 1 && kpi() === '+287.00', 'linked plan filter');
    await action('clear');
    await group('month');
    await shot('month');
    await click('[data-key=month][data-value="2025-11"]');
    check(rows() === 2, 'month filter');
    await action('reset');
    await group('holding');
    await click('[data-key=holding][data-value="1天"]');
    check(rows() === 2, 'holding');
    await action('clear');
    await group('tags');
    await click('[data-key=tag][data-value="回踩"]');
    check(rows() === 1 && kpi() === '+287.00', 'tags');
    await action('export');
    await action('reset');
    await click('[data-key=deviation][data-value="追涨"]');
    check(rows() === 1 && kpi() === '-343.00', 'mistakes');
    await action('reset');
    set('#d20Filters [name=query]', '复查');
    await click('#d20Filters [type=submit]');
    check(rows() === 1 && kpi() === '+287.00', 'search');
    await action('reset');
    await click('#d20Ledger tr:last-child [data-d20=delete]');
    await action('close');
    check(rows() === 6, 'cancel delete');
    await click('#d20Ledger tr:last-child [data-d20=delete]');
    await action('confirm');
    check(rows() === 5, 'delete');
    await group('strategy');

    await nav('paper16');
    await click('[data-paper-open]');
    await click('#paper16Open [type=submit]');
    await until('#paper16Order');
    const target = el('#paper16Order [name=code]');
    target.focus();
    target.value = '000001';
    target.dispatchEvent(new Event('input', {bubbles:true}));
    await click('[data-paper-symbol="000001"]');
    await click('#paper16Order [type=submit]');
    await until('[data-paper-cancel]');
    // Press both without yielding to the host. The tab must not be lost during settlement.
    el('[data-paper-step="1"]').click();
    check(el('#paper16View[aria-busy]'), 'settlement is in progress');
    const positions = el('[data-paper-tab=positions]');
    check(getComputedStyle(positions).pointerEvents === 'auto', 'ledger navigation remains interactive');
    positions.click();
    check(el('[data-paper-tab=positions][aria-pressed=true]'), 'switched during settlement');
    await until(() => !el('#paper16View[aria-busy]'));
    await click('[data-paper-stock="000001"][data-paper-side=sell]');
    await click('#paper16Order [type=submit]');
    await until('[data-paper-cancel]');
    await click('[data-paper-step="1"]');
    await until(() => !el('[data-paper-cancel]'));
    await click('#paper16View [data-a=diaryFrom20]');
    await until('#d20Ledger');
    check(rows() === 2 && !el('[data-d20=delete],[data-d20=new]'), 'paper trades');
    const paper = el('#d20Account').value;
    const balance = kpi();
    await action('edit');
    check(el('.d20-fill') && !el('#d20Entry [name=qty]') && el('[name=planId]').length === 1, 'immutable');
    fields({deviation:'过早卖出', tags:'复核', note:'按模拟账户结算日回看'});
    await shot('annotation');
    await submit();
    check(kpi() === balance && rows() === 2, 'paper P&L unchanged');
    await shot('paper');
    await action('account');
    await until('[data-paper-account]');
    check(el('[data-paper-account]').value === paper, 'reopen paper');
    await nav('diary20');
    await until('#d20Account');
    set('#d20Account', '0');
    await ready();
    check(rows() === 5, 'manual account restored');
    window.outcome = 'OK';
  } catch(e) {
    window.capture = 'diary20-error';
    window.outcome = [e.message,e.stack,el('main').innerText.slice(0,900),el('#toast').textContent].join(' ');
  }
})();
"""


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        tempfile.TemporaryDirectory() as exports,
        patch("radar.market.quotes.urlopen", side_effect=AssertionError("network")) as feed,
        patch("radar.market.sector_rotation.urlopen", side_effect=AssertionError("network")) as sectors,
        patch(
            "radar.app.web_bridge.QFileDialog.getSaveFileName",
            return_value=(str(Path(exports) / "trades.csv"), "CSV"),
        ),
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
        start_when_ready(page, script, poll)
        QTimer.singleShot(55000, win.quit)
        app.exec()
        assert results == ["OK"], results
        with (Path(exports) / "trades.csv").open(encoding="utf-8-sig", newline="") as file:
            exported = list(csv.DictReader(file))
        assert len(exported) == 1 and exported[0]["股票代码"] == "000001"
        assert exported[0]["复盘笔记"] == "复查 <成交量> & 支撑位"
        restored = Core(folder)
        try:
            manual = journal.request(restored, "diary20", {})
            assert len(manual["entries"]) == 5
            assert manual["entries"][0]["plan"]["entry"] == 10
            paper = journal.request(restored, "diary20", {"account": manual["accounts"][1]["id"]})
            assert paper["summary"]["count"] == 1
            assert paper["entries"][0]["note"] == "按模拟账户结算日回看"
        finally:
            restored.db.close()
        feed.assert_not_called()
        sectors.assert_not_called()
        print("Desktop diary, paper annotations, filtered CSV and database reopen OK")
