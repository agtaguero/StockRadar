"""Joint simulation, saved evidence, cancellation and isolated library round trip using Qt."""

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import QApplication, QTimer, Window
from radar import joint30
from radar.core import Core

SCRIPT = r"""
(async () => {
  const q=s=>document.querySelector(s), all=s=>[...document.querySelectorAll(s)];
  const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const check=(x,t)=>{if(!x)throw Error(t)};
  const until=async f=>{
    for(let i=0;i<220;i++){if(f())return;await wait(40)}
    throw Error('Timeout '+f)
  };
  const click=async s=>{await until(()=>q(s)&&!q(s).disabled);q(s).click()};
  const ready=()=>until(()=>q('#joint30View:not([aria-busy]) .j30-body'));
  const action=async(k,v)=>{
    await click('[data-j30="'+k+'"]'+(v==null?'':'[data-val="'+v+'"]'));await ready()
  };
  function change(s,v,event='change'){
    const el=q(s);check(el,'missing '+s);
    el.value=v;check(el.value===v,'invalid '+s+' '+v);
    el.dispatchEvent(new Event(event,{bubbles:true}));
  }
  const input=(s,v)=>change(s,v,'input');
  const launch=async()=>{
    await click('[form=joint30Form]');await ready();
    check(q('#j30Detail')&&!q('#joint30View [role=alert]'),'report ready');
  };
  const shot=async name=>{
    document.activeElement?.blur();
    await wait(150);
    for(const el of all('main,#joint30View .panel,.j30-row,.j30-grid,.j30-check,.j30-factor,.j30-card')){
      check(el.scrollWidth<=el.clientWidth+1,'overflow '+el.className+' '+el.scrollWidth+' / '+el.clientWidth);
    }
    check(!/NaN|undefined/.test(q('main').innerText),'bad value');
    window.capture='joint30-'+name;await until(()=>!window.capture)
  };

  RadarUI.navigate('joint30');await new Promise(r=>setTimeout(r,150));await ready();
  check(q('[name=pool]').value==='local'&&all('.j30-factor').length===2,'default multi-stock');
  check(q('[name=metric]').value==='main'&&all('[name=metric]')[1].value==='roe','fund and report');
  await shot('setup');
  await launch();
  check(q('.j30-summary').innerText.includes('100.00%')&&q('.j30-summary').innerText.includes('-12.07%'),'demo return');
  check(q('.j30-summary').innerText.includes('4,929.98')&&q('.j30-summary').innerText.includes('956'),'cost and signals');
  check(q('.j30-proof').innerText.includes('首次采集')&&q('.j30-proof').innerText.includes('披露'),'version sources');
  check(q('.j30-proof').innerText.includes('技术卖出')&&all('.j30-signal').length===20,'evidence');
  await shot('report');
  const chart=q('#j30Chart'),final=q('#j30Readout').innerText;
  chart.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,key:'Home'}));
  check(q('#j30Readout').innerText!==final,'keyboard chart');
  await action('more',2);
  await shot('evidence');
  await action('filter','unmatched');
  change('#j30Code','000001');await ready();
  change('#j30Day','2025-12-17');await ready();
  check(all('.j30-signal').length===1&&q('.j30-signal').innerText.includes('平安银行'),'code and date filter');
  await action('panel','stocks');
  check(all('#j30Detail tbody tr').length===45,'stock coverage');
  await action('stock','600519');
  check(q('#j30Code').value==='600519'&&!q('#j30Day').value,'stock drilldown');
  await action('panel','deals');
  check(all('#j30Detail tbody tr').length===15&&q('#j30Detail').innerText.includes('滑点成本'),'fills');
  await shot('deals');
  await action('jump',2);
  const [code,day]=q('[data-j30=trace]').dataset.val.split('|');
  await action('trace');
  check(q('#j30Code').value===code&&q('#j30Day').value===day&&all('.j30-signal').length===1,'trade signal');
  await action('panel','deals');
  for(const [v,t] of [['trades','净盈亏'],['rejected','拒单原因'],['positions','浮动盈亏']]){
    await action('deal',v);check(q('#j30Detail').innerText.includes(t),v);
  }
  await action('deal','trades');
  all('[data-j30=trace]')[1].click();await ready();
  check(q('.j30-exit').innerText.includes('收盘相对涨跌'),'historical exit trigger');
  await action('panel','params');
  check(q('#j30Detail').innerText.includes('佣金')&&q('#j30Detail').innerText.includes('23:59:59'),'parameters');
  await action('repeat');
  check(q('[name=pool]').value==='custom'&&q('[name=codes]').value.split(',').length===45,'reuse stock snapshot');
  input('[name=codes]','000001，600519');
  await action('add');
  change('.j30-factor:last-child [name=metric]','industry');
  check(q('.j30-factor:last-child [name=op]').disabled,'text comparison');
  input('.j30-factor:last-child [name=value]','<img src=x>');
  await action('add');check(!q('#joint30View img'),'escape text values');
  await action('remove',3);
  change('.j30-factor:last-child [name=metric]','net5');
  input('.j30-factor:last-child [name=value]','-50000000');
  if(!q('#j30Fees').open)await click('#j30Fees summary');
  input('[name=commissionBps]','3');
  await shot('custom');
  await launch();
  check(q('.j30-summary').innerText.includes('指定代码 2 只'),'custom pool');
  await action('filter','all');
  check(q('.j30-proof').innerText.includes('资金窗口'),'five-session evidence');
  await click('.j30-window summary');
  check(all('.j30-window[open]>div>div').length===5,'five records');
  await action('repeat');
  input('[name=codes]','000999');
  await launch();
  check(!q('#j30Chart')&&q('.j30-empty').innerText.includes('没有可用的联合样本'),'no false return');
  check(q('.j30-proof').innerText.includes('缺数据')&&q('.j30-proof').innerText.includes('资金记录'),'missing data explanation');
  await shot('empty');
  await action('view','history');
  check(all('#j30History tbody tr').length===3,'recent reports');
  await shot('recent');
  await action('open',1);
  const [refCode,refDay]=q('.j30-check [data-val$="|report"]').dataset.val.split('|');
  await click('.j30-check [data-val$="|report"]');
  await until(()=>q('#h30Results'));
  check(q('#h30Code').value===refCode&&q('#h30Day').value===refDay&&q('[data-h30=kind].selected').dataset.value==='report','archive link');
  RadarUI.navigate('joint30');await new Promise(r=>setTimeout(r,150));await ready();
  await click('[data-j30=quality]');await until(()=>q('#quality30View'));
  RadarUI.navigate('language29',{text:'行业为银行，PE大于0，市盈率小于30，ROE大于5%'});
  await click('#language29View:not([aria-busy]) [data-l29=joint]');await ready();
  check(q('#joint30Form .notice').innerText.includes('已添加默认技术策略')&&q('[name=value]').value==='银行','explicit default for snapshots');
  RadarUI.navigate('language29',{text:'涨幅大于0%，主力净流入大于1000万，ROE大于7%，止损6%'});
  await click('#language29View:not([aria-busy]) [data-l29=joint]');await ready();
  check(q('[name=stopLoss]').value==='6'&&q('[name=value]').value==='10000000'&&all('[name=value]')[1].value==='7','language handoff');
  await click('[data-j30=edit]');
  await until(()=>q('#formula26View:not([aria-busy]) [data-f26=joint]'));
  input('#formula26View [name=stopLoss]','8');
  await click('[data-f26=joint]');await ready();
  check(q('[name=stopLoss]').value==='8'&&all('[name=value]')[1].value==='7','workshop handoff');
  await action('reset');
  await click('[form=joint30Form]');
  check(q('#j30Progress'),'running progress');
  await click('[data-j30=stop]');await ready();
  check(q('#joint30View [role=alert]').innerText.includes('取消'),'cancel');
  await action('view','history');
  check(all('#j30History tbody tr').length===3,'cancel saved nothing');
  for(const mode of ['live','demo']){
    await click('[data-a=mode]');await click('[data-a=switch][data-v='+mode+']');
    await until(()=>RadarUI.here()==='home'&&RadarUI.live()===(mode==='live'));
    RadarUI.navigate('joint30');await new Promise(r=>setTimeout(r,150));await ready();
    if(mode==='live'){
      check(q('[form=joint30Form]').disabled&&q('.j30-warn'),'no bars in live library');
      check(!q('[data-j30=view][data-val=report]'),'cleared report');
    }
    await action('view','history');
    check(all('#j30History tbody tr').length===(mode==='live'?0:3),'library isolation');
  }
  await action('open',1);
  check(q('.j30-summary').innerText.includes('-12.07%'),'read saved return');
  window.outcome='OK';
})().catch(e=>{
  window.capture='joint30-error';
  window.outcome=e.message+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,1000)+' '+document.querySelector('#toast').innerText;
});
"""

