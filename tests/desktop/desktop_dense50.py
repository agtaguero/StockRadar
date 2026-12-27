"""Exercise every narrow candle and sub-pixel crosshair selection at the window's real scale."""

from tests.support.desktop_kit import run

run(
    "dense50",
    r"""
const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
const settle=async()=>{await frame();await frame()};
const box=document.createElement('div');
box.style.cssText='position:fixed;top:40px;left:10.25px;width:688px;height:450px;z-index:1200';
document.body.appendChild(box);
const bars=Array.from({length:1750},(_,i)=>{
  const p=13+(i%70)/100;
  return {date:new Date(Date.UTC(2019,0,i+1)).toISOString().slice(0,10),
    low:i===411?7:12,high:i===804?25:14,open:p,close:p+(i%3-1)*.1,
    volume:100000+i*100,amount:1500000+i*1100};
});
const highlighted=804;
bars[918]={...bars[918],open:13,close:13,low:13,high:13};
const stop=RadarUI.renderChart(box,{bars,markers:[bars[highlighted].date]});
const canvas=box.querySelector('canvas'),ctx=canvas.getContext('2d'),front=canvas.nextElementSibling.getContext('2d');
const marks=[],text=[];
const rect=ctx.fillRect, label=front.fillText;
ctx.fillRect=function(x,y,w,h) {
 if(w>0&&w<1.1&&this.globalAlpha===1)marks.push({x,y,w,h,color:this.fillStyle});
 return rect.call(this,x,y,w,h);
};
front.fillText=function(value,...args){text.push(value);return label.call(this,value,...args)};
await settle();
const size=canvas.getBoundingClientRect();
marks.length=0;
for(let i=0;i<40;i++)canvas.dispatchEvent(new WheelEvent('wheel',{clientX:size.left+231,clientY:size.top+108,deltaY:100,cancelable:true}));
await settle();
check(stop.view().ranges.day.count===bars.length,'full history');
const W=canvas.parentElement.clientWidth;
const sx=canvas.width/W;
check(marks.length===bars.length,'one physical column per narrow candle '+marks.length);
for(let i=0;i<bars.length;i++){
 const bar=bars[i],m=marks[i];
 const px=(14+(i+.5)*(W-76)/bars.length)*sx;
 check(Math.abs(m.x*sx-Math.floor(px))<1e-4&&Math.abs(m.w*sx-1)<1e-4,'pixel alignment '+i);
 check(m.h>0&&m.color===(bar.close>bar.open?'#ff646e':bar.close<bar.open?'#22c69b':'#91a2b9'),'direction '+i);
}
check(marks[highlighted].y<marks[0].y&&marks[411].y+marks[411].h>marks[0].y+marks[0].h,'range extrema');
for(const i of [0,17,411,804,918,1749]){
 const x=(14+(i+.5)*(W-76)/bars.length)*size.width/W;
 text.length=0;
 canvas.dispatchEvent(new PointerEvent('pointermove',{clientX:size.left+x,clientY:size.top+80}));
 await settle();
 check(text.includes((i===highlighted?'◆ ':'')+bars[i].date),'cursor date '+i);
 for(const [k,title] of [['open','开盘'],['high','最高'],['low','最低'],['close','收盘']]){
   check(text[text.indexOf(title)+1]===bars[i][k].toFixed(2),'readout '+i+' '+k);
 }
}
await shot('columns');
check(marks.length===bars.length,'readout triggered full repaint');
stop();box.remove();
""",
    configure=lambda win: win.updater.timer.stop(),
)
