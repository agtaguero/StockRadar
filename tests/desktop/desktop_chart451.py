"""Chart interaction contracts in Qt WebEngine. See chart_performance451.py for timings."""

from tests.support.desktop_kit import run

SCRIPT = r"""
const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
const settle=async()=>{await frame();await frame()};
const errors=[];
window.addEventListener('error', e=>errors.push(e.message));
window.addEventListener('unhandledrejection', e=>errors.push(String(e.reason)));
const bucket=document.createElement('div');
bucket.style.cssText='position:fixed;top:40px;left:17px;width:782px;height:480px;z-index:1000';
document.body.appendChild(bucket);
const bars=Array.from({length:460},(_,i)=>({
  date:new Date(Date.UTC(2021,0,i+1)).toISOString().slice(0,10),
  open:10+i/100,close:10.125+i/100,low:9+i/100,high:11+i/100,volume:400*i,amount:5000*i
}));
const sample={bars:bars.slice(0,-1),prev:11,markers:[bars[402].date],cost:12.6,
  intraday:[{time:'09:30',price:10,volume:100},{time:'11:30',price:12,volume:250},
    {time:'13:00',price:11,volume:300},{time:'14:59',price:11.5,volume:100}]};
const labels=[], proto=CanvasRenderingContext2D.prototype;
let bodies=0, strokes=0, canvas, end, bounds;
const text=proto.fillText, fill=proto.fillRect, stroke=proto.stroke;
proto.fillText=function(value,...args){
  if(this.canvas===canvas || this.canvas===canvas?.nextElementSibling) labels.push(value);
  return text.call(this,value,...args);
};
proto.fillRect=function(x,y,w,h) {
  if(this.canvas===canvas && x===0 && y===0 && w>400 && h>200) bodies++;
  return fill.call(this,x,y,w,h);
};
proto.stroke=function(...args) {
  if(this.canvas===canvas)strokes++;
  return stroke.apply(this,args);
};
const bind=async el=>{
  canvas=el;
  canvas.setPointerCapture=()=>{};
  await settle();
  bounds=canvas.getBoundingClientRect();
  const cursor=canvas.nextElementSibling;
  check(cursor?.getAttribute('aria-hidden')==='true'&&getComputedStyle(cursor).pointerEvents==='none','cursor hit-test');
  check(cursor.width===canvas.width && cursor.height===canvas.height,'cursor backing store');
  check(Math.abs(canvas.width-bounds.width*devicePixelRatio)<.1 &&
    Math.abs(canvas.height-bounds.height*devicePixelRatio)<.1,'incorrect device scale');
  const viewport=canvas.parentElement.getBoundingClientRect();
  check(Math.abs(viewport.width-bounds.width)*devicePixelRatio<=1.02 &&
    Math.abs(viewport.height-bounds.height)*devicePixelRatio<=1.02,'plot no longer fills viewport');
};
const mount=async (data,view)=>{
  end=RadarUI.renderChart(bucket,data,view);
  await bind(bucket.querySelector('canvas'));
};
const point=(x,y=94)=>({bubbles:true,cancelable:true,clientX:bounds.left+x,clientY:bounds.top+y,pointerId:27});
const pointer=(type,x=300,y)=>canvas.dispatchEvent(new PointerEvent('pointer'+type,point(x,y)));
const wheel=(dy,x=300,mode=0)=>canvas.dispatchEvent(new WheelEvent('wheel',{...point(x),deltaY:dy,deltaMode:mode}));
const key=k=>canvas.dispatchEvent(new KeyboardEvent('keydown',{key:k,bubbles:true,cancelable:true}));
const tap=async k=>{bucket.querySelector('[data-sr-chart="'+k+'"]').click();await settle()};
const day=()=>end.view().ranges.day;
const anchor=(px,range)=>range.first+Math.floor((px-14)/(canvas.clientWidth-76)*range.count);
await mount(sample);
const start=day(), focus=anchor(300,start);
const before=bodies;
labels.length=0;
for(let i=0;i<400;i++)pointer('move',300+i%2,100+i%40);
pointer('move',300);
await settle();
check(bodies===before,'pointer repainted bars');
check(labels.includes(bars[focus].date)&&labels.includes(bars[focus].close.toFixed(3)),'date or three-decimal close');
const drawn=labels.length;
pointer('move',300);await settle();
check(labels.length===drawn,'identical cursor redrawn');
for(let i=0;i<20;i++)wheel(-1);
await settle();
check(day().count<start.count && day().count>start.count*.9,'trackpad jumped');
check(anchor(300,day())===focus,'cursor moved on trackpad');
check(bodies===before+1,'wheel burst not coalesced');
wheel(-3,300,1);await settle();
check(anchor(300,day())===focus,'line wheel anchor');
wheel(1,300,2);await settle();
check(anchor(300,day())===focus,'page wheel anchor');
key('0');await settle();
check(day().count===start.count && day().first===start.first,'keyboard reset');
let count=bodies;
pointer('down');pointer('move',301);await settle();
let completed=false;
end.dragEnd().then(()=>{completed=true});
await settle();
check(!completed,'refresh interrupted a drag');
check(bodies===count,'sub-candle drag');
pointer('move',525);pointer('up',525);await settle();
check(completed && day().first<start.first && bodies===count+1,'pan earlier');
const earlier=day().first;
pointer('move',380);await settle();
check(day().first===earlier,'drag stuck after release');
pointer('down');pointer('cancel');pointer('move',500);await settle();
check(day().first===earlier,'drag stuck after cancellation');
pointer('down');window.dispatchEvent(new Event('blur'));pointer('move',511);await settle();
check(day().first===earlier && !end.dragEnd(),'drag stuck after task switch');
key('Home');await settle();count=bodies;
key('ArrowLeft');key('Home');await settle();
check(day().first===0 && count===bodies,'left limit');
key('End');await settle();
for(let i=0;i<50;i++)wheel(-100,555);
await settle();
count=bodies;wheel(-100,555);await settle();
check(day().count===10 && count===bodies,'minimum zoom');
for(let i=0;i<50;i++)wheel(100,555);
await settle();
check(day().count===sample.bars.length && day().first===0,'maximum zoom');
await tap('reset');await tap('macd');await tap('5');await tap('plus');
key('ArrowLeft');await settle();
// Find a boundary where truncating the pointer's CSS coordinate would choose
// the previous candle, even when running this test on an integer-scale display.
const slot=day();
let coordinate;
for(let i=3;i<slot.count-2;i++){
  const w=canvas.parentElement.clientWidth;
  const x=(14+i*(w-76)/slot.count)*bounds.width/w;
  const fraction=(bounds.left+x)%1;
  if(fraction>.05 && fraction<.9){ coordinate=x+.04; break; }
}
check(coordinate!==undefined,'missing fractional test point');
pointer('move',coordinate);
await settle();
const target=labels.at(-1);
const selected=labels.filter(v=>/^\d{4}-\d{2}-\d{2}$/.test(v)).at(-1);
labels.length=0;
wheel(-100,coordinate);await settle();
check(labels.includes(selected)&&labels.at(-1)===target,'fractional wheel moved to adjacent candle');
const old=end.view(), date=day().date;
end();
const expanded=[{...bars[0],date:'2020-12-31'},...bars];
await mount({...sample,bars:expanded},old);
check(day().date===date && day().first===old.ranges.day.first+1 &&
  day().count===old.ranges.day.count,'lost historical anchor');
check(end.view().toggles.macd&&!end.view().toggles[5],'indicators lost');
key('End');await settle();
const latest=end.view();end();
const newer=[...expanded,{...bars.at(-1),date:'2022-04-06'}];
await mount({...sample,bars:newer},latest);
check(day().first+day().count===newer.length,'latest window did not follow');
await tap('week');key('+');await settle();
const weekly=end.view().ranges.week;
await tap('day');await tap('week');
check(weekly.count===end.view().ranges.week.count,'independent weekly zoom');
await tap('minute');
for(const [frac,expected] of [[.05,'09:30'],[.48,'11:30'],[.52,'13:00'],[.92,'14:59']]){
  labels.length=0;
  pointer('move',58+(canvas.clientWidth-120)*frac);
  await settle();
  check(labels.includes(expected),'lunch or gaps '+expected);
}
bucket.style.width='460px';bucket.style.height='370px';await settle();
check(canvas.clientWidth===460 && canvas.width===canvas.nextElementSibling.width,'resize');
count=bodies;
pointer('move');wheel(-100);end();await settle();
check(bodies===count&&!bucket.childElementCount,'queued paint after dispose');
bucket.remove();

// Real stock detail and the adjustment wrapper, including a user-saved range.
RadarUI.navigate('market');
const code=q('main tr[data-code]').dataset.code;
await RadarUI.call('importActions17',{code,csv:'kind,date,cash,bonus,transfer,resume,source\n分红送转,2025-11-12,1,,,,图表测试'});
const table=q('main tr[data-code]'), market=q('main');
market.scrollTop=137;
const priorTop=market.scrollTop;
await click('main tr[data-code]');await until(()=>q('#chart canvas'));
await bind(q('#chart canvas'));
check(getComputedStyle(q('#overlay')).backdropFilter==='none','full-page blur still active');
check(getComputedStyle(table).visibility==='hidden' && market.clientHeight>0,'underlying page still painting or collapsed');
check([canvas,q('#toast')].every(el=>getComputedStyle(el).visibility==='visible'),'covered chart or notifications');
await click('[data-sr-chart="plus"]');key('Home');await settle();
labels.length=0;pointer('move',300);await settle();
const stamp=labels.filter(x=>/^\d{4}-\d{2}-\d{2}$/.test(x)).at(-1);
check(stamp,'missing stock date');
pointer('down');
await click('[data-adjust=qfq]');await settle();
check(q('#chart canvas')===canvas,'adjustment interrupted drag');
pointer('up');
await until(()=>q('[data-adjust=qfq][aria-pressed=true]'));
await bind(q('#chart canvas'));
labels.length=0;pointer('move',300);await settle();
check(labels.includes(stamp),'adjustment changed visible range');
check(all('#chart canvas').length===2,'leaked overlay');
RadarUI.closeModal();
await settle();
check(table.isConnected && getComputedStyle(table).visibility==='visible' && market.scrollTop===priorTop,
  'market position not restored');
RadarUI.navigate('minute18');
await until(()=>q('#minute18Chart'));
const oldMinute=q('#minute18Chart'),normalCall=RadarUI.call;
// Exercise the second read with a reply later than the click helper's delay.
RadarUI.call=async(op,x)=>{
  if(op==='minute18')await delay(140);
  return normalCall(op,x);
};
try{await click('[data-m18-period="1"]');}finally{RadarUI.call=normalCall;}
await until(()=>q('#minute18Chart')!==oldMinute&&q('#minute18Chart')?.width>350&&
  q('[data-m18-period="1"][aria-pressed=true]'),'minute read settled');
await bind(q('#minute18Chart'));
const quote=()=>q('#m18Quote b').textContent;
const quoteNode=q('#m18Quote b');
pointer('move',300);await settle();
const time=quote();
count=bodies;
pointer('move',300,171);await settle();
check(quoteNode===q('#m18Quote b') && quote()===time && count===bodies,'minute quote churn');
wheel(-100);await settle();
check(quote()===time,'minute anchor moved '+time+' / '+quote());
pointer('down');pointer('up');pointer('leave');await settle();
check(quote()===time,'pin lost');
pointer('down');pointer('move',420);pointer('cancel',420);await settle();
count=bodies;pointer('move',211);await settle();check(bodies===count,'minute drag stuck');
pointer('down');window.dispatchEvent(new Event('blur'));pointer('move',401);await settle();
check(bodies===count,'minute drag stuck after task switch');
pointer('down');
RadarUI.Studio.pages.minute18.receive({minuteReady:true});
await delay(120);await settle();
check(q('#minute18Chart')===canvas,'refresh interrupted minute drag');
pointer('move',409);pointer('up',409);
await until(()=>q('#minute18Chart') && q('#minute18Chart')!==canvas,'minute refresh after drag');
for(const k of ['ATR','KDJ','RSI','OBV','BOLL','VWAP']){
  await click('[data-m18-series="'+k+'"]');
  check(all('.m18-plot canvas').length===2,'minute overlay leak '+k);
}
await bind(q('#minute18Chart'));
pointer('move',330);
RadarUI.navigate('replay23');
await until(()=>q('#rpSetup .primary'));await click('#rpSetup .primary');
await until(()=>q('#rpChart'));await bind(q('#rpChart'));
const oldStrokes=strokes, initial=q('#rpQuote').textContent;
for(let i=0;i<120;i++)pointer('move',120+i);
await settle();
check(strokes===oldStrokes && initial!==q('#rpQuote').textContent,'replay full redraw or stale quote');
pointer('move',300);
RadarUI.navigate('home');await settle();
check(!q('#rpChart')&&!q('#minute18Chart')&&!q('#chart')&&!errors.length,'teardown '+errors.join(', '));
proto.fillText=text;proto.fillRect=fill;proto.stroke=stroke;
"""

if __name__ == "__main__":
    run("chart451", SCRIPT, timeout=135000)
