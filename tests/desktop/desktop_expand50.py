"""Display the base review while optional expansion is working, then open both revisions."""

from contextlib import ExitStack
from unittest.mock import patch

from radar.app import core, web_bridge
from radar.app import market_desk as work50
from radar.base import timing
from radar.market import data_center as center17
from radar.market import flow_evidence as flow50
from radar.market import inputs as research50
from radar.market import peer_valuation as value50
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.research import close_schedule as closeplan50
from radar.research import price_downloads as supplement50
from tests.support.desktop_kit import Core, QTimer, run
from tests.unit.test_daily50 import DATE, D, P, S, quote, report, series, snapshot
from tests.unit.test_value50 import value


def prepare(path):
    (path / "mode").write_text("live")
    c = Core(path)
    try:
        db = c.db.connection
        c.db.configure(dict(auto=False, dailyBackup=False))
        d = dict(names={P: "银行", S: "示例"}, complete=True, day=DATE, source="示例")
        f = dict(snapshot(quote(P), quote(S)), complete=True)
        for k, v in [("directory", d), ("snapshot", f), ("closing", f)]:
            market50.save(db, k, v)
        center17.write(db, closeplan50.KEY, dict(day=DATE, status="done", attempt=1))
    finally:
        c.db.close()


def configure(win):
    win.updater.timer.stop()
    b = win.bridge
    timer = QTimer(win)
    timer.timeout.connect(lambda: b.plus.desks[work50].poll(D) if b.ready else None)
    timer.start(250)


def values(day, codes, token, post):
    post("progress", "测试估值数据")
    if token.wait(1.8):
        raise InterruptedError
    return {c: value(c) for c in codes}


with ExitStack() as stack:
    for module in (web_bridge, core, feeds, timing):
        stack.enter_context(patch.object(module, "now", return_value=D))
    stack.enter_context(patch.object(feeds, "get_text", side_effect=AssertionError("network disabled")))
    stack.enter_context(patch.object(flow50, "_batch", return_value=[]))
    stack.enter_context(patch.object(research50, "period_reports", return_value=[]))
    stack.enter_context(patch.object(market50, "MIN_LIST", 2))
    stack.enter_context(patch.object(value50, "fetch", side_effect=values))
    stack.enter_context(patch.object(feeds, "fetch_history", side_effect=lambda *a, **kw: series(n=100)))
    stack.enter_context(patch.object(supplement50, "DELAY", 0))
    stack.enter_context(
        patch.object(
            research50, "enrich", side_effect=lambda codes, *a, **kw: {c: report(c) for c in codes}
        )
    )
    run(
        "expand50",
        r"""
await until(()=>RadarUI.live()&&RadarUI.state().workBadge50.close?.n===2);
await open('review50');
await click('[data-more65=plan] summary');
const version=()=>q('main [name=version50]');
await until(()=>version()?.value==='1');
const choose=async v=>{await click('#overlay [data-v="'+v+'"]');await until(()=>!q('.w50-options[aria-busy]'))};
await click('#tools [data-a=dailySettings50]');
await choose('review.full');
await click('.w50-accept summary');await choose('extra.accept');
await click('#overlay [data-a=close]');
await until(()=>q('main [data-progress50=expand50]'));
check(!!version()&&version().value==='1','base report must remain visible');
check(q('main [data-do=stop50][data-value=expand50]'),'stop expansion');
await shot('running');
await until(()=>version()?.value==='2'&&visible().includes('补资料已完成'),'revised after enrichment');
check(version().options.length===2,'two versions');
check(visible().includes('日线 2 / 2'),'real counts');
await shot('new');
enter('version50','1');await delay(300);
check(version().value==='1'&&!RadarUI.state().jobs.includes('expand50'),'original report and no retry');
await shot('first');
""",
        prepare=prepare,
        configure=configure,
    )
