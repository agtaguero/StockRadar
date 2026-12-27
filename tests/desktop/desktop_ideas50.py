"""Keep the marked prices separate from the ordered recommendation list and exercise a frozen edition."""

from contextlib import ExitStack
from datetime import datetime
from threading import Event
from unittest.mock import patch

from radar.app import core, market_desk, web_bridge
from radar.base import timing
from radar.market import data_center
from radar.market import quotes as feeds
from radar.research import close_review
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
        data_center.write(db, "review50", dict(enabled=False, network=False))
        for day in (DAYS[59], "2026-12-09", "2026-12-11"):
            t = datetime.fromisoformat(day + " 15:05:00")
            prices = [
                quote(code, 10, t, name=name, low=9.77, high=10.01, open=9.83, prev=9.8)
                for code, name in ((S, "合成甲"), (P, "合成乙"))
            ]
            single = day == "2026-12-09"
            if single:
                prices = [dict(prices[0], name="超长模拟证券股份有限公司")]
            report, quotes, _ = close_review.calculate(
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
            close_review.record(db, report, quotes)
            if single:
                close_review.record(db, dict(report, online=True), quotes)
        for code in (S, P):
            c.save_bars(code, raw(code))
    finally:
        c.db.close()


def configure(win):
    win.updater.timer.stop()
    d = win.bridge.plus.desks[market_desk]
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
// A new date must not show the previous publication while waiting. A late
// response must not republish the old list or overwrite the current badge.
const readReport=RadarUI.call;
const dayInput=()=>q('main [name=day50]');
for(const pageKey of ['review50','ideas50']){
  await open(pageKey);
  const day='2026-12-09',current=dayInput().value;
  check(current==='2026-12-11','initial '+pageKey);
  let release,started=false,finished=false;
  const gate=new Promise(res=>{release=res;});
  RadarUI.call=async(op,args)=>{
    const result=await readReport(op,args);
    if(op==='review50'&&args?.day===day){
      started=true;
      await gate;
      result.badge={...result.badge,lateReport:true};
      finished=true;
    }
    return result;
  };
  try{
    RadarUI.navigate(pageKey,{day});
    await until(()=>started,'waiting for '+pageKey);
    check(!dayInput()&&!q('.w50-pick')&&visible().includes('正在读取'),'stale publication during load '+pageKey);
    RadarUI.render();
    check(q('main [aria-busy=true] .sr-body[inert]')&&!dayInput(),'lost pending after redraw '+pageKey);
    await open(pageKey,{day:current});
    check(dayInput().value===current,'latest '+pageKey);
    release();await until(()=>finished,'late response '+pageKey);
    RadarUI.render();
    check(dayInput().value===current&&!RadarUI.state().workBadge50.lateReport,'old result took over '+pageKey);
  }finally{release();RadarUI.call=readReport;}
  let failed=false;
  RadarUI.call=(op,args)=>{
    if(op==='review50'&&!failed){failed=true;return Promise.reject(Error('暂时读不到本期'));}
    return readReport(op,args);
  };
  try{
    RadarUI.navigate(pageKey,{day});
    await until(()=>q('main [data-do=retry]')||q('main .sr-alert')?.innerText.includes('暂时读不到本期'),'read failed');
    check(!dayInput()&&q('main [data-do=retry]'),'wrong edition after failure '+pageKey);
    RadarUI.render();
    check(q('main [data-do=retry]')&&visible().includes('暂时读不到本期'),'lost retry after redraw '+pageKey);
    await act('retry');await ready(pageKey);
    check(dayInput().value===day,'retry changed date '+pageKey);
    // A failed dropdown selection must keep the labels consistent with the visible report.
    const edition=()=>q('main [name=version50]').value;
    check(edition()==='2','two recorded editions '+pageKey);
    for(const [name,value] of [['day50',current],['version50','1']]){
      failed=false;
      enter(name,value);
      await until(()=>q('main .sr-alert')?.innerText.includes('暂时读不到本期'),'picker failed '+name);
      check(dayInput().value===day&&edition()==='2','failed picker changed labels '+name+' '+pageKey);
      await act('dismiss');
    }
    enter('version50','1');await ready(pageKey);
    check(dayInput().value===day&&edition()==='1','change revision '+pageKey);
    enter('day50',current);await ready(pageKey);
    check(dayInput().value===current&&edition()==='1','change day '+pageKey);
  }finally{RadarUI.call=readReport;}
}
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
