"""Exercise a *trusted* DEB in a disposable profile. Default run is entirely offline.

The test adds click instrumentation only to a temporary copy of the UI.
--close YYYY-MM-DD opts in to a manual public quote refresh during a market closure.
"""

import argparse
import json
import os
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from datetime import date
from pathlib import Path

from tests.release.verify_release import DEBIAN, DEFAULT, VERSION, check

BEFORE = r"""
;(async()=>{
 const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
 const check=(ok,label)=>{if(!ok)throw Error(label)};
 const el=s=>document.querySelector(s);
 const until=async (fn,label)=>{for(let i=0;i<500;i++){if(fn())return;await wait(75)}throw Error('timeout '+label)};
 const click=async s=>{await until(()=>el(s)&&!el(s).disabled&&!el(s).closest('[inert]'),s);el(s).click();await wait(110)};
 const goto=async k=>{
   RadarUI.navigate(k);
   await until(()=>el('#'+k+'View:not([aria-busy])'),'open '+k);
   await wait(130);check(!el('main .sr-alert')?.innerText,'error '+k);
 };
 try{
   await until(()=>window.RadarUI?.state(),'ready');
   const {call,state}=RadarUI;
   const text=()=>el('main').innerText;
   const guard=await call('vault41');
   check(!guard.protected&&!guard.active&&guard.version==='@VERSION@','profile');
   check(!(await call('ai29')).settings.enabled,'AI default');
   check(!(await call('focus34')).cfg.enabled,'monitor default');
   check(!(await call('collector41')).cfg.enabled,'collector default');
   check(!(await call('schedule31')).enabled,'maintenance default');
"""
AFTER = r"""
   console.error('FLOW41 OK');
 }catch(e){console.error('FLOW41 FAIL '+e.message+' '+e.stack)}
})();
"""
DEMO = r"""
   check(!RadarUI.live(),'mode');
   await click('.welcome41 [data-a=startGuide41]');
   await until(()=>el('#guideBody h2'),'guide');
   check(el('#guideBody h2').innerText==='第一次打开','welcome');
   await click('[data-guidego=account37]');
   await click('main [data-do=sample]');
   await click('main [name=confirm]');
   await click('main [data-submit=confirm] button[type=submit]');
   await click('main [data-do=go][data-value*=profile40]');
   await until(()=>text().includes('优先复查'),'review');
   check(text().includes('591.42'),'account balance');
   for(const key of ['cockpit35','facts41','calendar38','forward36','rights33','lab39']){
     await goto(key);
     if(key==='calendar38')await click('[data-do=example]');
     if(key==='forward36')await until(()=>text().includes('正收益占比'),'tracking');
   }
   await click('[data-submit=run] button[type=submit]');
   await until(()=>text().includes('日末权益'),'minute report');
   await goto('replay32');
   const options={rights:'known',facts:'strict',scale:'wide'};
   for(const [name,value] of Object.entries(options)){
     const field=el('main select[name='+name+']');
     field.value=value;field.dispatchEvent(new Event('change',{bubbles:true}));
   }
   await click('[data-r32=run]');
   await until(()=>el('#r32Detail'),'historical pool');
   check(text().includes('权益对照')&&text().includes('关键状态齐全'),'research settings');
   const id=(await call('replay32')).runs[0].id;
   const {params}=await call('reportReplay32',{id});
   for(const [name,value] of Object.entries(options))check(params[name]===value,'stored '+name);
   await goto('vault41');
   document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'F1',bubbles:true,cancelable:true}));
   await until(()=>el('.help41 h2'),'context help');
   check(el('.help41 article h2').textContent.includes('密码'),'help target');
"""
LIVE = r"""
   check(RadarUI.live() && state().phase==='上次收盘' && state().calendar.previousVerified
      && state().calendar.previous==='@CLOSE@','requires verified previous close');
   await click('main [data-a=refresh]');
   await until(()=>state().quotes.length>=22,'quotes');
   await until(()=>!state().jobs.length,'finalization');
   await until(()=>el('main [data-code]'),'home page');
   check(!el('main [data-a=lastCloseHelp41]'),'no quotes');
"""


def scenario(close):
    return LIVE.replace("@CLOSE@", close.isoformat()) if close else DEMO


def exercise(program, home, live):
    home.mkdir(mode=0o700)
    (home / "runtime").mkdir(mode=0o700)
    (home / "mode").write_text("live" if live else "demo")
    with (program / "_internal/ui/shared/app.js").open("a") as handle:
        handle.write(BEFORE.replace("@VERSION@", VERSION) + scenario(live) + AFTER)
    env = dict(os.environ, HOME=str(home), STOCKRADAR_HOME=str(home), QT_QPA_PLATFORM="offscreen")
    for k in ("CONFIG_HOME", "DATA_HOME", "CACHE_HOME", "STATE_HOME", "RUNTIME_DIR"):
        env["XDG_" + k] = str(home / k.split("_")[0].lower())
    log = home / "console.log"
    with (
        log.open("w") as f,
        subprocess.Popen(
            [program / "StockRadar"], cwd=home, env=env, stdout=f, stderr=subprocess.STDOUT
        ) as proc,
    ):
        try:
            deadline = time.monotonic() + 150
            while proc.poll() is None and time.monotonic() < deadline:
                if "FLOW41 " in log.read_text(errors="replace"):
                    break
                time.sleep(0.25)
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=10)
    text = log.read_text(errors="replace")
    check("FLOW41 OK" in text and "FLOW41 FAIL" not in text, text[-1800:])


def validate(home, close):
    platform = "Windows" if os.name == "nt" else "DEB"
    path = home / ("live.sqlite3" if close else "demo.sqlite3")
    check(not (home / ("demo.sqlite3" if close else "live.sqlite3")).exists(), "library isolation")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "integrity")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
        if close:
            quotes = [json.loads(r[0]) for r in db.execute("SELECT data FROM quotes")]
            check(len(quotes) == 22, f"报价 {len(quotes)} / 22")
            for q in quotes:
                row = db.execute(
                    "SELECT close,finalized FROM bars WHERE code=? AND date=?", (q["code"], str(close))
                ).fetchone()
                check(
                    q["time"][:10] == str(close) and q["time"][11:] >= "15:00:00" and q["volume"] > 0,
                    (q["code"], q["time"]),
                )
                check(row and row[1] and abs(row[0] - q["price"]) <= 1e-5, q["code"])
            print(f"{platform} {close} · 22 只股票与指数的时间、报价和确认日线均匹配")
        else:
            for table, count in (
                ("fills37", 10),
                ("runs39", 1),
                ("replay32_runs", 1),
                ("replay32_rows", 120),
            ):
                check(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == count, table)
            print(platform, "· 离线引导、默认权限、个人账本、日历、推荐、分钟及历史池回测通过")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=DEFAULT)
    parser.add_argument(
        "--close", type=date.fromisoformat, help="仅在盘前或休市时联网检查公开行情，指定预期的上一交易日"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="stockradar-flow-") as tmp:
        root = Path(tmp)
        subprocess.run(["dpkg-deb", "-x", args.folder / DEBIAN, root], check=True)
        exercise(root / "opt/stockradar", root / "profile", args.close)
        validate(root / "profile", args.close)
