"""A click during a mode switch should apply only to the destination library."""

from unittest.mock import patch

from desktop_kit import run

from radar.core import Core
from radar.store import Store


@patch("radar.core.Store", Store)
def seed(path):
    c = Core(path)
    c.switch("live")
    c.db.configure(dict(auto=False, dailyBackup=False))
    c.switch("demo")
    c.db.configure(dict(dailyBackup=False))
    c.db.close()


attempts = []


def fail_first(path, **kwargs):
    if path.endswith("live.sqlite3") and not attempts:
        attempts.append(path)
        raise OSError("failure")
    return Store(path, **kwargs)


with patch("radar.core.Store", side_effect=fail_first):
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
  await click('#nav [data-a=allPages41]');
  await click('[data-a=mode]');
  const button=q('[data-a=switch][data-v='+mode+']');
  check(button,'mode');
  button.click();
  check(q('#shell').inert,'old form not blocked');
  if(mode==='live')commit.click();
  q('aside [data-v='+first+']').click();
  q('aside [data-v='+last+']').click();
  await until(()=>RadarUI.state().mode===mode&&!q('#shell').inert);
  check(RadarUI.here()===last,'last navigation kept '+RadarUI.here());
  await until(()=>!RadarUI.state().jobs.length);
};
await change('live','home','quality30');
await until(()=>q('#quality30View .empty h2'));
await open('profile40');check(visible().includes('尚无买入'),'live remains empty');
await change('demo','rules21','schedule31');await until(()=>q('#s31Enabled'));
await open('profile40');check(visible().includes('尚无买入'),'demo remains empty');
await shot('isolated');
""",
        prepare=seed,
    )
