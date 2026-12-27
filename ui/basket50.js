/* A single portfolio ticket. Selecting another chart never submits an order or clears drafts. */
(() => {
  'use strict';
  const {e,n,delta,note,block,table}=RadarUI.Studio;
  const label=i=>'ABCDE'[i], $=id=>document.getElementById(id);
  const button=(op,text,i,cls='link',attrs='')=>`<button type="button" class="${cls}" data-rp23="${op}" data-val="${i}" ${attrs}>${text}</button>`;
  const side=o=>o.action==='buy'?'买入':'卖出';
  const direction=o=>o.action==='buy'?'up':'dn';
  const indices=p=>Array.from({length:p.size},(_,i)=>i);
  const codes=p=>indices(p).map(i=>String(p['pick'+i]||'').normalize('NFKC').trim());
  function entry(p){
    return `<div class="rp-picks50">${indices(p).map(i=>`<input aria-label="股票 ${i+1} 代码" name="pick${i}" placeholder="股票 ${i+1}" pattern="[0-9]{6}"
      ${RadarUI.StockInput.attrs('replay')} value="${e(p['pick'+i]||'')}" required>`).join('')}</div>`;
  }
  function coverage(p,list,need){
    const requested=p.source==='stock'?new Set(codes(p)):null;
    const enough=list.filter(r=>(!requested||requested.has(r.code))&&r.count>=need).length;
    const scope=requested?'指定组合':'当前范围';
    return {enough:enough>=p.size,caption:`${scope}有 ${n(enough,0)} 只条数达标，需 ${p.size} 只日期一致。`};
  }
  function blank(g){
    return g.assets.map(()=>({action:'hold',qty:100}));
  }
  function focus(g,slot){
    if(!g.assets)return g;
    const orders=[];
    for(const d of g.decisions){
      const o=d.orders.find(o=>o.slot===slot);
      if(o)orders.push({...o,step:d.step});
    }
    return {...g,bars:g.assets[slot].bars,decisions:orders};
  }
  const name=(a,i)=>a.code?`${label(i)} · ${e(a.name===a.code?a.code:a.name)}`:`标的 ${label(i)}`;
  function trend(bars){
    const series=bars.slice(-21).map(b=>b.close);
    const min=Math.min(...series),span=Math.max(...series)-min;
    const y=v=>span?22-20*(v-min)/span:12;
    const path=series.map((v,i)=>`${i*3},${y(v).toFixed(2)}`).join(' ');
    const color=series[20]<series[0]?'#41cfa5':series[20]>series[0]?'#ff7780':'#aac1dc';
    return `<svg class="rp-trend50" viewBox="-1 0 62 24" preserveAspectRatio="none" role="img" aria-label="最近 20 个交易日的收盘走势">
      <title>近 20 日收盘价，各图独立缩放</title>
      <path d="M0 ${y(series[0])} H60" stroke="#5f7594" stroke-dasharray="2 3" vector-effect="non-scaling-stroke"/>
      <polyline fill="none" stroke="${color}" stroke-width="1.4" stroke-linejoin="round" vector-effect="non-scaling-stroke" points="${path}"/>
    </svg>`;
  }
  function tabs(g,slot){
    return `<div class="rp-pool50 ${g.finished?'settled':'active'}" role="group" aria-label="切换标的 K 线">${g.assets.map((a,i)=>{
      const bars=a.bars,last=bars.at(-1).close;
      const change=100*(last/bars.at(-2).close-1);
      const hint=g.finished?`${e(a.code)}　${delta(g.gains[i],' 元')}`:`5 日 ${delta(100*(last/bars.at(-6).close-1))}`;
      return button('slot',`<strong>${name(a,i)}</strong><span>${n(last)}　${delta(change)}</span><small>${hint}</small>
        <small>${g.positions[i]?`持有 ${n(g.positions[i],0)} 股`:'空仓'}</small>${g.finished?'':trend(bars)}`,i,
        i===slot?'selected':'',`aria-pressed="${i===slot}"`);
    }).join('')}</div>`;
  }
  function orders(s){
    return s.orders.flatMap((o,slot)=>o.action==='hold'?[]:[{slot,action:o.action,qty:Number(o.qty)}]);
  }
  function estimate(s){
    const g=s.game,active=orders(s);
    let cash=g.cash;
    for(const o of active){
      if(!Number.isInteger(o.qty)||o.qty<=0||o.qty>1e9)return '请核对委托股数';
      if(o.action==='sell'&&o.qty>g.positions[o.slot])return `${label(o.slot)} 的卖单超过持仓`;
      cash+=g.assets[o.slot].bars.at(-1).close*o.qty*(o.action==='buy'?-1:1);
    }
    if(cash<0)return `按收盘价估算，现金缺 ${n(-cash)} 元`;
    return active.length?`按收盘价估算，余 ${n(cash)} 元，未扣费`:'选买入或卖出后填写股数';
  }
  function advance(s){
    const len=orders(s).length;
    return len?`确认 ${len} 笔，推进一天`:'全部观望，推进一天';
  }
  function account(s,position,loss){
    const g=s.game;
    return `<section class="panel rp-side rp-active50">
      <div class="rp-funds50">
        <div class="line"><small>总资产</small><strong>${n(g.equity)}</strong>${delta(g.returnPct)}</div>
        <div class="line"><small>现金　<b>${n(g.cash)}</b></small><small>仓位　<b>${n(position,1)}%</b></small></div>
        <div class="line"><small>盈亏　${delta(g.pnl,'')}</small><small>最大回撤　<b>${e(loss)}</b></small></div>
      </div>
      ${ticket(s)}
    </section>`;
  }
  function ticket(s){
    const g=s.game;
    return `<div class="rp-ticket50" ${s.confirm?'inert':''}>
      <div class="line"><b>次日委托</b><small>先卖后买，同向按字母顺序</small></div>
      ${s.orders.map((o,i)=>`<div class="rp-row50">
        ${button('slot',label(i),i,i===s.slot?'link':'dim',`aria-label="查看标的 ${label(i)}"`)}
        <select aria-label="${label(i)} 操作" data-ticket50="${i}" id="rpSide${i}" class="${o.action}">
          ${[['hold','不动'],['buy','买入'],['sell','卖出']].map(([v,t])=>`<option value="${v}" ${v===o.action?'selected':''} ${v==='sell'&&!g.positions[i]?'disabled':''}>${t}</option>`).join('')}
        </select>
        <input type="number" id="rpLots${i}" aria-label="${label(i)} 委托股数" data-lots50="${i}" required min="1" max="1000000000" step="1"
          value="${o.action==='hold'?'':e(o.qty)}" placeholder="股数" ${o.action==='hold'?'disabled':''}>
        ${button('allocate',o.action==='sell'?'全卖':'均分',i,'link',`id="rpFast${i}" title="买入按当前现金均分给 ${g.size} 只，卖出选全部持仓"`)}
      </div>`).join('')}
      <small id="rpBalance50" aria-live="polite">${e(estimate(s))}</small>
      <textarea id="rpReason" rows="2" maxlength="500" aria-label="本日决策理由" placeholder="为何买卖或等待，何时改变判断（可选）">${e(s.reason)}</textarea>
      <button type="button" class="primary" data-rp23="orders" id="rpAdvance50">${advance(s)}</button>
      <small>按开盘撮合，未成交也推进。主板和创业板按 100 股递增，科创板 200 股起。</small>
    </div>`;
  }
  function change(s,i,fast){
    const o=s.orders[i],g=s.game;
    const selector=$('rpSide'+i),input=$('rpLots'+i);
    const was=o.action;
    o.action=fast&&was==='hold'?'buy':selector.value;
    if(o.action==='sell'&&(was!=='sell'||fast))o.qty=g.positions[i];
    if(o.action==='buy'){
      if(fast){
        const lot=Math.floor(.99*g.cash/g.size/g.assets[i].bars.at(-1).close/100)*100;
        o.qty=lot||'';
      }else if(was!=='buy')o.qty=100;
    }
    selector.value=o.action;selector.className=o.action;
    input.disabled=o.action==='hold';
    input.value=input.disabled?'':o.qty;
    $('rpFast'+i).textContent=o.action==='sell'?'全卖':'均分';
    sync(s);
    if(fast&&!o.qty){
      $('rpBalance50').textContent='均分现金不足 100 股，请手动设定股数';
      input.focus();
    }
  }
  function sync(s){
    $('rpBalance50').textContent=estimate(s);
    $('rpAdvance50').textContent=advance(s);
  }
  function input(s,el){
    if(el.dataset.ticket50!=null)change(s,Number(el.dataset.ticket50),false);
    if(el.dataset.lots50!=null){
      s.orders[Number(el.dataset.lots50)].qty=el.value;
      sync(s);
    }
  }
  function valid(){
    return Array.from(document.querySelectorAll('#replay23View [data-lots50]')).every(el=>el.disabled||el.reportValidity());
  }
  const summary=d=>d.orders.map(o=>`${label(o.slot)} ${side(o)} ${n(o.qty,0)}`).join(' · ')||'观望';
  function feedback(d){
    if(!d.orders.length)return '全部观望';
    return d.orders.map(o=>`<span><b class="${direction(o)}">${label(o.slot)} ${side(o)}</b>　${o.fill.ok?
      `${n(o.fill.qty,0)} 股 × ${n(o.fill.price)}`:`<span class="gold">未成交 · ${e(o.fill.reason)}</span>`}</span>`).join('');
  }
  function log(g){
    return block('组合决策记录',g.decisions.slice().reverse().map(d=>`<div class="rp-log50">
      <div><b>${g.finished?e(g.assets[0].bars.find(b=>b.day===d.step).date):'T+'+d.step}</b>
        <small>资产 ${n(d.equity)}</small><small>现金 ${n(d.cash)}</small></div>
      <div>${d.orders.map(o=>`<div><span class="${direction(o)}">${label(o.slot)} ${side(o)} ${n(o.qty,0)} 股</span>　
        ${o.fill.ok?`成交 ${n(o.fill.price)} 元<small>费用 ${n(o.fill.fees)}　滑点 ${n(o.fill.slippage)}</small>`:`<span class="gold">未成交 · ${e(o.fill.reason)}</span>`}</div>`).join('')||'全部观望'}</div>
      <div class="rp-note">${e(d.reason||'未记录理由')}</div>
    </div>`).join('')||note('设置次日委托，或选择全部观望。确认后记录结果并保存。'),note(`初始资金 ${n(g.initial)} 元`),'w50 rp50');
  }
  function parts(g){
    const rows=g.lesson.parts.map((r,i)=>{
      const p=r.passive;
      return [button('slot',name(g.assets[i],i),i),delta(g.gains[i],''),delta(r.rate),n(g.positions[i],0),
        n(r.invested,0),r.fills+' / '+r.attempts,delta(r.overnight,''),delta(r.intraday,''),n(r.cost),p.ok?delta(p.pnl,''):note(p.reason)];
    });
    return block('每只股票贡献了多少',
      table(['标的','净贡献（元）','区间涨跌','期末股数','持有天数','成交 / 委托','隔夜','日内','成本','均分后持有盈亏'],rows)+
      note('净贡献包含卖出和未平仓估值，已经扣除费用和滑点，各股合计等于本局累计盈亏。点击标的查看买卖点。'),
      note('按收盘持仓统计天数'),'w50 rp50');
  }
  function passive(g){
    const p=g.lesson.passive;
    return note(`首日每只分配 ${n(p.budget)} 元，按申报单位和费用买入，成功 ${p.count} / ${g.size} 只，不能成交的保留现金。`)+
      `<b>均分后持有对照　${delta(p.rate)}　${delta(p.pnl,' 元')}</b>`;
  }
  RadarUI.Basket50={entry,coverage,codes,blank,focus,tabs,account,input,valid,change,orders,summary,feedback,log,parts,passive};
})();
