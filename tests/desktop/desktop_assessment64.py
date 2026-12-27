"""Exercise the actual background check, reload, cost editing, day ledger and cancellation."""

from unittest.mock import patch

from radar.ai import transport as transport29
from radar.market import quotes as feeds
from radar.research import price_tape as tape64
from radar.research import study_inputs as history64
from tests.support.desktop_kit import offline_libraries, run
from tests.unit.test_comparison64 import one_day

read = history64.load
attempts = []


def load(path, mode, cfg, x, token, post):
    attempts.append(x["basis"])
    if len(attempts) == 2:
        post("等候停止")
        if not token.wait(10):
            raise AssertionError("cancel not received")
        raise InterruptedError
    if len(attempts) == 4:
        fixture = one_day()
        fixture.benchmark.state[1] = tape64.MISSING
        return fixture
    return read(path, mode, cfg, x, token, post)


with (
    patch.object(history64, "load", side_effect=load),
    patch.object(feeds, "get_text", side_effect=AssertionError("no network")) as quotes,
    patch.object(transport29, "chat", side_effect=AssertionError("no model")) as model,
):
    run(
        "assessment64",
        r"""
await until(()=>RadarUI.state().workBadge50?.close?.n,'demo close');
await open('ideas50');
const show=async()=>{await act('open64','short');await until(()=>q('.audit64'),'inspection')};
check(q('[data-do=open64]'),'inspect the recommendation next to its list');
await show();
check(q('form[data-submit=start64]')&&!q('.results64'),'nothing runs by default');
await until(()=>document.activeElement===q('.audit64 h2'),'announce the scorecard title');
check(!visible().includes('胜率')&&visible().includes('示例数据'),'illustrative only');
await click('.costs64 summary');
enter('commissionBps','3.2');
enter('days','100');
await submit('start64');
await until(()=>q('.results64')&&!q('[data-do=stop64]'),'completed');
check(q('.results64').innerText.includes('3.2')&&q('.results64').innerText.includes('合格'),'exact costs and peer group');
check(!q('.options64').open&&q('.results64').getBoundingClientRect().top<330,'result before parameters');
check(q('.results64').innerText.includes('历史表现'),'keep caution visible');
// A winning comparison can still lose money. Render a copy of the completed
// report through the real view without altering the saved library or verdicts.
const sample=await RadarUI.call('audit64');
const preview=(overrides)=>{
  const test64=structuredClone(sample),r=test64.reports.replay;
  Object.assign(r.groups.short[0],overrides);
  const host=document.createElement('div');
  host.innerHTML=RadarUI.Assessment64.view({test64,panel64:{mode:'replay',h:1,draft:test64.defaults}});
  return host.querySelector('.results64');
};
const down=preview({verdict:'历史上领先',net:-.0012,peer:-.1112,excess:.11,low:.0002,high:.15});
check(down.querySelector('.reading64')?.textContent.includes('亏损 0.0012%'),'negative return despite relative lead');
check(down.textContent.includes('高 0.11 个百分点')&&!down.textContent.includes('-0.00%'),'precise sign and explicit units');
check(down.textContent.includes('0.0002'),'confidence bound does not round to zero');
const up=preview({verdict:'历史上落后',net:1.12,peer:1.27,excess:-.15});
check(up.querySelector('.reading64')?.textContent.includes('盈利 1.12%')&&up.textContent.includes('低 0.15 个百分点'),'profitable laggard');
const tiny=preview({net:-.00000004,peer:0,excess:-.00000004});
check(tiny.querySelector('.reading64')?.textContent.includes('亏损不足 0.0001%'),'sub-precision loss');
const flat=preview({net:0,peer:0,excess:0});
check(flat.querySelector('.reading64')?.textContent.includes('持平'),'exact zero');
const cash=preview({filled:0,net:0,verdict:'证据不足'});
check(cash.querySelector('.reading64')?.textContent.includes('未买入'),'cash is not a trading result');
const empty=preview({n:0,filled:0,net:null,peer:null,excess:null,verdict:'证据不足'});
check(!empty.querySelector('.reading64'),'no invented comparison');
await shot('summary');
await act('term64','30');
check(q('.limits64')?.innerText.includes('621')&&visible().includes('20 段'),'thirty-day range is too short');
await until(()=>document.activeElement===q('[data-do=term64][aria-pressed=true]'),'focus follows holding period');
await click('.options64 summary');
await click('.costs64 summary');
enter('days','121');
enter('minCommission','4');
await act('term64','3');
check(q('.options64').open&&q('.costs64').open&&q('[name=days]').value==='121'&&q('[name=minCommission]').value==='4','keep edited, unsubmitted parameters');
const key=key=>document.body.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
key('F1');await until(()=>q('.help41'));
check(q('.help41 article h2').innerText.includes('怎样读推荐成绩单')&&q('.help41').innerText.includes('少亏'),'scorecard help');
key('Escape');
check(!q('.help41')&&q('[name=days]').value==='121'&&q('[data-do=term64][aria-pressed=true]').dataset.value==='3','help keeps draft and period');
await click('.options64 summary');
await act('days64','0');
await until(()=>q('.ledger64'),'day comparison');
check(q('.ledger64 details summary'),'single-day orders');
const sold=all('.ledger64 details').find(el=>el.querySelector('tbody'));
check(sold,'a completed order');sold.querySelector('summary').click();sold.scrollIntoView({block:'center'});
check(sold.innerText.includes('净盈亏'),'trade details');
await shot('day');
await act('return64');
await until(()=>q('[data-do=open64][data-value=short]')?.innerText.includes('3 日'),'badge after finish');
await until(()=>document.activeElement===q('[data-do=open64][data-value=short]'),'back to original short badge');
key('F1');await until(()=>q('.help41'));
check(q('.help41 article h2').innerText.includes('每日推荐与不同持有周期'),'list still has its own help');
key('Escape');
const labels=()=>q('[data-do=open64][data-value=short]').innerText;
const verdict=labels();
const spoken=q('[data-do=open64][data-value=short]').getAttribute('aria-label');
check(spoken.includes('示例检验')&&spoken.includes('短线')&&spoken.includes('证据不足')&&spoken.includes('天'),'announced source, horizon and evidence');
check(all('.ideas65 .w50-pick').length===15,'all horizons with results');
for(const el of all('.ideas65 .w50-pick,.score64')){
  check(el.getBoundingClientRect().bottom<=q('main').getBoundingClientRect().bottom+1,'all outcomes and lists on first screen');
  check(el.scrollWidth<=el.clientWidth+1,'no horizontal clipping');
}
await shot('badges');
await act('open64','long');
check(q('[data-do=source64][data-value=published]').classList.contains('on'),'long requires published lists');
await act('source64','replay');
await until(()=>document.activeElement===q('[data-do=source64][data-value=replay]'),'keyboard on active source');
await act('term64','10');
await act('return64');
await until(()=>document.activeElement===q('[data-do=open64][data-value=long]'),'changed source and term still return to long');
check(labels()===verdict,'empty long report does not conceal short verdicts');
await open('review50');await open('ideas50');
await show();
check(q('.results64')&&q('[name=commissionBps]').value==='3.2','read complete result and chosen fees again');
check(q('[name=days]').value==='100','no unsubmitted parameters in the report');
const before=await RadarUI.call('audit64');
await click('.options64 summary');
await submit('start64');
await until(()=>q('[data-do=stop64]'),'stop button');
await act('stop64');
await until(()=>!q('[data-do=stop64]')&&visible().includes('保留上次完整结果'),'cancelled');
check(before.reports.replay.id===(await RadarUI.call('audit64')).reports.replay.id,'cancellation did not replace study');
await act('return64');
await click('[data-a=mode]');await click('[data-a=switch][data-v=live]');
await until(()=>RadarUI.live()&&!q('#shell').inert);
await open('ideas50');
await show();
check(!q('.results64'),'separate market database');
await act('source64','published');
await submit('start64');
await until(()=>q('.results64')&&!q('[data-do=stop64]'),'empty real lists');
check(visible().includes('长线')&&visible().includes('证据不足'),'never simulate real long-term lists');
check(visible().includes('未找到')&&visible().includes('次日开盘前'),'missing lists have a specific explanation');
await act('term64','250');
check(visible().includes('5,021')&&visible().includes('1,200')&&visible().includes('仅供跟踪'),'long cannot meet the inference threshold');
await act('term64','120');
check(visible().includes('2,421')&&visible().includes('仅供跟踪'),'120 days is also descriptive');
check(!visible().includes('无未配对日期'),'no duplicate empty counts');
await shot('empty');
await click('.options64 summary');
await submit('start64');
await until(()=>!q('[data-do=stop64]')&&visible().includes('本机检验完成'),'new report');
await act('term64','1');
check(visible().includes('缺少沪深 300')&&visible().includes('开盘价'),'explain a missing index');
await act('term64','3');
check(visible().includes('还没到期')&&!visible().includes('缺少沪深 300'),'a pending trade is not a gap');
""",
        prepare=offline_libraries,
        timeout=80000,
    )
    quotes.assert_not_called()
    model.assert_not_called()
    assert attempts == ["auto", "auto", "published", "published"]
