"""Replay the same gestures in a real Qt desktop. No network, live library or timing gates.

Run python -m tools.chart_performance451 in the checkout, or pass the script to the packaged Windows
Python with -I -B. Use --baseline to collect measurements without regression
assertions on older versions. Frame intervals include compositor scheduling.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

if os.name == "nt" and (Path(sys.executable).parent / "python313._pth").is_file():
    import launch

    launch.prepare()
    sys.path.append(str(Path(__file__).resolve().parents[1]))

from tests.support.desktop_kit import PRELUDE, QApplication, QTimer, Window

REPLAY = r"""
const record = {scale:devicePixelRatio, samples:SAMPLES, timings:{}, fullPaints:{}};
const errors = [];
addEventListener('error', e => errors.push(e.message));
addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
const next = requestAnimationFrame.bind(window);
const frame = () => new Promise(resolve => next(resolve));
const settle = async () => {await frame();await frame();};
await until(()=>!RadarUI.state().jobs.length);
const profile = PROFILE;
record.entry=profile?'profile':'market';
let savedPosition;
if(profile) {
  RadarUI.navigate('profile50',{code:'600519'});
  await until(()=>q('#profile50View:not([aria-busy]) [data-a=direct50][data-op=detail]'));
  if(VERIFY) {
    field('#profile50View [name=term]','保留输入');
    q('main').scrollTop=110;
    await settle();
    savedPosition=q('main').scrollTop;
  }
  await click('#profile50View [data-a=direct50][data-op=detail]');
} else {
  RadarUI.navigate('market');
  await click('main [data-code]');
}
await until(()=>q('#chart canvas'));
await settle();
const wrap = q('#chart canvas').closest('.sr-chart').parentElement;
if(VERIFY) {
  check(getComputedStyle(q('#shell')).willChange!=='transform','chart background layer');
  const isolate=profile && RadarUI.state().platform==='Windows' && matchMedia('(min-resolution: 1.25dppx)').matches;
  const style=getComputedStyle(wrap.querySelector('.sr-chart'));
  check((style.contain==='paint')===isolate && (style.willChange==='transform')===isolate,'chart layer');
  const nav=wrap.querySelector('.sct-nav');
  check(nav.clientWidth && nav.scrollWidth<=nav.clientWidth+2,'chart controls overflow');
}
const bars = Array.from({length:1750}, (_,i)=>{
  const price = 20 + Math.sin(i/20) + Math.sin(i*1.5)/4;
  return {date:new Date(Date.UTC(2018,0,i+1)).toISOString().slice(0,10),
    open:price,close:price+Math.cos(i)*.21,high:price+.25,low:price-.25,
    volume:200000+i*500, amount:4000000+i*3000};
});
const closeChart = RadarUI.renderChart(wrap, {bars, prev:20, cost:19.9, markers:[bars.at(-20).date]});
const tap = async k=>{wrap.querySelector('[data-sr-chart="'+k+'"]').click();await settle();};
await tap('macd');
let canvas, rect, used, paints;
const bind = el=>{
  canvas = el;
  rect = el.getBoundingClientRect();
  check(rect.width>250 && rect.height>150,'missing plot');
  // Untrusted DOM events cannot establish native capture. Only the test instance is stubbed.
  el.setPointerCapture = ()=>{};
};
bind(wrap.querySelector('canvas'));
record.plot = [rect.width,rect.height];
const point = (x,y=.43) => ({bubbles:true,cancelable:true,pointerId:12,
  clientX:rect.left+x*rect.width,clientY:rect.top+y*rect.height});
