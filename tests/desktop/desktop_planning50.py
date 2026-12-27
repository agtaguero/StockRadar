"""Roll an open, idle live desktop across market boundaries with no external requests."""

from contextlib import ExitStack
from datetime import datetime
from unittest.mock import patch

from radar.ai import session_controller as cloud50
from radar.ai import transport as transport29
from radar.app import core, desktop_window, web_bridge
from radar.base import timing
from radar.market import data_center as center17
from radar.market import quotes as feeds
from tests.support.desktop_kit import Core, run
from tests.unit.test_cloud50 import SECRET, at

CLOCK = at(hms="09:29:58")
BRIDGE = []
CANCELLED = []
original = desktop_window.LocalPage.javaScriptConsoleMessage


def prepare(path):
    (path / "mode").write_text("live")
    c = Core(path)
    try:
        c.db.configure(dict(auto=False, dailyBackup=False))
        center17.write(c.db.connection, "review50", dict(enabled=False, network=False))
    finally:
        c.db.close()


def setup(win):
    win.updater.timer.stop()
    BRIDGE.append(win.bridge)
    win.bridge.plus.desks[cloud50].models.request(
        "saveModel29", dict(provider="openai", model="gpt-4o-mini", enabled=True, cloud=True, key=SECRET)
    )


def advance(page, level, message, *args):
    global CLOCK
    if message == "discard50":
        CANCELLED.append(BRIDGE[0].plus.desks[cloud50].ticket is None)
        return
    if not message.startswith("clock50 "):
        return original(page, level, message, *args)
    CLOCK = datetime.fromisoformat(message[8:])
    BRIDGE[0].poll()


with ExitStack() as stack:
    for module in (web_bridge, core, timing, feeds):
        stack.enter_context(patch.object(module, "now", side_effect=lambda: CLOCK))
    stack.enter_context(patch.object(desktop_window.LocalPage, "javaScriptConsoleMessage", advance))
    net = stack.enter_context(patch.object(feeds, "get_text", side_effect=AssertionError("offline")))
    chat = stack.enter_context(patch.object(transport29, "chat", side_effect=AssertionError("cloud")))
    run(
        "planning50",
        r"""
await until(()=>RadarUI.live());await open('cloud50');
const tick=iso=>console.log('clock50 '+iso);
const dates=()=>all('#dates50 b').map(el=>el.innerText);
const send='form[data-submit=consent] [type=submit]';
const preview='form[data-submit=preview] [type=submit]';
check(dates()[0]==='12-14'&&!q('input[name=full]'),'initial');
enter('capital','125000');enter('strictCoverage',true);enter('requests','20');
check(!q(preview).disabled,'ready');
await submit('preview');enter('costs',true);check(!q(send).disabled,'first consent');
tick('2026-12-14 09:30:02');
await until(()=>q('#expiredPlan50')?.innerText.includes('已过期'));
check(!q(send)&&!q('input[name=costs]'),'withdraw old consent');
await shot('expired');
await act('cancel');check(q('input[name=full]')&&!q('input[name=full]').checked,'partial day');
check(dates()[0]==='12-14'&&q('#dates50').innerText.includes('已开盘'),'open');
check(q('input[name=capital]').value==='125000'&&q('input[name=strictCoverage]').checked,'draft after expiration');
enter('full',true);check(dates()[0]==='12-15','next full');
await submit('preview');check(!q('input[name=costs]').checked&&q(send).disabled,'fresh consent');
enter('costs',true);tick('2026-12-14 09:35:03');
await until(()=>!q(send));
await act('cancel');
check(q('input[name=full]').checked,'still next full');
await submit('preview');enter('costs',true);await act('cancel');console.log('discard50');
await submit('preview');enter('costs',true);await open('market50');console.log('discard50');
await open('cloud50');check(!q(send)&&q('input[name=full]').checked,'fresh plan after navigation');
const amount=q('input[name=capital]');
amount.focus();enter('capital','126000');
tick('2026-12-14 14:50:02');await until(()=>!q('input[name=full]'));
check(dates()[0]==='12-15'&&amount.isConnected&&document.activeElement===amount,'late day');
tick('2026-12-19 14:15:03');await until(()=>dates()[0]==='12-21');
check(amount.isConnected&&document.activeElement===amount,'focus on weekend');
tick('2027-12-29 09:31:00');await until(()=>q('#dates50').innerText.includes('2028'));
check(!dates().length&&q(preview).disabled&&q('#dates50 [data-do=go]'),'unverified annual calendar');
check(amount.value==='126000'&&amount.isConnected&&document.activeElement===amount,'retained input');
check(q('input[name=requests]').value==='20'&&q('input[name=strictCoverage]').checked,'retained limits');
q('#dates50').scrollIntoView({block:'center'});await shot('calendar');
check(!RadarUI.state().cloudBadge50.id&&!visible().includes('fixture-session-credential'),'no leak');
""",
        prepare=prepare,
        configure=setup,
    )
    assert CANCELLED == [True, True], CANCELLED
    chat.assert_not_called()
    net.assert_not_called()