if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("radar.feeds.urlopen", side_effect=AssertionError("network")) as feed,
        patch("radar.sectors.urlopen", side_effect=AssertionError("network")) as sector,
        patch("radar.calendar17.build_opener", side_effect=AssertionError("network")) as calendar,
        patch("radar.flowfeeds28.urlopen", side_effect=AssertionError("network")) as flow,
        patch("radar.statements28._read", side_effect=AssertionError("network")) as finance,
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

        QTimer.singleShot(800, lambda: page.runJavaScript(SCRIPT))
        QTimer.singleShot(1000, poll)
        QTimer.singleShot(45000, win.quit)
        app.exec()
        assert results == ["OK"], results
        for source in (feed, sector, calendar, flow, finance):
            source.assert_not_called()
        core = Core(folder)
        try:
            assert raw == core.db.bars("600519")
            db = core.db.connection
            first = joint30.report(db, 1)
            m = first["run"]["metrics"]
            assert m["filled"] == 549 and m["trades"] == 272
            assert m["final"] == 87934.02 and m["fees"] == 4929.98
            assert m["final"] == round(m["initial"] + m["realizedPnl"] + m["unrealizedPnl"], 2)
            assert joint30.report(db, 2)["params"]["costs"]["commissionBps"] == 3
            assert not joint30.report(db, 3)["coverage"]["available"]
        finally:
            core.db.close()
        print("desktop_joint30 OK")
