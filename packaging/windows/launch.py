"""Entry point of both x64 desktop executables. Always run inside bundled CPython."""

import ctypes
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QT = ROOT / "runtime/site-packages/PySide6"


def message(text, error=False):
    ctypes.windll.user32.MessageBoxW(None, text, "观潮 · StockRadar", 16 if error else 64)


def prepare():
    for required in (
        ROOT / "app/main.py",
        ROOT / "app/ui/index.html",
        ROOT / "app/ui/app.js",
        QT / "QtWebEngineProcess.exe",
        QT / "resources/icudtl.dat",
        QT / "resources/qtwebengine_resources.pak",
        QT / "plugins/platforms/qwindows.dll",
    ):
        if not required.is_file():
            raise FileNotFoundError("incomplete package")
    # Avoid other Qt installations and global developer switches leaking into the
    # local web view. Keep Chromium's sandbox enabled and disable remote debugging.
    for key in (
        "QTWEBENGINE_DISABLE_SANDBOX",
        "QTWEBENGINE_REMOTE_DEBUGGING",
        "QT_QPA_PLATFORM_PLUGIN_PATH",
        "QT_QPA_PLATFORM",
        "QML2_IMPORT_PATH",
    ):
        os.environ.pop(key, None)
    os.environ.update(
        QT_PLUGIN_PATH=str(QT / "plugins"),
        QTWEBENGINEPROCESS_PATH=str(QT / "QtWebEngineProcess.exe"),
        QTWEBENGINE_RESOURCES_PATH=str(QT / "resources"),
        QTWEBENGINE_LOCALES_PATH=str(QT / "translations/qtwebengine_locales"),
        QT_OPENGL="software",
        QT_QUICK_BACKEND="software",
        QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --disable-gpu-compositing",
    )
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("StockRadar.Desktop")


def launch():
    args = sys.argv[1:]
    test = args in (["--self-test"], ["--self-test-quiet"])
    stage = "启动环境"
    try:
        prepare()
        if test:
            from wincheck import checks

            completed = []
            for stage, action in checks(ROOT):
                print("CHECK", stage)
                completed.append("✓ " + stage + "　" + action())
            print("SELFTEST OK", *completed, sep="\n")
            if args == ["--self-test"]:
                warning = any("未找到系统根证书" in item for item in completed)
                message(
                    ("离线功能正常，联网证书待检查\n\n" if warning else "Windows 版离线自检通过\n\n")
                    + "\n".join(completed)
                    + "\n\n检查使用临时资料。双击 StockRadar.exe 可进入观潮。"
                )
            return 0
        stage = "加载程序组件"
        from main import run

        stage = "打开观潮"
        return run()
    except Exception as exc:
        # No profile path, holdings, credential or raw server errors in a report.
        kind = type(exc).__name__
        code = getattr(exc, "winerror", None)
        if code:
            kind += f" / Windows {code}"
        if sys.stderr is not None:
            traceback.print_exc()
        if not args or args[0] in {"--login", "--self-test"}:
            message(
                f"{stage}未通过（{kind}）。\n\n"
                "请确认使用 64 位 Windows 10 或 11，完整解压至本机新目录后再次运行 "
                "StockRadarCheck.exe。若问题持续，请保留原资料，反馈此提示和系统版本。",
                True,
            )
        return 1


if __name__ == "__main__":
    sys.exit(launch())
