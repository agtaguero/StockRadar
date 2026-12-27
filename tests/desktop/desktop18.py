"""Exercise minute charts and alerts with the actual Qt bridge, isolated demo data and no network."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests.support.desktop_kit import QApplication, QTimer, Window, start_when_ready

SCRIPT = r"""
(async () => {
  const one = q => document.querySelector(q);
  const all = q => Array.from(document.querySelectorAll(q));
  const check = (ok, message) => { if (!ok) throw new Error(message); };
  const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
  const frame = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const until = async target => {
    for (let i = 0; i < 160; i++) {
      if (typeof target === 'string' ? one(target) : target()) return;
      await delay(60);
    }
    throw new Error('Timeout waiting for ' + target);
  };
  const click = async q => {
    const button = one(q);
    check(button && !button.disabled, 'Cannot click ' + q);
    button.click();
    await frame();
  };
  const change = (q, value) => {
    const el = one(q);
    el.value = value;
    el.dispatchEvent(new Event('change', {bubbles: true}));
  };
  const shot = async name => {
    for (const el of all('main, .m18-layout, .m18-head, .m18-period, .m18-bottom, .m18-feedtitle, .m18-table .tablewrap')) {
      check(el.scrollWidth <= el.clientWidth + 1, 'Overflow ' + name + ' ' + (el.id || el.className));
    }
    document.activeElement?.blur();
    await frame();
    window.capture = 'minute18-' + name;
    await until(() => !window.capture);
  };
  const chart = () => one('#minute18Chart');
  const stock = () => one('#m18Switch')?.value;
  const available = () => chart() && one('[data-m18=refresh]') && one('[data-m18-stock]');
  const choosePeriod = async n => {
    const selector = '[data-m18-period="' + n + '"]';
    // The same period can already be pressed. Wait for the reply's new canvas
    // and the first animation frame painting its opaque background.
    const previous = chart();
    await click(selector);
    await until(() => {
      const canvas = chart();
      return canvas && canvas !== previous && one(selector)?.getAttribute('aria-pressed') === 'true' &&
        canvas.width > 1 && canvas.height > 1 && canvas.getContext('2d').getImageData(1,1,1,1).data[3] > 0;
    });
    check(one('.m18-source').innerText.includes((240/n) + ' 根'), 'Candle count at ' + n + ' minutes');
    check(chart().width > 350 && chart().height > 180, 'Candle canvas too small');
  };
  const openDetail = async code => {
    const search = one('#query');
    search.value = code;
    search.dispatchEvent(new Event('input', {bubbles:true}));
    await click('#popup [data-code="' + code + '"]');
    await until('#overlay [data-a=minuteFrom18]');
  };
  const fromDetail = async code => {
    await openDetail(code);
    await click('#overlay [data-a=minuteFrom18]');
    await until(available);
    check(!one('#overlay .modal'), 'Detail should close before chart navigation');
  };
  const errors = [];
  window.addEventListener('error', e => errors.push(e.message));
  window.addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
  try {
    RadarUI.navigate('minute18');await new Promise(r=>setTimeout(r,150));
    await until(available);
    await until('[data-m18-event]');
    check(one('#title').innerText.includes('盘中异动'), 'Navigation title');
    check(one('.m18-source').innerText.includes('模拟') && !one('.m18-ok'), 'Demo labels');
    check(all('[data-m18-stock]').length > 1 && all('[data-m18-stock]').length <= 20, 'Monitor pool');
    const alertCount = RadarUI.state().alerts.length;
    const events = one('.m18-feedtitle b').innerText;
    check(Number(events) > 0, 'Demo events');
    await until(() => !one('#toast').innerText);
    await shot('monitor');
    await choosePeriod(1);
    const pixels = chart().getContext('2d').getImageData(0,0,chart().width,chart().height).data;
    let rising = 0, falling = 0;
    for (let p = 0; p < pixels.length; p += 4) {
      const red = pixels[p], green = pixels[p+1], blue = pixels[p+2];
      if (red > 190 && red > green * 1.6 && red > blue) rising++;
      if (green > 135 && green > red * 1.6 && green > blue) falling++;
    }
    check(rising > 3 && falling > 3, 'Canvas did not paint both candle directions');
    await click('[data-m18-series=BOLL]');
    check(one('[data-m18-series=BOLL][aria-pressed=true]') &&
      one('[data-m18-series=VWAP][aria-pressed=true]'), 'Combined overlays');
    await click('[data-m18-zoom=all]');
    check(one('[data-m18-zoom=out]').disabled, 'Full session');
    await click('[data-m18-zoom=in]');
    check(!one('[data-m18-zoom=out]').disabled, 'Zoom in');
    await click('[data-m18-zoom=reset]');
    const quoteTime = () => one('#m18Quote b').textContent;
    const rect = chart().getBoundingClientRect();
    chart().dispatchEvent(new PointerEvent('pointermove',{
      clientX:rect.left + rect.width/2, clientY:rect.top+50, bubbles:true
    }));
    await frame();
    const cursor = quoteTime();
    check(cursor !== '15:00', 'Hover readout');
    chart().dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft'}));
    await frame();
    check(quoteTime() < cursor, 'Keyboard movement');
    await shot('crosshair');
    await click('[data-m18-zoom=reset]');
    for (const name of ['RSI','ATR','OBV','KDJ']) {
      await click('[data-m18-series=' + name + ']');
      check(one('#m18Readout').innerText.includes(name === 'KDJ' ? 'J ' : name), 'Indicator ' + name);
    }
    for (const n of [5,15,30,60]) {
      await choosePeriod(n);
      check(one('.m18-feedtitle b').innerText === events, 'Changing chart period changed events');
    }
    check(one('#m18Readout').innerText.includes('样本不足'), 'Indicator warm-up');
    await shot('hour');
    const hit = all('[data-m18-event]').find(row => row.querySelector('.m18-subject small').innerText !== stock());
    check(hit, 'No event for a different stock');
    const dest = hit.querySelector('.m18-subject small').innerText;
    const stamp = hit.querySelector('time').innerText.slice(-5);
    hit.click();
    await until(() => stock() === dest && quoteTime() === stamp);
    check(one('[data-m18-period="1"][aria-pressed=true]'), 'Event should select its one-minute candle');
    await click('[data-m18-filter=stock]');
    check(all('.m18-subject small').every(el => el.innerText === dest), 'Per-stock event filter');
    await click('[data-m18-filter=ready]');
    check(!one('[data-m18-event]') && one('#m18Events').innerText.includes('可提醒'), 'Demo cannot alert');
    await click('[data-m18-filter=all]');
    change('#m18Kind','flow');
    check(one('.m18-signal') && all('.m18-signal').every(el => /量|额/.test(el.innerText)), 'Volume filter');
    change('#m18Kind','');
    await click('[data-m18-sort=speed3]');
    const speeds = all('#m18Table tbody td:nth-child(5)').map(el => parseFloat(el.innerText));
    check(speeds.every((v,i) => !i || speeds[i-1] >= v), 'Speed order');
    one('main').scrollTop = one('main').scrollHeight;
    await shot('stocks');
    const other = all('[data-m18-stock]').find(el => el.dataset.m18Stock !== stock()).dataset.m18Stock;
    await click('[data-m18-stock="' + other + '"]');
    await until(() => stock() === other);
    check(one('main').scrollTop === 0, 'Return to chart after selecting row');
    change('#m18Switch', dest);
    await until(() => stock() === dest);
    await click('[data-m18=guide]');
    check(one('#m18Guide[open]').innerText.includes('VWAP'), 'Indicator guide');
    await click('#m18Guide button');
    await click('[data-m18=settings]');
    await until('#m18Settings[open]');
    change('#m18Settings [name=pool]','custom');
    const codes = one('#m18Settings [name=codes]');
    codes.value = '300308，002475';
    await click('#m18Settings [name=auto]');
    await click('#m18Settings [name=notify]');
    await shot('settings');
    codes.value = 'INVALID';
    await click('#m18Settings [value=save]');
    check(one('#m18Settings[open] [role=alert]').innerText, 'Reject unknown code');
    codes.value = '300308，002475 300308';
    await click('#m18Settings [value=update]');
    await until(() => !one('#m18Settings[open]') && available() && all('[data-m18-stock]').length === 2);
    check(one('[data-m18-stock="300308"]') && one('[data-m18-stock="002475"]'), 'Custom pool');
    check(!one('.m18-ok') && RadarUI.state().alerts.length === alertCount, 'No simulated notification');
    RadarUI.navigate('home');await new Promise(r=>setTimeout(r,150));
    check(!one('#minute18View'), 'Leave monitor');
    RadarUI.navigate('minute18');await new Promise(r=>setTimeout(r,150));
    await until(available);
    check(all('[data-m18-stock]').length === 2, 'Preserved cache');
    await click('[data-m18=settings]');
    check(one('#m18Settings [name=pool]').value === 'custom', 'Saved pool');
    check(one('#m18Settings [name=codes]').value === '300308 002475', 'Deduplicated codes');
    change('#m18Settings [name=pool]','watch');
    check(one('#m18Codes').hidden, 'Hide code field for watchlist');
    await click('#m18Settings [value=save]');
    await until(() => !one('#m18Settings[open]'));
    await click('[data-m18=refresh]');
    await until(() => available() && all('[data-m18-stock]').length > 2);
    await fromDetail('300308');
    check(stock() === '300308', 'Open cached code from the stock detail');
    await fromDetail('300502');
    if (stock() !== '300502') {
      check(one('main').innerText.includes('300502'), 'Identify requested code before refresh');
      await click('[data-m18=refresh]');
      await until(() => available() && stock() === '300502');
    }
    check(one('.m18-name').innerText.includes('新易盛'), 'Update the requested symbol');
    await openDetail('300308');
    await click('#overlay [data-a=subscribe18]');
    await until('[data-form=watch18]');
    const watch = one('[data-form=watch18]').elements;
    check(watch.code.value === '300308' && watch.strategy.options.length === 12, 'Individual subscriptions');
    change('[data-form=watch18] [name=strategy]', '放量突破');
    await click('[data-form=watch18] [name=closeOnly]');
    await shot('subscribe');
    await click('[data-form=watch18] button[type=submit]');
    await until('[data-a=toggle18]');
    const row = () => one('[data-a=toggle18]')?.closest('tr');
    check(RadarUI.here() === 'radar' && row().innerText.includes('中际旭创') &&
      row().innerText.includes('放量突破') && row().innerText.includes('仅收盘'), 'Subscription saved');
    await click('[data-a=toggle18]');
    await until(() => row()?.innerText.includes('已暂停'));
    await click('[data-a=toggle18]');
    await until(() => one('[data-a=toggle18]')?.innerText === '暂停');
    check(row().innerText.includes('仅收盘'), 'Toggling preserves close-only setting');
    RadarUI.navigate('home');await new Promise(r=>setTimeout(r,150));
    RadarUI.navigate('radar');await new Promise(r=>setTimeout(r,150));
    await until('[data-a=toggle18]');
    await shot('subscriptions');
    await click('[data-a=remove18]');
    await click('[data-a=removeConfirmed18]');
    await until(() => !one('[data-a=toggle18]'));
    check(!RadarUI.state().multiWatch.length, 'Remove subscription');
    check(RadarUI.state().alerts.length === alertCount, 'Subscription setup must not replay alerts');
    check(!errors.length, errors.join('\n'));
    window.outcome = 'OK';
  } catch (err) {
    window.capture = 'minute18-error';
    window.outcome = [err.stack || err.message, errors.join('\n'), one('main')?.innerText.slice(0,700),
      one('#toast')?.innerText, one('[role=alert]')?.innerText].join('\n');
  }
})();
"""


def main():
    with (
        TemporaryDirectory() as folder,
        patch.dict(
            os.environ,
            XDG_CONFIG_HOME=folder,
            XDG_DATA_HOME=folder,
            XDG_CACHE_HOME=folder,
            QT_QPA_PLATFORM=os.getenv("QT_QPA_PLATFORM", "offscreen"),
        ),
        patch("radar.market.quotes.urlopen", side_effect=AssertionError("unexpected network")) as feeds,
        patch(
            "radar.market.sector_rotation.urlopen", side_effect=AssertionError("unexpected network")
        ) as sectors,
        patch.object(Window, "notify") as notifications,
    ):
        shots = Path(os.environ["SR_SHOTS"]) if os.getenv("SR_SHOTS") else None
        if shots:
            shots.mkdir(parents=True, exist_ok=True)
        app = QApplication([])
        win = Window(folder)
        win.resize(int(os.getenv("SR_TEST_WIDTH", "1440")), int(os.getenv("SR_TEST_HEIGHT", "960")))
        win.show()
        result = []
        page = win.view.page()

        def capture(data):
            name, outcome = json.loads(data or '["",""]')
            if name and shots and not win.grab().save(str(shots / (name + ".png"))):
                result.append(f"Could not save screenshot {name}")
            if outcome:
                result.append(outcome)
                win.quit()
            else:
                QTimer.singleShot(80, poll)

        def poll():
            page.runJavaScript(
                "(()=>{const shot=window.capture;window.capture='';"
                "return JSON.stringify([shot||'',window.outcome||''])})()",
                capture,
            )

        start_when_ready(page, SCRIPT, poll)
        QTimer.singleShot(55000, win.quit)
        app.exec()
        print(result)
        assert result == ["OK"]
        feeds.assert_not_called()
        sectors.assert_not_called()
        notifications.assert_not_called()


if __name__ == "__main__":
    main()
