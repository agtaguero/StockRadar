"""Exercise the actual strategy form, range worker and day-by-day coverage in a fresh Qt demo."""

from tests.desktop.desktop_history30 import run_offline

SCRIPT = r"""
(async()=>{
  const q=s=>document.querySelector(s),wait=ms=>new Promise(r=>setTimeout(r,ms));
  const assert=(x,why)=>{if(!x)throw Error(why)};
  const until=async f=>{
    for(let i=0;i<180;i++){if(f())return;await wait(50)}
    throw Error('Timeout '+f);
  };
  const click=async sel=>{await until(()=>q(sel)&&!q(sel).disabled);q(sel).click()};
  const action=k=>click('[data-j30="'+k+'"]');
  const ready=()=>until(()=>q('#joint30View:not([aria-busy]) #joint30Form'));
  const input=(name,val)=>{
    const el=q('#joint30Form [name="'+name+'"]');
    el.value=val;
    el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}));
  };
  const shot=async name=>{
    for(const el of document.querySelectorAll('main,#j31Preview,.j31-range,.j31-factors,.j30-row')){
      assert(el.scrollWidth<=el.clientWidth+1,'overflow '+el.className);
    }
    assert(!/NaN|undefined/.test(q('main').innerText),'invalid text');
    document.activeElement?.blur();await wait(190);
    window.capture='range31-'+name;await until(()=>!window.capture);
  };
  const preview=async()=>{
    await action('checkRange');await ready();
    assert(q('#j31Preview')&&!q('[role=alert]'),'no result');
  };
  await until(()=>window.RadarUI?.state());
  RadarUI.navigate('joint30');await ready();
  await preview();
  assert(q('.j31-stats').innerText.includes('5,400 / 5,400'),'demo coverage');
  const bar=q('#j31Strip');bar.dispatchEvent(new KeyboardEvent('keydown',{key:'Home',bubbles:true}));
  assert(q('#j31Point').innerText.includes('2025-06-25'),'keyboard readout');
  await shot('full');
  input('pool','custom');assert(!q('#j31Preview'),'stale preview after pool change');
  input('codes','600519');
  const from=q('[name=start]').min;input('start',from);
  await preview();
  assert(q('[name=start]').value===from&&q('[data-j30=useRange]'),'unexpected automatic edit');
  await click('#j31Breakdown summary');await shot('suggestion');
  assert(q('.j31-gaps').innerText.includes(from),'warmup missing');
  await action('useRange');
  assert(q('[name=start]').value==='2025-04-25'&&!q('#j31Preview'),'date suggestion');
  await preview();assert(q('.j31-stats').innerText.includes('100.00%'),'suggestion usable');
  input('codes','600519,000999');assert(!q('#j31Preview'),'stale code');
  await preview();assert(q('.j31-stats').innerText.includes('50.00%')&&!q('[data-j30=useRange]'),'partial series');
  await shot('partial');
  input('value','1');assert(!q('#j31Preview'),'stale threshold');
  input('codes','000999');await preview();
  assert(q('#j31Preview').innerText.includes('0 / 159')&&!q('[data-j30=useRange]'),'empty series');
  await click('#j31Breakdown summary');await action('calendar');
  await until(()=>q('#c31Code')?.value==='000999');
  RadarUI.navigate('joint30');await ready();
  await action('reset');await action('checkRange');
  await action('stop');await ready();
  assert(q('#joint30View [role=alert]')?.innerText.includes('取消'),'cancel');
  assert((await RadarUI.call('joint30')).runs.length===0,'preview stored a report');
  input('pool','custom');input('codes','600519');
  input('start',from);await preview();await action('useRange');
  await click('[form=joint30Form]');
  await until(()=>q('.j30-summary'));
  assert(q('.j30-summary').innerText.includes('159 / 159'),'report consistency');
  assert((await RadarUI.call('joint30')).runs.length===1,'one real report');
  window.outcome='OK';
})().catch(e=>{
  window.capture='range31-error';
  window.outcome=e.message+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,560);
});
"""

if __name__ == "__main__":
    run_offline(SCRIPT)
    print("desktop_range31 OK")