const move = (x,y) => canvas.dispatchEvent(new PointerEvent('pointermove',point(x,y)));
const wheel = (deltaY,x=.43) => canvas.dispatchEvent(new WheelEvent('wheel',{...point(x),deltaY}));
const down = () => canvas.dispatchEvent(new PointerEvent('pointerdown',point(.25)));
const up = () => {
  canvas.dispatchEvent(new PointerEvent('pointerup',point(.75)));
  canvas.dispatchEvent(new PointerEvent('lostpointercapture',point(.75)));
};
const reset = async () => {canvas.dispatchEvent(new MouseEvent('dblclick',point(.5)));await settle();};
const percentile = (v,p) => v.sort((a,b)=>a-b)[Math.ceil(v.length*p)-1];
const stats = times => ({
  mean:+(times.reduce((a,b)=>a+b,0)/times.length).toFixed(3),
  p50:+percentile(times,.5).toFixed(2), p95:+percentile(times,.95).toFixed(2)
});
// Track actual chart callbacks and complete repaints separately from frame intervals.
const originalFill = CanvasRenderingContext2D.prototype.fillRect;
CanvasRenderingContext2D.prototype.fillRect = function(x,y,w,h) {
  if (this.canvas===canvas && x===0 && y===0 && w>=rect.width-1 && h>=rect.height-1) paints++;
  return originalFill.call(this,x,y,w,h);
};
window.requestAnimationFrame = fn => next(t=>{
  const start=performance.now();
  try { fn(t); } finally { used+=performance.now()-start; }
});
const measure = async (key, gesture) => {
  const callbacks=[], intervals=[];
  let time=await frame();
  for(let i=-8; i<SAMPLES; i++){
    used=0;
    if(i===0)paints=0;
    const start=performance.now();
    gesture(i+8);
    used+=performance.now()-start;
    const end=await frame();
    if(i>=0){ callbacks.push(used); intervals.push(end-time); }
    time=end;
  }
  record.timings[key]={scriptMs:stats(callbacks),frameMs:stats(intervals)};
  record.fullPaints[key]=paints;
  await settle();
};
const track=i=>move(.12+(i%33)*.021,.39+(i%10)*.012);
const scroll=i=>wheel((i%8<4?-1:1)*100);
const pan=i=>move(.25+.57*Math.abs((i%30)/15-1));
await measure('day', track);
await measure('zoom', scroll);
await reset();
down();await measure('drag',pan);up();await reset();
for(let n=0;n<10;n++){wheel(100);await settle();}
await measure('dense',track);
down();await measure('denseDrag',pan);up();
await tap('week');
await measure('week',track);
closeChart();
RadarUI.closeModal();
await settle();
if(VERIFY) {
  check(!q('#chart') && getComputedStyle(q('#shell')).visibility==='visible','chart close');
  if(profile) {
    check(q('#profile50View [name=term]')?.value==='保留输入','profile draft lost');
    check(q('main').scrollTop===savedPosition,'profile scroll lost');
    check((getComputedStyle(q('#shell')).willChange==='transform')===(RadarUI.state().platform==='Windows'),'profile layer');
  }
}
RadarUI.navigate('minute18');
await until(()=>q('#minute18Chart'));
await click('[data-m18-period="1"]');
await until(()=>q('#minute18Chart')?.width>350);
await settle();
bind(q('#minute18Chart'));
record.minutePlot=[rect.width,rect.height];
if(VERIFY) {
  const expected=RadarUI.state().platform==='Windows' && Math.abs(devicePixelRatio-1.25)<.0001;
  for(const node of [q('#shell'),q('body > aside')]) {
    check((getComputedStyle(node).willChange==='transform')===expected,'minute compositing');
  }
}
await measure('minute', track);
await measure('minuteZoom',scroll);
await reset();
down();await measure('minuteDrag',pan);up();
await reset();
await measure('sameBar',()=>move(.5));
window.requestAnimationFrame = next;
CanvasRenderingContext2D.prototype.fillRect=originalFill;
if(VERIFY) {
  RadarUI.navigate('market');
  await until(()=>q('main [data-code]'));
  await settle();
  check(!q('#minute18View') && getComputedStyle(q('#shell')).willChange!=='transform','minute layer retained');
}
check(!errors.length,'JS errors '+errors.join(', '));
if (VERIFY) {
  for(const key of ['day','week','dense','minute','sameBar'])
    check(record.fullPaints[key]===0,key+' repainted candles on pointer move');
  for(const key of ['zoom','drag','denseDrag','minuteZoom','minuteDrag'])
    check(record.fullPaints[key]>0 && record.fullPaints[key]<=SAMPLES,key+' invalid redraws');
}
window.answer=JSON.stringify(record);
})().catch(e=>window.answer=JSON.stringify({error:String(e)+' '+e.stack}));
"""


def main():
    samples = int(os.getenv("SR_FRAMES", "60"))
    assert 8 <= samples <= 300
    # Wine filters inherited QT_* variables. Set the test scale inside Python
    # and still report the actual WebEngine devicePixelRatio in the results.
    if scale := os.getenv("SR_TEST_SCALE"):
        os.environ["QT_SCALE_FACTOR"] = scale
    script = PRELUDE + REPLAY.replace("SAMPLES", str(samples)).replace(
        "VERIFY", json.dumps("--baseline" not in sys.argv)
    )
    script = script.replace("PROFILE", json.dumps("--profile" in sys.argv))
    with tempfile.TemporaryDirectory() as folder:
        for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
            os.environ[key] = folder
        app = QApplication([])
        window = Window(folder)
        window.bridge.timer.stop()
        # A headless Windows desktop can be only 1024x720 pixels. A resizable
        # window gets clamped to the work area and activates the application's
        # small-window zoom. Keep the benchmark viewport fixed at every DPI.
        from PySide6.QtCore import Qt

        window.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        window.setFixedSize(1160, 760)
        window.move(0, 0)
        window.show()
        page = window.view.page()
        results = []

        def result(raw):
            if raw:
                data = json.loads(raw)
                data["display"] = dict(
                    requested=scale,
                    qt=window.devicePixelRatioF(),
                    zoom=window.view.zoomFactor(),
                    viewport=[window.width(), window.height()],
                )
                results.append(data)
                window.quit()
            else:
                QTimer.singleShot(120, poll)

        def poll():
            page.runJavaScript("window.answer||''", result)

        QTimer.singleShot(800, lambda: page.runJavaScript(script))
        QTimer.singleShot(1000, poll)
        QTimer.singleShot(480000, window.quit)
        app.exec()
        assert results, "chart replay timed out"
        print(json.dumps(results[0], ensure_ascii=False), flush=True)
        assert "error" not in results[0], results[0]
        display = results[0]["display"]
        assert display["viewport"] == [1160, 760] and abs(display["zoom"] - 1) < 0.001, display
        assert abs(results[0]["scale"] - display["qt"]) < 0.005, display
        if scale:
            assert abs(results[0]["scale"] - float(scale)) < 0.005, "requested pixel ratio not reached"


if __name__ == "__main__":
    main()
