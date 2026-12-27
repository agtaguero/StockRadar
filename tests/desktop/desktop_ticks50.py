"""Visible quote rows under the real Qt bridge. All snapshots and timestamps are synthetic."""

from contextlib import ExitStack
from datetime import datetime, timedelta
from unittest.mock import patch

from radar.app import core, desktop_window, web_bridge
from radar.app import market_desk as work50
from radar.base import timing
from radar.market import data_center as center17
from radar.market import flow_evidence as flow50
from radar.market import intraday as minute18
from radar.market import quotes as feeds
from tests.support.desktop_kit import Core, run
from tests.unit.test_daily50 import DATE, quote, series
from tests.unit.test_flow50 import wire
from tests.unit.test_timeline50 import at, bar, packet

CLOCK = datetime.fromisoformat(DATE + " 10:00:10")
CODES = ("600519", "000001", "600000", "688001", "300750")
NAMES = {c: v for c, v in zip(CODES, ("示例甲", "示例乙", "示例丙", "示例丁", "示例戊"), strict=True)}
BRIDGE = []
CALLS = []
TICK = 0
TIMES = []


def minutes(c, q, bars, mode, t):
    assert c == CODES[0] and mode == "live"
    last = int((t - at("09:30")).total_seconds() // 60)
    TIMES.append(last)
    return packet(*[bar(i, 10 + ((i + 2) % 9) / 100) for i in range(1, last + 1) if i != 8])


def prices(codes, *, book="", cancel=None):
    CALLS.append((codes, book))
    if TICK == 4:
        raise feeds.FeedError("本次行情连接失败")
    depth = {
        side: [
            dict(price=round(10 + TICK / 100 + sign * (i + 1) / 100, 2), qty=(i + 1) * 1000 + 100 * TICK)
            for i in range(5)
        ]
        for side, sign in (("bids", -1), ("asks", 1))
    }
    return [
        quote(c, 10 + TICK / 100, CLOCK, name=NAMES[c], **(dict(depth=depth) if book == c else {}))
        for c in codes
    ]


def prepare(path):
    (path / "mode").write_text("live")
    c = Core(path)
    try:
        c.db.configure(dict(auto=False, dailyBackup=False, interval=15))
        center17.write(c.db.connection, "review50", dict(enabled=False, network=False))
        c.db.save_quotes([quote(k, 10, CLOCK, name=name) for k, name in NAMES.items()])
        c.db.save_bars(CODES[0], series(CODES[0]))
    finally:
        c.db.close()


def configure(win):
    win.updater.timer.stop()
    BRIDGE.append(win.bridge)


original = desktop_window.LocalPage.javaScriptConsoleMessage


def event(page, level, message, *args):
    global CLOCK, TICK
    if message == "flow-outage50":
        CLOCK += timedelta(seconds=60)
        money.side_effect = feeds.FeedError("push2.eastmoney.com HTTP 502")
        BRIDGE[0].plus.desks[work50].money.poll(CLOCK)
        return
    if message != "tick50":
        return original(page, level, message, *args)
    TICK += 1
    CLOCK += timedelta(seconds=135 if TICK == 4 else 5 if TICK >= 12 else 20)
    b = BRIDGE[0]
    b.core.config["auto"] = True
    b.plus.desks[work50].poll(CLOCK)


with ExitStack() as stack:
    for module in (web_bridge, core, timing, feeds):
        stack.enter_context(patch.object(module, "now", side_effect=lambda: CLOCK))
    stack.enter_context(patch.object(feeds, "get_text", side_effect=AssertionError("offline test")))
    stack.enter_context(patch.object(feeds, "fetch_quotes", side_effect=prices))
    stack.enter_context(patch.object(minute18, "fetch", side_effect=minutes))
    money = stack.enter_context(
        patch.object(
            flow50,
            "_batch",
            side_effect=lambda codes: [wire(c, CLOCK, f2=10 + TICK / 100, f14=NAMES[c]) for c in codes],
        )
    )
    stack.enter_context(patch.object(desktop_window.LocalPage, "javaScriptConsoleMessage", event))
    run(
        "ticks50",
        r"""
const codes=['600519','000001','600000','688001','300750'];
const tick=async text=>{
  console.log('tick50');
  await until(()=>text==='已过期'?q('#price50')?.innerText.includes(text):
    (q('#price50 .w50-value')||cell).innerText===text,'waiting for '+text);
};
await open('profile50',{codes});
const table=q('.w50-compare .sr-table'),cell=table.querySelector('tbody tr:nth-child(3) td:nth-child(2)');
check(cell.innerText.includes('10.00'),'initial price');
const relative=all('.w50-compare tbody tr').find(tr=>tr.cells[0].innerText==='较当日均价').cells[1];
check(relative.innerText.includes('0.00%'),'zero gap and actual quote');
check(all('.w50-compare th .w50-name').length===5,'valid header controls');
check(table.scrollWidth<=table.clientWidth+2,'fit five stocks');
await shot('five');
const entry=q('main [name=term]');
entry.focus();enter('term','未来');
entry.dispatchEvent(new CompositionEvent('compositionstart',{data:'quan',bubbles:true}));
table.scrollLeft=table.scrollWidth;table.scrollTop=150;
const x=table.scrollLeft,y=table.scrollTop;
for(const text of ['10.01','10.02']){
  await tick(text);
  check(cell.isConnected&&cell.innerText.includes(text),'same row changed');
  check(table.scrollLeft===x&&table.scrollTop===y&&document.activeElement===entry,'focus and scroll');
}
check(relative.isConnected&&relative.innerText.includes('0.20%'),'live comparison change from session mean');
entry.dispatchEvent(new CompositionEvent('compositionend',{data:'全',bubbles:true}));
check(entry.value==='未来','existing draft');
await click('th [data-a=profile50][data-v="600519"]');
await until(()=>q('#price50')?.innerText.includes('10.02'));
const chart=q('.w50-curve'),input=q('main [name=term]');
check(chart,'history');
input.focus();enter('term','银行');
await tick('10.03');
const avg=()=>q('#facts50 [title]');
check(avg()?.textContent==='10.0000'&&avg().title.includes('80,000,000 股')&&q('#facts50').innerText.includes('0.30%'),'current mean and amount');
check(q('#book50 .w50-level')&&all('#book50 .w50-level').length===10,'live book');
const depth=()=>q('#book50 .w50-depth');
check(depth()?.innerText.includes('16,500')&&depth().innerText.includes('0.02 元')&&depth().innerText.includes('0.00%'),'two sided depth');
check(q('#book50').innerText.includes('按手换算'),'depth precision');
check(document.activeElement===input&&input.value==='银行'&&chart.isConnected,'steady graph and draft');
await shot('new-book');
RadarUI.state().config.auto=true;
await tick('已过期');
check(q('.w50-speed').innerText.includes('再试'),'backoff explains retry time');
check(avg()?.textContent==='—'&&!depth()&&!q('#book50 .w50-level'),'expired average and depth withheld');
check(visible().includes('本次行情连接失败'),'outage visible');
await tick('10.05');
check(avg()?.textContent==='10.0000'&&depth()?.innerText.includes('17,500'),'average and book recover');
q('#book50').scrollIntoView({block:'center'});await shot('depth');
check(!q('.w50-speed').innerText.includes('再试'),'normal interval restored');
check(!visible().includes('本次行情连接失败')&&!visible().includes('已过期'),'recovered');
check(chart.isConnected&&input.value==='银行','no replaced chart');
await shot('recovered');
RadarUI.state().config.auto=true;
await act('span','minute');
await until(()=>q('.w50-count')?.innerText.includes('32 / 33'),'first intraday');
check(visible().includes('中间缺 1 分钟'),'gap visible');
check(!q('.w50-route.avg')?.getAttribute('d').includes('NaN'),'no fabricated average');
const plot=q('.w50-field');
plot.scrollIntoView({block:'center'});plot.focus();
const key=k=>document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,cancelable:true,key:k}));
key('Home');key('ArrowRight');check(q('.w50-plot figcaption').innerText.includes('09:32'),'minute index');
await tick('10.06');await tick('10.07');
check(plot.isConnected&&plot===document.activeElement,'no graph redraw on simple ticks');
await tick('10.08');await until(()=>q('.w50-count')?.innerText.includes('33 / 34'),'new minute');
check(q('.w50-plot figcaption').innerText.includes('09:32')&&document.activeElement===q('.w50-field'),'retain minute and focus');
key('End');check(q('.w50-plot figcaption').innerText.includes('10:04'),'follow last complete minute');
await shot('minute-live');
await act('stopLine');check(visible().includes('已暂停分时刷新'),'pause price graph');
await tick('10.09');await tick('10.10');await tick('10.11');
check(q('.w50-count').innerText.includes('33 / 34'),'minute paused only');
await act('refreshLine');await until(()=>q('.w50-count')?.innerText.includes('34 / 35'),'manual resume');
await act('span','d20');check(visible().includes('20 日'),'back to daily');
await click('.w50-speed');
await until(()=>q('#overlay [data-v="rate.5"]'));
await click('#overlay [data-v="rate.5"]');
await until(()=>q('main .w50-speed').innerText.includes('约 5 秒'),'fast preview enabled');
await click('#overlay [data-a=close]');
const chart2=q('.w50-curve'),input2=q('main [name=term]');
input2.focus();enter('term','证券');
for(const text of ['10.12','10.13','10.14']){
  await tick(text);check(chart2.isConnected&&document.activeElement===input2&&input2.value==='证券','fast quote draft');
}
await shot('fast');
await act('kind','funds');
await until(()=>q('#moneyNow50')?.innerText.includes('已核对'),'flow');
const flows=q('#moneyNow50');
check(flows.innerText.includes('600.00')&&flows.innerText.includes('700.00'),'separate amounts');
flows.scrollIntoView({block:'center'});await shot('current-flow');
await tick('10.15');
check(!flows.innerText.includes('600.00')&&flows.innerText.includes('不匹配'),'stale flow not displayed');
await shot('stale-flow');
console.log('flow-outage50');
await until(()=>flows.innerText.includes('HTTP 502'),'local flow diagnostic');
check(flows.innerText.includes('最早')&&!flows.innerText.includes('600.00'),'no stale flow on 502');
check(!flows.innerText.includes('eastmoney.com'),'no raw provider error');
await shot('flow-unavailable');
RadarUI.navigate('home');await until(()=>q('#home-position-search'));
await delay(150);console.log('tick50');await delay(150);
""",
        prepare=prepare,
        configure=configure,
    )
assert [(list(codes), book) for codes, book in CALLS] == [(list(CODES), "")] * 2 + [
    ([CODES[0]], CODES[0])
] * 13, CALLS
assert [call.args for call in money.call_args_list] == [([CODES[0]],)] * 2
assert TIMES == [33, 34, 35], TIMES
