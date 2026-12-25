"""Offline Qt smoke test for evidence, preview, cancellation and approval across three pages."""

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

  window.confirm=()=>true;
  const action=k=>click('[data-ai29='+k+']');
  const tab=k=>click('[data-ai29=tab][data-value='+k+']');
  RadarUI.navigate('ai29');await new Promise(r=>setTimeout(r,150));
  await until(()=>q('.a29-fact'));fits();
  check(!(await RadarUI.call('ai29')).settings.enabled,'opt-in');
  await shot('ai29-stock');
  await action('ref');check(q('#a29Proof').open&&q('.a29-on'),'proof');
  await RadarUI.call('saveModel29',{enabled:true,provider:'ollama',model:'qwen3:8b'});
  for (const k of ['before','after','risk','diary','compare','stock']){
    await tab(k);
    await until(()=>q('.a29-hero'));fits();
    check((await RadarUI.call('ai29')).report.kind===k,'wrong tab '+k);
    if(k==='compare')await shot('ai29-compare');
  }
  const ticker=q('#a29Code');
  ticker.value='x';ticker.dispatchEvent(new Event('input',{bubbles:true}));
  check(!q('.a29-hero')&&!q('[data-ai29=ask]'),'stale report');
  await click('#a29Run button.primary');
  await until(()=>q('.a29-warning'));check(!q('.a29-hero'),'invalid ticker');
  await until(()=>q('#a29Code'));
  q('#a29Code').value='600519';q('#a29Code').dispatchEvent(new Event('input',{bubbles:true}));
  await click('#a29Run button.primary');
  await until(()=>q('.a29-hero'));
  await action('ask');
  await until(()=>q('#a29Payload'));
  check(q('#a29Payload').innerText.includes('合成演示'),'prompt');
  await shot('ai29-preview');
  await click('#a29Cancel');
  check(!q('#a29Payload')&&!q('.a29-analysis'),'cancelled');
  await action('ask');await click('#a29Approve');
  await until(()=>q('.a29-analysis'));
  await action('save');await until(()=>q('[data-ai29=save]').disabled);
  await action('export');
  await tab('history');await action('open');
  await until(()=>q('.a29-analysis'));
  await tab('history');await action('delete');
  await until(()=>!q('.a29-entry'));
  RadarUI.navigate('language29');await new Promise(r=>setTimeout(r,150));
  await click('[data-l29=model]');await click('#a29Approve');await until(()=>q('#l29Confirm'));
  check(q('[data-l29=run]').disabled,'strategy review');
  RadarUI.navigate('events29');await new Promise(r=>setTimeout(r,150));
  await click('[data-ev29=ai]');await click('#a29Approve');await until(()=>q('.ev29-answer'));
  check(q('.ev29-answer').innerText.includes('核对公告'),'event');
  window.outcome='OK';
})().catch(e=>{window.capture='error-ai29';window.outcome=e.message+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,380)+' '+document.querySelector('#toast').innerText});
"""


def generator(config, system, user, cancel):
    if "策略草稿生成器" in system:
        return '{"name":"顺势观察","buy":{"logic":"all","conditions":[{"metric":"change","days":1,"op":">","value":0}]},"sell":null,"stopLoss":5,"takeProfit":12,"unsupported":[]}'
    if "公告与新闻" in system:
        return "材料可能影响经营预期，需核对公告原文。"
    return "[E1] 收盘价格只能代表已确认的时点，关注后续波动。"


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        tempfile.TemporaryDirectory() as exported,
        patch("radar.model29.generate", side_effect=generator) as model,
        patch(
            "main.QFileDialog.getSaveFileName", return_value=(str(Path(exported) / "report.md"), "MD")
        ),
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
        assert model.call_count == 3
        contents = (Path(exported) / "report.md").read_text()
        assert "原始依据" in contents and "[E1] 收盘价格" in contents
        feed.assert_not_called()
        sector.assert_not_called()
        calendar.assert_not_called()
        print("desktop_ai29 OK")
