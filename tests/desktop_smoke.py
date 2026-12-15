"""Exercise actual QtWebChannel screens, using an independent temporary database."""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import Core, QApplication, QTimer, Window

JS = r"""
(async () => {
const wait = (ms=90)=>new Promise(r=>setTimeout(r,ms));
const find = css=>document.querySelector(css);
const click = async css=>{
 const el=find(css);
 if (!el) throw new Error('missing '+css);
 el.click(); await wait();
};
const expect=(condition,text)=>{ if(!condition) throw new Error(text) };
const go=async value=>{
 await click('[data-a=nav][data-v='+value+']');
 expect(find('#main').innerText.length>0 && find('h1').textContent===find('aside [data-v='+value+']').childNodes[1].textContent,'page '+value);
};
try{
 expect(find('tr[data-code]'), 'home');
 await click('.picks [data-code]');
 expect(find('#chart canvas'),'candles');
 await click('#styleTab button:last-child');
 await click('[data-a=close]');
 await click('#nav [data-a=allPages41]');
 for(const p of ['market','sector','select','radar','star','wallet','record','study']) await go(p);
 await click('[data-form=study] .primary');
 expect(find('#studyResult h2'),'study submitted');
 await go('settings');
 find('[name=minScore]').value = 82;
 await click('[data-form=settings] .primary');
 await go('home');
 const input=find('#query');
 input.value='GZMT';input.dispatchEvent(new Event('input'));
 await click('#popup [data-code="600519"]');
 await click('.modal button[data-a=position]');
 find('[name=qty]').value=400;
 await click('[data-form=position] .primary');
 await go('wallet');
 expect(find('[data-code="600519"]').innerText.includes('400'),'position');
 await click('[data-code="600519"] [data-a=rule]');
 find('[name=value]').value='5';
 await click('[data-form=rule] .primary');
 await go('radar');
 await click('[data-v="radar|触发记录"]');
 expect(find('tbody').innerText.includes('5 元'),'new rule and alert');
 await click('[data-a=read]');
 await go('market');
 await click('[data-code="000001"] [data-a=star]');
 await go('star');
 expect(find('[data-code="000001"]'),'watch saved');
 await go('home');
 window.outcome='OK';
}catch(e){window.outcome=e.message+' '+e.stack}
})();
"""
if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        app = QApplication([])
        w = Window(temp)
        w.resize(int(os.getenv("SR_TEST_WIDTH", "1024")), int(os.getenv("SR_TEST_HEIGHT", "720")))
        w.show()
        page = w.view.page()
        result = []

        def consume(val):
            if val:
                print(val)
                result.append(val)
                w.quit()
            else:
                QTimer.singleShot(200, query)

        def query():
            page.runJavaScript('window.outcome||""', consume)

        QTimer.singleShot(1400, lambda: page.runJavaScript(JS))
        QTimer.singleShot(2000, query)
        QTimer.singleShot(18000, w.quit)
        app.exec()
        assert result == ["OK"]
        data = Core(temp)
        assert data.config["minScore"] == 82
        assert any(p["qty"] == 400 for p in data.db.snapshot()["positions"])
        assert len(data.db.snapshot()["watch"]) == 9
        data.db.close()
        print("SQLite reopen OK")
