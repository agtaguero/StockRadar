"""Offline teaching and a full anonymous table on a completed synthetic experiment."""

from contextlib import ExitStack
from math import fsum
from unittest.mock import patch

from radar.ai import audit as audit50
from radar.ai import transport as transport29
from radar.market import data_center as center17
from radar.market import quotes as feeds
from radar.research import screen_inputs
from tests.support.desktop_kit import Core, run
from tests.unit.test_picklesson50 import event
from tests.unit.test_repeat50 import simulate


def prepare(path):
    c = Core(path)
    try:
        c.switch("live")
        c.db.configure({"auto": False, "dailyBackup": False})
        db = c.db.connection
        center17.write(db, "review50", dict(enabled=False, network=False))
        audit50.setup(db)
        s = simulate()
        choices = event(s, "compare")
        packet = event(s, "decision")["request"]
        other = next(r for r in choices["rows"] if not r["buy"])
        for i in range(2, screen_inputs.MAX_RESEARCH):
            name, code, price = f"练习股{i}", str(600100 + i), 42 + i
            close = price + 2
            row = dict(
                packet["rows"][0],
                name=name,
                code=code,
                price=price,
                pct=i / 10,
                roe=i * 0.25,
                turnoverPct=i / 5,
                pct5=-i / 10,
                volRatio=1.23,
                liveMainWan=400 - i * 8,
            )
            packet["rows"].append(row)
            choices["rows"].append(
                dict(
                    other,
                    name=name,
                    code=code,
                    start=price,
                    close=close,
                    rate=round(100 * (close / price - 1), 6),
                )
            )
            s["daily"][0]["closes"].append(code)
        group = choices["choice"]["other"]
        rates = [r["rate"] for r in choices["rows"] if not r["buy"]]
        group.update(
            count=len(rates), total=len(rates), up=len(rates), rate=round(fsum(rates) / len(rates), 4)
        )
        choices["choice"]["difference"] = round(choices["choice"]["buy"]["rate"] - group["rate"], 4)
        s["daily"][0]["choice"] = choices["choice"]
        audit50.save(db, s)
        c.switch("demo")
    finally:
        c.db.close()


