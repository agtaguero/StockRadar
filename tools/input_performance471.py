"""Compare overview forms with large quote lists. No network or time-based assertions.

Run python -m tools.input_performance471 from the checkout. Windows package
tests use the same launch.prepare() bootstrap as tests/release/windows_release46.py.
The "open" sample ends at a forced layout. The "frame" sample includes focus
and a stock-picker click and ends at the next rAF, not at screen presentation.
"""

import json
from statistics import median
from unittest.mock import patch

from radar.app.desktop_window import LocalPage
from tests.support.desktop_kit import run

SCRIPT = r"""
const stocks = RadarUI.state().quotes.filter(q=>/^\d{6}$/.test(q.code)).length;
const results = {stocks, scale:devicePixelRatio, times:{}};
const frame = () => new Promise(resolve=>requestAnimationFrame(resolve));
const measure = (key, start) => {
  void document.body.offsetHeight;
  (results.times[key]??=[]).push(performance.now()-start);
};
await frame();
for (const op of ['rule','position']) {
  const tab='[data-w51=tab][data-id="'+(op==='rule'?'activity.rule':'mine.position')+'"]';
  if(q(tab)){
    await click(tab);
    // The card switches after the asynchronous preference save. Wait outside
    // the timing samples, then still verify the actual button and input.
    await until(()=>q(tab)?.getAttribute('aria-pressed')==='true',op+' tab selection');
  }
  const button = q('main [data-home-card="'+op+'"] .home-add')||q('main [data-a="'+op+'"]');
  check(button,'missing '+op);
  check(button.getClientRects().length,'not visible '+op);
  for (let i=0; i<10; i++) {
    await frame();
    const start = performance.now();
    button.click();
    measure(op+'Open',start);
    const form = q('#overlay form[data-form="'+op+'"]');
    check(form,'missing form');
    const el = form.elements.code;
    check(el.type!=='hidden','fixed code instead of a picker');
    el.focus();
    el.click();
    results[op+'Items'] = el.options?.length ?? all('.stock-menu [role=option]').length;
    await frame();
    measure(op+'Frame',start);
    if (el.tagName==='INPUT') {
      for (const term of ['测试','测试股份5899','贵州']) {
        const begin = performance.now();
        el.value = term;
        el.dispatchEvent(new Event('input',{bubbles:true}));
        measure(op+'Edit',begin);
        check(q('.stock-menu [role=option]')?.innerText.includes(term),'match '+term);
      }
    }
    const close = performance.now();
    RadarUI.closeModal();
    measure(op+'Close',close);
  }
  const input = q('#home-'+op+'-search');
  if (input) {
    input.focus();
    for (let i=0; i<10; i++) {
      for (const term of ['测试','测试股份5899','贵州']) {
        await frame();
        const start = performance.now();
        input.value = term;
        input.dispatchEvent(new Event('input',{bubbles:true}));
        measure(op+'CardEdit',start);
        const choices = input.closest('.home-card').querySelectorAll('[role=option]');
        check(choices.length<=3 && choices[0]?.innerText.includes(term),'inline '+term);
      }
    }
    input.value = '';
    input.dispatchEvent(new Event('input',{bubbles:true}));
  }
}
console.info('input471 '+JSON.stringify(results));
"""


def configure(win):
    snapshot = win.bridge.snapshot

    def large_sample(*args, **kwargs):
        data = snapshot(*args, **kwargs)
        data.update(alerts=[], positions=[])
        quote = next(q for q in data["quotes"] if q["code"] == "600519")
        data["quotes"].extend(
            dict(quote, code=str(603700 + i), name=f"测试股份{i}", initials="CSGF", line=[])
            for i in range(5900)
        )
        return data

    win.bridge.snapshot = large_sample


def main():
    results = []
    original = LocalPage.javaScriptConsoleMessage

    def receive(page, level, message, *args):
        if message.startswith("input471 "):
            results.append(json.loads(message.removeprefix("input471 ")))
        else:
            original(page, level, message, *args)

    with patch.object(LocalPage, "javaScriptConsoleMessage", receive):
        run("input-performance", SCRIPT, configure=configure, timeout=180000)
    assert len(results) == 1
    report = results[0]
    report["milliseconds"] = {
        key: {"n": len(values), "median": round(median(values), 2), "max": round(max(values), 2)}
        for key, values in report.pop("times").items()
    }
    print(json.dumps(report))


if __name__ == "__main__":
    main()
