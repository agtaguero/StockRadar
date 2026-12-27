"""Exercise the real desktop, timer, workers and web bridge using a virtual market clock."""

import json
import os
from contextlib import ExitStack
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from radar.ai import audit as audit50
from radar.ai import decision_protocol
from radar.ai import market_inputs as scout50
from radar.ai import session_controller as cloud50
from radar.ai import transport as transport29
from radar.app import core, web_bridge, workspace_jobs
from radar.app import market_desk as work50
from radar.base import timing
from radar.market import inputs as research50
from radar.market import listings as listings50
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from tests.support.desktop_kit import QTimer, offline_libraries, run
from tests.unit.test_cloud50 import LAST, SECRET, SYMBOLS, at, decision, directory, frame, quote
from tests.unit.test_daily50 import flow

STAGED = os.getenv("SR_TEST_STAGE50") == "1"
clock = at(hms="09:31:00")
calls = []


def listed():
    return dict(
        directory(clock),
        source=listings50.SOURCE,
        profiles={c: dict(industry="制造业", listed="2010-02-02") for c in SYMBOLS},
    )


def quotes(codes, **kwargs):
    price = 10.5 if clock.day > 14 else 10.3 if clock.hour == 10 else 10
    return [quote(clock, c, price, prev=10.5 if clock.day > 15 else 10) for c in codes]


def chat(address, key, payload, cancel):
    assert key == SECRET and "api.openai.com" in address
    assert SECRET not in json.dumps(payload)
    assert payload["model"] == "gpt-6-luna"
    assert payload["response_format"]["json_schema"]["strict"]
    system, user = payload["messages"]
    request = json.loads(user["content"])
    assert payload["reasoning_effort"] == ("none" if "part" in request else "low")
    assert payload["max_completion_tokens"] == (2048 if request.get("sample") else 4096)
    calls.append(request)
    if system["content"] == decision_protocol.SCOUT:
        rows = request["rows"]
        picks = (
            [dict(code=LAST, why="成交活跃且报价可核实", basis=["price", "amountYi", "industryGap"])]
            if LAST in {r[0] for r in rows}
            else []
        )
        if request.get("sample"):
            symbol = rows[-1][0]
            picks = [dict(code=symbol, why="观察价格与成交活跃度", basis=["price", "amountYi"])]
        answer = dict(view="核对日内振幅、流动性与估值", picks=picks)
    elif request.get("sample"):
        answer = decision(request["rows"][0]["code"])
    elif request.get("priceTrigger"):
        assert request["priceTrigger"]["matches"][0]["current"] == 10.3
        assert request["entryChecks"][0]["code"] == LAST
        assert request["entryChecks"][0]["anchors"][0]["basis"][0]["value"] == 10
        assert next(r for r in request["rows"] if r["code"] == LAST)["heldPeak"] == 10.3
        answer = decision(orders=[], view="价位确认后观察，不追加仓位")
    elif request["day"] == 1:
        answer = decision(LAST, next=45)
        answer["orders"][0]["basis"].append("sinceScanPct")
    elif request["day"] == 2:
        answer = decision(LAST, "sell", 0)
    else:
        answer = decision(orders=[])
    if "part" not in request:
        assert bool(request.get("rebalance")) == STAGED
        assert ("sellQty" in json.dumps(payload["response_format"])) == STAGED
        if STAGED:
            for order in answer["orders"]:
                order["sellQty"] = 500 if order["side"] == "sell" else 0
            if not request.get("sample") and request["day"] > 1:
                pos = request["positions"][LAST]
                assert pos["sellableQty"] == (1400 if request["day"] == 2 else 900)
                assert "lots" not in pos
    if request.get("priceReview"):
        answer["levels"] = (
            [
                dict(
                    code=LAST,
                    why="观察上涨后的波动",
                    basis=["price", "pct"],
                    price=10.21,
                    direction="above",
                )
            ]
            if request["day"] == 1 and not request.get("priceTrigger")
            else []
        )
    return dict(
        choices=[dict(finish_reason="stop", message=dict(role="assistant", content=json.dumps(answer)))],
        usage=dict(prompt_tokens=1234, completion_tokens=100, total_tokens=1334),
    )


