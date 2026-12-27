"""Try the search box and keyboard destinations before the initial Qt reply."""

from unittest.mock import patch

from PySide6.QtWebEngineCore import QWebEngineScript

from radar.app import desktop_window
from tests.support.desktop_kit import run

EARLY = r"""
(() => {
  const probe=window.startProbe={errors:[],early:false};
  const onerror=e=>probe.errors.push(e.message);
  const watch=new MutationObserver(()=>{
    const input=document.getElementById('query');
    if(!input)return;
    watch.disconnect();
    probe.early=!!window.RadarUI&&!RadarUI.state();
    probe.disabled=input.disabled;
    window.addEventListener('error',onerror);
    try{
      input.focus();
      input.dispatchEvent(new Event('input',{bubbles:true}));
      for(const params of [{key:'/'},{key:'B',ctrlKey:true,shiftKey:true},{key:'F1'}])
        document.body.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,...params}));
      RadarUI.navigate('calendar31');
    }catch(e){probe.errors.push(e.message)}
    finally{window.removeEventListener('error',onerror)}
  });
  watch.observe(document,{childList:true,subtree:true});
})();
"""


class EarlyPage(desktop_window.LocalPage):
    def __init__(self, view):
        super().__init__(view)
        script = QWebEngineScript()
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setSourceCode(EARLY)
        self.scripts().insert(script)


with patch.object(desktop_window, "LocalPage", EarlyPage):
    run(
        "startup63",
        r"""
check(startProbe.early,'did not exercise loading state');
check(!startProbe.errors.length,'startup errors '+startProbe.errors.join(', '));
check(startProbe.disabled&&!q('#query').disabled,'search availability');
check(RadarUI.here()==='home'&&!q('#popup').innerHTML,'unrequested destination');
const key=params=>document.body.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,...params}));
key({key:'/'});
check(document.activeElement===q('#query'),'search after init');
q('#query').blur();key({key:'Escape'});
key({key:'B',ctrlKey:true,shiftKey:true});
await until(()=>q('#runtime60View:not([aria-busy])'),'runtime after init');
check(RadarUI.here()==='runtime60','shortcut destination');
""",
    )
