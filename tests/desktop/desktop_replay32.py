"""Exercise historical pool setup, saved comparisons and evidence in isolated Qt libraries."""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from radar.app.core import Core
from radar.backtest import historical_universe
from radar.market import universe_versions
from tests.support.desktop_kit import QApplication, QTimer, Window, start_when_ready

SCRIPT = r"""
(async () => {
  const q=s=>document.querySelector(s), all=s=>[...document.querySelectorAll(s)];
  const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const check=(x,t)=>{if(!x)throw Error(t)};
  const until=async f=>{
    for(let i=0;i<350;i++){if(f())return;await wait(40)}
    throw Error('Timeout '+f)
  };
  const click=async s=>{await until(()=>q(s)&&!q(s).disabled);q(s).click()};
  const ready=()=>until(()=>q('#replay32View:not([aria-busy]) .r32-body'));
  const enter=async()=>{RadarUI.navigate('replay32');await new Promise(r=>setTimeout(r,150));await ready()};
  const action=async(k,v,key='r32')=>{
    await click('[data-'+key+'="'+k+'"]'+(v==null?'':'[data-val="'+v+'"]'));await ready();
  };
  const change=(s,v,evt='change')=>{
    const node=q(s);check(node,'missing '+s);node.value=v;
    check(node.value===v,'bad value '+s+' '+v);
    node.dispatchEvent(new Event(evt,{bubbles:true}));
  };
  const launch=async()=>{
    await action('run');
    check(q('#r32Detail')&&!q('#replay32View [role=alert]'),'report ready');
  };
  const shot=async name=>{
    document.activeElement?.blur();
    await wait(130);
    for(const el of all('main,#replay32View .panel,.r32-row,.r32-grid,.r32-params,.r32-stats,.r32-three,.r32-pools button,.r32-proof,.r32-text')){
      if(el.clientWidth)check(el.scrollWidth<=el.clientWidth+1,'overflow '+el.className+' '+el.scrollWidth+' / '+el.clientWidth);
    }
    check(!/NaN|undefined|\[object Object\]/.test(q('main').innerText),'invalid text');
    window.capture='replay32-'+name;await until(()=>!window.capture);
  };

  await enter();
  check(q('.r32-pools [aria-pressed=true]').dataset.val==='watch','default watch');
  check(q('.r32-params').innerText.includes('ROE')&&all('.r32-pools button').length===3,'coverage and terms');
  await shot('setup');
  await launch();
  check(q('#r32Summary').innerText.includes('100.00%')&&q('#r32Summary').innerText.includes('1,007'),'historical members');
  check(all('.r32-compare strong').map(t=>t.innerText).join(',')==='189,191,204','parallel signals');
  check(q('#r32Filter').value==='signalChanged'&&all('.r32-signal').length===20,'first page of changes');
  check(q('.r32-proof').innerText.includes('首见')&&q('.r32-proof').innerText.includes('主力净流入'),'versioned evidence');
  await shot('report');
  const chart=q('#r32Chart'),end=q('#r32Readout').innerText;
  chart.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,key:'Home'}));
  check(q('#r32Readout').innerText!==end&&q('#r32Readout').innerText.includes('2025-06-25'),'keyboard chart');
  chart.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,key:'Enter'}));await ready();
  check(q('#r32Day').value==='2025-06-25'&&all('.r32-signal').length===10,'curve to signal date');
  await action('filter','signalChanged');
  await action('more',2);
  change('[data-r32-page=more] input','3','input');
  await click('[data-r32-page=more] button');await ready();
  check(all('.r32-signal').length===19,'last of 59 changes');
  await action('filter','memberChanged');
  check(q('.r32-signal').innerText.includes('不可选'),'membership change');
  await action('filter','revised');
  check(all('.r32-signal').length===2,'two revised signals');
  change('#r32Code','600519');await ready();
  change('#r32Day','2025-12-10');await ready();
  check(all('.r32-signal').length===1,'combined code and date filter');
  const flags=all('.r32-signal summary>span').slice(3,6).map(e=>e.innerText);
  check(flags.join(',')==='未通过,买入,买入','original versus corrected result');
  const proof=q('.r32-proof').innerText;
  check(proof.includes('1,449.00')&&proof.includes('1,456.09')&&proof.includes('2025-12-11'),'revision timing');
  await shot('revised');
  await click('.r32-proof [data-r32=bars][data-val$="|2"]');
  await until(()=>q('#ledger32View:not([aria-busy]) .l32-row[aria-pressed=true]'));
  check(q('#l32Code').value==='600519'&&q('#l32Day').value==='2025-12-10'&&
    q('.l32-row[aria-pressed=true]').innerText.includes('v2'),'price version handoff');
  await enter();
  check(q('.r32-proof').innerText===proof,'preserve active report and filters');
  await click('.r32-proof [data-r32=pool]');
  await until(()=>q('#ledger32View:not([aria-busy]) #l32Version'));
  check(q('#l32Pool').value==='watch'&&q('#l32Code').value==='600519'&&q('#l32Day').value==='2025-12-10','member handoff');
  await enter();
  await click('.r32-proof [data-r32=funds]');
  await until(()=>q('#h30Results'));
  check(q('#h30Code').value==='600519'&&q('#h30Day').value==='2025-12-10','fund and report handoff');
  await enter();
  await action('panel','days');
  check(all('#r32Detail tbody tr').length===20,'day page');
  await shot('days');
  await action('dayPage',2);
  const day=q('[data-r32=day]').dataset.val;
  await action('day',day);
  check(q('#r32Day').value===day&&all('.r32-signal').length===10&&!q('#r32Code').value,'day drilldown');
  await action('filter','late');
  check(q('#r32Detail .empty'),'empty filter');
  await action('clear');
  check(q('#r32Filter').value==='all'&&q('#r32Detail').innerText.includes('1,200'),'union of members');
  await action('panel','deals');
  check(all('#r32Detail tbody tr').length===15&&q('#r32Detail').innerText.includes('滑点成本'),'fills');
  await shot('deals');
  await action('jump',2,'j30');
  const [code,date]=q('[data-j30=trace]').dataset.val.split('|');
  await action('trace',null,'j30');
  check(q('#r32Code').value===code&&q('#r32Day').value===date&&all('.r32-signal').length===1,'order trace');
  await action('panel','deals');
  for(const [v,t] of [['positions','浮动盈亏'],['rejected','拒单原因'],['trades','净盈亏']]){
    await action('deal',v,'j30');check(q('#r32Detail').innerText.includes(t),v);
  }
  all('[data-j30=trace]')[1].click();await ready();
  check(q('.j30-exit').innerText.includes('收盘相对涨跌'),'exit trigger');
  await action('panel','params');
  check(q('#r32Detail').innerText.includes('佣金')&&q('#r32Detail').innerText.includes('23:59:59'),'method');
  await shot('params');
  await action('reuse');
  await click('[data-r32=edit]');
  await until(()=>q('#joint30View:not([aria-busy]) [data-j30=replay]'));
  check(q('[name=pool]').value==='watch'&&q('[name=capital]').value==='100000','edit replay draft');
  change('[name=pool]','custom');
  check(q('[data-j30=replay]').disabled,'custom pool unavailable');
  change('[name=pool]','positions');
  change('[name=start]','2025-12-10','input');change('[name=end]','2025-12-12','input');
  change('[name=value]','1000000000000','input');change('[name=capital]','87654','input');
  change('[name=commissionBps]','3','input');
  await click('[data-j30=replay]');await ready();
  check(q('.r32-params').innerText.includes('87,654.00')&&q('.r32-params').innerText.includes('佣金 3 基点'),'copied costs');
  await click('[data-fold62=fees32] summary');
  check(q('.r32-costs').innerText.includes('佣金 3 基点')&&all('.r32-costs span').length===5,'expanded details');
  check(q('.r32-pools [aria-pressed=true]').dataset.val==='positions'&&!q('#r32Detail'),'no auto run');
  await launch();
  check(!q('#r32Chart')&&q('.r32-empty')&&q('.r32-warn').innerText.includes('缺档 1 日'),'missing snapshot without false return');
  check(q('.r32-signal').innerText.includes('未留档'),'unknown membership');
  await shot('gaps');
  await action('view','setup');
  await action('reset');await action('pick','local');
  await click('[data-r32=run]');check(q('#r32Progress'),'progress');
  await click('[data-r32=stop]');await ready();
  check(q('#replay32View [role=alert]').innerText.includes('取消'),'cancel');
  await action('view','history');
  check(all('#r32History tbody tr').length===2,'no partial report on cancel');
  await shot('history');
  await action('open',1);
  for(const mode of ['live','demo']){
    await click('[data-a=mode]');await click('[data-a=switch][data-v='+mode+']');
    await until(()=>RadarUI.here()==='home'&&RadarUI.live()===(mode==='live'));
    await enter();
    check(!q('[data-r32=view][data-val=report]'),'clear previous report');
    if(mode==='live'){
      check(q('[data-r32=run]').disabled&&q('.r32-warn'),'no live bars');
      await shot('empty');
    }
    await action('view','history');
    check(all('#r32History tbody tr').length===(mode==='live'?0:2),'library isolation');
  }
  await action('open',1);await action('filter','revised');
  check(q('.r32-proof').innerText===proof,'saved proof');
  window.outcome='OK';
})().catch(e=>{
  window.capture='replay32-error';
  window.outcome=e.message+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,1600)+' '+document.querySelector('#toast').innerText;
});
"""

