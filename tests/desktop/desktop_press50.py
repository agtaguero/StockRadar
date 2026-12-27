"""Open only whitelisted articles and take a public title to the local event editor."""

from contextlib import ExitStack
from unittest.mock import patch

from radar.app import core, web_bridge
from radar.base import timing
from radar.market import articles as press50
from radar.market import data_center as center17
from radar.market import quotes as feeds
from tests.support.desktop_kit import Core, run
from tests.unit.test_daily50 import D, S, quote
from tests.unit.test_press50 import DOC, fixture


def prepare(folder):
    (folder / "mode").write_text("live")
    c = Core(folder)
    try:
        c.db.configure(dict(auto=False, dailyBackup=False))
        center17.write(c.db.connection, "review50", dict(enabled=False, network=False))
        c.db.save_quotes([quote(S, name="云桥科技")])
    finally:
        c.db.close()


with ExitStack() as stack:
    browser = stack.enter_context(patch("PySide6.QtGui.QDesktopServices"))
    browser.openUrl.return_value = True
    for module in (web_bridge, core, timing, feeds):
        stack.enter_context(patch.object(module, "now", return_value=D))
    get = stack.enter_context(patch.object(feeds, "get_text", return_value=fixture()))
    model = stack.enter_context(
        patch("radar.ai.transport.chat", side_effect=AssertionError("offline test"))
    )
    run(
        "press50",
        r"""
const code='600519',read=async()=>{await open('profile50',{code,kind:'press'});await until(()=>q('.w50-press'))};
await read();
check(visible().includes('尚未取得个股资讯'),'no network on visit');
await shot('before');
await act('section','press');
await until(()=>all('.w50-press .w50-news').length===5,'all 5 articles');
check(!q('.w50-press a')&&!q('.w50-press img'),'no embedded remote links or media');
q('.w50-press').scrollIntoView();await shot('press');
await act('mentions','match');
await until(()=>all('.w50-press .w50-news').length===2,'exact name only');
check(q('.w50-press').innerText.includes('股东大会 & 会议纪要'),'escaped title');
await act('pressSource');
await act('pressMaterial');
const title=()=>q('#events29View [data-field=title]');
await until(()=>title()?.value==='云桥科技发布新产品','selected title');
check(q('[data-field=code]').value===code&&q('[data-field=source]').value.includes('14:23'),'symbol and source');
check(q('[data-field=body]').value===''&&!q('[data-ev29=ai]')?.checked,'no article text or AI');
await shot('material');
field('#events29View [data-field=title]','已有标题');
await read();await act('pressMaterial');
await until(()=>q('.ev29-confirm'),'ask before replacing');
await click('[data-ev29=keep]');
check(title().value==='已有标题','original kept');
await read();await act('pressMaterial');
await click('[data-ev29=replace]');
check(title().value==='云桥科技发布新产品','confirmed replacement');
await click('[data-ev29=analyze]');
await until(()=>q('[data-ev29=save]'),'local analysis');
await shot('review');
await open('profile50',{code,kind:'news'});
check(visible().includes('最近公告')&&!visible().includes('云桥科技发布新产品'),'news not disclosures');
""",
        prepare=prepare,
        configure=lambda win: win.updater.timer.stop(),
    )
    model.assert_not_called()
    get.assert_called_once_with(press50.URL.format("sh" + S))
    browser.openUrl.assert_called_once()
    assert browser.openUrl.call_args[0][0].toString() == DOC
