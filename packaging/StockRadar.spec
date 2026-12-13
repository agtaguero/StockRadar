# -*- mode: python ; coding: utf-8 -*-
import ssl
from pathlib import Path

project = Path(SPECPATH).parent
# Some CPython distributions load a CA distrust list next to ssl.py on
# every SSLContext construction. Keep it next to the frozen module as well.
resources = [(str(project / 'ui'), 'ui')]
reject_list = Path(ssl.__file__).with_name('codex-rejected-cas.pem')
if reject_list.is_file():
    resources.append((str(reject_list), '.'))

a = Analysis(
    [str(project / 'main.py')],
    pathex=[str(project)],
    datas=resources,
    # WebEngineWidgets links some Qt Quick libraries but needs no QML imports.
    excludes=['tkinter', 'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtQuickWidgets'],
    hiddenimports=['pypinyin'],
)

# Use the desktop's own graphics, X11, NSS and C runtime libraries. Copying
# those from the build host can prevent a different GPU driver from loading.
a.exclude_system_libraries()
unused = (
    '/plugins/egldeviceintegrations/', '/plugins/position/', '/plugins/generic/',
    'libqeglfs', 'libqlinuxfb', 'libqvnc', 'libqvkkhrdisplay',
    'libQt6EglFS', 'libQt6EglFs', 'libQt6SerialPort', 'libQt6VirtualKeyboard',
    'libqtvirtualkeyboardplugin', 'libQt6Pdf', 'libqpdf',
)
a.binaries = [b for b in a.binaries if not any(token in b[0] for token in unused)]
a.datas = [
    d for d in a.datas
    if not d[0].endswith('.chk') and not any(token in d[0] for token in unused)
    and ('Qt/translations/' not in d[0] or d[0].endswith((
        '_zh_CN.qm', '_zh_TW.qm', '_en.qm', 'zh-CN.pak', 'zh-TW.pak', 'en-US.pak'
    )))
]

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='StockRadar', upx=False, console=False)
bundle = COLLECT(exe, a.binaries, a.datas, name='StockRadar', upx=False)
