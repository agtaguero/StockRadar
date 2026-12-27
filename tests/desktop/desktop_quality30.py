"""Qt WebEngine acceptance for the local checklist and manual refresh journal."""

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from radar.app.core import Core
from radar.base import timing
from radar.market import fundamentals as finance28
from radar.market import minute_archive as archive25
from radar.market import quotes as feeds
from radar.market import watchlist_refresh as refresh30
from tests.support.desktop_kit import QApplication, QTimer, Window, start_when_ready

SCRIPT = r"""
(async()=>{
  const q=s=>document.querySelector(s),wait=ms=>new Promise(r=>setTimeout(r,ms));
  const check=(ok,t)=>{if(!ok)throw Error(t)};
  const until=async f=>{for(let i=0;i<140;i++){if(f())return;await wait(50)}throw Error('Timeout '+f)};
  const click=async selector=>{await until(()=>q(selector)&&!q(selector).disabled);q(selector).click();await wait(70)};
  const act=(k,v='')=>click('[data-q30="'+k+'"]'+(v?'[data-val="'+v+'"]':''));
  const change=(id,value)=>{
    const el=q('#q30'+id);
    el.value=value;
    el.dispatchEvent(new Event(id==='Search'?'input':'change',{bubbles:true}));
  };
  const nav=page=>{RadarUI.navigate(page);return new Promise(r=>setTimeout(r,120))};
  const mode=async name=>{
    await click('[data-a=mode]');await click('[data-a=switch][data-v='+name+']');
    await until(()=>RadarUI.state().mode===name&&!q('#shell').inert);
  };
  const body=()=>q('#quality30View').innerText;
  const ready=()=>q('#quality30View:not([aria-busy])');
  const shot=async name=>{
    await until(()=>ready());
    for(const el of document.querySelectorAll('main,#quality30View .panel,#q30Rows,#quality30View .q30-row')){
      check(el.scrollWidth<=el.clientWidth+1,'overflow '+el.className+' '+el.id);
    }
    check(!/undefined|NaN|fixture-private/.test(body()),'unsafe content');
    document.activeElement?.blur();
    await wait(120);
    window.capture=name;
    await until(()=>!window.capture);
  };
  const original=RadarUI.call;
  const calls=[];
  RadarUI.call=(op,args={})=>{
    if(['refresh30','retryRefresh30','stopRefresh30','repair63'].includes(op))calls.push([op,args]);
    return original(op,args);
  };
  await nav('star');
  await click('[data-a=qualityFrom30][data-v=watch]');
  await until(()=>ready()&&q('.summary63'));
  check(q('[data-q30=scope].on').dataset.val==='watch','watch scope');
  check(q('#checks63').hidden&&!q('.q30-matrix'),'table deferred');
  await act('details');
  await until(()=>ready()&&q('.q30-matrix'));
  await act('calendar');
  await until(()=>q('#calendar31View:not([aria-busy]) [data-c31=scope].on')?.dataset.val==='watch');
  await nav('wallet');
  await click('[data-a=qualityFrom30][data-v=positions]');
  await until(()=>ready()&&q('.summary63'));
  check(q('[data-q30=scope].on').dataset.val==='positions','positions scope');
  await act('details');
  await act('scope','all');
  await until(()=>ready()&&q('.summary63'));
  check(q('#checks63').hidden&&!q('#checks63').clientHeight,'details stay collapsed');
  check(!q('[data-q30=repair]')||q('[data-q30=repair]').disabled,'demo repair disabled');
  await act('details');
  await until(()=>ready()&&q('.q30-matrix'));
  check(q('[data-q30=start]').disabled&&body().includes('示例数据'),'demo lock');
  q('[data-q30=start]').click();
  check(!calls.length,'unexpected automatic refresh');
  check(document.querySelectorAll('.q30-metric').length===6,'coverage');
  await act('select','600519');
  check(q('#q30Detail').innerText.includes('披露')&&body().includes('2025-12-17'),'dates');
  await shot('quality30');
  change('Kind','report');change('Status','ok');change('Search','贵州');
  check(q('#q30Count').innerText==='1 只'&&q('.q30-active').dataset.val==='600519','combined filter');
  check(q('.q30-item').dataset.kind==='report','filtered details first');
  change('Search','不存在');
  check(q('#q30Detail').hidden&&q('#q30Count').innerText==='0 只','empty filter');
  await act('clear');
  await act('select','600519');
  await act('history','report');
  await until(()=>q('[data-h30=kind].selected')?.dataset.value==='report');
  check(q('#h30Code').value==='600519','archive scope');
  await nav('quality30');
  await until(()=>ready()&&q('.summary63'));
  await act('joint');
  await until(()=>q('#joint30Form [name=codes]')?.value==='600519');
  await mode('live');
  await nav('quality30');
  await until(()=>q('#quality30View .empty h2'));
  check(!q('.summary63')&&!q('[data-q30=repair]'),'empty library is not healthy');
  check(q('[data-q30=start]').disabled&&!body().includes('贵州'),'empty live pool');
  await shot('seed');
  await act('reload');
  await until(()=>ready()&&q('.summary63'));
  check(q('.summary63 h2').innerText==='有 10 项需要处理','counts separate items');
  check(q('#checks63').hidden&&!calls.length,'local check only');
  await shot('repair63');
  await act('details');
  await until(()=>ready()&&q('.q30-matrix'));
  check(q('#q30Count').innerText==='2 只'&&!body().includes('600036'),'deduplicate and exclude');
  check(body().includes('缺失 10 项')&&body().includes('待补日期'),'missing data');
  await shot('quality30-missing');
  change('Search','600519');
  check(q('[data-q30=start]').innerText.includes('2 只'),'filter changed update pool');
  await act('start');
  await until(()=>q('#q30Progress')?.innerText.includes('1 / 10'));
  await nav('home');await nav('quality30');
  await until(()=>q('#q30Progress')?.innerText.includes('000001'));
  await act('stop');
  await until(()=>ready()&&body().includes('更新已停止'));
  await act('latest');
  await until(()=>q('.q30-results'));
  check(body().includes('跳过 10')&&body().includes('已停止'),'cancellation journal');
  await act('view','check');
  await act('scope','watch');
  await until(()=>ready()&&q('#q30Count')?.innerText==='1 只');
  await act('repair');
  check(calls.at(-1)[0]==='repair63'&&calls.at(-1)[1].confirm,'explicit repair');
  await until(()=>ready()&&q('[data-q30=latest]')&&body().includes('成功 1'));
  check(q('.summary63 h2').innerText==='有 4 项需要处理','recheck after failure');
  check(body().includes('待核查')&&body().includes('离线样本'),'saved data');
  await act('latest');
  await until(()=>q('#q30Run')?.value==='2');
  check(body().includes('HTTP 503')&&body().includes('缺项 3')&&body().includes('失败 1'),'partial failure');
  check(!q('#q30Rows img'),'unescaped source');
  await shot('quality30-log');
  change('Status','failed');change('Kind','stock');
  check(q('#q30Count').innerText==='1 项','result filter');
  await act('retry');
  await until(()=>ready()&&q('#q30Run')?.value==='3'&&!q('#q30Progress'));
  check(q('#q30Count').innerText==='4 项'&&!q('.q30-results .q30-ok'),'retry skips success');
  change('Run','2');
  await until(()=>ready()&&q('#q30Run')?.value==='2'&&q('#q30Count').innerText==='5 项');
  await act('locate','600519');
  await until(()=>q('#q30Search')?.value==='600519');
  await act('scope','positions');
  await until(()=>ready()&&q('#q30Count')?.innerText==='2 只');
  await act('start');
  await until(()=>q('#q30Progress')?.innerText.includes('000001'));
  await mode('demo');
  await nav('quality30');
  await until(()=>ready()&&q('.summary63'));
  check(!q('#q30Progress')&&!q('[data-q30=start]'),'detached task');
  await act('view','log');
  await until(()=>ready()&&q('.q30-log')||ready()&&body().includes('尚无更新记录'));
  check(!q('#q30Run')&&!body().includes('HTTP 503'),'isolated journal');
  await mode('live');
  await nav('quality30');
  await until(()=>ready()&&q('.summary63'));
  await act('view','log');
  await until(()=>ready()&&q('#q30Run'));
  check(q('#q30Run').value==='4'&&body().includes('已停止'),'interrupted run retained');
  await shot('extra');
  await act('view','check');await act('reload');
  await until(()=>ready()&&q('.summary63'));
  check(q('.summary63 h2').innerText==='有 65 项需要处理','exclude suspensions');
  await act('details');
  await until(()=>ready()&&q('.q30-pager'));
  check(body().includes('停牌等 4 项')&&body().includes('1 / 66 项正常'),'suspension denominator');
  await act('page','2');
  check(document.querySelectorAll('.q30-matrix tbody tr').length===4,'pagination');
  change('Kind','value');change('Status','stale');
  check(q('#q30Count').innerText==='1 只'&&q('.q30-active').dataset.val==='600001','stale filter');
  check(q('.q30-item').innerText.includes('2026-12-10')&&q('.q30-item').innerText.includes('2026-12-11'),'age');
  change('Status','partial');
  check(q('#q30Count').innerText==='1 只'&&q('.q30-item').innerText.includes('PB'),'incomplete fields');
  change('Status','suspended');
  check(q('#q30Count').innerText==='1 只'&&q('.q30-item').innerText.includes('测试停牌'),'suspension');
  await act('clear');
  await click('tr[data-val="600002"] [data-kind=value] .q30-mark');
  check(q('.q30-item').innerText.includes('PB'),'selected issue first');
  q('main').scrollTop=0;
  await shot('quality30-issues');
  const plan=calls[2][1].plan;
  check(/^[0-9a-f]{64}$/.test(plan),'local plan reference only');
  check(JSON.stringify(calls)===JSON.stringify([
    ['refresh30',{scope:'all'}],['stopRefresh30',{}],['repair63',{scope:'watch',plan,confirm:true}],
    ['retryRefresh30',{id:2}],['refresh30',{scope:'positions'}]
  ]),'unexpected update arguments');
  window.outcome='OK';
})().catch(e=>{window.capture='quality30-error';window.outcome=String(e)+' '+e.stack+' '+
  document.querySelector('main').innerText.slice(0,700)+' '+document.querySelector('#toast').innerText});
"""


