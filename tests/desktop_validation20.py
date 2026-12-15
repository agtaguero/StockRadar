"""验证本地样本外策略对比、取消、报告复读和 CSV 导出。使用临时演示库，禁止联网。"""

import csv
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import QApplication, QTimer, Window
from radar import validation20
from radar.core import Core

SCRIPT = r"""
(async () => {
  const el = s => document.querySelector(s);
  const all = s => [...document.querySelectorAll(s)];
  const check = (ok, reason) => {if (!ok) throw Error(reason);};
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const until = async test => {
    for (let i = 0; i < 450; i++) {
      if (typeof test === 'string' ? el(test) : test()) return;
      await sleep(55);
    }
    throw Error('timeout ' + test);
  };
  const click = async s => {
    await until(s);
    check(!el(s).disabled, 'disabled ' + s);
    el(s).click();
    await sleep(55);
  };
  const action = (a, v) => click('[data-v20="' + a + '"]' + (v === undefined ? '' : '[data-value="' + v + '"]'));
  const set = (s, v) => {
    const node = el(s);
    check(node, 'missing ' + s);
    node.value = v;
    node.dispatchEvent(new Event('input', {bubbles:true}));
    node.dispatchEvent(new Event('change', {bubbles:true}));
  };
  const shot = async label => {
    document.activeElement?.blur();
    if (window.saveShots) await until(() => !el('#toast').textContent);
    await sleep(window.saveShots ? 350 : 50);
    for (const item of all('main,#validation20View,.v20-bar,.v20-rounds,.v20-pair,.v20-col,.v20-fields,.v20-pad,#validation20View .tablewrap')) {
      if (item.clientWidth) check(item.scrollWidth <= item.clientWidth + 1,
        'overflow ' + label + ' ' + item.className + ' ' + item.scrollWidth + '/' + item.clientWidth);
    }
    if (window.saveShots) {
      window.capture = 'validation20-' + label;
      await until(() => !window.capture);
    }
  };
  try {
    await click('#nav [data-a=allPages41]');
    await click('aside [data-v="lab16"]');
    await click('[data-a="nav"][data-v="validation20"]');
    await until('#validation20Form');
    check(all('[data-v20=strategy][aria-pressed=true]').length === 12, 'default strategies');
    check(all('#v20Timeline>div').length === 2, 'default folds');
    await shot('setup');

    await action('source','journal');
    check(el('[name=pool]').value === 'archive', 'journal pool');
    await action('source','history');
    await action('folds','3');
    check(all('#v20Timeline>div').length === 3, 'three folds');
    set('[name=trainPct]', '70');
    set('[name=commissionBps]', '4.5');
    set('[name=pool]', 'custom');
    set('[name=codes]', '000001');
    await action('group', 'all');
    await click('#runValidation20');
    check(el('.v20-error') && el('[name=commissionBps]').value === '4.5', 'empty selection');
    await action('reset');
    check(el('[name=trainPct]').value === '60' && el('[name=commissionBps]').value === '2.5', 'reset');
    const original = el('[name=start]').value;
    set('[name=start]', el('[name=end]').value);
    await click('#runValidation20');
    await until('.v20-error');
    check(!el('#v20Progress'), 'bad range accepted');
    set('[name=start]', original);

    await click('#runValidation20');
    await until('#v20Progress');
    await action('stop');
    await until('#validation20Form');
    check(el('.v20-error')?.textContent.includes('取消'), 'cancellation');
    check(!(await window.RadarUI.call('validation20')).runs.length, 'cancel saved partial report');
    await click('#runValidation20');
    await until('#v20Progress');
    await until('#v20Detail');
    check(all('#v20Compare tbody tr').length === 12, 'all strategies');
    check(all('.v20-rounds button').length === 2 && all('.v20-chart svg').length === 2, 'two periods');
    check(!/undefined|NaN|null/.test(el('#validation20View').innerText), 'invalid report values');
    const runs = (await window.RadarUI.call('validation20')).runs;
    check(runs.length === 1, 'expected a single complete report');
    const id = runs[0].id;
    const report = await window.RadarUI.call('report20', {id});
    check(report.folds[0].winner === el('#v20Strategy').value, 'trained winner');
    await shot('report');
    await action('fold','1');
    check(report.folds[1].winner === el('#v20Strategy').value, 'next trained winner');
    const next = el('#v20Strategy option:nth-child(2)').value;
    set('#v20Strategy', next);
    const plot = el('[data-chart20=test]');
    plot.focus();
    plot.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));
    check(plot.querySelector('output').textContent.includes(report.folds[1].test.start), 'daily data cursor');
    plot.blur();
    check(plot.querySelector('output').hidden, 'cursor dismissed');
    await click('#v20Detail summary');
    check(el('#v20Detail summary').textContent.includes(next), 'candidate details');
    el('#v20Detail').scrollIntoView();
    await shot('detail');
    await action('series', report.folds[1].winner);
    await click('.v20-params summary');
    el('#v20Compare').scrollIntoView();
    await shot('compare');
    await action('export');
    await until(() => el('#toast').textContent.includes('导出'));
    await action('reuse');
    check(el('[name=pool]').value === 'custom' && el('[name=codes]').value.includes(' '), 'reuse symbols');
    await action('view', 'history');
    await until('#v20History');
    await shot('history');
    await action('open');
    await until('#v20Detail');
    check(el('#v20Strategy').value === report.folds[0].winner, 'reopened report');
    await action('view', 'settings');
    window.RadarUI.navigate('validation20', {id});
    await until('#v20Compare');
    check(all('#v20Compare tbody tr').length === 12, 'linked report');

    // The demo lacks auction history. Do not rank idle cash as a winning strategy.
    await action('view', 'settings');
    await action('group', 'all');
    await action('strategy', '竞价异动');
    await action('folds', '3');
    set('[name=codes]', '000001');
    set('[name=stopLoss]', '3');
    set('[name=slippageBps]', '6.5');
    await click('#runValidation20');
    await until('#v20Detail');
    check(all('.v20-rounds button').length === 3, 'three validation periods');
    check(el('.v20-rounds').innerText.includes('无入选策略'), 'empty winner');
    check(el('.v20-metrics strong').textContent === '—', 'idle cash is not a winner');
    check(el('.v20-foot').innerText.includes('样本不足'), 'small sample warning');
    check(el('#v20Detail').innerText.includes('无评分数据'), 'missing scoring data');
    await shot('inactive');
    window.outcome = 'OK';
  } catch (e) {
    window.capture = 'validation20-error';
    window.outcome = [e.message, e.stack, el('main')?.innerText.slice(0,850), el('#toast')?.textContent].join(' ');
  }
})();
"""


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("radar.feeds.urlopen", side_effect=AssertionError("network")) as feed,
        patch("radar.sectors.urlopen", side_effect=AssertionError("network")) as sectors,
        patch("main.QFileDialog.getSaveFileName", return_value=(str(Path(folder) / "report.csv"), "")),
    ):
        home = Path(folder) / "profile"
        os.environ.update(XDG_CONFIG_HOME=folder, XDG_DATA_HOME=folder, STOCKRADAR_HOME=str(home))
        shots = os.getenv("SR_SHOTS")
        if shots:
            Path(shots).mkdir(parents=True, exist_ok=True)
        app = QApplication([])
        win = Window(home)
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
        QTimer.singleShot(85000, win.quit)
        app.exec()
        assert results == ["OK"], results
        restored = Core(home)
        try:
            runs = validation20.recent(restored.db.connection)
            assert len(runs) == 2
            inactive = validation20.report(restored.db.connection, runs[0]["id"])
            assert inactive["params"]["costs"]["slippageBps"] == 6.5
            assert inactive["params"]["stopLoss"] == 3
            assert len(inactive["folds"]) == 3 and not inactive["summary"]["selectedFolds"]
            report = validation20.report(restored.db.connection, runs[1]["id"])
            assert len(report["folds"]) == 2
            assert not restored.db.connection.execute("SELECT 1 FROM lab16_runs").fetchone()
            with (Path(folder) / "report.csv").open(encoding="utf-8-sig", newline="") as fh:
                rows = list(csv.DictReader(fh))
            assert len(rows) == 48 and {r["区间"] for r in rows} == {"训练", "验证"}
        finally:
            restored.db.close()
        feed.assert_not_called()
        sectors.assert_not_called()
        print("Desktop validation, CSV and SQLite reopen OK")
