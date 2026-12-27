"""Exercise a round trip through the desktop with a synthetic 5,948-stock quote list.

Eight rounds for CI. Set SR_NAV_ROUNDS=200 for a longer comparison. With
SR_NAV_IDLE_MS=650 the user pauses before the next action. Idle time is not
included in results. Times end at a frame callback before presentation.
On Linux, SR_NAV_RSS=1 also samples the application and renderer separately
after each timed round. The two RSS readings can include shared pages.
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
    sys.path.append(str(Path(__file__).resolve().parents[2]))

from radar.app.desktop_window import LocalPage
from tests.support.desktop_kit import offline_libraries, run
from tools.input_performance471 import configure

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
  const composite = key==='home' || RadarUI.state().platform==='Windows';
  check((getComputedStyle(q('#shell')).willChange==='transform')===composite,'compositing '+key);
}
await find('#s51today');
check(['Linux','Windows'].includes(RadarUI.state().platform) &&
      document.body.dataset.platform===RadarUI.state().platform,'desktop platform');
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


def rss_mib(pid):
    """Read just the resident set size for one of this test's own processes."""
    if pid > 0:
        with Path(f"/proc/{pid}/status").open(encoding="utf-8", errors="replace") as status:
            for line in status:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    raise RuntimeError("RSS sample unavailable")


def memory_summary(values):
    count = len(values)
    blocks = min(count, 5)
    return {
        "n": count,
        "min": round(min(values), 1),
        "max": round(max(values), 1),
        "p95": round(sorted(values)[math.ceil(0.95 * count) - 1], 1),
        "medians": [
            round(median(values[i * count // blocks : (i + 1) * count // blocks]), 1)
            for i in range(blocks)
        ],
    }


def main():
    rounds = int(os.getenv("SR_NAV_ROUNDS", "8"))
    if not 2 <= rounds <= 500:
        raise ValueError("SR_NAV_ROUNDS must be in [2, 500]")
    dwell = int(os.getenv("SR_NAV_IDLE_MS", "0"))
    if not 0 <= dwell <= 3000:
        raise ValueError("SR_NAV_IDLE_MS must be in [0, 3000]")
    trace = os.getenv("SR_NAV_RSS") == "1"
    if trace and sys.platform != "linux":
        raise ValueError("SR_NAV_RSS requires Linux /proc")
    samples, host, renderer = [], [], []
    original = LocalPage.javaScriptConsoleMessage

    def collect(page, level, message, *args):
        if message.startswith("navigation60 "):
            samples.append(json.loads(message.removeprefix("navigation60 ")))
            if trace:
                try:
                    host.append(rss_mib(os.getpid()))
                    renderer.append(rss_mib(page.renderProcessPid()))
                except (OSError, RuntimeError, ValueError):
                    # Report unavailable samples after leaving the Qt callback.
                    pass
        else:
            original(page, level, message, *args)

    with patch.object(LocalPage, "javaScriptConsoleMessage", collect):
        run(
            "navigation60",
            SCRIPT.replace("ROUNDS", str(rounds)).replace("DWELL", str(dwell)),
            prepare=offline_libraries,
            configure=configure,
            timeout=90000 + rounds * (5000 + 6 * dwell),
        )
    assert len(samples) == rounds
    report = {"idleMs": dwell, **summarize(samples)}
    if trace:
        assert len(host) == len(renderer) == rounds, "incomplete RSS samples"
        report["rssMiB"] = {"host": memory_summary(host), "renderer": memory_summary(renderer)}
    print(json.dumps(report))


if __name__ == "__main__":
    main()
