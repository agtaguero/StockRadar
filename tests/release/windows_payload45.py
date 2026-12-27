"""Run via a trusted package's runtime/python.exe -I -X utf8. Never read a production profile."""

import argparse
import os
import secrets
import subprocess
import sys
import time
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.append(str(Path(__file__).resolve().parents[2]))
from tests.release.verify_release import VERSION, check


def flow(home, close):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from radar.app.desktop_window import Window
    from tests.release import package_flow41 as steps

    home.mkdir(mode=0o700)
    (home / "mode").write_text("live" if close else "demo")
    app = QApplication([])
    win = Window(home)
    win.show()
    page = win.view.page()
    results = []
    script = (
        steps.BEFORE.replace("@VERSION@", VERSION)
        + steps.scenario(close)
        + """
        check(state().platform==='Windows','host');
        check(guard.windows,'Windows verifier');
        window.observed='OK';
        }catch(e){window.observed=String(e)+' '+e.stack;}
        })();
        """
    )

    def record(text):
        if text:
            results.append(text)
            win.quit()
        else:
            QTimer.singleShot(150, poll)

    def poll():
        page.runJavaScript("window.observed || ''", record)

    QTimer.singleShot(500, lambda: page.runJavaScript(script))
    QTimer.singleShot(1100, poll)
    QTimer.singleShot(130000, win.quit)
    app.exec()
    check(results == ["OK"], results)
    steps.validate(home, close)


def login(exe):
    import winreg

    from radar.base import host as host45
    from radar.base import windows as win45
    from radar.market import maintenance

    # Test the exact registry operations but *never* use the real Run key here.
    key = r"Software\StockRadarTest-" + secrets.token_hex(10)
    with patch.object(win45, "RUN", key), patch.object(sys, "executable", str(exe)):
        check(not maintenance.autostart_enabled(), "unexpected autostart")
        try:
            check(maintenance.set_autostart(True), "login enable")
            check(maintenance.autostart_enabled(), "registry read")
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as reg:
                value, kind = winreg.QueryValueEx(reg, win45.ENTRY)
                check(kind == winreg.REG_SZ and value == win45._login(host45.profile()), "login value")
            check(not maintenance.set_autostart(False), "login disable")
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as reg:
                winreg.SetValueEx(reg, win45.ENTRY, 0, winreg.REG_SZ, "foreign")
            check(not maintenance.autostart_enabled(), "foreign login")
            for state in (True, False):
                try:
                    maintenance.set_autostart(state)
                except ValueError:
                    continue
                raise RuntimeError("edited foreign login")
        finally:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
    print("Windows · 登录启动、关闭和同名保护通过")


def native_dialogs(exe, home, case):
    import ctypes as ct
    from ctypes import wintypes as wt

    gui = ct.WinDLL("user32")
    callback = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    gui.GetWindowThreadProcessId.argtypes = [wt.HWND, ct.POINTER(wt.DWORD)]
    gui.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ct.c_int]
    gui.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]

    def window(proc, title):
        seen = []

        @callback
        def visit(hwnd, _):
            pid = wt.DWORD()
            gui.GetWindowThreadProcessId(hwnd, ct.byref(pid))
            if pid.value == proc.pid:
                label = ct.create_unicode_buffer(256)
                gui.GetWindowTextW(hwnd, label, 256)
                if label.value == title:
                    seen.append(hwnd)
            return True

        limit = time.monotonic() + 45
        while not seen and proc.poll() is None and time.monotonic() < limit:
            gui.EnumWindows(visit, 0)
            time.sleep(0.15)
        check(seen, "missing expected window")
        return seen[0]

    procs = []
    try:
        if case == "selfcheck":
            app = subprocess.Popen([exe.with_name("StockRadarCheck.exe")])
            procs.append(app)
            gui.PostMessageW(window(app, "观潮 · StockRadar"), 16, 0, 0)
            check(app.wait(timeout=15) == 0, "offline checker failed")
            check(not home.exists(), "checker used the regular profile")
            print("Windows · 双击离线自检、结果提示及资料隔离通过")
            return
        if case == "partial":
            from shutil import copyfile

            target = Path(copyfile(exe, home.parent / "未完整解压的应用.exe"))
            app = subprocess.Popen([target], cwd=exe.parent)
            procs.append(app)
            gui.PostMessageW(window(app, "观潮 StockRadar"), 16, 0, 0)
            check(app.wait(timeout=15) == 1, "incomplete copy should fail")
            check(not home.exists(), "incomplete launcher touched the profile")
            print("Windows · 单独复制 EXE 会提示完整解压，未创建资料")
            return
        first = subprocess.Popen([exe])
        procs.append(first)
        frame = window(first, "观潮  ·  StockRadar")
        check((home / "stockradar.lock").exists(), "profile lock")
        second = subprocess.Popen([exe])
        procs.append(second)
        dialog = window(second, "观潮")
        gui.PostMessageW(dialog, 16, 0, 0)
        check(second.wait(timeout=20) == 1 and first.poll() is None, "duplicate not rejected")
        gui.PostMessageW(frame, 16, 0, 0)
        check(first.wait(timeout=30) == 0, "first launch failed")
        check(not (home / "stockradar.lock").exists(), "stale profile lock")
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)
    print("Windows · 正常启动、重复运行保护、关闭和锁释放通过")


def main():
    import launch

    import radar

    exe = Path(sys.executable).resolve().parents[1] / "StockRadar.exe"
    check(os.name == "nt" and exe.is_file(), "use the Windows package runtime")
    check(Path(radar.__file__).resolve().is_relative_to(exe.parent / "app"), "wrong package")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("workers", "flow", "login", "duplicate", "selfcheck", "partial"))
    parser.add_argument("--close", type=date.fromisoformat, help="联网核对指定的上次收盘日期")
    args = parser.parse_args()
    if args.close and args.case != "flow":
        parser.error("--close requires flow")
    with TemporaryDirectory(prefix="sr-") as tmp:
        home = Path(tmp) / "临时 测试资料"
        os.environ["STOCKRADAR_HOME"] = str(home)
        launch.prepare()
        if args.case == "workers":
            from tests.release import package_workers41

            package_workers41.run(exe, home, False)
        elif args.case == "flow":
            flow(home, args.close)
        elif args.case in ("duplicate", "selfcheck", "partial"):
            native_dialogs(exe, home, args.case)
        else:
            login(exe)


if __name__ == "__main__":
    main()