def fetch(code, kind, target, token):
    if code == "000001":
        # Keep a request in flight until the user stops the job or switches libraries.
        token.wait(12)
    if kind == "stock":
        raise feeds.FeedError("HTTP 503 fixture-private")
    if kind == "value":
        return [
            dict(
                code=code,
                kind=kind,
                name="离线样本",
                period=target,
                observed=timing.now().isoformat(" ", timespec="seconds"),
                notice=None,
                source="测试 <img>",
                pe=18.5,
                pb=3,
            )
        ]
    return []


def more_samples(core):
    for i in range(1, 13):
        core.db.watch(f"6000{i:02}", "自选")
    stale = fetch("600001", "value", "2026-12-10", None)[0]
    partial = fetch("600002", "value", "2026-12-11", None)[0]
    partial["pb"] = None
    finance28._save(core.db.connection, [stale, partial])
    archive25.change_state(core, dict(code="600003", day="2026-12-11", kind="停牌", source="测试停牌"))


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch.object(refresh30, "_fetch", side_effect=fetch) as provider,
        patch.object(refresh30, "INTERVAL", 0),
        patch.object(timing, "now", return_value=datetime(2026, 12, 13, 12)),
        patch("radar.market.quotes.urlopen", side_effect=AssertionError("network")) as network,
    ):
        for key in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"):
            os.environ[key] = folder
        core = Core(folder)
        core.switch("live")
        core.mutate("settings", dict(auto=False))
        core.switch("demo")
        core.db.close()
        app = QApplication([])
        win = Window(folder)
        win.resize(int(os.getenv("SR_TEST_WIDTH", "1440")), int(os.getenv("SR_TEST_HEIGHT", "960")))
        win.show()
        page = win.view.page()
        results = []

        def result(raw):
            name, answer = json.loads(raw or '["",""]')
            if name == "seed":
                db = win.bridge.core.db
                db.watch("600519", "自选", "fixture-private")
                db.position("600519", 10, 100)
                db.position("000001", 11, 200)
                db.watch("600036", "黑名单")
                db.position("600036", 12, 300)
            elif name == "extra":
                more_samples(win.bridge.core)
            elif name and os.environ.get("SR_SHOTS"):
                target = Path(os.environ["SR_SHOTS"])
                target.mkdir(parents=True, exist_ok=True)
                assert win.grab().save(str(target / (name + ".png")))
            if answer:
                results.append(answer)
                win.quit()
            else:
                QTimer.singleShot(90, poll)

        def poll():
            page.runJavaScript(
                "(()=>{const n=window.capture||'';window.capture='';return JSON.stringify([n,window.outcome||''])})()",
                result,
            )

        start_when_ready(page, SCRIPT, poll)
        QTimer.singleShot(40000, win.quit)
        app.exec()
        assert results == ["OK"], results
        network.assert_not_called()
        requests = [c.args[:2] for c in provider.call_args_list]
        assert {code for code, _ in requests} == {"000001", "600519"}
        assert [kind for code, kind in requests if code == "600519"] == [
            "quote",
            "bars",
            "stock",
            "value",
            "report",
            "quote",
            "bars",
            "stock",
            "report",
        ]
        print("desktop_quality30 OK")
