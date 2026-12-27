"""Exercise actual QtWebChannel screens, using an independent temporary database."""

import os
from tempfile import TemporaryDirectory

from tests.support.desktop_kit import Core, QApplication, QTimer, Window, start_when_ready

JS = r"""
(async () => {
const wait = (ms=90)=>new Promise(r=>setTimeout(r,ms));
const find = css=>document.querySelector(css);
const until = async (ready, label) => {
 for(let i=0;i<150;i++){if(ready()) return;await wait(40);}
 throw new Error('timeout '+label);
};
const click = async css=>{
 await until(()=>find(css)&&!find(css).disabled,css);
 find(css).click(); await wait();
};
const expect=(condition,text)=>{ if(!condition) throw new Error(text) };
const go=async value=>{
 RadarUI.navigate(value);await wait();
 expect(find('#main').innerText.length>0 && find('h1').textContent===RadarUI.pages()[value],'page '+value);
};
try{
 await until(()=>find('#home471'),'home');
 if(find('[data-a=dismissGuide41]'))await click('[data-a=dismissGuide41]');
 await until(()=>find('tr[data-code]')&&!find('.welcome41'),'home records');
 // Open a quote via a visible market row rather than an old hidden home slot.
 await go('market');
 await click('main tr[data-code]');
 await until(()=>find('#chart canvas'),'candles');
 await click('#styleTab button:last-child');
 await click('[data-a=close]');
 for(const p of ['market','sector','select','radar','star','wallet','record','study']) await go(p);
 await click('[data-form=study] .primary');
 await until(()=>find('#studyResult h2'),'study submitted');
 await go('settings');
 await until(()=>find('[data-form=settings] [name=minScore]'),'settings');
 find('[data-form=settings] [name=minScore]').value = 82;
 await click('[data-form=settings] .primary');
 await until(()=>RadarUI.state().config.minScore===82,'settings saved');
 await go('home');
 const input=find('#query');input.focus();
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
}catch(e){window.outcome=e.message+' '+e.stack+' '+find('main').innerText.slice(0,320)}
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

        start_when_ready(page, JS, query)
        QTimer.singleShot(55000, w.quit)
        app.exec()
        assert result == ["OK"]
        data = Core(temp)
        assert data.config["minScore"] == 82
        assert any(p["qty"] == 400 for p in data.db.snapshot()["positions"])
        assert len(data.db.snapshot()["watch"]) == 9
        data.db.close()
        print("SQLite reopen OK")
