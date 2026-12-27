"""Test the real initial geometry and native keys, before any caller resizes the window."""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def check(width, height, home):
    for key in ("HOME", "STOCKRADAR_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
        os.environ[key] = str(home)
    config = home / "offscreen.json"
    params = dict(
        name="monitor", x=0, y=0, width=width, height=height, logicalDpi=96, logicalBaseDpi=96, dpr=1
    )
    config.write_text(json.dumps(dict(screens=[params])))
    os.environ["QT_QPA_PLATFORM"] = "offscreen:configfile=" + str(config)
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from radar.app.desktop_window import Window

    app = QApplication([])
    win = Window(home)
    win.bridge.timer.stop()
    win.show()
    win.activateWindow()
    win.view.setFocus()
    target = win.view.focusProxy()

    def read(expr):
        answer = []
        win.view.page().runJavaScript("JSON.stringify((" + expr + "))", answer.append)
        until(lambda: answer, "WebEngine response")
        return json.loads(answer[0]) if answer[0] else None

    def until(fn, label):
        end = time.monotonic() + 10
        while not fn():
            assert time.monotonic() < end, label
            QTest.qWait(45)

    def ready(selector):
        until(lambda: read(f"!!document.querySelector('{selector}')"), selector)

    def capture(step):
        QTest.qWait(160)
        if os.environ.get("SR_SHOTS"):
            folder = Path(os.environ["SR_SHOTS"])
            folder.mkdir(parents=True, exist_ok=True)
            assert win.grab().save(str(folder / f"fit41-{width}-{step}.png"))

    try:
        ready(".welcome41")
        area = win.screen().availableGeometry()
        assert area.width() == width and area.height() == height, area
        assert area.contains(win.frameGeometry()), (area, win.frameGeometry())
        assert win.width() == min(width - 16, 1440) and win.height() == min(height - 52, 940)
        size = read("[innerWidth, innerHeight]")
        print(
            (width, height),
            "client",
            win.size().toTuple(),
            "scale",
            win.view.zoomFactor(),
            "layout",
            size,
            flush=True,
        )
        assert size[0] >= 999 and size[1] >= 659, size
        for selector in ("#footer", "#local", "header", ".welcome41", "aside", "#shell"):
            rect = read(
                "(()=>{const r=document.querySelector('"
                + selector
                + "').getBoundingClientRect();return [r.left,r.top,r.right-innerWidth,r.bottom-innerHeight]})()"
            )
            assert min(rect[:2]) >= -1 and max(rect[2:]) <= 1, (selector, rect)
        capture("home")
        QTest.keyClick(target, Qt.Key.Key_F1)
        ready(".help41 h2")
        capture("help")
        QTest.keyClick(target, Qt.Key.Key_Escape)
        until(lambda: read("!document.querySelector('#overlay>*')"), "dismiss help")
        QTest.keyClick(target, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
        ready("#find35")
        QTest.keyClicks(target, "cockpit35")
        until(lambda: read("document.querySelectorAll('[data-find35]').length===1"), "finder")
        QTest.keyClick(target, Qt.Key.Key_Return)
        ready("#cockpit35View:not([aria-busy])")
        capture("cockpit")
        point = read(
            """(()=>{const r=document.querySelector('#local [data-v=manual41]').getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()"""
        )
        QTest.mouseClick(
            target,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(*(round(x * win.view.zoomFactor()) for x in point)),
        )
        ready("#guideBody h2")
        capture("manual")
        win.resize(760, 510)
        until(lambda: win.view.zoomFactor() < 0.8, "small view")
        win.resize(1220, 780)
        until(lambda: abs(win.view.zoomFactor() - 1) < 0.001 and read("innerWidth>1200"), "restore")
        assert read("!!document.querySelector('#guideBody h2')"), "lost page"
    finally:
        win.quit()
        app.processEvents()


if __name__ == "__main__":
    if len(sys.argv) == 1:
        for w, h in [(1024, 720), (1366, 702), (1920, 1080), (960, 540), (800, 600)]:
            subprocess.run(
                [sys.executable, "-B", "-m", "tests.desktop.desktop_fit41", str(w), str(h)],
                cwd=Path(__file__).resolve().parents[2],
                check=True,
                timeout=55,
            )
        print("fit41 OK")
    else:
        with tempfile.TemporaryDirectory() as d:
            check(int(sys.argv[1]), int(sys.argv[2]), Path(d))
