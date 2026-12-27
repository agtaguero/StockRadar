"""Test the first-use flow and the separation of daily settings and paid requests."""

from contextlib import ExitStack
from unittest.mock import patch

from radar.app import core, web_bridge
from radar.base import timing
from radar.market import quotes as feeds
from radar.market import snapshots
from tests.support.desktop_kit import offline_libraries, run
from tests.unit.test_daily50 import D


def pending(previous, local, token, progress):
    progress("测试清单 · 等待服务")
    token.wait(10)
    raise InterruptedError


with ExitStack() as stack:
    for module in (web_bridge, core, feeds, timing):
        stack.enter_context(patch.object(module, "now", return_value=D))
    stack.enter_context(
        patch.object(feeds, "get_text", side_effect=AssertionError("Unexpected network"))
    )
    stack.enter_context(patch.object(snapshots, "discover", side_effect=pending))
    run(
        "dailysetup50",
        r"""
const action=v=>'#overlay [data-v="'+v+'"]';
const option=async v=>{await click(action(v));await until(()=>!q('.w50-options[aria-busy]'))};
const selected=v=>q(action(v))?.getAttribute('aria-pressed')==='true';
const entries=()=>all('aside [data-section]').map(a=>a.dataset.section).join();
const eight='today,market,watch,holdings,review,pick,lab,setup';
const settings=async()=>{await click('#tools [data-a=dailySettings50]');await until(()=>q('.w50-options'))};
await until(()=>q('.welcome41'));
check(all('main button').filter(b=>b.getClientRects().length).length===3,'one question');
check(entries()===eight,'eight entries '+entries());
check(q('#nav').scrollHeight<=q('#nav').clientHeight+2,'entries fit without scrolling');
await shot('welcome');
const pins=JSON.stringify(RadarUI.state().preferences35.pins);
await settings();
check(!q(action('review.full'))&&q(action('live')),'demo only');
check(!q('#overlay [data-v^="nav."]'),'one navigation, no mode to choose');
check(JSON.stringify(RadarUI.state().preferences35.pins)===pins,'existing pins');
await shot('demo');
await click('#overlay [data-a=close]');
await settings();
await option('live');
await until(()=>RadarUI.live()&&!q('#shell').inert&&!q('.w50-options'));
check(entries()===eight,'new live default');
await shot('first-live');
await click('.w50-intro [data-a=dailySettings50][data-v=review]');
check(selected('review.local')&&!q(action('extra.yes')),'review shortcut');
await click('#overlay [data-a=close]');
await until(()=>!RadarUI.state().jobs.includes('close50'),'local review complete');
await click('#firstWide50 [data-a=startMarket50]');
await until(()=>q('#firstState50').innerText.includes('测试清单'),'market progress');
await click('#firstWide50 [data-a=stopMarket50]');
await until(()=>q('#firstState50').innerText.includes('已停止')&&!RadarUI.state().jobs.includes('wide50'),'stop');
check(!RadarUI.state().workBadge50.config.network,'manual load leaves schedule alone');
await settings();
check(selected('auto.no')&&selected('review.local'),'isolated defaults');
await option('auto.yes');check(selected('auto.yes')&&RadarUI.state().config.auto,'auto on');
check(selected('rate.0'),'keep existing quote interval');
await option('rate.5');check(selected('rate.5')&&RadarUI.state().workBadge50.viewport.seconds===5,'fast page');
await option('rate.10');check(selected('rate.10'),'ten seconds');
await option('rate.0');check(selected('rate.0'),'follow personal interval');
await option('auto.no');check(selected('auto.no')&&!RadarUI.state().config.auto,'auto off');
await option('review.full');
check(selected('review.local')&&!RadarUI.state().workBadge50.config.network,'no network before consent');
await shot('consent');
await option('review.cancel');check(!q(action('review.accept')),'cancel');
await option('review.full');await option('review.accept');
check(RadarUI.state().workBadge50.config.network&&selected('review.full'),'scheduled');
check(!RadarUI.state().workBadge50.config.expand&&selected('extra.no'),'no background extension');
await option('extra.yes');
check(q('.w50-accept').innerText.includes('100 只日线')&&selected('extra.no'),'no expansion without confirmation');
await shot('extra-consent');
await option('extra.cancel');
await option('extra.yes');await option('extra.accept');
check(selected('extra.yes')&&RadarUI.state().workBadge50.config.expand,'extended close');
await option('extra.no');
check(selected('extra.no')&&selected('review.full'),'stop extension only');
await option('review.off');check(!RadarUI.state().workBadge50.config.enabled&&selected('review.off'),'disabled');
await option('review.full');
await click('.w50-accept details summary');
await option('extra.accept');
check(selected('extra.yes')&&selected('review.full'),'single consent bundle');
await option('review.local');
check(!RadarUI.state().workBadge50.config.expand,'cancel schedule');
check(selected('scope.main'),'live starts on main boards');
await option('scope.all');
check(RadarUI.state().config.growth&&RadarUI.state().config.tech&&selected('scope.all'),'all boards');
await option('scope.growth');check(RadarUI.state().config.growth&&!RadarUI.state().config.tech,'growth only');
await option('scope.tech');check(!RadarUI.state().config.growth&&RadarUI.state().config.tech,'tech only');
check(!RadarUI.state().config.auto&&selected('review.local'),'preserve preferences');
await shot('preferences');
check(!RadarUI.state().cloudBadge50?.id,'no paid tasks');
await option('cloud50');await ready('cloud50');
check(!q('.w50-options'),'navigate');
await click('#nav [data-v=home]');await settings();
check(selected('review.local'),'restored');
await option('settings');await until(()=>RadarUI.here()==='settings');
await click('[data-a=mode]');await click('[data-a=switch][data-v=demo]');
await until(()=>!RadarUI.live()&&!q('#shell').inert);
check(entries()===eight,'same entries in both libraries');
await settings();check(selected('scope.growth'),'board settings isolated');
await click('#overlay [data-a=close]');
for(const page of ['market50','profile50','review50','ideas50']){
  await open(page,page==='profile50'?{code:'300308'}:{});
  if(page==='profile50')check(visible().includes('300308'),'demo stock');
  await click('main [data-a=switchDesk50]');
  await until(()=>RadarUI.live()&&!q('#shell').inert);
  await ready(page);
  check(RadarUI.here()===page&&!visible().includes('300308')&&!visible().includes('示例数据'),'new library only '+page);
  check(!RadarUI.state().workBadge50.config.network&&!RadarUI.state().cloudBadge50?.id,'no new consents');
  await click('#tools [data-a=mode]');await click('[data-a=switch][data-v=demo]');
  await until(()=>!RadarUI.live()&&!q('#shell').inert);
  check(RadarUI.here()==='home','top menu respects home preference');
}
""",
        welcome=True,
        prepare=offline_libraries,
        configure=lambda win: win.updater.timer.stop(),
    )
