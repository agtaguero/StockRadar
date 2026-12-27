"""Use the actual quote worker and a local, instrumented feed on the personal lists."""

import json
from contextlib import ExitStack
from datetime import timedelta
from unittest.mock import patch

from radar.app import core, web_bridge
from radar.app import market_desk as work50
from radar.base import timing
from radar.market import data_center as center17
from radar.market import quotes as feeds
from tests.support.desktop_kit import Core, run
from tests.unit.test_daily50 import D, quote

CODES = [str(600000 + n) for n in range(1, 71)]
BLACK = CODES[1]
MISSING = CODES[-1]
clock = [D.replace(hour=10, minute=5)]
arrivals = []
launches = []


def prepare(folder):
    (folder / "mode").write_text("live")
    c = Core(folder)
    try:
        c.db.configure(dict(auto=False, dailyBackup=False))
        center17.write(c.db.connection, "review50", dict(enabled=False, network=False))
        c.db.save_quotes([quote(code, 10, clock[0], name="合成" + code) for code in CODES[:-1]])
        for code in CODES:
            c.db.watch(code, "黑名单" if code == BLACK else "自选", "不可发送的备注")
        for code in [CODES[0], BLACK, CODES[2], MISSING]:
            c.db.position(code, 9.332, 100)
    finally:
        c.db.close()


def fetch(codes, *, book, cancel):
    assert not book and not cancel.is_set()
    assert 0 < len(codes) <= 30
    assert not {BLACK, MISSING}.intersection(codes)
    arrivals.append(list(codes))
    return [quote(c, 10 + len(arrivals) / 100, clock[0], name="合成" + c) for c in codes]


def configure(win):
    win.updater.timer.stop()
    desk = win.bridge.plus.desks[work50]
    dispatch = desk.request

    def track(op, x):
        if op != "watchQuotes50":
            return dispatch(op, x)
        assert "不可发送" not in json.dumps(x, ensure_ascii=False)
        if x["codes"]:
            clock[0] += timedelta(seconds=11)
            launches.append((x["personal"], list(x["codes"])))
        answer = dispatch(op, x)
        win.view.page().runJavaScript(
            "(window.tracked50??=[]).push(" + json.dumps([x.get("personal"), x["codes"]]) + ")"
        )
        return answer

    desk.request = track


with ExitStack() as stack:
    for module in (web_bridge, core, feeds, timing):
        stack.enter_context(patch.object(module, "now", side_effect=lambda: clock[0]))
    stack.enter_context(patch.object(feeds, "get_text", side_effect=AssertionError("network")))
    stack.enter_context(patch.object(feeds, "fetch_quotes", side_effect=fetch))
    run(
        "listprices50",
        r"""
const history=()=>window.tracked50||[];
const changes=()=>history().filter(x=>x[1].length);
const latest=()=>changes().at(-1);
const stopped=()=>history().at(-1)?.[1].length===0;
const label=()=>q('main .personal-rate50')?.innerText;
const price=c=>RadarUI.state().personal50.quotes[c]?.price;
const settings=async v=>{
 await click('.personal-rate50');
 await click('#overlay [data-v="'+v+'"]');
 await until(()=>!q('.w50-options[aria-busy]'));
 await click('#overlay [data-a=close]');
};
const idle=async(n)=>{
 await delay(680);
 check(changes().length===n,'unexpected symbol request '+JSON.stringify(history()));
};
const next=async(n,c)=>{
 await until(()=>changes().length>=n&&price(c)===(1000+n)/100,'price update '+n);
 check(changes().length===n&&latest()[1].includes(c),'expected tracked security '+c);
};
RadarUI.navigate('star');await until(()=>label()?.includes('已关'));
await settings('auto.yes');await until(()=>label()?.includes('跟随'));
await idle(0);
await settings('rate.5');
await next(1,'600001');
check(latest()[0]==='star'&&latest()[1].length===29&&!latest()[1].includes('600002'),'first page and blacklist');
check(label().includes('5 秒')&&q('#personalRows50').innerText.includes('10.01'),'quote and update');
const firstRow=()=>all('.personal-filters50 .primary, .personal-filters50 label').map(t=>t.getBoundingClientRect().top);
check(Math.abs(firstRow()[1]-firstRow()[0])<5,'single toolbar');
check(!q('#footer').innerText.includes('更新失败'),'no extra refresh on startup');
await shot('watch');
const input=q('#termPersonal50'),edit=v=>field('#termPersonal50',v);
input.focus();
input.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}));
edit('拼音未提交');
RadarUI.render();
await idle(1);
check(all('#personalRows50 tbody tr').length===30&&input===document.activeElement,'background update during composition');
check(stopped(),'stop during input method composition');
input.value='合成600063';
input.dispatchEvent(new CompositionEvent('compositionend',{data:'合成600063',bubbles:true}));
await next(2,'600063');
check(input===document.activeElement&&latest()[1].length===1,'input, focus and filtered codes');
edit('600002');await idle(2);
edit('600070');await idle(2);
edit('没有匹配');await idle(2);
check(stopped(),'empty pages detach');
edit('');
for(let i=0;i<2;i++)q('main [data-personal50="1"]').click();
await next(3,'600061');
check(latest()[1].length===9&&latest()[1].at(-1)==='600069','only final page, first quote still missing');
await settings('rate.10');check(label().includes('10 秒'),'interval change');
RadarUI.navigate('wallet');await next(4,'600001');
check(latest()[0]==='wallet'&&latest()[1].join()==='600001,600003','position and watch scopes are separate');
check(q('#personalRows50').innerText.includes('3,008.00'),'position valuation and unchanged excluded price');
await shot('wallet');
await settings('rate.0');await until(stopped);await idle(4);
await settings('rate.5');await next(5,'600001');
await settings('auto.no');await until(stopped);await idle(5);
check(label().includes('已关'),'ordinary price switch');
await settings('auto.yes');await next(6,'600001');
RadarUI.navigate('home');await until(stopped);await idle(6);
RadarUI.navigate('star');edit('600005');RadarUI.navigate('home');await idle(6);
RadarUI.navigate('wallet');await next(7,'600001');
await click('#tools [data-a=mode]');await click('[data-a=switch][data-v=demo]');
await until(()=>!RadarUI.live()&&!q('#shell').inert);
RadarUI.navigate('star');await idle(7);
check(!label(),'no personal fast quote option in demo');
""",
        prepare=prepare,
        configure=configure,
        timeout=120000,
    )
assert len(launches) == 7
assert arrivals == [codes for _, codes in launches]
