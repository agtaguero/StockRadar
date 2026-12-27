"""Exercise the workshop, including the real Qt JSON bridge, in an offline profile."""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from radar.app.core import Core
from radar.strategy import formulas as formula26
from radar.strategy import rules as rules21
from tests.support.desktop_kit import QApplication, QTimer, Window, start_when_ready

SCRIPT = r"""
(async()=>{
  const q=s=>document.querySelector(s), count=s=>document.querySelectorAll(s).length;
  const check=(v,t)=>{if(!v)throw Error(t)};
  const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const until=async fn=>{
    for(let i=0;i<145;i++){if(fn())return;await wait(50)}
    throw Error('Timeout '+fn)
  };
  const ready=()=>until(()=>!q('#formula26View[aria-busy]'));
  const click=async selector=>{
    await until(()=>q(selector));
    check(!q(selector).disabled,'disabled '+selector);
    q(selector).click();await wait(20);await ready();
  };
  const set=async (selector,value)=>{
    const el=q(selector);check(el,'missing '+selector);
    el.value=value;
    el.dispatchEvent(new Event('input',{bubbles:true}));
    el.dispatchEvent(new Event('change',{bubbles:true}));
    await ready();
  };
  const act=(key,value)=>click('[data-f26='+key+']'+(value==null?'':'[data-val="'+value+'"]'));
  const shot=async name=>{
    document.activeElement?.blur();await wait(window.saveShots?230:25);
    for(const el of document.querySelectorAll('main,.f26-tools,.f26-layout,.f26-row,.f26-line,.f26-grid,.f26-group,.f26-evidence,.f26-check,.f26-stats,#f26Dialog[open]')){
      check(el.scrollWidth<=el.clientWidth+1,'overflow '+name+' '+el.className+' '+el.scrollWidth+' > '+el.clientWidth);
    }
    if(window.saveShots){window.capture=name;await until(()=>!window.capture)}
  };
  const rows=()=>count('.f26-stock');
  const list=async()=> (await RadarUI.call('formula26')).rules;
  const submit=()=>click('#f26Dialog [type=submit]');
  const name=async text=>{await set('#f26Dialog input',text);await submit()};
  const line=(path,field)=>'[data-path="'+path+'"] [name='+field+']';
  RadarUI.navigate('formula26');await new Promise(r=>setTimeout(r,150));
  await until(()=>q('.f26-stock'));
  check(rows()>0&&count('.f26-stock[open] .f26-check')===4,'template evidence');
  check(q('#f26Picker option[value=l0]'),'legacy list');
  await shot('formula26');
  await act('help');await set('#f26Dialog input','RSI');
  check(count('.f26-catalog>div:not([hidden])')===1,'catalog search');
  await act('cancel');
  await act('filter','all');check(rows()===24,'all');
  await act('sort','code');check(q('.f26-grid small').textContent==='000001','sort');
  await act('page','2');check(rows()===21,'page');
  await set('#f26Picker','t1');
  check(q(line(1,'period')).value==='W'&&q(line(2,'period')).value==='M','periods');
  check(q('.f26-evidence').innerText.includes('由早至晚'),'streak evidence');
  await shot('formula26-trend');
  await act('side','sell');check(!q('#f26Stale').hidden,'stale');
  await act('run');check(q('#f26Results h2').textContent.includes('卖出'),'sell screen');
  await act('new');await set('[name=days]',0);await act('run');
  check(q('#f26Error').innerText.includes('参数'),'parameter validation');
  await set('[name=metric]','close');await set('[name=streak]',21);
  await act('save');check(q('#f26Error').innerText.includes('连续'),'streak validation');
  await set('[name=streak]',2);await set('[name=value]',1);
  await act('group','');await act('group','1');await act('group','1.1');
  check(q('[data-f26=group][data-val="1.1.1"]').disabled,'4-level limit');
  await set(line('1.1.1.0','metric'),'chipProfit');
  await set(line('1.1.1.0','period'),'M');
  check(q('#f26Preview').textContent.includes('月线 筹码获利占比'),'draft preview');
  await shot('formula26-nested');
  await act('remove','1.1');await act('add','1');
  await set(line('1.1','metric'),'rsi');await set(line('1.1','period'),'W');
  await act('logic','any');await act('side','sell');
  check(q('[data-f26=run]').disabled,'cannot screen absent exit');
  await act('sell');await set('[name=metric]','macdDeath');await set('[name=takeProfit]',18);
  await set('[name=stopLoss]',101);await act('save');
  check(q('#f26Error').innerText.includes('止损'),'risk limits');
  await set('[name=stopLoss]',4);await act('sell');await act('sell');
  check(q('[name=metric]').value==='macdDeath','restore exits');
  await act('new');await act('cancel');check(q('[name=stopLoss]').value==='4','keep draft');
  await act('save');await name('趋势 <img src=x> & "测试"');
  const saved=(await list())[0];
  check(saved.buy.logic==='any'&&saved.buy.conditions[1].conditions[1].period==='W','nested persistence');
  check(!q('#formula26View img')&&saved.name==='趋势 <img src=x> & "测试"','escape');
  check(saved.sell.conditions[0].value===1&&saved.stopLoss===4&&saved.takeProfit===18,'risk persistence');
  await act('rename');await name('我的策略');await act('copy');await name('我的策略');
  check(q('#f26Dialog [role=alert]').textContent.includes('同名'),'duplicate');
  await name('副本');await act('delete');await act('cancel');check((await list()).length===2,'cancel delete');
  await act('delete');await submit();check((await list()).length===1,'delete');
  await set('#f26Picker','r'+saved.id);await set('[name=value]',2);await act('save');
  check((await list())[0].buy.conditions[0].value===2,'update');
  await shot('formula26-saved');
  await act('export');await act('import');check(q('#f26Picker').value==='r'+saved.id,'cancel import');
  await act('import');check(q('#f26Picker').value==='draft'&&!q('[data-f26=delete]'),'JSON draft');
  check(q(line('1.1','period')).value==='W'&&q('[name=stopLoss]').value==='4','JSON roundtrip');
  await set('#f26Pool','custom');await set('#f26Codes','<invalid>');await act('run');
  check(!q('#f26Error').hidden,'invalid codes');
  await set('#f26Codes','000001,600519');await set('#f26Day','2025-12-16');await act('run');
  check(rows()===2&&q('#f26Results').innerText.includes('2025-12-16'),'custom screen');
  await set('#f26Day','2020-01-02');await act('run');await act('filter','missing');
  check(rows()===2&&q('.f26-check').innerText.includes('缺少'),'missing data');
  await act('latest');await act('run');await set('[name=value]',3);
  const navigate=RadarUI.navigate,calls=[];
  RadarUI.navigate=(route,params)=>calls.push([route,params]);
  await act('tester');await act('alerts');
  await click('.f26-evidence [data-f26=tester]');await click('.f26-evidence [data-f26=alerts]');
  await act('side','sell');await act('alerts');await act('side','buy');
  RadarUI.navigate=navigate;
  check(calls[0][0]==='tester26'&&calls[1][0]==='alerts26'&&calls[0][1].strategy.buy.conditions[0].value===3,'draft routes');
  check(calls[2][1].code&&calls[3][1].strategy.buy.conditions[0].value===2,'snapshot routes');
  check(calls[3][1].side==='buy'&&calls[4][1].side==='sell','alert sides');
  await click('.f26-evidence [data-f26=tester]');await until(()=>q('#tester26Form [name=codes]'));
  check(q('#tester26Form [name=codes]').value===calls[2][1].code,'tester symbol');
  navigate('formula26',{...calls[4][1],code:'600519'});await ready();
  check(q('#f26Codes').value==='600519'&&q('[name=metric]').value==='macdDeath','return to draft sell side');
  await act('side','buy');
  await set('#f26Codes',Array.from({length:122},(_,i)=>String(600000+i)).join(','));
  q('[data-f26=run]').click();
  await until(()=>q('.f26-progress')?.innerText.includes('测试进度'));
  await act('stop');check(q('#f26Error').innerText.includes('取消')&&rows()===2,'cancel retains snapshot');
  navigate('home');navigate('formula26');await ready();
  check(q('[name=value]').value==='3','restore draft');
  RadarUI.navigate('rules21');await new Promise(r=>setTimeout(r,150));await until(()=>q('[data-r21=edit26]'));
  await click('[data-r21=edit26]');await submit();
  check(count('.f26-line[data-path]')===3&&q('[name=period]').value==='D'&&!q('[data-f26=delete]'),'legacy draft');
  const call=RadarUI.call;
  let resolve;
  RadarUI.call=(op,args)=>op!=='screen26'?call(op,args):new Promise(done=>{
    call(op,args).then(data=>{resolve=()=>done(data)});
  });
  await set('#f26Pool','watch');q('[data-f26=run]').click();await until(()=>resolve);
  RadarUI.call=call;
  navigate('home');RadarUI.Studio.pages.formula26.reset();navigate('formula26');await ready();
  resolve();await wait(50);
  check(q('#f26Pool').value==='local'&&q('#f26Picker').value==='t0'&&rows()>0,'ignore prior mode');
  window.outcome='OK';
})().catch(e=>{
  window.capture='formula26-error';
  window.outcome=[e.message,e.stack,document.querySelector('main').innerText.slice(0,850),
    document.querySelector('#toast').innerText].join(' ');
});
"""


