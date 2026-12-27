"""Stress real desktop inputs while replaying a large history. No external traffic.

python -m tools.window_scale64                  # 5,000 stocks x 250 days
python -m tools.window_scale64 --quick          # 320 x 64
python -m tools.window_scale64 --short --trace  # 5,000 x 64, add web timings
The temporary live-format library is synthetic. Qt timer gaps are observations,
not an FPS guarantee. The trace records locally dispatched composition events,
not a native IME. A frame callback does not measure physical presentation.
"""

import argparse
import json
import math
import sqlite3
import time
from contextlib import ExitStack, closing
from unittest.mock import patch

from radar.ai import transport as transport29
from radar.app.desktop_window import LocalPage
from radar.market import data_center as center17
from radar.market import quotes as feeds
from radar.research import assessment as assessment64
from tests.support.desktop_kit import Core, QTimer, run
from tests.unit.test_daily50 import quote
from tools.scale64 import seed

SCRIPT = r"""
const errs=[], latency=[];
addEventListener('error',e=>errs.push(String(e.message)));
addEventListener('unhandledrejection',e=>errs.push(String(e.reason)));
const status=()=>RadarUI.call('audit64');
const stopping='[data-do=stop64]';
async function panel(){
  await open('ideas50');
  await act('open64','short');
  await until(()=>q('.audit64'),'scorecard');
}
async function start(){
  if(q('.options64:not([open])'))await click('.options64 summary');
  enter('days',String(DAYS));enter('basis','local');enter('end','2025-12-31');
  await submit('start64');
  await until(()=>q(stopping),'work started');
}
function observe(action,ready){
  return new Promise((resolve,reject)=>{
    const node=new MutationObserver(()=>{
      if(!ready())return;
      node.disconnect();clearTimeout(timeout);resolve(performance.now()-begin);
    });
    const timeout=setTimeout(()=>{node.disconnect();reject(Error('action not applied'))},15000);
    node.observe(q('main'),{subtree:true,childList:true,characterData:true,attributes:true});
    const begin=performance.now();
    action();
  });
}
async function cancel(){
  await start();
  latency.push(await observe(()=>q(stopping).click(),
    ()=>!q(stopping)&&visible().includes('保留上次完整结果')));
  await until(()=>!q('main .studio[aria-busy]'));
}
check(RadarUI.live(),'temporary isolated live library');
await panel();await cancel();
check(!(await status()).reports.replay,'first cancellation wrote no report');
console.info('audit-window-start');
const began=performance.now();
await start();
console.info('audit-step market');
await open('market50');
const input='#market50View [name=search50]', el=q(input);
const rows=()=>all('#marketRows50 tbody tr[data-market65]');
await until(()=>rows().length>10,'populated quotes');
el.focus();
console.info('audit-step filter');
const filtered=await observe(()=>field(input,'60000'),
  ()=>rows().length===9&&rows().every(r=>r.dataset.market65.startsWith('60000')));
rows()[1].cells[2].click();
const code=rows()[1].dataset.market65;
rows()[1].dispatchEvent(new KeyboardEvent('keydown',{key:' ',bubbles:true,cancelable:true}));
el.focus();
el.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}));
let text='';
function compose(value){
  text='60000'+value;
  el.value=text;
  el.dispatchEvent(new InputEvent('input',{data:value,bubbles:true,isComposing:true}));
}
compose('观');
console.info('audit-step edit');
const trace=TRACE_ENABLED, samples={timer:[],call:[],input:[],frame:[]};
function summarize(values){
  const n=values.length;
  values.sort((a,b)=>a-b);
  const p=f=>n?Number(values[Math.ceil(n*f)-1].toFixed(2)):null;
  return {n,median:p(.50),p95:p(.95),p99:p(.99),maximum:p(1),over200:values.filter(v=>v>200).length};
}
let prev=performance.now();
const heartbeat=trace&&setInterval(()=>{
  const t=performance.now();samples.timer.push(t-prev);prev=t;
},20);
const pendingFrames=[];
function intact(){
  check(document.activeElement===el&&el.isConnected&&el.value===text,'composition or focus');
  const picked=q('#marketRows50 [aria-current=true]');
  check(picked?.dataset.market65===code&&picked.querySelector('input')?.checked,'comparison and selection');
  check(q('#marketActions65').innerText.includes(code),'toolbar changed');
}
let data=await status(), polls=0;
const stages=new Set();
check(data.running,'test must overlap the full replay');
while(data.running){
  intact();polls++;
  if(trace?(polls-1)%3===0:polls%10===0){
    const begin=trace&&performance.now();
    compose(text.endsWith('潮')?'观':'观潮');
    if(trace){
      samples.input.push(performance.now()-begin);
      pendingFrames.push(new Promise(resolve=>requestAnimationFrame(()=>{
        samples.frame.push(performance.now()-begin);
        resolve();
      })));
    }
  }
  stages.add(data.progress);
  await delay(500);
  const started=trace&&performance.now();
  data=await status();
  if(trace)samples.call.push(performance.now()-started);
}
const elapsed=performance.now()-began;
console.info('audit-window-done');
const webMs={};
if(trace){
  clearInterval(heartbeat);
  await Promise.all(pendingFrames);
  check(samples.input.length===samples.frame.length,'missing frame callback');
  for(const [k,v] of Object.entries(samples))webMs[k]=summarize(v);
}
intact();
el.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true}));
field(input,'');
const r=data.reports.replay;
check(r?.basis==='local'&&r.sessions===DAYS&&r.stocks===SIZE,'completed opening-auction comparison '+data.note);
const terms=Object.values(r.groups).flat();
check(terms.map(t=>t.h).join()==='1,3,5,10,20,30','all replay periods');
for (const t of terms){
  check(t.signals===DAYS&&t.n===DAYS-t.h-1,'signal count '+t.h);
  check(t.peers.orders===t.n*SIZE,'every eligible stock '+t.h);
}
await panel();
await until(()=>q('.results64'),'reloaded results');
await act('days64','0');
await until(()=>q('.ledger64 details summary'),'first page of operations');
await cancel();
check((await status()).reports.replay.id===r.id,'last report retained');
check(!errs.length,errs.join(' / '));
console.info('audit-window '+JSON.stringify({elapsed,filtered,polls,stages:stages.size,latency,webMs}));
"""


