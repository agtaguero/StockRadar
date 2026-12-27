"""Exercise the installed desk in both libraries without any external requests."""

from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from radar.ai import demo_replay
from radar.app import core, web_bridge
from radar.base import timing
from radar.market import demo
from radar.market import quotes as feeds
from tests.support.desktop_kit import QTimer, offline_libraries, run

clock = datetime(2025, 12, 11, 9, 31)
names = {q["code"]: q["name"] for q in demo.quotes()}
requests = []


def history(code, **kwargs):
    requests.append(code)
    return [dict(b, source="腾讯证券") for b in demo.history(code)[:-4]]


def quotes(codes, **kwargs):
    return [
        dict(demo_replay._row(c, names[c], demo.history(c), -5, clock), source="腾讯证券") for c in codes
    ]


def configure(win):
    def advance(value):
        global clock
        if value:
            clock = datetime.fromisoformat(value)
        win.bridge.plus.poll(clock)

    win.quant_timer = QTimer(win)
    win.quant_timer.timeout.connect(
        lambda: win.view.page().runJavaScript(
            "(()=>{let t=window.quantTime;window.quantTime='';return t||''})()", advance
        )
    )
    win.quant_timer.start(150)


with TemporaryDirectory() as tmp, ExitStack() as stack:
    out = Path(tmp) / "quant47.md"
    for mod in (web_bridge, core, timing, feeds):
        stack.enter_context(patch.object(mod, "now", side_effect=lambda: clock))
    stack.enter_context(patch.object(feeds, "fetch_history", side_effect=history))
    stack.enter_context(patch.object(feeds, "fetch_quotes", side_effect=quotes))
    stack.enter_context(
        patch.object(feeds, "get_text", side_effect=AssertionError("unexpected network"))
    )
    stack.enter_context(
        patch.object(web_bridge.QFileDialog, "getSaveFileName", return_value=(str(out), ""))
    )
    run(
        "quant47",
        r"""
await open('quant47');
check(visible().includes('示例数据')&&q('[name=capital]').value==='100000','setup');
await shot('setup');
await submit('preview');check(all('.q47-days strong').length===5,'five exchange dates');
await shot('preview');await act('edit');
enter('pool','manual');check(!q('.q47-manual').hidden,'manual selection');
enter('manual','not_a_stock');await submit('preview');
check(q('.sr-alert').innerText.includes('沪深'),'invalid code');await act('dismiss');
enter('pool','sample');await submit('preview');await act('start');
await until(()=>q('.q47-hero')&&visible().includes('已完成'),'demo finished');
await shot('finished');check(all('.q47-days .done').length===5,'settlements');
await act('tab','ledger');await act('fill');
check(q('#overlay').innerText.includes('佣金'),'fees');await shot('fill');RadarUI.closeModal();
await act('book','factor');check(visible().includes('逐笔成交'),'comparison');
await act('tab','model');enter('modelDay','2025-12-11');
await shot('model');await act('evidence');
check(q('#overlay').innerText.includes('成交')||q('#overlay').innerText.includes('系数'),'evidence');RadarUI.closeModal();
await act('tab','report');check(all('.q47-daily').length===5,'daily reports');await shot('report');
await act('export');await act('research');
await until(()=>q('.a29-hero')?.innerText.includes('五日策略复盘'),'research evidence');
check(!q('dialog[open]'),'model requires preview');
await open('quant47');
await act('new');enter('pool','manual');enter('manual','600030');
await submit('preview');await act('start');
await until(()=>q('[name=runId]')?.value==='2'&&visible().includes('1 只样本'),'second replay');
enter('runId','1');
await until(()=>visible().includes('18 只样本')&&q('[name=runId]')?.value==='1','previous report');
await click('[data-a=mode]');await click('[data-a=switch][data-v=live]');
await until(()=>RadarUI.live()&&!q('#shell').inert);
await open('quant47');
check(!q('.q47-hero'),'separate library');await shot('live');
enter('pool','manual');enter('manual','600030 601899 600547');
await submit('preview');await act('start');
await until(()=>visible().includes("本次没有新报价")||visible().includes("本轮已检查"),"waiting for a different tick");window.quantTime="2025-12-11 09:31:35";
await until(()=>visible().includes('本轮已检查'),'real-time paper');
let data=await RadarUI.call('quant47');
check(data.run.summary.ai.count>0 && data.run.status==='running','buys');
await shot('running');
await act('control','pause');await act('apply');check(visible().includes('已暂停'),'pause');
await act('control','resume');await act('apply');
await act('control','end');await act('apply');
check(visible().includes('提前结束'),'end');
await act('new');check(q('[name=capital]'),'new');
await act('back');check(q('.q47-hero'),'archive');
await shot('ended');
document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'F1',bubbles:true,cancelable:true}));
await until(()=>q('.help41 article h2')?.innerText.includes('五日复盘'),'manual');
""",
        prepare=offline_libraries,
        configure=configure,
    )
    assert set(requests) == {"600030", "601899", "600547"}
    assert "合成演示" in out.read_text(encoding="utf-8") and "逐笔模拟成交" in out.read_text(
        encoding="utf-8"
    )
