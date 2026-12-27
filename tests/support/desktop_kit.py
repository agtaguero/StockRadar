"""Isolated Qt WebEngine interactions for the personal research pages."""

import json
import os
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

import radar

# The comparison harness also runs on the installed 6.3.0 baseline.
if (Path(radar.__file__).parent / "app/desktop_window.py").is_file():
    from radar.app.core import Core
    from radar.app.desktop_window import LocalPage as LocalPage
    from radar.app.desktop_window import Window
    from radar.app.diagnostics import VERSION as VERSION
else:
    from radar.safety41 import VERSION as VERSION

    from main import Core, Window
    from main import LocalPage as LocalPage

if os.name == "nt" and (Path(sys.executable).parent / "python313._pth").is_file():
    root = Path(sys.executable).resolve().parents[1] / "app"
    for module in ("radar", Core.__module__, Window.__module__):
        assert Path(sys.modules[module].__file__).resolve().is_relative_to(root)

PRELUDE = r"""
(async()=>{
const q=s=>document.querySelector(s),all=s=>[...document.querySelectorAll(s)];
const delay=ms=>new Promise(r=>setTimeout(r,ms));
const check=(ok,why)=>{if(!ok)throw Error(why)};
const until=async(f,label='')=>{for(let i=0;i<450;i++){if(f())return;await delay(40)}throw Error('timeout '+(label||f))};
await until(()=>window.RadarUI&&RadarUI.state());
if(!window.keepWelcome){
  // Most tours start behind the one-time choice. Tests of that choice pass welcome=True.
  await until(()=>q('#home471')||RadarUI.here()!=='home','first page');
  const later=q('[data-a=dismissGuide41]');
  if(later){later.click();await until(()=>!q('.welcome41'),'welcome dismissed');}
}
const visible=()=>q('main').innerText;
const ready=async key=>{await until(()=>q('#'+key+'View:not([aria-busy])')&&!q('#'+key+'View .sr-body .sr-empty:only-child')?.innerText.includes('正在读取'),key);await delay(70)};
const open=async(key,params={})=>{RadarUI.navigate(key,params);await ready(key)};
const click=async selector=>{await until(()=>q(selector)&&!q(selector).disabled,selector);q(selector).click();await delay(75)};
const act=async(key,value)=>{await click('main [data-do="'+key+'"]'+(value===undefined?'':'[data-value="'+value+'"]'));await until(()=>!q('main .studio[aria-busy]'))};
const field=(selector,v)=>{const t=q(selector);check(t,'field '+selector);if(t.type==='checkbox')t.checked=v;else t.value=v;
 for(const k of ['input','change'])t.dispatchEvent(new Event(k,{bubbles:true}));};
const enter=(name,v)=>field('main [name="'+name+'"]',v);
const submit=async name=>{await click('main [data-submit="'+name+'"] button[type=submit]');await until(()=>!q('main .studio[aria-busy]'));};
const shot=async(name,allowError=false)=>{
 await delay(120);
 document.activeElement?.blur();q('#toast').textContent='';
 check(!/undefined|NaN|\[object Object\]/.test(visible()),'invalid content');
 check(!q('path[d="undefined"]'),'missing icon');
 if(!allowError)check(!q('.sr-alert')?.innerText,'unexpected error '+q('.sr-alert')?.innerText);
 for(const el of all('main,.studio,.sr-block,.sr-grid,.sr-split,.sr-line,.sr-inline,.sr-stats,.sr-field,.sr-body,.sr-tabs')){
   if(el.clientWidth)check(el.scrollWidth<=el.clientWidth+2,'overflow '+el.className+' '+el.scrollWidth+' / '+el.clientWidth+' '+el.innerText.slice(0,150));
 }
 window.capture=name;await until(()=>!window.capture);
};
"""
ENDING = r"""
window.answer='OK';
})().catch(e=>{window.capture='error';window.answer=String(e)+' '+e.stack+' '+document.querySelector('main').innerText.slice(0,950)});
"""


def start_when_ready(page, script, poll):
    """A cold WebEngine may still be on about:blank when a fixed delay expires."""

    def check():
        page.runJavaScript(
            "document.readyState==='complete' && !!window.RadarUI?.state?.()",
            launch,
        )

    def launch(ready):
        if ready:
            page.runJavaScript(script)
            QTimer.singleShot(100, poll)
        else:
            QTimer.singleShot(100, check)

    QTimer.singleShot(100, check)


def offline_libraries(folder):
    """Keep a tour of the empty live library offline, including during real trading hours."""
    core = Core(folder)
    try:
        core.switch("live")
        core.db.configure({"auto": False, "dailyBackup": False})
        core.switch("demo")
    finally:
        core.db.close()


def run(name, script, prepare=None, configure=None, timeout=65000, welcome=False):
    with tempfile.TemporaryDirectory() as folder:
        for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
            os.environ[key] = folder
        if prepare:
            prepare(Path(folder))
        app = QApplication([])
        win = Window(folder)
        win.bridge.timer.stop()
        if configure:
            configure(win)
        win.resize(int(os.getenv("SR_TEST_WIDTH", "1440")), int(os.getenv("SR_TEST_HEIGHT", "960")))
        win.show()
        page = win.view.page()
        results = []

        def advance(answer):
            if answer:
                results.append(answer)
                win.quit()
            else:
                QTimer.singleShot(80, poll)

        def result(raw):
            shot, answer = json.loads(raw or '["",""]')
            if not shot:
                return advance(answer)

            def take():
                if os.environ.get("SR_SHOTS"):
                    directory = Path(os.environ["SR_SHOTS"])
                    directory.mkdir(parents=True, exist_ok=True)
                    assert win.grab().save(str(directory / (name + "-" + shot + ".png")))
                page.runJavaScript("window.capture=''", lambda _: advance(answer))

            # On a software compositor the DOM can be ahead of the visible page.
            # Acknowledge the request only after the intended frame was captured.
            QTimer.singleShot(520 if name == "guide" else 0, take)

        def poll():
            page.runJavaScript(
                "JSON.stringify([window.capture||'',window.answer||''])",
                result,
            )

        start_when_ready(
            page, f"window.keepWelcome={str(welcome).lower()};" + PRELUDE + script + ENDING, poll
        )
        QTimer.singleShot(timeout, win.quit)
        app.exec()
        assert results == ["OK"], results
        print(name, "OK")
