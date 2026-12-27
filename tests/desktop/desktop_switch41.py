"""A click during a mode switch should apply only to the destination library."""

from unittest.mock import patch

from radar.app.core import Core
from radar.market.store import Store
from tests.support.desktop_kit import run


@patch("radar.app.core.Store", Store)
def seed(path):
    c = Core(path)
    c.switch("live")
    c.db.configure(dict(auto=False, dailyBackup=False))
    c.switch("demo")
    c.db.configure(dict(dailyBackup=False))
    c.db.close()


failures = ["live.sqlite3", "demo.sqlite3", "live.sqlite3"]


def fail_target(path, **kwargs):
    if failures and path.endswith(failures[0]):
        failures.pop(0)
        raise OSError("failure")
    return Store(path, **kwargs)


with patch("radar.app.core.Store", side_effect=fail_target):
    run(
        "switch41",
        r"""
await until(()=>!RadarUI.state().jobs.length);
await open('account37');
await act('sample');enter('confirm',true);
const commit=q('main [data-submit=confirm] button[type=submit]');
await click('[data-a=mode]');await click('[data-a=switch][data-v=live]');
await until(()=>!q('#shell').inert&&q('#toast').innerText.includes('已保留原行情库'));
check(RadarUI.state().mode==='demo'&&commit.isConnected&&q('[name=confirm]').checked,'restore preview');
await shot('retry');
const change=async(mode,first,last)=>{
  await click('[data-a=mode]');
  const button=q('[data-a=switch][data-v='+mode+']');
  check(button,'mode');
  button.click();
  check(q('#shell').inert,'old form not blocked');
  if(mode==='live')commit.click();
  q('aside [data-section='+first+']').click();
  q('aside [data-section='+last+']').click();
  await until(()=>RadarUI.state().mode===mode&&!q('#shell').inert);
  check(RadarUI.here()===q('aside [data-section='+last+']').dataset.v,'last navigation kept '+RadarUI.here());
  await until(()=>!RadarUI.state().jobs.length);
};
await change('live','today','review');
await open('profile40');check(visible().includes('尚无买入'),'live remains empty');
// Refusing the target library after authorization has been revoked must reset the old editor.
RadarUI.navigate('model29',{from:'cloud50'});
const provider=id=>'#m29-root [data-m29=provider][data-id='+id+']';
await click(provider('openai'));
await until(()=>q('#m29-key'),'trading draft');
const password=q('#m29-key');
field('#m29-key','revoked-local-test');
await click('[data-a=mode]');await click('[data-a=switch][data-v=demo]');
await until(()=>!q('#shell').inert&&q('#toast').innerText.includes('已保留原行情库'),'failed switch');
check(RadarUI.live()&&!password.isConnected&&!password.value,'stale private draft after reset');
await click(provider('qwen'));
await until(()=>q(provider('qwen'))?.getAttribute('aria-pressed')==='true','replacement usable');
check(q('#m29-root').dataset.purpose==='cloud50'&&!q('#m29-key').value&&!q('#m29-enabled').checked,
      'restored editor lost purpose or retained a credential');
await change('demo','pick','holdings');
await open('profile40');check(visible().includes('尚无买入'),'demo remains empty');
await shot('isolated');
// Returning to a subscription shortcut keeps its provider, without authorizing it.
RadarUI.navigate('model29',{from:'lab55',provider:'chatgpt'});
await until(()=>q('[data-m29=plan-login]'),'subscription shortcut');
const original=q('[data-m29=plan-login]');
await click('[data-a=mode]');await click('[data-a=switch][data-v=live]');
await until(()=>!q('#shell').inert&&!original.isConnected&&q(provider('chatgpt')),'shortcut restored');
check(!RadarUI.live()&&q('[data-m29=back]').innerText.includes('历史实验'),'lost history context');
check(q(provider('chatgpt')).getAttribute('aria-pressed')==='true'&&q('[data-m29=plan-login]'),
      'lost preferred subscription on failure');
""",
        prepare=seed,
    )
