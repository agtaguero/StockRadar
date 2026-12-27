"""Keep the marked prices separate from the ordered recommendation list and exercise a frozen edition."""

from contextlib import ExitStack
from datetime import datetime
from threading import Event
from unittest.mock import patch

from radar.app import core, web_bridge
from radar.app import market_desk as work50
from radar.base import timing
from radar.market import data_center as center17
from radar.market import quotes as feeds
from radar.research import close_review as daily50
from tests.support.desktop_kit import Core, run
from tests.unit.test_daily50 import P, S, quote, snapshot
from tests.unit.test_practice50 import DAYS, raw

NOW = datetime(2026, 12, 14, 10, 12, 20)
read = []
calls = []


def prepare(path):
    c = Core(path)
    try:
        c.switch("live")
        c.db.configure({"auto": False, "dailyBackup": False})
        db = c.db.connection
        center17.write(db, "review50", dict(enabled=False, network=False))
        for day in (DAYS[59], "2026-12-09", "2026-12-11"):
            t = datetime.fromisoformat(day + " 15:05:00")
            prices = [
                quote(code, 10, t, name=name, low=9.77, high=10.01, open=9.83, prev=9.8)
                for code, name in ((S, "合成甲"), (P, "合成乙"))
            ]
            single = day == "2026-12-09"
            if single:
                prices = [dict(prices[0], name="超长模拟证券股份有限公司")]
            report, quotes, _ = daily50.calculate(
                path / "live.sqlite3",
                snapshot(*prices),
                c.config,
                t,
                False,
                False,
                Event(),
                lambda _: None,
            )
            report["created"] = str(t)
            if day == "2026-12-11":
                report["online"] = True
                report["coverage"]["flowGap"] = "http502"
            assert len(report["groups"]["short"]["picks"]) == len(prices)
            daily50.record(db, report, quotes)
        for code in (S, P):
            c.save_bars(code, raw(code))
    finally:
        c.db.close()


def configure(win):
    win.updater.timer.stop()
    d = win.bridge.plus.desks[work50]
    d.prices = {
        S: quote(S, 10.21, NOW, name="合成甲"),
        P: quote(P, 9.91, NOW.replace(second=19), name="合成乙"),
    }
    previous = d.request

    def inspect(op, x):
        if op == "watchQuotes50":
            read.append(tuple(x["codes"]))
        if op == "ideaTape50":
            calls.append(dict(x))
            if len(calls) > 1:
                d.prices[P] = quote(P, 9.90, NOW, name="合成乙")
        return previous(op, x)

    d.request = inspect


