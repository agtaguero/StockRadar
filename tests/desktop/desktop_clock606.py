"""A wrong clock is visible on every live page, explained on request and cleared after correction."""

from datetime import datetime
from unittest.mock import patch

from radar.base import clock_check as clockcheck
from tests.support.desktop_kit import offline_libraries, run

ERROR = [75]


def prepare(folder):
    offline_libraries(folder)


def setup(win):
    bridge = win.bridge

    def adjust(message):
        if message.startswith("clock606:"):
            ERROR[0] = int(message.split(":")[1])
            bridge.poll()

    win.view.titleChanged.connect(adjust)


with (
    patch.object(clockcheck, "offset", lambda: ERROR[0]),
    patch("radar.app.web_bridge.now", return_value=datetime(2026, 12, 19, 10)),
    patch("radar.market.quotes.urlopen", side_effect=AssertionError("network")) as net,
    patch(
        "radar.market.calendar_updates.build_opener", side_effect=AssertionError("network")
    ) as calendar,
):
    run(
        "clock606",
        r"""
const tip=()=>q('#footer #clock606');
check(!tip(),'demo prices are fixed and need no clock notice');
await click('#tools [data-a=mode]');
await click('[data-a=switch][data-v=live]');
await until(()=>RadarUI.state().mode==='live');
await until(tip,'live notice');
for(const key of ['home','market50','star','wallet','cloud50','replay23','settings']){
  RadarUI.navigate(key,{});
  await until(()=>RadarUI.here()===key&&tip(),'notice on '+key);
  check(tip().innerText.includes('约慢 75 秒'),'label '+tip().innerText);
  const box=tip().getBoundingClientRect();
  check(box.width>40&&box.right<=innerWidth&&box.bottom<=innerHeight+1,'visible on '+key);
}
RadarUI.navigate('home',{});await until(()=>RadarUI.here()==='home'&&tip());
await shot('notice');
tip().focus();check(document.activeElement===tip(),'keyboard focus');
await click('#clock606');
await until(()=>q('#overlay [role=dialog]')?.innerText.includes('自动校时'));
check(q('#overlay').innerText.includes('不会修改系统时间'),'explain');
await shot('dialog');
await click('#overlay .primary');check(!q('#overlay [role=dialog]'),'closed');
document.title='clock606:-300';
await until(()=>tip()?.innerText.includes('约快 5 分钟'),'direction');
document.title='clock606:0';
await until(()=>!tip(),'cleared after correction');
""",
        prepare=prepare,
        configure=setup,
    )
    net.assert_not_called()
    calendar.assert_not_called()