snapshots = universe_versions.snapshots_db


def snapshots_with_gap(db, mode, pool, days, *args, **kwargs):
    """Keep the default example intact and simulate one missed close in the second run."""
    points = snapshots(db, mode, pool, days, *args, **kwargs)
    if pool == "positions":
        points.pop("2025-12-11", None)
    return points


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("radar.market.universe_versions.snapshots_db", snapshots_with_gap),
        patch("radar.market.quotes.urlopen", side_effect=AssertionError("network")) as feed,
        patch("radar.market.sector_rotation.urlopen", side_effect=AssertionError("network")) as sector,
        patch(
            "radar.market.calendar_updates.build_opener", side_effect=AssertionError("network")
        ) as calendar,
        patch("radar.market.flow_reports.urlopen", side_effect=AssertionError("network")) as flow,
        patch("radar.market.statements._read", side_effect=AssertionError("network")) as finance,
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
        raw = win.bridge.core.db.bars("600519")
        win.show()
        page = win.view.page()
        results = []

        def result(value):
            name, outcome = json.loads(value or '["",""]')
            if name and os.environ.get("SR_SHOTS"):
                target = Path(os.environ["SR_SHOTS"])
                target.mkdir(parents=True, exist_ok=True)
                assert win.grab().save(str(target / (name + ".png")))
            if outcome:
                results.append(outcome)
                win.quit()
            else:
                QTimer.singleShot(70, poll)

        def poll():
            page.runJavaScript(
                "(()=>{const n=window.capture||'';window.capture='';return JSON.stringify([n,window.outcome||''])})()",
                result,
            )

        start_when_ready(page, SCRIPT, poll)
        QTimer.singleShot(60000, win.quit)
        app.exec()
        assert results == ["OK"], results
        for source in (feed, sector, calendar, flow, finance):
            source.assert_not_called()
        core = Core(folder)
        try:
            assert raw == core.db.bars("600519")
            db = core.db.connection
            first = historical_universe.report(db, 1)
            m = first["run"]["metrics"]
            assert m["filled"] == 204 and m["trades"] == 100
            assert m["final"] == 100974.55 and m["fees"] == 1911.45
            assert m["final"] == round(m["initial"] + m["realizedPnl"] + m["unrealizedPnl"], 2)
            assert first["summary"]["signalChanged"] == 59
            second = historical_universe.report(db, 2)
            assert second["params"]["costs"]["commissionBps"] == 3
            assert second["summary"]["missingDays"] == 1
            assert len(historical_universe.recent(db)) == 2
        finally:
            core.db.close()
        print("desktop_replay32 OK")