with ExitStack() as stack:
    for m in (web_bridge, core, feeds, timing):
        stack.enter_context(patch.object(m, "now", return_value=NOW))
    network = stack.enter_context(patch.object(feeds, "get_text", side_effect=AssertionError("offline")))
    run(
        "ideas50",
        r"""
await open('ideas50');
const active=()=>q('.group65.on')?.closest('[data-kind]');
const rows=()=>all('.ideas65 [data-kind=short] .w50-pick');
await click('[data-more65=data] summary');
check(visible().includes('HTTP 502')&&visible().includes('不能按零计算')&&
      visible().includes('核对资金流向'),'unavailable candidate flows');
await click('[data-more65=data] summary');
rows()[0].click();await until(()=>q('.w50-candidate'));
const latest=()=>q('#ideaTape50')?.innerText||'';
await until(()=>latest().includes('可比 2 / 2'), 'Friday selections on Monday');
check(latest().includes('10.21')&&latest().includes('10:12:20'),'price and timestamp');
check(q('.w50-candidate .w50-entry strong').innerText==='10.00','original entry price');
check(rows().length===2&&q('.w50-pick').innerText.includes('10.00'),'original two stocks');
check(!q('.w50-picks').innerText.includes('10.21'),'later quotes do not modify publication');
check(q('main button[data-do=go][data-value*=codes]'),'two stocks can compare');
q('#ideaTape50').scrollIntoView();
await shot('intraday');
const offer=()=>q('[data-idea-price]');
const countRules=()=>RadarUI.state().rules.length;
const cancelRule=()=>click('[data-idea-price] [data-a=close]');
const ruleKey='.w50-candidate [data-do=ideaPrice]';
const proposed=async()=>{
  await click(ruleKey);
  await until(offer,'reminder proposal');
  check(offer().scrollWidth<=offer().clientWidth+2,'rule fits');
  return offer().elements;
};
check(visible().includes('2 只达标，入选 2 只')&&q('[data-do=horizon]').innerText.includes('2'),'display exact selected count');
let fields=await proposed();
check(fields.kind.value==='below'&&fields.value.value==='9.89',offer().innerText);
check(offer().innerText.includes('2026-12-11')&&offer().innerText.includes('10:12:19'),'both timestamps');
await shot('level');
field('[data-idea-price] [name=kind]','above');
check(fields.value.value==='9.89'&&offer().innerText.includes('已满足'),'switch directions retains level');
await cancelRule();check(countRules()===0,'no change on cancel');
fields=await proposed();
field('[data-idea-price] [name=value]','9.82');
field('[data-idea-price] [name=cooldown]','15');
await click('[data-idea-price] button[type=submit]');
await until(()=>!offer()&&countRules()===1);
const rule=RadarUI.state().rules[0];
check(rule.value===9.82&&rule.cooldown===15&&rule.kind==='below','edited price and cooldown');
check(RadarUI.here()==='ideas50','keep recommendation after saving');
await proposed();
check(q('[data-idea-price] button[type=submit]').disabled&&offer().innerText.includes('编辑原规则'),'no overwrite');
field('[data-idea-price] [name=kind]','above');
check(!q('[data-idea-price] button[type=submit]').disabled,'other direction possible');
await cancelRule();
check(countRules()===1,'original price reminder retained');
const grade=q('.w50-candidate details');
grade.open=true;
RadarUI.Studio.pages.ideas50.receive({viewportChanged50:true});
await until(()=>latest().includes('9.90'),'independent price refresh');
check(grade.isConnected&&grade.open,'evidence remains open');
await act('horizon','long');check(!q('#ideaTape50'),'no watch list after leaving short');
check(!active().querySelector('.w50-pick')&&q('.w50-rules').open&&!q('main button[data-value*=codes]'),'open criteria on empty group');
await act('horizon','short');await until(()=>latest().includes('10.21'));
enter('day50','2026-12-09');await until(()=>rows().length===1,'single');
check(q('.w50-pick').title.includes('超长模拟证券股份有限公司'),'full name in tooltip');
check(!q('main button[data-do=go][data-value*="profile50"][data-value*=codes]'),'no compare with single stock');
q('.w50-picks').scrollIntoView({block:'center'});await shot('single');
enter('day50','2025-12-10');await until(()=>latest().includes('用本组练习'),'link after five sessions');
check(!latest().includes('10.21'),'no price from unrelated session');
await shot('older');
rows()[0].click();await until(()=>q('.w50-candidate'));
fields=await proposed();
check(fields.value.value===''&&offer().innerText.includes('自行填写'),'no preset from old edition');
await cancelRule();
const oldCard=q('.w50-candidate details');
oldCard.open=true;q('.w50-candidate').scrollIntoView();
const previousY=q('#main').scrollTop;
await click('.w50-candidate .w50-name');await ready('profile50');
await click('.w50-back');await ready('ideas50');
check(q('[name=day50]').value==='2025-12-10'&&q('.w50-candidate details')?.open,'same dated recommendation');
check(Math.abs(previousY-q('#main').scrollTop)<3,'back to candidate '+previousY+' / '+q('#main').scrollTop);
await click('#ideaTape50 [data-do=go]');await until(()=>q('#rpSetup .rp-origin50'),'prefill exercise');
check(q('#rpDays').value==='5'&&q('#rpSetup [name=start]').value==='2025-12-11','next trading day');
check(q('.rp-origin50').innerText.includes('600519')&&q('.rp-origin50').innerText.includes('000001'),'both stocks');
await shot('exercise');
await click('#rpSetup [type=submit]');await until(()=>q('#rpAdvance50'),'open frozen basket');
check(!/600519|000001|20\d\d-\d\d-\d\d/.test(q('#replay23View').innerText),'hide original');
await click('#rpAdvance50');await click('[data-rp23=finish]');await click('[data-rp23=confirm]');
await until(()=>q('[data-rp23=origin]'));
await shot('revealed');
await click('[data-rp23=origin]');
// The cached list may already show the link while its parent is still inert.
await ready('ideas50');
await until(()=>latest().includes('用本组练习'),'full circle');
check(!q('#ideaTape50 [data-do=go]').closest('[inert]'),'current edition is interactive');
check(q('[name=day50]').value==='2025-12-10'&&q('[name=version50]').value==='1','correct original');
await click('#ideaTape50 [data-do=go]');await until(()=>q('#rpSetup .rp-origin50'));
await click('[data-rp23=detachCue]');
check(q('#rpSetup [name=pick1]')&&!q('.rp-origin50'),'detached in editable form');
""",
        prepare=prepare,
        configure=configure,
    )
    assert read and set(read[0]) == {P, S} and read[-1] == (), read
    network.assert_not_called()
