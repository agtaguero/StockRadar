"""Offline Qt smoke test for model settings, consent and connection tests."""

import json
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from radar.ai import providers
from tests.support.desktop_kit import QApplication, QTimer, Window, start_when_ready

SCRIPT = r"""
(async()=>{
  const q=s=>document.querySelector(s),wait=ms=>new Promise(r=>setTimeout(r,ms));
  const check=(ok,t)=>{if(!ok)throw Error(t)};
  const until=async f=>{for(let i=0;i<100;i++){if(f())return;await wait(60)}throw Error('Timeout '+f)};
  const click=async s=>{await until(()=>q(s)&&!q(s).disabled);q(s).click();await wait(85)};
  const act=k=>click('[data-m29="'+k+'"]');
  const field=(id,value)=>{const el=q('#m29-'+id);el.value=value;el.dispatchEvent(new Event('input',{bubbles:true}));};
  const shot=async name=>{
    check(q('main').scrollWidth<=q('main').clientWidth+1,'horizontal overflow');
    for(const el of document.querySelectorAll('#m29-root .panel')){
      check(el.scrollWidth<=el.clientWidth+1,'panel clipped');
    }
    document.activeElement?.blur();await wait(130);
    window.capture=name;await until(()=>!window.capture);
  };
  RadarUI.navigate('settings');await new Promise(r=>setTimeout(r,150));
  await click('main [data-v=model29]');
  await until(()=>q('#m29-model'));
  check(!q('#m29-enabled').checked&&!q('#m29-key'),'local/off default');
  check(q('main').innerText.includes('127.0.0.1:11434'),'loopback');
  await shot('model29-local');
  await click('#m29-enabled');await act('save');
  await act('preview');
  await until(()=>q('[data-m29=confirm]'));
  check(q('#m29-check').innerText.includes('连接正常'),'fixed message');
  await act('cancel');
  await click('[data-id=compatible]');
  field('model','sample');
  field('endpoint','http://example.invalid/v1');
  await act('save');
  await until(()=>q('#m29-status')?.innerText.includes('HTTPS'));
  check(!q('[data-m29=confirm]'),'unsafe endpoint accepted');
  await click('[data-id=qwen]');field('auth','env');
  check(q('main').innerText.includes('DASHSCOPE_API_KEY'),'dedicated environment variable');
  await click('[data-id=deepseek]');
  check(!q('#m29-enabled').checked&&q('#m29-key').type==='password','opt-in required');
  field('key','offline-test-credential');
  const draft=q('#m29-key');
  draft.focus();
  // Only the progress signal is simulated. The stop command returns a real local snapshot.
  RadarUI.state().jobs=['refresh'];RadarUI.shell();
  await click('[data-a=stop]');
  await until(()=>q('#toast').innerText.includes('已停止更新')&&!q('[data-a=stop]'));
  check(q('#m29-key')===draft&&draft.value==='offline-test-credential','lost draft on stop');
  check(!q('#m29-root').innerHTML.includes(draft.value),'draft copied into markup');
  await click('#m29-enabled');await act('save');
  await until(()=>q('[data-m29=preview]')&&!q('[data-m29=preview]').disabled);
  check(!q('#m29-key').value&&!q('#m29-root').innerHTML.includes('offline-test-credential'),'key echo');
  await act('preview');
  await until(()=>q('[data-m29=confirm]'));
  check(q('#m29-check').innerText.includes('https://api.deepseek.com/chat/completions'),'destination');
  await shot('model29-preview');
  await act('confirm');
  await until(()=>q('#m29-status')?.innerText.includes('收到文本回答'));
  await act('clear');
  await until(()=>!q('#m29-enabled')?.checked&&q('[data-m29=preview]')?.disabled&&!q('[data-m29=save]')?.disabled);
  check(!q('[data-m29=clear]'),'revoke');
  await act('back');
  await until(()=>q('#ai29View'));
  check(window.RadarUI.here()==='ai29','return to AI assistant');
  window.outcome='OK';
})().catch(e=>{window.capture='error-model29';window.outcome=String(e)+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,400)});
"""

if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("radar.market.quotes.urlopen", side_effect=AssertionError("network")) as quotes,
        patch("radar.ai.ollama._request", side_effect=AssertionError("ollama")) as local,
        patch(
            "radar.ai.transport.chat",
            return_value=dict(
                choices=[dict(message=dict(role="assistant", content="连接正常"), finish_reason="stop")]
            ),
        ) as chat,
    ):
        for key in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"):
            os.environ[key] = folder
        app = QApplication([])
        win = Window(folder)
        win.resize(int(os.getenv("SR_TEST_WIDTH", "1440")), int(os.getenv("SR_TEST_HEIGHT", "960")))
        win.show()
        page = win.view.page()
        results = []

        def result(value):
            name, outcome = json.loads(value or '["",""]')
            if name and os.environ.get("SR_SHOTS"):
                target = Path(os.environ["SR_SHOTS"])
                target.mkdir(parents=True, exist_ok=True)
                assert win.grab().save(str(target / (name + ".png")))
            if outcome:
                results.append(outcome)
                win.quit()
            else:
                QTimer.singleShot(100, poll)

        def poll():
            page.runJavaScript(
                "(()=>{const n=window.capture||'';window.capture='';return JSON.stringify([n,window.outcome||''])})()",
                result,
            )

        start_when_ready(page, SCRIPT, poll)
        QTimer.singleShot(20000, win.quit)
        app.exec()
        assert results == ["OK"], results
        quotes.assert_not_called()
        local.assert_not_called()
        chat.assert_called_once()
        assert chat.call_args.args[2]["messages"] == [
            dict(role="system", content=providers._TEST_SYSTEM),
            dict(role="user", content=providers._TEST_USER),
        ]
        with closing(sqlite3.connect(Path(folder) / "demo.sqlite3")) as db:
            assert "offline-test-credential" not in " ".join(db.iterdump())
        print("desktop_model29 OK")
