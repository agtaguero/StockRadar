"""Real desktop with a busy research worker, a large library and ongoing IME input.

The injected stage notifications use the normal Qt worker / bridge path.
Durations are descriptive. Correctness depends on focus, drafts and DOM writes.
"""

import json
import math
import threading
from statistics import median
from unittest.mock import patch

from radar.ai import agent as agent662
from radar.app.desktop_window import LocalPage
from tests.support.desktop_kit import offline_libraries, run
from tools.input_performance471 import configure

SCRIPT = r"""
const results={stocks:RadarUI.state().quotes.filter(s=>/^\d{6}$/.test(s.code)).length,
  footerChanges:0,times:{research:[],chat:[]}};
check(results.stocks>=5900,'small sample');
const action=k=>click('[data-r662="'+k+'"]');
const receive=RadarUI.Guide51.receive;
RadarUI.Guide51.receive=msg=>{
  if(!msg.agentProgress662||Object.keys(msg).length!==1)return receive(msg);
  const section=q('#s51ask').offsetHeight?'chat':'research';
  const observer=new MutationObserver(()=>{});
  observer.observe(q('#footer'),{subtree:true,childList:true,characterData:true});
  const start=performance.now();
  let handled;
  queueMicrotask(()=>{
    if(observer.takeRecords().length)results.footerChanges++;
    observer.disconnect();
    const layout=performance.now();
    void document.body.offsetHeight;
    const end=performance.now();
    results.times[section].push({total:end-start,handler:handled-start,wait:layout-handled,layout:end-layout});
  });
  receive(msg);
  handled=performance.now();
};
RadarUI.Guide51.research();
await until(()=>q('#r662question')?.offsetHeight,'research');
await action('exercise');
await action('start');
await until(()=>results.times.research.length>=8,'first stages');
await action('chat');
const chat=q('#s51ask');
chat.focus();
chat.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}));
const text='帮我查一下今天的行情';
for(let i=1;i<=text.length;i++){
  const n=results.times.chat.length;
  chat.value=text.slice(0,i);
  chat.dispatchEvent(new InputEvent('input',{bubbles:true,isComposing:true}));
  chat.setSelectionRange(i-1,i);
  chat.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',isComposing:true,bubbles:true}));
  await until(()=>results.times.chat.length>n,'typing during worker');
  check(q('#s51ask')===chat&&document.activeElement===chat,'lost editor or focus');
  check(chat.selectionStart===i-1&&chat.selectionEnd===i&&chat.value===text.slice(0,i),'lost IME range');
}
chat.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true}));
console.info('typed662');
await action('research');
await until(()=>q('#r662summary .r662-cite'),'report');
await action('chat');
check(q('#s51ask').value===text,'lost draft');
console.info('perf662 '+JSON.stringify(results));
"""


def summary(samples):
    values = sorted(samples)
    return {
        "median": round(median(values), 2),
        "p95": round(values[math.ceil(len(values) * 0.95) - 1], 2),
        "max": round(values[-1], 2),
    }


def main():
    results = []
    typed = threading.Event()
    original = LocalPage.javaScriptConsoleMessage
    worker = agent662.run

    def receive(page, level, message, *args):
        if message == "typed662":
            typed.set()
        elif message.startswith("perf662 "):
            results.append(json.loads(message.removeprefix("perf662 ")))
        else:
            original(page, level, message, *args)

    def delayed(seed, config, control, post):
        # Keep posting through the end of the IME sequence on a slower desktop.
        for i in range(512):
            if i >= 64 and typed.is_set():
                break
            control.checkpoint()
            post("progress", dict(stage=f"行情批次 {i + 1}"))
            control.wait(0.04)
        return worker(seed, config, control, post)

    with (
        patch.object(LocalPage, "javaScriptConsoleMessage", receive),
        patch("radar.ai.agent.run", side_effect=delayed),
        patch("radar.market.quotes.urlopen", side_effect=AssertionError("public network")) as public,
        patch("radar.ai.transport.request", side_effect=AssertionError("model network")) as model,
    ):
        run("assistant-performance", SCRIPT, offline_libraries, configure, timeout=120000)
        public.assert_not_called()
        model.assert_not_called()
    assert len(results) == 1
    report = results[0]
    report["milliseconds"] = {
        key: {
            "n": len(rows),
            **summary(row["total"] for row in rows),
            **{name: summary(row[name] for row in rows) for name in ("handler", "wait", "layout")},
        }
        for key, rows in report.pop("times").items()
    }
    print(json.dumps(report))
    assert report["footerChanges"] == 0, "research-only notifications touched the page footer"


if __name__ == "__main__":
    main()
