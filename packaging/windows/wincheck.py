"""Offline, disposable end-to-end checks, including a real local WebEngine page."""

import hashlib
import os
import ssl
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def files(root):
    # This file detects extraction errors. Authenticity is verified separately
    # against the project key and the signed release manifest before installation.
    rows = (root / "FILES.sha256").read_text(encoding="utf-8").splitlines()
    seen = set()
    for row in rows:
        expected, name = row.split("  ", 1)
        path = root / name
        if name in seen or path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError("invalid inventory")
        seen.add(name)
        with path.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != expected:
                raise ValueError("incomplete extraction")
    if not {"StockRadar.exe", "app/main.py", "runtime/python313.dll"} <= seen:
        raise ValueError("missing application files")
    return f"{len(rows)} 个文件"


def tls():
    ctx = ssl.create_default_context()
    if not ctx.check_hostname or ctx.verify_mode != ssl.CERT_REQUIRED:
        raise ValueError("TLS verification disabled")
    roots = ctx.cert_store_stats().get("x509_ca", 0)
    return f"{roots} 个根证书" if roots else "未找到系统根证书，联网前请检查"


def security():
    from radar.app import package_checks as check41

    check41.security()
    return "10 条样例交割记录"


def guide():
    from radar.app import manual as manual41
    from radar.app import package_checks as check41

    check41.guide()
    return f"{len(manual41.guide()['chapters'])} 章"


def locks(home):
    from radar.base import channels as channels34
    from radar.base import host as host45
    from radar.workers import monitor_worker as sentinel34

    home.mkdir(mode=0o700)
    config = home / ".test"
    channels34.write(config, {"ok": "观潮"})
    if channels34.read(config, strict=True) != {"ok": "观潮"} or not host45.alive(os.getpid()):
        raise RuntimeError("profile permission check failed")
    with (home / sentinel34.LOCK).open("a+b") as lock:
        host45.exclusive(lock)
        if not sentinel34.running(home):
            raise RuntimeError("missing lock")
    if sentinel34.running(home):
        raise RuntimeError("stale lock")
    return "中文路径、进程和文件锁"


def render(home):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from radar.app.desktop_window import Window

    app = QApplication(sys.argv[:1])
    app.setApplicationName("StockRadarCheck")
    win = Window(home)
    win.setWindowTitle("观潮 · 正在检查本地界面（演示数据）")
    win.show()
    timer = QTimer(win)
    ok = []

    def result(ready):
        if ready and not ok:
            ok.append(True)
            timer.stop()
            QTimer.singleShot(100, win.quit)

    def probe():
        win.view.page().runJavaScript(
            """(() => {
              const state = window.RadarUI?.state();
              if (state?.platform !== 'Windows' || state.mode !== 'demo') return false;
              // This window has its own temporary home. Never choose the live service.
              const example = document.querySelector('.welcome41 [data-a=dismissGuide41]');
              if (example) {
                if (!window.stockRadarCheckingExample && !example.disabled && example.getClientRects().length) {
                  window.stockRadarCheckingExample = true;
                  example.click();
                }
                return false;
              }
              return state.preferences35?.guide41 === true &&
                document.querySelector('main')?.innerText.includes('上证指数') &&
                document.body.innerText.includes('用户手册');
            })()""",
            result,
        )

    timer.timeout.connect(probe)
    timer.start(300)
    timeout = QTimer(win)
    timeout.setSingleShot(True)
    timeout.timeout.connect(win.quit)
    timeout.start(45000)
    app.exec()
    if not ok:
        raise RuntimeError("local view did not respond")
    return "市场总览和本地通信"


def checks(root):
    # Only the diagnostic process gets this temporary override. Main is imported
    # after it has been set so even the default HOME is never the user's profile.
    with TemporaryDirectory(prefix="StockRadar-check-") as folder:
        home = Path(folder) / "观潮 自检"
        os.environ["STOCKRADAR_HOME"] = str(home)
        yield "程序文件", lambda: files(root)
        yield "本机资料", lambda: locks(home)
        yield "HTTPS 校验配置", tls
        from radar.app import package_checks as check41

        yield "拼音检索", check41.initials
        yield "离线手册", guide
        yield "账本、加密与迁移", security
        yield "桌面显示", lambda: render(home)
