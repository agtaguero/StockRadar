/* The bridge owns the hidden bars, fills and training account. */
(() => {
  'use strict';
  const ui=()=>RadarUI, $=id=>document.getElementById(id);
  const root=()=>$('replay23View'), esc=s=>ui().esc(s), fmt=(n,d=2)=>ui().fmt(n,d);
  const icon=(name,size=16)=>ui().icon(name,size);
  const tone=n=>n>0?'up':n<0?'dn':'dim';
  const pct=n=>`<b class="num ${tone(n)}">${ui().pct(n)}</b>`;
  const act=(key,text,cls='link',value='',disabled=false)=>
    `<button type="button" data-rp23="${key}" data-val="${esc(value)}" class="${cls}" ${disabled?'disabled':''}>${text}</button>`;
  const caption=(key,text,extra='')=>`<div class="panelTop"><h2>${icon(key,18)}${text}</h2>${extra}</div>`;
  const meter=n=>`<div class="rp-meter"><i style="width:${Math.max(0,Math.min(100,n))}%"></i></div>`;
  const fields=rows=>`<div class="rp-fields">${rows.map(([k,v])=>`<div><small>${k}</small><strong>${v}</strong></div>`).join('')}</div>`;
  const actions={buy:'买入',sell:'卖出',hold:'观望'};
  const relative=day=>`T${day>0?'+':''}${day||''}`;
  const palette=[[5,'#ffc568'],[10,'#74adff'],[20,'#cb9cff']];
  let state, disposeChart, serial=Date.now();
  function stopPreparation(){
    if(!state?.preparing)return;
    const task=state.preparing;
    state.preparing=null;
    ui().call('stopPractice50',{mode:'live',task}).catch(()=>{});
  }
  const leavePage=()=>{
    disposeChart?.();stopPreparation();
    if(state?.loading){
      const {task}=state.loading;
      state.loading=null;state.busy=false;
      ui().call('stopPractice50',{mode:'live',task}).catch(()=>{});
    }
  };
  const resetPage=()=>{
    leavePage();
    root()?.replaceChildren();
    state={home:null,game:null,error:'',busy:false,limit:60,confirm:false,
      slot:0,orders:[],form:{source:'random',code:'',size:1,days:10,cash:100000,start:'',end:'',fixed:false},qty:100,reason:''};
  };
  resetPage();
  RadarUI.StockInput.register('replay',()=>state.home?.stocks||[]);

  function coverage(){
    const {home:h,form:p}=state;
    if(!h||h.demo)return;
    const list=p.source==='watch'?h.watch:h.stocks;
    const need=h.warmup+Math.max(0,Number(p.days)||0);
    if(p.size>1)return RadarUI.Basket50.coverage(p,list,need);
    const one=p.source==='stock',code=p.code.normalize('NFKC').trim();
    const c=one?list.find(r=>r.code===code):null;
    const enough=one?Number((c?.count||0)>=need):list.reduce((n,r)=>n+Number(r.count>=need),0);
    return {enough,caption:one?(c?`本股已确认 ${c.count>=180?'至少 ':''}${c.count} 根。`:code?'没有匹配的本地日线。':'请选择有日线的股票或联网取数。'):
      `本地条数达标 ${fmt(enough,0)} / ${fmt(list.length,0)} 只。`};
  }
  function setup(){
    const {home:h,form:p}=state;
    const chosen=p.source==='stock',multi=p.size>1;
    const group=(op,selected,choices)=>`<div class="seg">${choices.map(([k,label])=>
      act(op,label,k===selected?'on':'',k)).join('')}</div>`;
    const source=group('source',p.source,[['random','随机盲盘'],['watch','我的自选'],['stock','指定股票']]);
    const list=p.source==='watch'?h.watch:h.stocks;
    const count=list.length;
    const cue=state.cue,limit=Math.min(h.demo?100:120,cue?.days||120),available=coverage();
    const choices=[[10,'短线 · 10 日'],[60,'波段 · 60 日']].filter(([v])=>v<=limit);
    if(!choices.length)choices.push([limit,`可用 ${limit} 日`]);
    const need=()=>h.warmup+Math.max(0,Number(p.days)||0);
    const tip=count?`已收录 ${fmt(count,0)} 只股票的日线，随机抽取连续有效区间。`:
      p.source==='watch'?'自选暂无本地日线，可联网抽取已有自选或切换范围。':'暂无本地日线，可直接用公开历史行情开局。';
    return `<section class="panel rp-setup"><div class="rp-guide">
        <span class="rp-eyebrow">${icon('eyeoff')} K 线盲盘训练</span>
        <h2>只看当下，逐日决策</h2>
        <button type="button" data-a="nav" data-v="challenge59" class="link">从已完成实验开始对照练习 →</button>
        <p>隐藏股票身份、交易日期和后续行情。${multi?'切换标的 K 线，决定持有哪几只、如何分配资金，观察换仓的影响。':'用独立虚拟资金练习买卖。选 2 至 5 只还可以练组合换仓。'}</p>
        <ol><li><b>看盘</b> 从 ${fmt(h.warmup,0)} 根已收盘日线开始，看量价与均线。</li>
          <li><b>决策</b> 记录理由，按次日开盘模拟撮合，计入费用和滑点。</li>
          <li><b>复盘</b> 揭晓标的，对比买入持有收益，回看每笔交易，换个决策再练。</li></ol>
        <small>${icon('database',14)} ${h.demo?'模拟数据 · 仅供练习':'联网库 · 独立训练记录'} ${h.first&&h.last?'　'+esc(h.first)+' 至 '+esc(h.last):''}</small>
      </div>
      <form id="rpSetup" autocomplete="off">
        ${cue?`<div class="line"><h2>练习历史推荐</h2>${act('detachCue','解除关联')}</div>
          <div class="rp-origin50">
            <b>${esc(cue.day)} · 第 ${cue.revision} 版 · ${cue.codes.length} 只</b>
            <span>${cue.codes.map(esc).join('　')}</span>
            <small>${esc(cue.first)} 起，可选 5 至 ${limit} 日。保留当时的整组名单与首日，开局后再隐藏标的。若已看过后续走势，仅作学习。</small>
          </div>`:`<div class="line"><h2>新建训练</h2>${source}</div>
        <div class="line"><span>练习规模</span>
          ${group('sizeMode',p.size,[[1,'单股'],[2,'2 只'],[3,'3 只'],[4,'4 只'],[5,'5 只']])}</div>
        ${multi?' <small>组合训练 · 同一段行情共用一笔本金，练习选股、分仓和换仓。开局后随机排列，按字母标记。</small>':''}
        ${chosen&&multi?RadarUI.Basket50.entry(p):chosen?`<input aria-label="股票代码" name="code" placeholder="代码或名称" pattern="[0-9]{6}" ${RadarUI.StockInput.attrs('replay')} value="${esc(p.code)}" required>`:
          `<small>${tip} ${!count?ui().btn('nav','前往'+(p.source==='watch'?'自选':'数据中心'),'link','',p.source==='watch'?'star':'center17'):''}</small>`}`}
        <div class="line"><label for="rpDays">交易日数</label>
          ${group('preset',Number(p.days),choices)}
          <input id="rpDays" name="days" type="number" value="${esc(p.days)}" min="5" max="${limit}" required></div>
        <label class="line">初始资金（元）<input name="cash" type="number" value="${esc(p.cash)}" min="1000" max="100000000" step="0.01" required></label>
        <div ${cue?'hidden':''}><div class="line"><small>交易区间 · 留空随机</small><label class="sr-check">
          <input name="fixed" type="checkbox" ${p.fixed?'checked':''}>固定首个交易日</label></div><div class="line rp-dates">
          <input name="start" type="date" aria-label="最早交易日" value="${esc(p.start)}" ${p.fixed?'required':''}> 至
          <input name="end" type="date" aria-label="最晚交易日" value="${esc(p.end)}"></div></div>
        ${h.demo?`<button class="primary" type="submit" ${!chosen&&!count?'disabled':''}>开始训练 ${icon('right')}</button>`:
          `<div class="rp-source50"><small>${multi?'每只需要':'本局需要'} <b id="rpNeed50">${need()}</b> 根连续有效日线，含 ${h.warmup} 根预热。</small>
            <small><span id="rpCoverage50">${available.caption}</span>开局时另核对区间和连续性。</small>
            <div><button class="${available.enough?'primary':'btn'}" type="submit" ${!available.enough?'disabled':''}>用本地日线开始</button>
            ${act('online','联网取历史并开局',available.enough?'btn':'primary')}</div>
            <small>联网时查询公开清单和历史行情，仅发送必要的代码与日期，最多尝试 6 只。只保存本局，随时可停止。</small>
            <details><summary>取数范围与本地补充</summary><small>未指定起日时取截止日前约两年。更长的自定区间会随机抽取其中一段。选定首日后精确取数。随机范围按现有沪深清单，存在幸存者偏差。整库补充可前往${act('supply','个股资料')}。</small></details>
          </div>`}
      </form></section>`;
  }

  function history(){
    const h=state.home;
    return `<section class="panel">${caption('record','训练记录',act('refresh',icon('refresh',14)+' 刷新'))}
      ${h.history.map(g=>`<div class="rp-history">
        <span>${ui().tag(g.finished?'已结算':'进行中',g.finished?'':'good')}　#${esc(g.id)}${g.original?`<small>重练自 #${g.original}</small>`:''}</span>
        <span>${g.finished?esc(g.name)+' '+esc(g.code):icon('eyeoff',14)+(g.size?' 匿名组合 · '+g.size+' 只':' 匿名标的')}
          <small>${g.finished?esc(g.start)+' 至 '+esc(g.end):'结算后揭晓'}</small></span>
        <div>${fmt(g.step,0)} / ${fmt(g.days,0)} 日${meter(g.step*100/g.days)}</div>
        <span>${pct(g.returnPct)}<small>训练收益</small></span>
        <small>上次更新<br>${esc(g.updated)}</small>
        ${act('open',g.finished?'查看复盘':'继续训练',g.finished?'btn':'primary',g.id)}
      </div>`).join('')||'<div class="rp-blank">暂无训练记录。每次决策都会自动保存，可随时回来继续。</div>'}
      ${h.hasMore?act('more','加载更多','rp-more link'):''}</section>`;
  }

  // Draw only the revealed sequence. Moving averages use all known bars even when zoomed.
  function chart(g){
    const bar=g.bars.at(-1), prev=g.bars.at(-2);
    return `<section class="panel rp-chart">
      <div class="line"><div class="flex"><b class="rp-price num">${fmt(bar.close)}</b>${pct(100*(bar.close/prev.close-1))}<small>收盘</small></div>
        <div class="seg">${[[30,'30 日'],[60,'60 日'],[0,'全部']].map(([k,v])=>act('range',v,state.limit===k?'on':'',k)).join('')}</div></div>
      <div id="rpQuote" class="rp-info"></div><div id="rpMA" class="rp-info"></div>
      <div class="rp-plot"><canvas tabindex="0" id="rpChart" aria-label="日 K 线和成交量，移动指针或按左右方向键查看明细"></canvas></div>
      <div class="rp-info"><small><b class="up">B</b> 买入　<b class="dn">S</b> 卖出</small>
        <small>${g.finished?'移动光标查看日期和成交明细':'T 为决策起点，T+1 为首个执行日'}</small></div>
      </section>`;
  }

  function mountChart(){
    disposeChart?.();
    const canvas=$('rpChart');
    if(!canvas||!state.game)return;
    const g=RadarUI.Basket50.focus(state.game,state.slot), all=g.bars;
    const bars=all.slice(-state.limit), offset=all.length-bars.length;
    const ma=palette.map(([n,color])=>{
      let sum=0;
      const values=all.map((b,i)=>{
        sum+=b.close-(all[i-n]?.close||0);
        return i>=n-1?sum/n:null;
      }).slice(offset);
      return {n,color,values};
    });
    const trades=new Map(g.decisions.filter(d=>d.fill?.ok).map(d=>[d.step,d]));
    const label=b=>g.finished?b.date:relative(b.day);
    const vol=b=>b.volume>=1e6?fmt(b.volume/1e6)+' 万手':fmt(b.volume/100,0)+' 手';
    const plot=canvas.parentElement, w=plot.clientWidth,h=plot.clientHeight;
    if(!w||!h)return;
    const layer=RadarUI.StockRadarPlot.surface(canvas,paint,rescale);
    layer.fit(w,h);
    let ctx=layer.base;
    const right=w-66, dx=(right-10)/bars.length, width=Math.max(1,Math.floor(dx*.66));
    const prices=ma.flatMap(m=>m.values.filter(v=>v!=null));
    const high=Math.max(...bars.map(b=>b.high),...prices), low=Math.min(...bars.map(b=>b.low),...prices);
    const pad=Math.max((high-low)*.12,.02), top=high+pad, bottom=Math.max(0,low-pad);
    const base=h-26, sep=Math.floor(base*.76), maxVol=Math.max(1,...bars.map(b=>b.volume));
    const x=i=>Math.floor(5+dx*(i+.5))+.5;
    const y=v=>9+(top-v)/(top-bottom)*(sep-18);
    const text=(t,x,y,c='#91a5bf',align='left')=>{
      ctx.fillStyle=c;ctx.textAlign=align;ctx.fillText(t,x,y);
    };
    const line=(a,b,c,d,color='#28374c',dash=[])=>{
      ctx.strokeStyle=color;ctx.setLineDash(dash);ctx.beginPath();ctx.moveTo(a,b);
      ctx.lineTo(c,d);ctx.stroke();ctx.setLineDash([]);
    };
    const badge=(s,cy,color)=>{
      ctx.fillStyle=color;ctx.fillRect(right,cy-10,w-right,20);
      text(s,(w+right)/2,cy,'#fff','center');
    };
    let cursor=-1, cursorY=0, lastFocus;
    const last=bars.at(-1).close;
    const info=$('rpQuote'), legend=$('rpMA'), {textSlot}=RadarUI.StockRadarPlot;
    info.innerHTML='<b></b>'+['开','高','低','收','量'].map(
      k=>'<span>'+k+' <strong></strong></span>').join('');
    legend.innerHTML=ma.map(m=>'<span style="color:'+m.color+'">MA'+m.n+'　</span>').join('')+'<span hidden></span>';
    const fields=[...info.querySelectorAll('b,strong')].map(textSlot);
    const averages=ma.map((_,i)=>textSlot(legend.children[i]));
    const filled=legend.lastElementChild, setFill=textSlot(filled);
    function quote(){
      const focus=cursor<0?bars.length-1:cursor;
      if(focus===lastFocus)return;
      lastFocus=focus;
      const b=bars[focus], trade=trades.get(b.day);
      [label(b),fmt(b.open),fmt(b.high),fmt(b.low),fmt(b.close),vol(b)].forEach((v,i)=>fields[i](v));
      ma.forEach((m,i)=>averages[i](fmt(m.values[focus])));
      filled.hidden=!trade;
      setFill(trade ? actions[trade.action]+' '+fmt(trade.fill.qty,0)+' 股 @ '+fmt(trade.fill.price) : '');
    }
    function drawSeries(){
      ctx=layer.base;
      ctx.clearRect(0,0,w,h);ctx.font='11px Inter, sans-serif';ctx.textBaseline='middle';
      for(let j=0;j<=4;j++){
        const price=top-(top-bottom)*j/4, sy=Math.round(y(price))+.5;
        line(0,sy,right,sy);text(price.toFixed(2),right+8,sy);
      }
      const stride=Math.ceil((g.finished?86:65)/dx);
      bars.forEach((v,i)=>{
        const cx=x(i);
        if((bars.length-i-1)%stride===0&&cx>=(g.finished?32:16)){
          line(cx,8,cx,base,'#1f2e43');
          text(label(v),cx,base+15,'#92a6bf','center');
        }
        if(v.day===0)line(cx,8,cx,base,'#7386a5',[3,4]);
        const color=v.close>v.open?'#ff646f':v.close<v.open?'#22c99d':'#8fa1bd';
        line(cx,y(v.high),cx,y(v.low),color);
        ctx.fillStyle=color;
        ctx.fillRect(Math.round(cx-width/2),y(Math.max(v.open,v.close)),width,Math.max(1,Math.abs(y(v.close)-y(v.open))));
        ctx.globalAlpha=.7;
        ctx.fillRect(Math.round(cx-width/2),base,width,-Math.max(1,(base-sep-10)*v.volume/maxVol));
        ctx.globalAlpha=1;
      });
      line(0,base+.5,right,base+.5);
      text('成交量',right+8,sep+12);
      text(vol({volume:maxVol}),right+8,sep+29);
      ma.forEach(m=>{
        ctx.strokeStyle=m.color;ctx.lineWidth=1.4;ctx.beginPath();
        m.values.forEach((v,i)=>{if(v!==null)ctx.lineTo(x(i),y(v));});
        ctx.stroke();ctx.lineWidth=1;
      });
      line(0,y(last),right,y(last),'#588acc',[4,4]);
      ctx.font='bold 11px sans-serif';
      const marks=bars.flatMap((v,i)=>{
        const t=trades.get(v.day);
        if(!t)return [];
        const buy=t.action==='buy';
        return [{buy,i,cy:buy?y(v.low)+12:y(v.high)-12}];
      });
      marks.forEach(({buy,i,cy})=>{
        // Dense runs of fills use arrows, with the exact fill always in the hover legend.
        const dense=dx<17&&marks.some(m=>m.i!==i&&Math.abs(m.i-i)*dx<17&&Math.abs(m.cy-cy)<17);
        ctx.fillStyle=buy?'#ff7980':'#35dcad';ctx.beginPath();
        if(dense){
          const radius=Math.min(4,dx*.45), shift=buy?4:-4;
          ctx.moveTo(x(i),cy-shift);ctx.lineTo(x(i)-radius,cy+shift);ctx.lineTo(x(i)+radius,cy+shift);
        }else ctx.arc(x(i),cy,8,0,2*Math.PI);
        ctx.fill();
        if(!dense)text(buy?'B':'S',x(i),cy,'#0b1422','center');
      });
    }
    function paint(full){
      if(full)drawSeries();
      else layer.clear();
      ctx=layer.cursor;
      ctx.font='11px Inter, sans-serif';ctx.textBaseline='middle';
      const at=cursor,py=cursorY;
      quote();
      if(at<0||Math.abs(py-y(last))>20)badge(last.toFixed(2),y(last),'#315f9a');
      if(at>=0){
        line(x(at),7,x(at),base,'#9cb4d4',[4,3]);
        line(0,py,right,py,'#9cb4d4',[4,3]);
        if(py>=9&&py<=sep-9)badge((top-(py-9)*(top-bottom)/(sep-18)).toFixed(2),py,'#536781');
      }
    }
    function select(at=-1,py=0){
      if(at===cursor && py===cursorY)return;
      cursor=at;cursorY=py;
      layer.refresh();
    }
    canvas.onpointermove=e=>{
      const p=layer.point(e);
      select(Math.max(0,Math.min(bars.length-1,Math.floor((p.x-5)/dx))),p.y);
    };
    canvas.onpointerleave=canvas.onblur=()=>select();
    canvas.onkeydown=e=>{
      if(!['ArrowLeft','ArrowRight'].includes(e.key)||!root()||ui().here()!=='replay23')return;
      e.preventDefault();
      const i=Math.max(0,Math.min(bars.length-1,(cursor<0?bars.length-1:cursor)+(e.key==='ArrowLeft'?-1:1)));
      select(i,y(bars[i].close));
      quote();
    };
    const observer=new ResizeObserver(()=>{
      if(!canvas.isConnected)return;
      if(plot.clientWidth!==w || plot.clientHeight!==h)mountChart();
      else rescale();
    });
    observer.observe(plot);
    function rescale(){
      if(canvas.isConnected && layer.fit(w,h))layer.refresh(true);
    }
    disposeChart=()=>{
      observer.disconnect();
      layer.dispose();
      disposeChart=null;
    };
    quote();
    layer.refresh(true);
  }

  function drawdown(g){
    let peak=g.initial, loss=0;
    for(const p of g.curve){
      peak=Math.max(peak,p.equity);
      loss=Math.max(loss,100*(1-p.equity/peak));
    }
    return fmt(loss)+'%';
  }
  function estimate(g){
    const amount=Number(state.qty)*g.bars.at(-1).close;
    return amount>0?`按收盘估算 ${fmt(amount)} 元${amount>g.cash?' · 超出现金':''}`:'请输入正整数股数';
  }
  function decide(g){
    const position=g.equity>0?100*(g.equity-g.cash)/g.equity:0;
    if(g.assets)return RadarUI.Basket50.account(state,position,drawdown(g));
    return `<section class="panel rp-side">
      <div class="line"><small>总资产（元）</small>${pct(g.returnPct)}</div>
      <strong class="rp-price num">${fmt(g.equity)}</strong>
      ${fields([['可用现金',fmt(g.cash)],['持仓股数',fmt(g.shares,0)],['累计盈亏',`<span class="${tone(g.pnl)}">${fmt(g.pnl)}</span>`],['最大回撤',drawdown(g)]])}
      <div class="line"><small>当前仓位</small>${meter(position)}<b class="${position>80?'gold':''}">${fmt(position,1)}%</b></div>
      <div class="rp-order" ${state.confirm?'inert':''}>
        <div class="line"><label for="rpQty">委托股数</label>
          ${act('size','¼ 资金','link','quarter')}${act('size','½ 资金','link','half')}${act('size','全部持仓','link','all',!g.shares)}</div>
        <input type="number" id="rpQty" min="1" max="1000000000" step="1" required value="${esc(state.qty)}">
        <small id="rpEstimate">${estimate(g)}</small>
        <textarea id="rpReason" rows="2" maxlength="500" aria-label="决策理由" placeholder="决策理由、止损条件（可选）">${esc(state.reason)}</textarea>
        <div class="rp-buttons">${act('buy','买入','rp-buy')}${act('sell','卖出','rp-sell','',!g.shares)}${act('hold','观望','btn')}</div>
        <small>主板、创业板按 100 股递增，科创板 200 股起。次日开盘撮合，未成交也推进。估算不含费用、滑点及跳空。</small>
      </div></section>`;
  }

  function curve(g){
    const values=g.curve;
    const all=values.flatMap(v=>[v.returnPct,v.benchmarkPct]);
    const max=Math.max(...all,0), min=Math.min(...all,0);
    const y=v=>81-74*(v-min)/(max-min||1);
    const path=(field,color)=>`<polyline fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" vector-effect="non-scaling-stroke"
      points="${values.map(p=>`${p.step*300/Math.max(1,g.step)},${y(p[field])}`).join(' ')}"/>`;
    return `<svg class="rp-curve" role="img" aria-label="训练收益与买入持有基准走势" viewBox="0 0 300 90" preserveAspectRatio="none">
      <path d="M0 ${y(0)} H300" stroke="#475a77" stroke-dasharray="4 3"/>
      ${path('benchmarkPct','#ffbd55')}${path('returnPct','#659fff')}</svg>`;
  }
  function settlement(g){
    const rejected=g.assets?g.lesson.missed:g.decisions.filter(d=>d.fill&&!d.fill.ok).length;
    const fills=g.assets?g.lesson.filled:g.decisions.filter(d=>d.fill?.ok).length;
    return `<section class="panel rp-side">
        <div class="line"><h2>结算复盘</h2>${ui().tag(g.step<g.days?'提前结束':'已完成','good')}</div>
        <div class="line rp-result"><small>累计盈亏（元）</small><b class="${tone(g.pnl)}">${fmt(g.pnl)}</b></div>
        ${fields([['期末资产',fmt(g.equity)],['最大回撤',drawdown(g)],['交易费用',fmt(g.fees)],['滑点成本',fmt(g.slippage)]])}
        <div class="line"><span class="blue">训练收益</span>${pct(g.returnPct)}</div>
        <div class="line"><span class="gold">${g.assets?'等权持有':'买入持有'}</span>${pct(g.benchmarkPct)}</div>
        ${curve(g)}
        <div class="line"><b>超额收益</b>${pct(g.excessPct)}</div>
        <small>基准按首日开盘${g.assets?'等额':''}买入，末日收盘估值，不计费用。${g.assets?'组合内未卖出股票':`剩余 ${fmt(g.shares,0)} 股`}按收盘价计值。</small>
        <p>成交 ${fills} 笔，未成交 ${rejected} 笔。${rejected?'请核对下方未成交原因。':fills?'回看买卖点，核对决策理由与实际执行。':'本局全程空仓，可对照基准回看观望时机。'}</p>
        ${act('restart','同一段重练','primary','1')}${act('home','选择其他行情','link')}</section>`;
  }
  function fillText(d){
    const f=d.fill;
    if(!f)return '未交易';
    if(!f.ok)return `<span class="gold">未成交 · ${esc(f.reason)}</span>`;
    return `${fmt(f.qty,0)} 股 × ${fmt(f.price)} 元<small>费用 ${fmt(f.fees)}　滑点 ${fmt(f.slippage)}</small>`;
  }
  function log(g){
    return `<section class="panel">${caption('diary20','决策记录',`<small>按执行日倒序　·　初始资金 ${fmt(g.initial)} 元</small>`)}
      ${g.decisions.slice().reverse().map(d=>`<div class="rp-log">
        <span>${g.finished?esc(g.bars.find(b=>b.day===d.step)?.date):relative(d.step)}
          <small>收盘 ${fmt(d.close)}</small></span>
        <span class="${d.action==='buy'?'up':d.action==='sell'?'dn':'dim'}">${actions[d.action]}${d.qty?' '+fmt(d.qty,0)+' 股':''}</span>
        <span>${fillText(d)}</span>
        <span>资产 ${fmt(d.equity)}<small>持仓 ${fmt(d.shares,0)} 股</small></span>
        <span class="rp-note">${esc(d.reason||'未记录理由')}</span>
      </div>`).join('')||'<div class="rp-blank">还没有决策。选择买入、卖出或观望后，将在这里记录执行结果。</div>'}</section>`;
  }
  function session(g){
    const last=g.decisions.at(-1);
    return `<div class="rp-title">
        ${act('home',icon('undo')+' 训练记录','btn')}
        <h2>${g.finished?esc(g.name)+' '+esc(g.code):icon('eyeoff',18)+(g.assets?' 匿名组合 · '+g.size+' 只':' 匿名标的')} <small>#${esc(g.id)}</small></h2>
        ${g.finished?`<small>${esc(g.start)} 至 ${esc(g.end)}</small>`:ui().tag(g.demo?'模拟数据':g.online?'历史快照':'本地日线')}
        <div class="grow"></div>
        <span>已完成 <b>${fmt(g.step,0)} / ${fmt(g.days,0)}</b> 日</span>${meter(g.step*100/g.days)}
        ${g.finished?'':act('finish','提前结算','link','',g.step<(g.restart||1))}
      </div>
      ${state.confirm?`<div class="notice line">按当前收盘估值结算，之后无法继续本局。${act('cancel','取消','btn')}${act('confirm','确认结算','primary')}</div>`:''}
      ${g.original&&!g.finished?`<div class="rp-last">同段练习 · 从原局 #${g.original} 的第 ${g.restart} 天重练，之前的操作已保留。结算后显示对照。</div>`:''}
      ${g.assets?RadarUI.Basket50.tabs(g,state.slot):''}
      <div class="rp-grid ${g.assets?'rp-basket50':''}">${chart(RadarUI.Basket50.focus(g,state.slot))}${g.finished?settlement(g):decide(g)}</div>
      ${!g.finished&&last?`<div class="rp-last" role="status">${icon('record')} ${relative(last.step)}　${g.assets?RadarUI.Basket50.feedback(last):`${actions[last.action]}　${fillText(last)}`}</div>`:''}
      ${g.finished&&g.download?`<div class="rp-last rp-proof50"><b>历史快照 · ${esc(g.download.source)}</b>　${esc(g.download.asof)} 取得 · ${esc(g.download.scope)}
        <small>本局使用未复权历史日线，可能存在未标记的除权或分红。${g.download.verified?'':'部分年份缺已核验假期表，交易日按工作日估算。'}对照重练沿用本局快照。</small></div>`:''}
      ${g.origin?`<div class="rp-last">${esc(g.origin.day)} · 第 ${g.origin.revision} 版每日推荐 · 仅作学习，不计入推荐表现
        ${act('origin','回到原始名单')}</div>`:''}
      ${g.assets&&g.finished?RadarUI.Basket50.parts(g):''}
      ${g.finished&&g.lesson?RadarUI.Lesson50.review(g):RadarUI.Lesson50.observe(RadarUI.Basket50.focus(g,state.slot))}
      ${g.assets?RadarUI.Basket50.log(g):log(g)}`;
  }
  function markup(){
    if(state.preparing)return `<section class="panel rp-preparing50"><h2>准备训练行情</h2>
      <p id="rpStatus50" role="status">${esc(state.progress)}</p>
      <small>开局前核对连续性和已收盘状态，数据准备完成后自动进入。离开本页会停止准备。</small>
      <div>${act('stop','取消准备','btn')}</div></section>`;
    return `<div id="rpError" role="alert" ${state.error?'':'hidden'}>${esc(state.error)} ${act('refresh','重新加载')}</div>`+
      (state.game?session(state.game):state.home?setup()+history():state.error?'':'<div class="empty">正在读取本地日线…</div>');
  }
  function render(){
    if(!root())return;
    disposeChart?.();
    root().innerHTML=markup();
    root().inert=state.busy;
    if(state.game)mountChart();
  }
  function libraryResult(msg){
    const s=state;
    if(!s.loading||s.loading.task!==msg.task)return;
    const {before}=s.loading;
    s.busy=false;s.loading=null;
    if(msg.home){
      if(before)msg.home.history=s.home.history.concat(msg.home.history);
      s.home=msg.home;s.game=null;s.confirm=false;
    }else s.error=msg.error||'读取训练记录失败';
    if(root()&&!before)$('main').scrollTop=0;
    render();
  }
  async function request(op,args={}){
    const s=state;
    if(s.busy)return;
    s.busy=true;s.error='';
    if(root())root().inert=true;
    if(op==='replayHome'&&ui().state().mode==='live'){
      const task=++serial;
      s.loading={task,before:args.before};
      try{await ui().call('loadPractice50',{mode:'live',task,...args});}
      catch(err){libraryResult({task,error:err.message});}
      return;
    }
    try{
      const result=await ui().call(op,{...args,mode:ui().state().mode});
      if(s!==state)return;
      if(op==='replayHome'){
        if(args.before)result.history=s.home.history.concat(result.history);
        s.home=result;s.game=null;
      }else{
        const fresh=s.game?.id!==result.id;
        if(fresh){s.slot=0;s.qty=100;s.limit=60;s.reason='';}
        if(result.assets&&(fresh||s.game?.step!==result.step))s.orders=RadarUI.Basket50.blank(result);
        if(op==='replayStep'||op==='replayOrders50')s.reason='';
        if(result.finished)s.limit=0;
        s.game=result;
      }
      s.confirm=false;
      if(root()&&!args.before)$('main').scrollTop=0;
    }catch(err){
      if(s!==state)return;
      s.error=err.message;
      if(root())$('main').scrollTop=0;
    }finally{
      s.busy=false;
      if(s===state)render();
    }
  }
  const pageHtml=()=>{
    requestAnimationFrame(mountChart);
    return `<div id="replay23View">${markup()}</div>`;
  };
  const openPage=({code,id,cue}={})=>{
    if(cue&&Number.isInteger(cue.days)&&cue.days>=5&&cue.days<=120&&Number.isInteger(cue.revision)&&
      Array.isArray(cue.codes)&&cue.codes.length>0&&cue.codes.length<=5&&cue.codes.every(c=>RadarUI.StockInput.marketCode(c))){
      resetPage();
      state.cue=cue;
      const days=Math.min(cue.days,({short:5,swing:20,long:60})[cue.kind]||10);
      Object.assign(state.form,{source:'stock',code:cue.codes[0],size:cue.codes.length,start:cue.first,fixed:true,days});
      cue.codes.forEach((c,i)=>{state.form['pick'+i]=c;});
      render();
    }else if(code){
      resetPage();
      Object.assign(state.form,{source:'stock',code:String(code)});
      render();
    }
    if(id)return request('replayGet',{id:Number(id)});
    if(!state.game)return request('replayHome');
  };
  const onMessage=msg=>{
    const reply=msg.practice50;
    if(reply&&state.loading?.task===reply.task)return libraryResult(reply);
    if(reply&&state.preparing&&state.preparing===reply.task){
      if(reply.progress){
        state.progress=reply.progress;
        if($('rpStatus50'))$('rpStatus50').textContent=reply.progress;
        return;
      }
      state.preparing=null;
      if(reply.id)return request('replayGet',{id:reply.id});
      state.error=reply.error||'训练准备未完成，请重新开始';
      render();return;
    }
    if(root()&&msg.state&&!state.home&&!state.game&&!state.busy)request('replayHome');
  };
  RadarUI.events.onPage('replay23', 'input',e=>{
    if(!root()?.contains(e.target))return;
    const el=e.target;
    if(el.form?.id==='rpSetup'){
      state.form[el.name]=el.type==='checkbox'?el.checked:el.value;
      if(el.name==='fixed')el.form.elements.start.required=el.checked;
      if(el.name==='days'&&$('rpNeed50'))$('rpNeed50').textContent=state.home.warmup+Math.max(0,Number(el.value)||0);
      if((['code','days'].includes(el.name)||el.name.startsWith('pick'))&&$('rpCoverage50')){
        const {enough,caption}=coverage();
        const local=el.form.querySelector('[type=submit]'),online=el.form.querySelector('[data-rp23=online]');
        $('rpCoverage50').textContent=caption;
        local.disabled=!enough;local.className=enough?'primary':'btn';online.className=enough?'btn':'primary';
      }
      if(el.name==='days')root().querySelectorAll('[data-rp23=preset]').forEach(
        b=>b.classList.toggle('on',Number(el.value)===Number(b.dataset.val)));
    }
    if(state.game?.assets)RadarUI.Basket50.input(state,el);
    if(el.id==='rpReason')state.reason=el.value;
    if(el.id==='rpQty'){state.qty=el.value;$('rpEstimate').textContent=estimate(state.game);}
  });
  async function begin(network){
    const s=state,form=$('rpSetup');
    if(!form||s.busy||s.preparing||!form.reportValidity()||(!network&&form.querySelector('[type=submit]').disabled))return;
    const {days,cash,code=s.form.code,start,end}=Object.fromEntries(new FormData(form));
    const source=s.form.source;
    const size=s.form.size;
    const plan={days:Number(days),cash:Number(cash),code:source==='stock'&&size===1?code.normalize('NFKC').trim():'',
      watch:source==='watch',start,end,fixed:form.elements.fixed.checked};
    if(s.cue){
      const {day,revision,kind}=s.cue;
      plan.origin={day,revision,kind};
    }
    if(size>1){
      plan.size=size;
      if(source==='stock'){
        plan.codes=RadarUI.Basket50.codes(s.form);
        if(new Set(plan.codes).size!==size){
          s.error='请为每个标的选择不同的股票代码';render();$('main').scrollTop=0;return;
        }
      }
    }
    if(s.home.demo)return request('replayStart',plan);
    const task=++serial;
    Object.assign(s,{preparing:task,error:'',progress:network?'正在请求公开历史行情…':'正在核对本地日线…'});
    render();$('main').scrollTop=0;
    try{
      await ui().call('startPractice50',{mode:'live',task,network,plan});
    }catch(err){
      if(s!==state||task!==s.preparing)return;
      s.preparing=null;s.error=err.message;render();
    }
  }
  RadarUI.events.onPage('replay23', 'submit',e=>{
    if(e.target.id!=='rpSetup'||!root())return;
    e.preventDefault();begin(false);
  });
  RadarUI.events.onPage('replay23', 'click',e=>{
    const button=e.target.closest('[data-rp23]');
    if(!button||!root()?.contains(button)||state.busy)return;
    const {rp23:key,val}=button.dataset, g=state.game;
    switch(key){
      case 'online':return begin(true);
      case 'detachCue':state.cue=null;state.error='';render();return;
      case 'origin':{
        const {day,revision,kind}=g.origin;
        return ui().navigate('ideas50',{day,revision,horizon:kind});
      }
      case 'stop':stopPreparation();render();return;
      case 'supply':{
        const code=state.form.code.trim();
        return ui().navigate('profile50',state.form.source==='stock'&&RadarUI.StockInput.marketCode(code)?{code}:{});
      }
      case 'restart':return request('replayBranch50',{id:g.id,day:Number(val)});
      case 'source':state.form.source=val;render();return;
      case 'sizeMode':{
        const p=state.form;
        if(p.size===1&&!p.pick0)p.pick0=p.code;
        p.size=Number(val);
        if(p.size===1&&!p.code)p.code=p.pick0;
        render();return;
      }
      case 'slot':{
        state.slot=Number(val);render();
        const strip=root().querySelector('.rp-pool50');
        if(strip.getBoundingClientRect().top<$('main').getBoundingClientRect().top)$('main').scrollTop=0;
        return;
      }
      case 'allocate':return RadarUI.Basket50.change(state,Number(val),true);
      case 'orders':{
        if(!RadarUI.Basket50.valid())return;
        return request('replayOrders50',{id:g.id,step:g.step,orders:RadarUI.Basket50.orders(state),reason:$('rpReason').value.trim()});
      }
      case 'preset':state.form.days=Number(val);render();return;
      case 'refresh':return request(g?'replayGet':'replayHome',g?{id:g.id}:{});
      case 'home':return request('replayHome');
      case 'more':return request('replayHome',{before:state.home.history.at(-1).id});
      case 'open':return request('replayGet',{id:Number(val)});
      case 'range':state.limit=Number(val);render();return;
      case 'size':{
        const budget=g.cash*(val==='quarter'?.25:.5);
        const qty=Math.floor(budget/g.bars.at(-1).close/100)*100;
        $('rpQty').value=val==='all'?g.shares:qty;
        $('rpQty').dispatchEvent(new Event('input',{bubbles:true}));
        return;
      }
      case 'finish':case 'cancel':state.confirm=key==='finish';render();return;
      case 'confirm':return request('replayFinish',{id:g.id,step:g.step});
      case 'buy':case 'sell':case 'hold':{
        if(key!=='hold'&&!$('rpQty').reportValidity())return;
        return request('replayStep',{id:g.id,step:g.step,action:key,
          qty:key==='hold'?0:Number($('rpQty').value),reason:$('rpReason').value.trim()});
      }
    }
  });

  RadarUI.Studio.register('replay23', {
    page: pageHtml, enter: openPage, receive: onMessage, reset: resetPage, leave: leavePage
  });
})();
