"""Replay the same gestures in a real Qt desktop. No network, live library or timing gates.

Run from tests/ in either checkout, or pass the script to the packaged Windows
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
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from desktop_kit import PRELUDE, QApplication, QTimer, Window

REPLAY = r"""
const record = {scale:devicePixelRatio, samples:SAMPLES, timings:{}, fullPaints:{}};
const errors = [];
addEventListener('error', e => errors.push(e.message));
addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
const next = requestAnimationFrame.bind(window);
const frame = () => new Promise(resolve => next(resolve));
const settle = async () => {await frame();await frame();};
await until(()=>!RadarUI.state().jobs.length);
RadarUI.navigate('market');
await click('main [data-code]');
await until(()=>q('#chart canvas'));
await settle();
const wrap = q('#chart canvas').closest('.sr-chart').parentElement;
const bars = Array.from({length:1750}, (_,i)=>{
  const price = 20 + Math.sin(i/20) + Math.sin(i*1.5)/4;
  return {date:new Date(Date.UTC(2018,0,i+1)).toISOString().slice(0,10),
    open:price,close:price+Math.cos(i)*.21,high:price+.25,low:price-.25,
    volume:200000+i*500, amount:4000000+i*3000};
});
const closeChart = renderChart(wrap, {bars, prev:20, cost:19.9, markers:[bars.at(-20).date]});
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
RadarUI.navigate('minute18');
await until(()=>q('#minute18Chart'));
await click('[data-m18-period="1"]');
await until(()=>q('#minute18Chart')?.width>350);
await settle();
bind(q('#minute18Chart'));
record.minutePlot=[rect.width,rect.height];
// Within one process, keep the same picture, viewport and sample count.
// Compare both execution orders so the first draw cannot dominate.
record.minuteCompare={};
const paint=document.createElement('style');
document.head.append(paint);
for(const mode of ['current1','layers1','layers2','current2']) {
  const layers=mode.startsWith('layers');
  paint.textContent=layers?'body > #shell,body > aside{will-change:transform}':'';
  await settle();
  check((getComputedStyle(q('#shell')).willChange==='transform')===layers,'unexpected layers');
  bind(q('#minute18Chart'));
  check(record.minutePlot[0]===rect.width && record.minutePlot[1]===rect.height,'plot geometry');
  await reset();
  await measure('minute',track);
  await measure('minuteZoom',scroll);
  await reset();
  down();await measure('minuteDrag',pan);up();
  const sample={};
  for(const k of ['minute','minuteZoom','minuteDrag']) {
    const count=record.fullPaints[k];
    check(k==='minute'?count===0:count>0 && count<=SAMPLES,'unexpected complete redraw');
    const {frameMs,scriptMs}=record.timings[k];
    sample[k]=[frameMs.p50,frameMs.p95,scriptMs.p95];
  }
  record.minuteCompare[mode]=sample;
}
paint.remove();
await reset();
await measure('sameBar',()=>move(.5));
window.requestAnimationFrame = next;
CanvasRenderingContext2D.prototype.fillRect=originalFill;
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
    script = PRELUDE + REPLAY.replace("SAMPLES", str(samples)).replace("VERIFY", json.dumps("--baseline" not in sys.argv))
    with tempfile.TemporaryDirectory() as folder:
        for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
            os.environ[key] = folder
        app = QApplication([])
        window = Window(folder)
        window.bridge.timer.stop()
        # A small RDP desktop may shrink a resizable window to fit and trigger
        # the production zoom fallback. Lock the test viewport, not the app.
        from PySide6.QtCore import Qt
        window.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        window.setFixedSize(1160, 760)
        window.move(0, 0)
        window.show()
        page = window.view.page()
        results = []
        def geometry():
            print("DPI probe", scale, "screen", window.screen().availableGeometry(), "client", window.size(),
                  "Qt", window.devicePixelRatioF(), "zoom", window.view.zoomFactor(), flush=True)

        QTimer.singleShot(750, geometry)

        def result(raw):
            if raw:
                results.append(json.loads(raw))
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
        if scale:
            assert abs(results[0]["scale"]-float(scale)) < .01, "requested DPI not reached"


if __name__ == "__main__":
    main()