with ExitStack() as stack:
    network = stack.enter_context(patch.object(feeds, "get_text", side_effect=AssertionError("network")))
    chat = stack.enter_context(patch.object(transport29, "chat", side_effect=AssertionError("cloud")))
    run(
        "picklesson50",
        r"""
await open('cloud50');
enter('capital','102400');
const memo='中国 · 等收盘确认 <b id="example-pick">看看</b>';
const grid=()=>q('#pickGrid50 .sr-table'),boxes=()=>all('[data-pick-index]');
const practice=()=>q('.c50-practice');
await act('lessonStart','example');
check(boxes().length===2&&visible().includes('虚构')&&!/教学甲|教学乙|600001|2026-03/.test(visible()),'anonymous');
check(q('[data-do=lessonReveal]').disabled,'explicit skip');
field('#memoPick50',memo);
await click('[data-pick-sort=price]');await click('[data-pick-sort=price]');
boxes()[0].click();
check(q('[data-do=lessonSkip]').disabled,'cannot conflate a skip with selections');
await shot('blind');
await act('lessonReveal');
check(visible().includes('共同选中')&&visible().includes('教学甲')&&visible().includes('示例数据')&&!q('main').innerHTML.includes('模拟行情'),'disclose teaching identity');
check(visible().includes(memo)&&!q('#example-pick')&&!visible().includes('600001'),'notes as text only');
check(visible().includes('现价（元） 10.2')&&visible().includes('较昨收（%） 2'),'original basis');
check(visible().includes('可比较 1 / 1 日')&&visible().includes('0.00 个百分点'),'same first pick');
await shot('compare');
for(let i=2;i<=5;i++){
  await act('lessonNext');
  check(visible().includes('第 '+i+' / 5 题')&&!q('#memoPick50').value&&!visible().includes(memo),'separate days');
  await act('lessonSkip');
  if(i===3)check(visible().includes('空仓可能错过下午反弹'),'explain abstention');
  check(visible().includes('未选')&&visible().includes('不可比')&&visible().includes('可比较 1 / '+i+' 日'),'skipped not 0');
}
q('.p50-scores details').open=true;q('.p50-scores').scrollIntoView({block:'center'});
check(q('.p50-scores').innerText.includes(memo)&&!q('[data-do=lessonNext]'),'review until exit');
await shot('complete');
await act('lessonDone');
check(!practice()&&q('[name=capital]').value==='102400','return draft');
await act('example');await act('lessonStart');
field('#memoPick50',memo);await act('lessonDone');
check(visible().includes('五日示例周报')&&!visible().includes(memo),'nested return');
await act('leaveExample');
await click('main [data-a=switchDesk50]');
await until(()=>RadarUI.live()&&!q('#shell').inert);await ready('cloud50');
const state=()=>RadarUI.call('cloud50'),prior=await state();
check(prior.session.status==='finished'&&prior.session.daily.length===5,'isolated archive');
await act('lessonStart','archive');
check(boxes().length===72&&!/600171|练习股|教学甲|2026-03|模型意向/.test(visible()),'large blind grid');
check(grid().scrollHeight>grid().clientHeight,'local scroll');
field('#memoPick50',memo);
q('#memoPick50').dispatchEvent(new KeyboardEvent('keydown',{key:'F1',bubbles:true}));
await until(()=>q('.help41 article h2')?.innerText.includes('如何评价五日'));
await click('.help41 .guide-tools [data-a=close]');
RadarUI.Studio.pages.cloud50.receive({reviewNote50:'updated'});
await delay(230);
await click('[data-pick-sort=price]');
check(grid().querySelector('tbody tr').innerText.includes('113.00'),'descending');
grid().scrollTop=500;
const ordered=boxes().map(b=>b.dataset.pickIndex).join(',');
for(const b of boxes().slice(13,18))b.click();
check(boxes().filter(b=>b.checked).length===5&&boxes().filter(b=>b.disabled).length===67,'cap');
await click('[data-pick-tab="趋势估值"]');
check(grid().scrollTop===500&&grid().innerText.includes('1.23'),'scroll and trend');
check(boxes().map(b=>b.dataset.pickIndex).join(',')===ordered&&grid().querySelector('[aria-sort=descending]')?.innerText.includes('价格'),'same order across tabs');
await shot('large');
await click('[data-pick-tab="资金财务"]');
check(boxes().map(b=>b.dataset.pickIndex).join(',')===ordered&&visible().includes('沿用价格'),'hidden sort');
await click('[data-pick-sort=liveMainWan]');
check(grid().innerText.includes('盘中主力')&&q('#memoPick50').value===memo,'no input loss');
await click('#onlyPick50');
check(boxes().length===5&&boxes().every(b=>b.checked),'filter');
boxes()[1].click();
check(boxes().length===4&&q('#countPick50').innerText.includes('4 / 5'),'unpick');
await shot('capital');
while(q('#onlyPick50').checked)boxes()[0].click();
check(boxes().length===72&&q('#onlyPick50').disabled,'return to all');
await click('[data-pick-tab="当日量价"]');
await click('[data-pick-sort=price]');boxes()[0].click();
await act('lessonReveal');
check(visible().includes('600171')&&visible().includes('练习股71')&&visible().includes('模型买入意向'),'sorted number linked');
check(q('.p50-result tbody tr:first-child').innerText.includes('练习股71'),'selected first');
check(visible().includes(memo)&&!q('#example-pick')&&visible().includes('确认收盘'),'reveal');
await shot('evidence');
await act('lessonNext');field('#memoPick50',memo);
RadarUI.Studio.pages.cloud50.receive({cloudReset50:true});
await until(()=>!practice()&&q('[data-do=lessonStart]')&&!q('#cloud50View[aria-busy]'));
await act('lessonStart');
check(!q('#memoPick50').value&&visible().includes('第 1 / 5 题'),'cleared on lock');
field('#memoPick50',memo);
await open('ideas50');await open('cloud50');
check(!practice()&&!visible().includes(memo),'cleared on leave');
const after=await state();
check(!after.active&&!after.authorized&&after.history.total===1&&
 JSON.stringify(after.session)===JSON.stringify(prior.session),'no ledger writes or permissions');
""",
        prepare=prepare,
        configure=lambda win: win.updater.timer.stop(),
    )
    network.assert_not_called()
    chat.assert_not_called()