def funding(codes, day, token, post):
    for c in codes:
        post("fund", (c, flow(c, day=day)))
    return True


def counters(codes, token, post):
    for c in codes:
        post(
            "feature",
            (
                c,
                dict(
                    noticeAt=str(clock), notices7=2, caution7=1, earnings7=0, title="不得转发的公告标题"
                ),
            ),
        )


def configure(win):
    win.updater.timer.stop()
    detached_once = False
    closed = False

    def advance(value):
        nonlocal detached_once, closed
        global clock
        if not value or win.quitting or win.bridge.core.mode != "live":
            return
        desk = win.bridge.plus.desks[cloud50]
        if value == "reattach" and not detached_once:
            detached_once = True
            win.bridge.plus.detach(True)
            win.bridge.plus.attach()
            return
        if value == "closeCompare" and not closed:
            daily = win.bridge.plus.desks[work50]
            if set(daily.b.jobs) & workspace_jobs.BULK:
                return
            closed = True
            clock = at("2026-12-18", "15:08:00")
            quotes = {
                c: quote(clock, c, 10.5 if c == LAST else 10.25, high=10.5, low=9.9) for c in SYMBOLS
            }
            daily.frame = dict(frame(clock), quotes=quotes, phase=timing.CLOSED)
            daily.request("refreshClose50", dict(online=False))
            return
        if desk.tasks:
            return
        session = audit50.read(desk.db)
        if not session or session["status"] != "running":
            return
        if value == "price":
            if session["today"].get("advanced"):
                return
            clock = max(clock, at(hms="10:00:00"))
        elif value == "advance":
            if session["book"]["trades"] or session["status"] != "running":
                return
            clock = max(clock, at(hms="09:31:00"))
        else:
            day = session["today"]
            if day["day"] > str(clock.date()):
                clock = datetime.fromisoformat(day["day"] + " 09:31:00")
            elif day["decisions"] and not session["pending"]:
                clock = datetime.fromisoformat(day["day"] + " 15:00:00")
        clock += timedelta(seconds=15)
        if desk.auth:
            desk.auth.limits.starts.clear()  # virtual clock advances 15 seconds per poll
        desk.poll(clock)

    win.cloud_timer = QTimer(win)
    win.cloud_timer.timeout.connect(
        lambda: win.view.page().runJavaScript("window.testClock50||''", advance)
    )
    win.cloud_timer.start(90)