def until_cancelled(path, task, cancel, progress):
    progress("测试进度")
    if not cancel.wait(5):
        raise AssertionError("未收到桌面取消事件")
    raise InterruptedError("已取消")


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as folder,
        tempfile.TemporaryDirectory() as exports,
        patch("radar.market.quotes.urlopen", side_effect=AssertionError("network")) as feed,
        patch("radar.market.sector_rotation.urlopen", side_effect=AssertionError("network")) as sectors,
        patch("radar.market.calendar_updates.build_opener", side_effect=AssertionError("network")) as calendar,
        patch("radar.strategy.formulas.compute", side_effect=until_cancelled),
        patch(
            "radar.app.web_bridge.QFileDialog.getSaveFileName", return_value=(str(Path(exports) / "strategy.json"), "")
        ),
        patch(
            "radar.app.web_bridge.QFileDialog.getOpenFileName",
            side_effect=[("", ""), (str(Path(exports) / "strategy.json"), "")],
        ),
    ):
        os.environ.update(XDG_CONFIG_HOME=folder, XDG_DATA_HOME=folder, XDG_CACHE_HOME=folder)
        shots = os.getenv("SR_SHOTS")
        if shots:
            Path(shots).mkdir(parents=True, exist_ok=True)
        app = QApplication([])
        win = Window(folder)
        win.resize(int(os.getenv("SR_TEST_WIDTH", "1440")), int(os.getenv("SR_TEST_HEIGHT", "960")))
        core = win.bridge.core
        original = core.db.bars("600519")
        rules21.request(core, "saveRule21", {"rule": rules21.TEMPLATES[1]})
        win.show()
        page = win.view.page()
        results = []

        def result(value):
            name, outcome = json.loads(value or '["",""]')
            if name and shots:
                assert win.grab().save(str(Path(shots) / (name + ".png")))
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

        script = "window.saveShots=" + json.dumps(bool(shots)) + ";" + SCRIPT
        start_when_ready(page, script, poll)
        QTimer.singleShot(35000, win.quit)
        app.exec()
        assert results == ["OK"], results
        reopened = Core(folder)
        try:
            assert original == reopened.db.bars("600519")
            strategy = formula26.saved(reopened.db.connection)[0]
            assert strategy.pop("id") > 0 and strategy["name"] == "我的策略"
            assert formula26.import_json((Path(exports) / "strategy.json").read_bytes()) == strategy
            assert len(rules21.request(reopened, "rules21", {})["rules"]) == 1
        finally:
            reopened.db.close()
        feed.assert_not_called()
        sectors.assert_not_called()
        calendar.assert_not_called()
        print("desktop_formula26 OK")