def prepare(home, size, days):
    path = seed(home, size, days)
    c = Core(home)
    try:
        db = c.db.connection
        center17.write(db, "review50", dict(enabled=False, network=False))
        codes = [r[0] for r in db.execute("SELECT DISTINCT code FROM bars32") if r[0].isdigit()]
        assert len(codes) == size
        c.db.save_quotes([quote(code, name=f"示例{code}") for code in codes])
    finally:
        c.db.close()
    print("fixture", size, days, path.stat().st_size, flush=True)
    return path


def inspect(path, size, days):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA quick_check").fetchone() == ("ok",)
        result = assessment64._reports(db)["replay"]
        assert result["sessions"] == days and result["stocks"] == size
        pages = math.ceil(days / assessment64.PAGE)
        assert db.execute("SELECT count(*) FROM audit64").fetchone()[0] == 1 + 6 * pages
        for group in result["groups"].values():
            for term in group:
                span = dict(mode="replay", id=result["id"], h=term["h"])
                batches = [assessment64._page(db, dict(span, page=i)) for i in range(pages)]
                assert sum(len(batch["rows"]) for batch in batches) == days
                assert sum(r["status"] == "ok" for b in batches for r in b["rows"]) == term["n"]
        return 6 * pages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    dimensions = parser.add_mutually_exclusive_group()
    dimensions.add_argument("--quick", action="store_true")
    dimensions.add_argument("--short", action="store_true")
    parser.add_argument("--trace", action="store_true")
    args = parser.parse_args()
    size = 320 if args.quick else 5000
    days = 64 if args.quick or args.short else 250
    result = {}
    times, steps = [], []
    original = LocalPage.javaScriptConsoleMessage
    fixtures = []

    def configure(win):
        win.updater.timer.stop()
        timer = QTimer(win)
        timer.timeout.connect(lambda: times.append(time.perf_counter()))

        def receive(page, level, message, *args):
            if message == "audit-window-start":
                steps.append(("start", 0))
                times.append(time.perf_counter())
                timer.start(20)
            elif message.startswith("audit-step "):
                steps.append((message.removeprefix("audit-step "), len(times)))
            elif message == "audit-window-done":
                timer.stop()
                times.append(time.perf_counter())
            elif message.startswith("audit-window "):
                result.update(json.loads(message.removeprefix("audit-window ")))
                result["pages"] = inspect(fixtures[0], size, days)
            else:
                original(page, level, message, *args)

        stack.enter_context(patch.object(LocalPage, "javaScriptConsoleMessage", receive))

    script = SCRIPT.replace("DAYS", str(days)).replace("SIZE", str(size))
    script = script.replace("TRACE_ENABLED", json.dumps(args.trace))
    with (
        ExitStack() as stack,
        patch("socket.create_connection", side_effect=AssertionError("offline")) as network,
        patch.object(feeds, "get_text", side_effect=AssertionError("no quotes")) as quotes,
        patch.object(transport29, "chat", side_effect=AssertionError("no model")) as model,
    ):
        run(
            "window-scale64",
            script,
            prepare=lambda folder: fixtures.append(prepare(folder, size, days)),
            configure=configure,
            timeout=180000 if size < 5000 else 1500000,
        )
    for target in (network, quotes, model):
        target.assert_not_called()
    assert len(times) > 5 and result["pages"] > 0
    spans = [round((b - a) * 1000, 2) for a, b in zip(times, times[1:])]
    gaps = sorted(spans)
    result["stepMaxMs"] = {
        key: max(spans[max(0, lo - 1) : hi - 1], default=None)
        for (key, lo), (_, hi) in zip(steps, steps[1:] + [("end", len(times))])
    }
    result["qtMs"] = dict(
        n=len(gaps),
        median=gaps[math.ceil(0.50 * len(gaps)) - 1],
        p95=gaps[math.ceil(0.95 * len(gaps)) - 1],
        p99=gaps[math.ceil(0.99 * len(gaps)) - 1],
        maximum=gaps[-1],
        over200=sum(v > 200 for v in gaps),
    )
    if args.trace:
        assert result["webMs"]["call"]["n"] == result["polls"]
        assert result["webMs"]["input"]["n"] == math.ceil(result["polls"] / 3)
    else:
        assert not result.pop("webMs")
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
