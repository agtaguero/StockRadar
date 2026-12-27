"""Run with python -m tests.desktop.chart_smoke in the desktop environment, or with QT_QPA_PLATFORM=offscreen."""

import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

# Capture the canvas text at the point of rendering. These checks exercise the actual
# Chromium engine shipped with Qt and need no local server or additional packages.
CHECKS = r"""
window.testResult = '';
(async () => {
  const target = document.querySelector('#chart');
  const labels = [];
  const drawText = CanvasRenderingContext2D.prototype.fillText;
  CanvasRenderingContext2D.prototype.fillText = function(...args) {
    labels.push(args[0]);
    drawText.apply(this, args);
  };
  const expect = str => {
    if (!labels.includes(str)) throw new Error('Missing ' + str + ' in ' + JSON.stringify(labels));
  };
  const frame = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  async function click(key) {
    labels.length = 0;
    target.querySelector('[data-sr-chart="' + key + '"]').click();
    await frame();
  }
  const bars = Array.from({length: 5}, (_, i) => ({
    date: '2025-12-' + (15+i), high:12+i, low:9+i, open:10+i, close:11+i, volume:100*(i+1)
  }));
  const intraday = [{time:'09:30',price:10,volume:100}, {time:'09:31',price:11,volume:300}];
  const dispose = RadarUI.renderChart(target, {bars, intraday, prev:9.5, cost:12, markers:[bars[1].date]});
  await frame();
  expect('MA5  13.00');
  expect('成交量  5手');
  expect('成本 12.00');
  expect('◆  推荐记录');
  await click('week');
  expect('成交量  15手');
  expect('2025-12-19');
  await click('macd');
  expect('MACD  0.000');
  await click('minute');
  expect('均价  10.75');
  expect('15:00');
  const canvas = target.querySelector('canvas');
  canvas.dispatchEvent(new PointerEvent('pointermove', {
    clientX:62, clientY:canvas.getBoundingClientRect().top+60
  }));
  await frame();
  expect('09:31');
  expect('+15.79%'); // Relative to the previous trading day’s close.
  await click('plus');
  expect('分时  11.00');
  target.style.width = '460px';
  target.style.height = '350px';
  await frame();
  if (canvas.clientWidth !== 460 || canvas.clientHeight < 290) throw new Error('Resize failed');
  dispose();
  if (target.children.length) throw new Error('Dispose failed');
  RadarUI.renderChart(target, {});
  await frame();
  expect('暂无历史行情');
  window.testResult = 'ok';
})().catch(e => {window.testResult = String(e)});
"""


def main():
    app = QApplication(sys.argv)
    view = QWebEngineView()
    view.resize(760, 440)
    chart = (Path(__file__).resolve().parents[2] / "ui" / "pages/stocks/price-chart.js").read_text(
        encoding="utf-8"
    )
    view.setHtml(
        '<!DOCTYPE html><body style="margin:0"><div id="chart" style="height:440px"></div>'
        f"<script>window.RadarUI={{}};{chart}\n{CHECKS}</script>"
    )
    view.show()

    def result(status):
        if status:
            print(status)
            app.exit(0 if status == "ok" else 1)
        else:
            QTimer.singleShot(100, check)

    def check():
        view.page().runJavaScript("window.testResult", result)

    QTimer.singleShot(100, check)
    QTimer.singleShot(10000, lambda: app.exit(2))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
