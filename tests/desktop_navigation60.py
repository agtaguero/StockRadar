"""Exercise a round trip through the desktop with a synthetic 5,948-stock quote list.

Eight rounds for CI. Set SR_NAV_ROUNDS=200 for a longer comparison. With
SR_NAV_IDLE_MS=650 the user pauses before the next action. Idle time is not
included in results. Times end at a frame callback before presentation.
"""

import json
import math
import os
import sys
from pathlib import Path
from statistics import median
from unittest.mock import patch

if os.name == "nt" and (Path(sys.executable).parent / "python313._pth").is_file():
    import launch

    launch.prepare()
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from desktop_kit import offline_libraries, run
from input_performance471 import configure

from main import LocalPage

SCRIPT = r"""
const errors=[];
addEventListener('error',e=>errors.push(String(e.message)));
addEventListener('unhandledrejection',e=>errors.push(String(e.reason)));
const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
async function measure(action, key, row) {
  if(DWELL) await delay(DWELL);
  await frame();
  const start=performance.now();
  await action();
  void q('main').offsetHeight;
  await frame();
  row[key]=performance.now()-start;
}
async function find(selector) {
  for(let i=0;i<1200;i++) {
    const item=q(selector);
    if(item) return item;
    await frame();
  }
  throw Error('Missing '+selector);
}
async function press(selector) {
  const button=await find(selector);
  check(!button.disabled && button.getClientRects().length,selector);
  button.click();
}
async function visit(key,selector,options={}) {
  RadarUI.navigate(key,options);
  await find(selector);
  check(!/undefined|NaN|\[object Object\]/.test(visible()),'invalid '+key);
  check(!q('main .sr-alert')?.innerText,'alert '+key);
}
await find('#s51today');
if(q('[data-a=dismissGuide41]')) await click('[data-a=dismissGuide41]');
const stocks=RadarUI.state().quotes.filter(q=>/^\d{6}$/.test(q.code)).length;
check(stocks>=5900,'stock count');
for(let i=0;i<ROUNDS;i++) {
  const row={stocks};
  const op=i%2?'position':'rule';
  const tab=i%2?'mine.position':'activity.rule';
  const selector='#home-'+op+'-search';
  await measure(async()=>{
    await press('[data-w51=tab][data-id="'+tab+'"]');
    // A saved tab preference can take more than one frame to reach the page.
    await find('[data-tab51="'+op+'"]:not([hidden]) '+selector);
  },'tab',row);
  const el=q(selector);
  check(el.getClientRects().length,'missing tab');
  await measure(async()=>{
    el.focus();
    field(selector,'贵州');
    RadarUI.render();
    check(el.isConnected && document.activeElement===el && el.value==='贵州','focus '+op);
  },'edit',row);
  field(selector,'');
  await press('#s51launch');
  await find('#s51guide:not([hidden]) #s51ask');
  field('#s51ask','什么是回撤？');
  await press('[data-g51=min]');
  check(q('#s51guide').hidden,'minimize');
  await measure(()=>visit('market50','#market50View [name=search50]'),'market',row);
  await measure(()=>visit('profile50','#profile50View:not([aria-busy]) [name=term]',
                         {code:'600519'}),'profile',row);
  await measure(()=>visit('wallet','#personal50[data-page=wallet] #termPersonal50'),'wallet',row);
  await measure(()=>visit('home','#s51today'),'home',row);
  await frame();
  for(const key of ['#s51launch','#s51guide','#home-position-search','#home-rule-search']) {
    check(all(key).length===1,'duplicate '+key);
  }
  check(!errors.length,errors.join(' / '));
  check(q('main').scrollWidth<=q('main').clientWidth+2,'overflow');
  row.nodes=all('*').length;
  console.info('navigation60 '+JSON.stringify(row));
}
"""


def summarize(rows):
    count = len(rows)
    segment = max(1, count // 5)
    nodes = [row["nodes"] for row in rows]
    result = {"rounds": count, "stocks": rows[0]["stocks"], "nodes": [min(nodes), max(nodes)]}
    for key in ("tab", "edit", "market", "profile", "wallet", "home"):
        values = [row[key] for row in rows]
        result[key] = {
            "median": round(median(values), 2),
            "p95": round(sorted(values)[math.ceil(count * 0.95) - 1], 2),
            "first": round(median(values[:segment]), 2),
            "last": round(median(values[-segment:]), 2),
        }
    return result


def main():
    rounds = int(os.getenv("SR_NAV_ROUNDS", "8"))
    if not 2 <= rounds <= 500:
        raise ValueError("SR_NAV_ROUNDS must be in [2, 500]")
    dwell = int(os.getenv("SR_NAV_IDLE_MS", "0"))
    if not 0 <= dwell <= 3000:
        raise ValueError("SR_NAV_IDLE_MS must be in [0, 3000]")
    variant = os.getenv("SR_NAV_STYLE", "default")
    assert variant in ("default", "layers")
    experiment = ""
    if variant == "layers":
        experiment = r"""
const style60=document.createElement('style');
style60.textContent='body:has(#market50View, #profile50View, #personal50):not(:has(> #overlay #chart)) > :is(#shell, aside) { will-change: transform; }';
document.head.append(style60);
"""
    samples = []
    original = LocalPage.javaScriptConsoleMessage

    def collect(page, level, message, *args):
        if message.startswith("navigation60 "):
            samples.append(json.loads(message.removeprefix("navigation60 ")))
        else:
            original(page, level, message, *args)

    with patch.object(LocalPage, "javaScriptConsoleMessage", collect):
        run(
            "navigation60",
            experiment + SCRIPT.replace("ROUNDS", str(rounds)).replace("DWELL", str(dwell)),
            prepare=offline_libraries,
            configure=configure,
            timeout=90000 + rounds * (5000 + 6 * dwell),
        )
    assert len(samples) == rounds
    print(json.dumps({"variant": variant, "idleMs": dwell, **summarize(samples)}))


if __name__ == "__main__":
    main()
