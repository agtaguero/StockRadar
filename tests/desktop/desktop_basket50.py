"""Desktop exercise for stock selection, shared cash, switching, recovery and review."""

from tests.support.desktop_kit import offline_libraries, run

run(
    "basket50",
    r"""
const rp=async (k,v)=>{
  await click('[data-rp23="'+k+'"]'+(v==null?'':'[data-val="'+v+'"]'));
  await until(()=>!q('#replay23View[inert]'));
};
const codes=['000063','002463','002475','601138','600580'];
const page=()=>q('#replay23View').innerText;
const blind=()=>{
  check(!/20\d\d-\d\d-\d\d/.test(page())&&codes.every(c=>!page().includes(c)),'anonymous chart');
  check(q('#rpChart')?.clientHeight>=245,'chart size');
  check(q('.rp-pool50 .selected'),'visible selection');
  if(!page().includes('同段练习')){
    const end=q('#rpAdvance50').getBoundingClientRect().bottom, limit=q('main').getBoundingClientRect().bottom;
    check(end<=limit,'advance visible '+end+' / '+limit);
  }
  for(const el of all('.rp-pool50,.rp-pool50 button,.rp-ticket50,.rp-row50,.rp-side,.rp-grid,.rp-chart,.rp-log50'))
    check(el.scrollWidth<=el.clientWidth+2,'horizontal overflow '+el.className+' '+el.scrollWidth+' / '+el.clientWidth);
};
await open('replay23');await until(()=>q('#rpSetup'));
await rp('source','stock');await rp('sizeMode',5);
for(const [i,code] of codes.entries())enter('pick'+i,code);
enter('days',5);enter('start','2025-12-11');enter('fixed',true);
await shot('setup');
enter('pick4',codes[1]);await click('#rpSetup [type=submit]');
check(q('#rpError').innerText.includes('不同'),'duplicate codes');
enter('pick4',codes[4]);await click('#rpSetup [type=submit]');
await until(()=>q('#rpChart'));
blind();check(all('.rp-row50').length===5,'five tickets');
check(q('#rpLots0').disabled&&q('#rpSide0 option[value=sell]').disabled,'initial orders');
field('#rpSide0','buy');field('#rpLots0','200');
field('#rpReason','观察突破 <img src=x>');
await rp('slot',2);await rp('range',30);
check(q('#rpReason').value.includes('观察突破')&&q('#rpLots0').value==='200','preserve order');
await rp('allocate',2);check(Number(q('#rpLots2').value)>0,'split cash');
field('#rpLots2','100');
check(q('#rpAdvance50').innerText.includes('2 笔'),'basket size');
await shot('ticket');await rp('orders');blind();
check(q('#rpLots0').disabled&&q('#rpAdvance50').innerText.includes('观望'),'reset orders');
check(!q('.rp-note img')&&q('.rp-note').innerText.includes('观察突破 <img'),'safe text');
await rp('home');check(q('.rp-history').innerText.includes('匿名组合'),'resume link');
await rp('open');blind();
check(q('.rp-pool50 button').innerText.includes('200 股'),'resume shares');
field('#rpSide0','sell');check(q('#rpLots0').value==='200','all shares');
field('#rpSide1','buy');
field('#rpReason','比较趋势，改持 B');
await shot('switch');
await rp('orders');blind();
check(q('.rp-last').innerText.includes('A 卖出')&&q('.rp-last').innerText.includes('B 买入'),'rebalance');
field('#rpSide2','sell');field('#rpLots2','202');
await rp('orders');blind();check(page().includes('未成交'),'rejection');
await rp('orders');await rp('orders');
await until(()=>page().includes('结算复盘'));
check(codes.every(c=>page().includes(c))&&page().includes('等权持有')&&page().includes('净贡献'),'reveal');
check(page().includes('均分后持有对照')&&all('.rp-log50').length===5,'report');
await shot('result');
q('.rp50').scrollIntoView();await shot('contributions');
await rp('restart',2);blind();
check(q('.rp-pool50 button').innerText.includes('200 股'),'restore prefix');
await rp('orders');await rp('finish');await rp('confirm');
check(page().includes('与原局')&&page().includes('资产差额')&&all('.rp-log50').length===2,'same day compare');
await shot('branch');
await rp('home');await rp('sizeMode',1);
check(q('#rpSetup [name=code]')&&!q('#rpSetup [name=pick0]'),'single stock remains');
""",
    prepare=offline_libraries,
    configure=lambda w: w.updater.timer.stop(),
)
