"""Optional local timing of three everyday pages on a fresh example library.

Run python -B -m tools.daily_performance65 from the checkout. For comparisons,
run the same script on each target desktop. Each action reports the median,
95th percentile and maximum milliseconds to layout and the next frame callback.
These are observations, with no timing gates. SR_DAILY_ROUNDS defaults to 60
after three unreported warm-ups. No quote requests, model calls or personal data.
"""

import json
import math
import os
from statistics import median
from unittest.mock import patch

from tests.support.desktop_kit import VERSION, LocalPage, offline_libraries, run

SCRIPT = r"""
const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
const results=[], errors=[];
addEventListener('error',e=>errors.push(String(e.message)));
addEventListener('unhandledrejection',e=>errors.push(String(e.reason)));
await until(()=>RadarUI.state().workBadge50?.close?.n,'example close');
const selectors={
  ideas50: '#ideas50View:not([aria-busy]) .w50-pick',
  review50: '#review50View:not([aria-busy]) :is(.brief65,.w50-breadth)',
  market50: '#market50View:not([aria-busy]) #marketRows50 tbody tr td',
};
const shown=el=>el.getClientRects().length && getComputedStyle(el).visibility!=='hidden';
async function time(action, selector) {
  await frame();
  const start=performance.now();
  action();
  // Wait for actual content. A transient loading card has the same view id.
  if(!q(selector))await new Promise((resolve,reject)=>{
    const observer=new MutationObserver(()=>{
      if(!q(selector))return;
      observer.disconnect();clearTimeout(timer);resolve();
    });
    const timer=setTimeout(()=>{
      observer.disconnect();reject(Error('missing '+selector));
    },15000);
    observer.observe(document.body,{subtree:true,childList:true,attributes:true});
  });
  void q('main').offsetHeight;
  const layout=performance.now()-start;
  await frame();
  const next=performance.now()-start;
  check(shown(q(selector)),selector);
  return {layout,next};
}
function dimensions(key) {
  const main=q('main');
  check(!main.querySelector('.sr-alert')?.innerText,'alert '+key);
  check(!/undefined|NaN|\[object Object\]/.test(visible()),'invalid '+key);
  check(main.scrollWidth<=main.clientWidth+2,'overflow '+key);
  return {
    buttons:all('main button,main [role=button]').filter(shown).length,
    total:all('main button').length,
    candidates:all('main .w50-pick').filter(shown).length,
    nodes:main.getElementsByTagName('*').length,
    screens:Number((main.scrollHeight/main.clientHeight).toFixed(2)),
  };
}
for(let i=-3;i<ROUNDS;i++) {
  const row={};
  for(const [key,selector] of Object.entries(selectors)){
    const elapsed=await time(()=>RadarUI.navigate(key),selector);
    row[key]={...elapsed,...dimensions(key)};
  }
  check(row.ideas50.candidates>=5,'candidate list');
  const rows=()=>all('#marketRows50 tbody tr');
  const codes=()=>rows().map(tr=>tr.cells[1].textContent);
  const before=codes();
  check(before.length>10 && before.every(Boolean),'populated quotes');
  const headings=()=>q('#marketRows50 thead').innerText;
  const original=headings();
  for(const mode of ['value','tape']){
    const selector='[data-market-fields="'+mode+'"]',btn=q(selector);
    check(btn && !btn.disabled && shown(btn) && !btn.classList.contains('on'),'change '+mode);
    row[mode]=await time(()=>btn.click(),selector+'[aria-pressed="true"]');
    check((headings()===original)===(mode==='tape'),'quote headings '+mode);
    check(JSON.stringify(codes())===JSON.stringify(before),'quote list changed');
  }
  row.market50.rows=before.length;
  check(!errors.length,errors.join(' / '));
  if(i>=0)results.push(row);
}
console.info('daily65 '+JSON.stringify({platform:RadarUI.state().platform,
  viewport:[innerWidth,innerHeight],scale:devicePixelRatio,results}));
"""


def summarize(report):
    rows = report.pop("results")
    report.update(version=VERSION, rounds=len(rows))
    for key, fields in rows[0].items():
        report[key] = {}
        for field in fields:
            values = sorted(row[key][field] for row in rows)
            if field in ("layout", "next"):
                report[key][field] = dict(
                    median=round(median(values), 2),
                    p95=round(values[math.ceil(len(rows) * 0.95) - 1], 2),
                    max=round(values[-1], 2),
                )
            else:
                report[key][field] = [values[0], values[-1]]
    return report


def main():
    rounds = int(os.getenv("SR_DAILY_ROUNDS", "60"))
    if not 2 <= rounds <= 200:
        raise ValueError("SR_DAILY_ROUNDS must be in [2, 200]")
    reports = []
    original = LocalPage.javaScriptConsoleMessage

    def receive(page, level, message, *args):
        if message.startswith("daily65 "):
            reports.append(json.loads(message.removeprefix("daily65 ")))
        else:
            original(page, level, message, *args)

    def offline(win):
        win.updater.timer.stop()

    with (
        patch.object(LocalPage, "javaScriptConsoleMessage", receive),
        patch("socket.create_connection", side_effect=AssertionError("offline trial")) as network,
    ):
        run(
            "daily-performance",
            SCRIPT.replace("ROUNDS", str(rounds)),
            prepare=offline_libraries,
            configure=offline,
            timeout=75000 + 3000 * rounds,
        )
    network.assert_not_called()
    assert len(reports) == 1 and len(reports[0]["results"]) == rounds
    print(json.dumps(summarize(reports[0]), allow_nan=False))


if __name__ == "__main__":
    main()