with ExitStack() as stack:
    root = Path(stack.enter_context(TemporaryDirectory()))
    dest = root / "模拟复盘"
    save = stack.enter_context(
        patch.object(web_bridge.QFileDialog, "getSaveFileName", return_value=(str(dest), ""))
    )
    for m in (web_bridge, core, feeds, timing):
        stack.enter_context(patch.object(m, "now", side_effect=lambda: clock))
    for m, name, fn in [
        (feeds, "get_text", AssertionError("unexpected network")),
        (transport29, "chat", chat),
        (feeds, "fetch_quotes", quotes),
        (market50, "discover", lambda *args: listed()),
        (market50, "fetch", lambda *args: dict(frame(clock), source=listings50.SOURCE)),
        (research50, "enrich", lambda *args, **kwargs: {}),
        (scout50, "histories", lambda *args: None),
        (scout50, "notices", counters),
        (scout50.flow50, "previous", funding),
        (scout50.flow50, "_batch", feeds.FeedError("push2.eastmoney.com HTTP 502")),
    ]:
        stack.enter_context(patch.object(m, name, side_effect=fn))
    run(
        "cloud50",
        r"""
const staged=STAGED_TEST;
await open('cloud50');
check(visible().includes('仅预览')&&q('main [type=submit]').disabled,'no demo network');
await shot('intro');
enter('capital','125000');enter('strictCoverage',true);
await click('main [data-a=switchDesk50]');
await until(()=>RadarUI.live()&&!q('#shell').inert);
await ready('cloud50');
check(!q('main [name=strictCoverage]').checked,'demo choices do not cross libraries');
check(q('main [name=capital]').value==='100000','ten thousand x10');
check(q('main [type=submit]').disabled,'no cloud model');
await shot('setup');
await click('[data-do=go][data-value*=model29]');
await until(()=>q('[data-m29=provider][data-id=openai][aria-pressed=true]'),'openai selected');
check(!q('[data-m29=provider][data-id=ollama]')&&!q('#m29-enabled').checked,'separate disabled cloud profile');
q('#m29-model').dispatchEvent(new KeyboardEvent('keydown',{key:'F1',bubbles:true}));
await until(()=>q('.help41 article h2')?.innerText.includes('云端 AI 操盘'),'help for trading profile');
await click('.help41 .guide-tools [data-a=close]');
await click('[data-id=compatible]');
check(!q('#m29-auth option[value=none]'),'no loopback-only keyless choice');
await click('[data-m29=provider][data-id=openai]');
check(q('#m29-model').value==='gpt-6-luna','modern default');
check(q('#m29-check').innerText.includes('OpenAI')&&!q('#m29-check').innerText.includes('Ollama'),'unsaved model card');
check(q('aside button.on').dataset.section==='lab'&&q('#subnav .on').dataset.v==='cloud50','model return location');
await click('[data-suggest29="gpt-6.2-sol"]');
check(q('#m29-model').value==='gpt-6.2-sol'&&!q('#m29-enabled').checked,'suggestion stays disabled');
await click('[data-suggest29="gpt-6-luna"]');
await shot('choose');
field('#m29-key','fixture-session-credential');
await click('[data-m29=save]');
check(q('#m29-dirty').innerText.includes('勾选')&&q('#m29-key').value,'keep private input until enabled');
field('#m29-enabled',true);await click('[data-m29=save]');
await until(()=>q('#m29-status').innerText.includes('已保存'),'model enabled');
const research=await RadarUI.call('model29');
check(research.provider==='ollama'&&!research.hasKey&&!research.enabled,'cloud cannot grant research');
await click('[data-m29=back]');await ready('cloud50');
enter('capital','120000');check(q('#capital50').innerText.includes('120,000'),'preview updates');
await click('main [data-help41]');
await until(()=>q('.help41 article h2')?.innerText.includes('云端 AI 操盘'));
await click('.help41 .guide-tools [data-a=close]');
check(q('main [name=capital]').value==='120000','preserve the plan while reading the guide');
await act('trialAsk');
check(visible().includes('模拟样本甲')&&visible().includes('模拟样本乙')&&visible().includes('1 次模型调用'),'sample preview');
check(!q('main [name=trialFee]').checked&&q('main [type=submit]').disabled,'separate permission');
await shot('trial-preview');await act('trialCancel');
check(q('main [name=capital]').value==='120000','retain settings');
await act('trialAsk');enter('trialFee',true);window.testClock50='reattach';
await until(()=>q('main [name=capital]')&&visible().includes('示例已失效'),'reset after unlock');
window.testClock50='';
check(!q('main [name=trialFee]')&&q('main [name=capital]').value==='120000','reset consent only');
check(!q('[data-do=trialAsk]')&&q('main [type=submit]').disabled,'lock revoked the model');
await click('[data-do=go][data-value*=model29]');
await until(()=>q('#m29-key'),'reconfigure');
check(!q('#m29-enabled').checked&&!q('#m29-key').value&&!q('#m29-key').placeholder.includes('留空保持'),'cleared in memory');
field('#m29-key','fixture-session-credential');
field('#m29-enabled',true);await click('[data-m29=save]');
await until(()=>q('#m29-status').innerText.includes('已保存'),'model re-enabled');
await click('[data-m29=back]');await ready('cloud50');
check(q('main [name=capital]').value==='120000','keep plan across model settings');
check(!q('main [name=rebalance]').checked,'staged orders need opt-in');
if(staged)enter('rebalance',true);
await act('trialAsk');
check(visible().includes('本次也会检查分批调仓格式')===staged,'sample contract');
enter('trialFee',true);await submit('trialConfirm');
await until(()=>visible().includes('示例通过'),'trial validation');
const trial=all('main details').find(d=>d.innerText.includes('查看示例结果'));
trial.open=true;trial.scrollIntoView({block:'center'});
check(trial.innerText.includes('模拟样本甲')&&!trial.querySelector('[data-do=go]'),'no fake quote links');
check(!RadarUI.state().cloudBadge50?.id,'trial never starts an experiment');
await shot('trial-result');
await act('trialAsk');enter('trialFee',true);await act('trialType','scout');
await until(()=>visible().includes('5,300 只虚构股票')&&q('main [name=trialFee]'),'batch preview');
check(!q('main [name=trialFee]').checked&&q('main [type=submit]').disabled,'new permission for batch');
check(q('main .c50-json').textContent.includes('全市场的分批初选'),'scout prompt');
await shot('batch-preview');
await act('batchSize');
await until(()=>document.activeElement?.name==='batch','go to batch settings');
enter('batch','350');await act('trialAsk');await act('trialType','scout');
await until(()=>visible().includes('分成 16 批')&&q('main [name=trialFee]'),'new batch count');
enter('trialFee',true);await submit('trialConfirm');
await until(()=>visible().includes('一轮初选约 21,344 token'),'sample usage projection');
const batchDetail=all('main details').find(d=>d.innerText.includes('查看示例结果'));
batchDetail.open=true;batchDetail.scrollIntoView({block:'center'});
check(batchDetail.innerText.includes('观察价格与成交活跃度')&&!batchDetail.querySelector('[data-do=go]'),'only batch samples');
await shot('batch-result');
check(!RadarUI.state().cloudBadge50?.id,'sample batch does not start experiment');
enter('batch','600');
enter('capital','100000');enter('outputLimit','4096');enter('tokenLimit','1000000');enter('requestGap','15');
check(q('#dates50').innerText.includes('12-14'),'partial start');
check(!q('[name=strictCoverage]').checked,'coverage opt-in');
enter('strictCoverage',true);
check(!q('[name=liveFlow]').checked,'optional public feed off by default');enter('liveFlow',true);
check(!q('[name=priceReview]').checked,'price review off by default');enter('priceReview',true);
enter('full',true);check(q('#dates50').innerText.includes('12-21'),'next full trading day');
await submit('preview');check(visible().includes('今天不调用模型'),'full preview');
check(visible().includes('至少 5,000 只合格股票'),'strict disclosure');
check(visible().includes('已允许提前复查'),'price review disclosure');
check(visible().includes('分批调仓已开启')===staged,'staged order disclosure');
check(visible().includes('资料库解锁')&&visible().includes('实验日期不顺延'),'runtime disclosure');
check(visible().includes('4,096')&&visible().includes('初选 none'),'limits and effort preview');
const cost=q('.c50-cost'),calc=cost.querySelector('output');
cost.parentElement.open=true;cost.scrollIntoView({block:'center'});
check(calc.innerText.includes('0.0028')&&calc.innerText.includes('0.504'),'illustrative USD use');
enter('inRate','');check(calc.innerText.includes('补全'),'no invented zero');
enter('inRate','1');enter('outRate','2');enter('outCount','5000');
check(calc.innerText.includes('不能超过'),'output cap');
enter('outCount','1000');enter('inCount','8000');
check(calc.innerText.includes('0.01')&&calc.innerText.includes('1.80'),'custom scenario');
check(!q('[name=costs]').checked&&q('main [type=submit]').disabled,'no approval by calculation');
check(visible().includes('允许额外查询候选和模拟持仓'),'flow consent');await shot('fee-preview');
await act('cancel');check(q('[name=full]').checked&&q('[name=strictCoverage]').checked,'choices preserved');
check(q('[name=priceReview]').checked,'price draft retained');
check(q('[name=liveFlow]').checked,'flow draft retained');enter('liveFlow',staged);
enter('full',false);await submit('preview');
check(visible().includes('剩余时段'),'partial day disclosure');
check(visible().includes('至少间隔 15 秒'),'minimum request gap');
check(visible().includes('每日停止线')&&visible().includes('结构化输出'),'usage limit and output preview');
check(visible().includes('上次委托结果'),'paper feedback disclosure');
check(q('[name=costs]')&&!q('[name=costs]').checked,'consent not assumed');
check(q('main [type=submit]').disabled,'confirm disabled');
await shot('consent');
await act('cancel');await submit('preview');enter('costs',true);await submit('consent');
check(visible().includes('运行中'),'started');
const thisDay=()=>q('.c50-days .current')?.innerText;
check(thisDay()?.includes('进行中'),'today is running');
await act('pause');check(visible().includes('已暂停'),'paused');
check(thisDay()?.includes('已暂停')&&all('.c50-days>div').filter(el=>el.innerText.includes('待开市')).length===4,'paused today, four later dates');
await act('resume');enter('costs',true);await submit('consent');
check(thisDay()?.includes('进行中'),'today resumed');
window.testClock50='advance';
await until(()=>q('main [data-do=number]')&&visible().includes('模拟甲'),'first fill');
window.testClock50='';
check(q('.c50-runtime')?.innerText.includes('复盘设置'),'connection and lock status');
const checkHelp=async title=>{
  await click('main [data-help41]');
  await until(()=>q('.help41 article h2')?.innerText.includes(title),'manual '+title);
  await click('.help41 [data-a=close]');
};
await shot('running');
if(staged){
  const lots=all('main details').find(d=>d.querySelector('summary')?.innerText.includes('查看剩余买入批次'));
  lots.open=true;lots.scrollIntoView({block:'center'});
  check(lots.innerText.includes('1,400')&&visible().includes('可卖 0 股'),'newly acquired shares');
  await shot('buy-lots');
}
await checkHelp('云端 AI 操盘');
await act('section','review');
await until(()=>q('main [data-path50]')?.ariaValueText,'live curve loads on demand');
check(q('.t50-events')?.innerText.includes('买入'),'live fill');
await checkHelp('如何评价五日盈亏');
await act('section','account');
check(visible().includes('盘中观察价位')&&visible().includes('≥ 10.21 元'),'price review in force');
await act('section','universe');
check(visible().includes('服务商已报用量')&&visible().includes('输入 token'),'token reports');
check(visible().includes('5,210'),'coverage');await shot('universe');await checkHelp('初选范围');
const spread=all('main details').find(d=>d.innerText.includes('各批股票数与板块分布'));
spread.open=true;spread.scrollIntoView({block:'center'});
check(spread.innerText.includes('沪市主板')&&spread.innerText.includes('已核验'),'board mix');
await shot('distribution');
const groups=all('main details').find(d=>d.innerText.includes('初选同行参照'));
groups.open=true;groups.scrollIntoView({block:'center'});
check(groups.innerText.includes('C 制造业')&&visible().includes('入围快照'),'full scan reference');
await shot('industries');
await act('category','market');await shot('market');
await act('section','account');await act('number');
check(visible().includes('日内量价可核实')&&visible().includes('留意盘中回落'),'reason and risk');
check(visible().includes('未附金额不代表净额为零')===staged,'missing flow explained only when enabled');
check(visible().includes('当时权益')&&visible().includes('本轮首次交易判断'),'decision input shows only prior state');
check(visible().includes('模拟甲 601210')&&visible().split('评估成交量与振幅').length===2,'proposal name and single explanation');
await shot('basis');
const records=q('main .c50-proof details');
records.open=true;
records.scrollIntoView({block:'center'});
check(records.innerText.includes('样本不足')&&records.innerText.includes('2026-12-14'),'single candidate has no rank');
check(records.innerText.includes('入围快照')&&records.innerText.includes('本次 10'),'original scout quote');
await shot('proof');
const lastY=q('#main').scrollTop,priorCalls=(await RadarUI.call('cloud50')).session.today.calls;
await click('main .c50-proposal [data-do=go]');await ready('profile50');
check(q('.w50-back').innerText.includes('云端 AI 操盘'),'origin from evidence');
await click('.w50-back');await ready('cloud50');
check(q('main .c50-proof details')?.open&&visible().includes('日内量价可核实'),'same reviewed decision');
check((await RadarUI.call('cloud50')).session.today.calls===priorCalls,'no new model calls from navigation');
check(Math.abs(q('#main').scrollTop-lastY)<3&&!q('[name=costs]'),'restore scroll, never a confirmation');
await act('back');await act('category','calls');await shot('journal');await checkHelp('核对模型理由');
q('.c50-journal button:nth-child(2)').click();
await until(()=>q('[data-do=snap]'),'evidence');
await act('snap','2');await shot('samples');
await act('section','account');
all('main .sr-block h2').find(el=>el.innerText.includes('盘中观察价位')).scrollIntoView({block:'center'});
await shot('levels');
window.testClock50='price';
await until(()=>visible().includes('价位确认后观察，不追加仓位'),'price confirmation');
window.testClock50='';
check(visible().includes('首次触及')&&visible().includes('再次确认')&&!visible().includes('盘中观察价位'),'two ticks, consumed');
await shot('price-trigger');
await act('number');
const previousBuy=q('.c50-entry-review details');
check(previousBuy,'entry evidence for holding on price check');
previousBuy.open=true;previousBuy.scrollIntoView({block:'center'});
check(previousBuy.innerText.includes('10.30 元')&&previousBuy.innerText.includes('买入判断时')&&previousBuy.innerText.includes('本次判断时'),'paired stock numbers');
await shot('entry');
await click('.c50-entry-review [data-do="number"]');
check(visible().includes('本轮首次交易判断')&&!q('.c50-entry-review'),'original purchase has no future path');
await act('section','account');
window.testClock50='finish';
await until(()=>visible().includes('五日复盘')&&visible().includes('个股盈亏贡献'),'settlement');
window.testClock50='';const final=await RadarUI.call('cloud50');
check(q('#checks50')?.innerText.includes('选股差异')&&visible().includes('委托执行'),'review evidence limits');
check(all('.c50-days .done').length===5&&!thisDay(),'all five dates settled');
check(!final.session.weekly.totals.errors,'clean provider responses');
check(final.session.daily.length===5&&final.session.trades.length===2&&!final.authorized,'five days, two fills');
check(final.session.result.pnl>0&&final.session.result.equity===10000000+final.session.result.pnl,'reconciled');
check(visible().includes('首轮选股对照'),'same-day comparison');
await shot('weekly');
const chart=()=>q('[data-curve50]'),cursor=()=>q('[data-path50]');
const dayKey=day=>'[data-curve-act=scope][data-day="'+day+'"]';
check(final.session.trace.points.length>4&&Object.keys(final.session.trace.links).length===2,'retained fill marks');
check(final.session.trace.worst?.rate===final.session.result.drawdown,'exact drawdown');
chart().scrollIntoView({block:'center'});await delay(100);
check(cursor().getAttribute('aria-valuetext')?.includes('权益')&&!chart().innerHTML.includes('NaN'),'readable marks');
check(chart().querySelector('.t50-route').getAttribute('d').split('M').length>5,'separate long gaps');
await click('[data-curve-act=prev]');
check(chart().querySelector('.t50-events').innerText.includes('卖出'),'sale sample');
await click('[data-curve-act=prev]');
check(chart().querySelector('.t50-events').innerText.includes('买入'),'buy sample');
await click('[data-curve-act=next]');
await click(dayKey('2026-12-15'));
check(q(dayKey('2026-12-15')).getAttribute('aria-pressed')==='true','single trading day');
await click(dayKey('2026-12-14'));
const step=k=>cursor().dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,cancelable:true,key:k}));
step('Home');check(cursor().ariaValueNow==='1','go to first sample');
step('ArrowRight');check(cursor().ariaValueNow==='2','advance one valuation');
step('End');check(cursor().ariaValueNow===cursor().ariaValueMax,'go to last sample');
await click('[data-curve-act=trough]');
const chosen=cursor().ariaValueText;
check(chosen.startsWith(final.session.trace.worst.end)&&q(dayKey('')).getAttribute('aria-pressed')==='true','exact trough and full interval');
const rect=cursor().getBoundingClientRect();
cursor().dispatchEvent(new PointerEvent('pointermove',{bubbles:true,clientX:rect.right}));
// The move is coalesced at animation-frame boundaries. A busy compositor can take
// longer than a 60 ms timer, so assert against the first frame that can show it.
await new Promise(requestAnimationFrame);
check(cursor().ariaValueNow===cursor().ariaValueMax,'move cursor');
cursor().dispatchEvent(new PointerEvent('pointerout',{bubbles:true}));
check(cursor().ariaValueText===chosen,'restore pinned sample');
chart().scrollIntoView({block:'center'});await shot('trace');
await click('.t50-events [data-do=number]');
await until(()=>visible().includes('返回日报'),'linked trade');
await act('back');
await until(()=>cursor()?.ariaValueText===chosen,'restored pin');
check(final.session.impact.count===2&&final.session.impact.valid===5,'two executions fully reconciled');
check(visible().includes('当天操作与不交易对照'),'daily impact');
const impact=q('main .c50-impact');
impact.scrollIntoView({block:'center'});
await shot('impact');
const sellDay=impact.querySelectorAll('details')[1];
sellDay.open=true;
sellDay.scrollIntoView({block:'center'});
check(sellDay.innerText.includes('已实现盈亏')&&sellDay.innerText.includes('等待影响'),'sale and sale impact');
await shot('daily-impact');
sellDay.querySelector('[data-do=number]').click();
await until(()=>visible().includes('与当日不交易对照'),'sales reasoning linked');
check(visible().includes('返回日报')&&visible().includes('风险'),'review navigation');
await act('back');
await until(()=>q('main .c50-impact details[open]'),'return to expanded impact');
check(visible().includes('缺当日收盘复盘'),'comparison needs independent close');
window.testClock50='closeCompare';
await until(()=>q('main [data-do=screen]'),'local market comparison');
window.testClock50='';
q('main .c50-screen').scrollIntoView({block:'center'});
check(visible().includes('1 / 5 日可比较'),'eligible day count');
await shot('matching');
await act('screen');check(visible().includes('逐只核对')&&visible().includes('同批未入围样本'),'matched rows');
await shot('match');
await click('#c50-body [data-do=number]');
// The response and its peer comparisons load asynchronously from the local journal.
await until(()=>visible().includes('返回逐批核对')&&q('main .c50-proof details'),'linked initial decision');
check(visible().includes('成交活跃且报价可核实'),'original accepted scout answer');
const peers=q('main .c50-proof details');
peers.open=true;peers.scrollIntoView({block:'center'});
check(peers.innerText.includes('初选同批')&&peers.innerText.includes('参照中位数')&&peers.innerText.includes('更低'),'same-batch references');
check(peers.innerText.includes('其他 5209 家中位数'),'reference among all other eligible members');
await shot('scout-proof');
await act('back');await act('backReview');
check(visible().includes('全市场初选对照')&&q('main .c50-cost'),'return and use reported amounts');
check(visible().includes('持仓过程与离场时机'),'observed position path');
all('main .sr-block h2').find(el=>el.innerText.includes('持仓过程')).scrollIntoView();
await shot('exit-timing');
if(staged){
  check(visible().includes('拆分或合并，不作比较'),'no full liquidation counterfactual');
  check(final.session.positions[0].available===900&&final.session.trades[0].qty===500,'remaining shares');
  await act('section','account');
  const lots=all('main details').find(d=>d.querySelector('summary')?.innerText.includes('查看剩余买入批次'));
  lots.open=true;lots.scrollIntoView({block:'center'});
  check(lots.innerText.includes('900')&&visible().includes('可卖 900 股'),'remaining shares now sellable');
  await shot('sale-lots');
  await act('section','journal');await act('category','trades');
  all('.c50-journal button').find(r=>r.innerText.includes('已成交')&&r.innerText.includes('卖出')).click();
  await until(()=>visible().includes('本次卖出分摊'),'allocation evidence');
  check(visible().includes('持仓变化 · 1,400 股 → 900 股')&&visible().includes('卖出费用'),'matched purchase');
  all('main tr').find(r=>r.innerText.includes('卖出费用')).scrollIntoView({block:'center'});
  await shot('partial');
  await act('section','review');
}
await act('compare');check(visible().includes('判断前报价')&&visible().includes('模拟甲'),'see each price');
await shot('compare');await act('back');await act('export');
await act('archives');check(visible().includes('最大回撤')&&visible().includes('5 日结算'),'history comparison');
await shot('history');
await act('study');
check(q('main .c50-study')&&visible().includes('采样不足'),'partial day visibly excluded');
await act('reuse');
check(q('[name=strictCoverage]').checked&&q('[name=priceReview]').checked&&q('[name=rebalance]').checked===staged,'authorized parameters cloned');
check(q('[name=outputLimit]').value==='4096'&&q('[name=requestGap]').value==='15','limits copied');
await submit('preview');
check(!q('[name=costs]').checked&&q('main [type=submit]').disabled,'no authorization copied');
check(visible().includes('2026-12-21')&&!visible().includes('2026-12-14'),'fresh dates');
await act('cancel');await act('defaults');
check(!q('[name=priceReview]').checked&&!q('[name=strictCoverage]').checked,'default restored');
await act('round','1');
await act('create');await submit('preview');enter('costs',true);await submit('consent');
await act('askEnd');await act('end');check(visible().includes('提前结束报告'),'early finish');
check(all('.c50-days>div').every(el=>el.innerText.includes('未进行'))&&!thisDay(),'ended before first date');
await act('archives');await act('round','1');check(visible().includes('五日复盘'),'previous week');
await shot('archive');
""".replace("STAGED_TEST", "true" if STAGED else "false"),
        prepare=offline_libraries,
        configure=configure,
        timeout=110000,
    )
    save.assert_called_once()
    content = dest.with_suffix(".md").read_text(encoding="utf-8")
    assert all(
        t in content
        for t in (
            "首",
            "五日复盘",
            "持仓过程与离场时机",
            "当天操作与不交易对照",
            "收盘依据",
            "初选同批另",
            "评估成交量与振幅",
            "日内量价可核实",
            "留意盘中回落",
            "判断 #",
            "卖出 500 股" if STAGED else "卖出全部可用股数",
        )
    )
    if STAGED:
        assert "本次分摊 · 买入判断 #" in content and "1400 股 → 900 股" in content
    assert SECRET not in content and "api.openai.com" not in content
    assert "且合格至少 5,000 只" in content and "各板块均分" in content and "实收 5,210 只" in content
    assert "不得转发的公告标题" not in json.dumps(calls, ensure_ascii=False)
    assert any("caution7" in r for p in calls if "part" not in p for r in p["rows"])
    assert any(
        r.get("flowWan") == 600 and r["flowDay"] < r["at"][:10]
        for p in calls
        if "part" not in p
        for r in p["rows"]
    )
    assert "预留提前复查 1 次" in content and "观察上涨后的波动" in content
    assert len(calls) == 53
    assert sum("priceTrigger" in msg for msg in calls) == 1
    assert sum("sample" in msg for msg in calls) == 2
    assert sum(len(msg["rows"]) for msg in calls if "part" in msg and "sample" not in msg) == 5 * len(
        SYMBOLS
    )
