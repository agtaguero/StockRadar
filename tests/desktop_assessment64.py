"""Exercise the actual background check, reload, cost editing, day ledger and cancellation."""

from unittest.mock import patch

from desktop_kit import offline_libraries, run

from radar import feeds, history64, transport29

read = history64.load
attempts = []


def load(path, mode, cfg, x, token, post):
    attempts.append(x["basis"])
    if len(attempts) == 2:
        post("等候停止")
        if not token.wait(10):
            raise AssertionError("cancel not received")
        raise InterruptedError
    return read(path, mode, cfg, x, token, post)


with (
    patch.object(history64, "load", side_effect=load),
    patch.object(feeds, "_get", side_effect=AssertionError("no network")) as quotes,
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
check(!visible().includes('胜率')&&visible().includes('示例数据'),'illustrative only');
await click('.costs64 summary');
enter('commissionBps','3.2');
enter('days','100');
await submit('start64');
await until(()=>q('.results64')&&!q('[data-do=stop64]'),'completed');
check(q('.results64').innerText.includes('3.2')&&q('.results64').innerText.includes('合格'),'exact costs and peer group');
await shot('summary');
await act('term64','3');
await act('days64','0');
await until(()=>q('.ledger64'),'day comparison');
check(q('.ledger64 details summary'),'single-day orders');
const sold=all('.ledger64 details').find(el=>el.querySelector('tbody'));
check(sold,'a completed order');sold.querySelector('summary').click();sold.scrollIntoView({block:'center'});
check(sold.innerText.includes('净盈亏'),'trade details');
await shot('day');
await act('return64');
await until(()=>q('[data-do=open64][data-value=short]')?.innerText.includes('3 日'),'badge after finish');
const labels=()=>q('[data-do=open64][data-value=short]').innerText;
const verdict=labels();
check(all('.ideas65 .w50-pick').length===15,'all horizons with results');
for(const el of all('.ideas65 .w50-pick,.score64')){
  check(el.getBoundingClientRect().bottom<=q('main').getBoundingClientRect().bottom+1,'all outcomes and lists on first screen');
  check(el.scrollWidth<=el.clientWidth+1,'no horizontal clipping');
}
await shot('badges');
await act('open64','long');
check(q('[data-do=source64][data-value=published]').classList.contains('on'),'long requires published lists');
await act('return64');
check(labels()===verdict,'empty long report does not conceal short verdicts');
await open('review50');await open('ideas50');
await show();
check(q('.results64')&&q('[name=commissionBps]').value==='3.2','read complete result and chosen fees again');
const before=await RadarUI.call('audit64');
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
await shot('empty');
""",
        prepare=offline_libraries,
        timeout=80000,
    )
    quotes.assert_not_called()
    model.assert_not_called()
    assert len(attempts) == 3
