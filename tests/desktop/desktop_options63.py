"""Local-only acceptance of the combined preferences, update editor and backup routes."""

from unittest.mock import patch

from radar.app.core import Core
from radar.base import channels as channels34
from radar.market import quotes as feeds
from radar.workers import collector as collector41
from radar.workers import monitor_worker as sentinel34
from tests.support.desktop_kit import run


def prepare(folder):
    c = Core(folder)
    try:
        c.switch("live")
        c.db.configure({"auto": False, "dailyBackup": False})
        c.db.watch("600036", "自选")
        c.db.position("000001", 12, 100)
        c.db.watch("600519", "黑名单")
        channels34.write(
            folder / collector41.CONFIG,
            dict(collector41.DEFAULT, enabled=True, scope="watch", time="18:42", minutes=True),
        )
    finally:
        c.db.close()


with (
    patch.object(sentinel34, "start", return_value=None),
    patch.object(feeds, "get_text", side_effect=AssertionError("unexpected network request")) as fetch,
):
    run(
        "options63",
        r"""
const task=k=>click('#subnav [data-v="'+k+'"]:not([data-mode62])');
const mode=k=>click('#subnav [data-mode62][data-v="'+k+'"]');
const settingsReady=()=>until(()=>q('#schedule31View:not([aria-busy]) #s31Enabled'),'update settings');
const config=async()=>await RadarUI.call('schedule31');
const saved=()=>until(()=>q('#schedule31View:not([aria-busy]) #s31Note')?.innerText==='设置已保存','save feedback');
const button=key=>'[data-s31='+key+']';
const option=key=>'#daily63 [data-v="'+key+'"]';
const visibleFields=selector=>all(selector+' :is(input,select,textarea)').filter(el=>el.clientHeight&&!el.closest('[hidden],details:not([open])'));
const checkForm=selector=>{
  check(visibleFields(selector).length<=6,'too many fields '+selector);
  for(const el of all('#prefs63,#prefs63 .seg,#prefs63 section,#s31Editor,#s31Editor .s31-row,#subnav'))
    check(!el.clientWidth||el.scrollWidth<=el.clientWidth+2,'overflow '+el.id+' '+el.className);
};
const switchMode=async name=>{
  await click('[data-a=mode]');await click('[data-a=switch][data-v='+name+']');
  await until(()=>RadarUI.state().mode===name&&!q('#shell').inert);
};
const events=[],real=RadarUI.call;
RadarUI.call=(name,args={})=>{
 if(['saveCollector41','saveSchedule31','saveUpdates63','retryCollector41','schedule50','refresh30','repair63'].includes(name))events.push(name);
 return real(name,args);
};
await click('aside [data-section=setup]');
await until(()=>q('#quality30View:not([aria-busy]) .summary63'));
check(q('#checks63').hidden&&q('.summary63 h2').innerText==='有 10 项需要处理','summary');
check(RadarUI.Menu61.keys(RadarUI.Menu61.of('quality30')).includes('tools'),'backup reachable');
await task('schedule31');await settingsReady();checkForm('#s31Editor');
check(q('#s31Enabled').checked&&q('#s31Background').checked,'old worker retained');
check(q('#s31Minutes').checked&&q('#s31Hour').value==='18'&&q('#s31Minute').value==='42','old inputs');
check(q('#s31Total').textContent==='1 只'&&!events.length,'reading older settings is passive');
await shot('old');
await click('#s31Background');await click(button('undo'));
check(q('#s31Background').checked&&!events.length,'undo without writes');
await click('#s31Background');await click(button('save'));await saved();
const fg=await config();
check(fg.enabled&&!fg.updates.selection.background&&fg.time==='18:42','foreground only');
await click('#s31Background');
check(q(button('save')).disabled&&!q('#s31Consent').checked,'no carried consent');
await click('#s31Consent');await click('[data-s31=scope][data-id=all]');
check(q('#s31Total').textContent==='2 只'&&!q('#s31Consent').checked,'scope revokes consent');
field('#s31Hour','17');await click('#s31Options');await click('#s31Ledger');await click('#s31Options');
await click('#s31Consent');await click(button('reload'));await settingsReady();
check(q('#s31Hour').value==='17'&&q('#s31Ledger').checked,'draft on refresh');
await mode('collector41');await ready('collector41');
check(!q('input[name=enabled]')&&!q('[data-submit=save]'),'one update editor');
await mode('schedule31');await settingsReady();
check(!q('#s31Consent').checked&&q(button('save')).disabled,'fresh consent when returning');
checkForm('#s31Editor');
check(q(button('save')).getBoundingClientRect().bottom<=q('main').getBoundingClientRect().bottom+1,'save in view');
await shot('authorize');
await click('#s31Consent');await click(button('save'));await saved();
const bg=await config();check(!bg.enabled&&bg.updates.selection.background&&bg.updates.selection.ledger,'independent only');
await click('#s31Enabled');await click(button('save'));await saved();
check(!(await config()).updates.selection.enabled,'opt out');
check(events.join()===Array(3).fill('saveUpdates63').join(),'no implicit data or AI actions '+events);

await task('settings');await until(()=>q('#daily63'));
checkForm('#prefs63');
const before=RadarUI.state().config.minScore;
const score=before===83?85:83;
enter('minScore',score);enter('interval','120');
await click(option('scope.all'));await until(()=>!q('#daily63[aria-busy]'));
check(RadarUI.state().config.growth&&RadarUI.state().config.tech,'daily setting saved');
check(+q('main [name=minScore]').value===score&&RadarUI.state().config.minScore===before,'unsaved form preserved');
await click(option('review.full'));
check(document.activeElement===q(option('review.cancel')),'keyboard focus on cancel');
await click(option('review.cancel'));
check(!q('.w50-accept')&&document.activeElement===q(option('review.local')),'denied and restored focus');
check(!events.includes('schedule50')&&!RadarUI.state().workBadge50.config.network,'no cloud or market consent');
await click('[data-form=settings] .primary');
await until(()=>RadarUI.state().config.minScore===score,'saved');
check(RadarUI.state().config.interval===120&&RadarUI.state().config.tech&&RadarUI.state().config.growth,'no stale overwrite');
check(!RadarUI.state().config.auto&&q('#daily63').innerText.includes('120 秒'),'cadence refreshed');
q('main').scrollTop=0;
await shot('preferences');
await task('vault41');await ready('vault41');await act('tab','layout');checkForm('#vault41View');
await click('[data-fold62=keys63] summary');
check(q('main [name=quick5]').clientHeight>0,'all shortcuts preserved');
await act('tab','backup');
await click('main [data-do=go][data-value*="backups"]');
await until(()=>q('main [data-a=dailyBackup]'),'daily backup');
check(q('main [data-a=toolSection].on').dataset.v==='backups'&&!RadarUI.state().config.dailyBackup,'correct backup route');
await shot('backup');
await click('[data-a=transfer63][data-v=vault41]');await ready('vault41');
check(q('[data-do=portable41]')&&q('[data-do=restore41]'),'whole library transfer');
await mode('tools');await until(()=>q('main [data-a=dailyBackup]'));
await click('[data-a=transfer63][data-v=runtime60]');await ready('runtime60');
check(q('[data-do=tab60][data-value=sync].on'),'selective transfer');
await mode('tools');await until(()=>q('main [data-a=dailyBackup]'));
await click('main [data-a=toolSection][data-v=health]');
check(q('main [data-a=runQuality]')&&q('main [data-a=startLogin]'),'checks reachable');
await mode('runtime60');await ready('runtime60');await mode('tools');
await until(()=>q('main [data-a=dailyBackup]'),'direct link always opens backups');
await switchMode('demo');await click('aside [data-section=setup]');await task('schedule31');await settingsReady();
check(q('#s31Enabled').disabled&&!q('#s31Enabled').checked,'demo isolated');
await task('settings');checkForm('#prefs63');
check(!q(option('review.full')),'no network in demo');
await shot('example');await switchMode('live');await click('aside [data-section=setup]');await task('settings');
check(+q('[name=minScore]').value===score&&q(option('scope.all')).getAttribute('aria-pressed')==='true','live settings retained');
check(!RadarUI.state().config.auto&&!RadarUI.state().config.dailyBackup,'no auto changes');
check(events.length===3,'no side effects on re-entry');
""",
        prepare=prepare,
        timeout=105000,
    )
    fetch.assert_not_called()
