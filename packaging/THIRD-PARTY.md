# 观潮 StockRadar 7.0.0 · 第三方软件说明

随包文件位于程序目录下的 `licenses/`，Debian 安装后路径为 `/opt/stockradar/licenses/`。构建时记录的版本见 `licenses/VERSIONS.txt`。以下信息说明主要依赖，不授予行情、商标或其他内容的再分发权。本项目的源码压缩包不含第三方依赖的完整对应源码。提供项目源码也不代表授予本项目的开源许可。

## 主要组件

| 组件 | 用途与许可 | 文件或上游资料 |
| --- | --- | --- |
| CPython 3.12 | Python Software Foundation 及各贡献者，含标准库各自的许可 | `Python.txt`，<https://docs.python.org/3.12/license.html> |
| pypinyin 0.55.0 | 拼音检索，MIT，© 2016 mozillazg、闲耘 | `pypinyin.txt`，<https://github.com/mozillazg/python-pinyin> |
| openpyxl 3.1.5、et-xmlfile 2.0.0 | 读取 XLSX，MIT 及所附 Python 衍生代码声明 | `openpyxl.txt`、`et-xmlfile.txt` |
| xlrd 2.0.2、defusedxml 0.7.1 | 读取 XLS 及限制危险 XML 内容，BSD、PSF 许可 | `xlrd.txt`、`defusedxml.txt` |
| SQLCipher Community 4.12.0、sqlcipher3-binary 0.6.0 | 加密数据库，Zetetic BSD 风格许可与 Python 绑定许可 | `SQLCipher.txt`、`sqlcipher3-binary.txt`，[SQLCipher 原文](https://github.com/sqlcipher/sqlcipher/blob/v4.12.0/LICENSE.md) |
| cryptography 51.0.1、cffi 2.1.1、pycparser 3.12 | 加密封装与接口，Apache 2.0 或 BSD，另附 MIT 和 BSD 声明 | `cryptography.txt`、`cffi.txt`、`pycparser.txt` |
| OpenSSL | 上述二进制依赖中的 libcrypto 3.5.4 和 cryptography 绑定中的 OpenSSL 4.1.1，Apache 2.0。系统 Python TLS 模块另使用系统库 | `Apache-2.0.txt`，[OpenSSL Project](https://www.openssl.org/) |
| Qt、PySide6、Shiboken6 6.8.3 | The Qt Company Ltd. 及各贡献者，所用开源 Qt 模块及绑定按 LGPLv3 条款动态加载 | `LGPL-3.txt`、`GPL-3.txt`，<https://doc.qt.io/qtforpython-6/licenses.html> |
| Qt WebEngine 6.8.3 | Qt 部分按 LGPLv3 使用。内含 Chromium 122.0.6261.171 及其第三方代码，分别受 BSD、LGPL 2.1 等许可约束 | `Chromium.txt`、`LGPL-2.1.txt`、`Apache-2.0.txt`，[官方组件与许可清单](https://doc.qt.io/qt-6.8/qtwebengine-licensing.html#third-party-licenses) |
| ICU 73.2 | Unicode, Inc. 及各贡献者，Unicode 数据和软件许可及附带声明 | `ICU-73.2.txt`，[原文](https://github.com/unicode-org/icu/blob/release-73-2/icu4c/LICENSE) |
| PyInstaller 6.22.3、pyinstaller-hooks-contrib 2026.11 | 启动器适用 GPLv2 或后续版本及 Bootloader Exception。常规构建钩子适用 GPLv2 或后续版本，运行时钩子适用 Apache 2.0 | `pyinstaller.txt`、`pyinstaller-hooks-contrib.txt`、`GPL-2.txt`、`Apache-2.0.txt` |

pypinyin 自带的单字拼音来自 [pinyin-data](https://github.com/mozillazg/pinyin-data)，词组拼音来自 [phrase-pinyin-data](https://github.com/mozillazg/phrase-pinyin-data)。构建时原样保留这两份 JSON 数据，并通过 `radar/base/name_initials.py` 生成仅用于本地名称检索的首字母表 `stockradar-initials.json`。

Qt WebChannel 客户端脚本由 Qt 自带的 `qrc:///qtwebchannel/qwebchannel.js` 提供。Qt、PySide6 和 Shiboken6 共享库位于 `_internal/PySide6/Qt/lib/`、`_internal/PySide6/` 和 `_internal/shiboken6/`。使用者可以在程序副本中用接口兼容版本替换这些库，并可为调试此类修改而进行逆向工程。保留目录结构、辅助进程、资源和符号链接。替换前退出程序并留存原件。

## 公开再分发前

1. 按实际发布物核对每个动态库、插件、嵌入代码和数据文件的许可。保留版权声明，补齐适用的完整第三方通知和许可文本。特别核对 [Qt 许可说明](https://doc.qt.io/qt-6.8/licensing.html)、[Qt WebEngine](https://doc.qt.io/qt-6.8/qtwebengine-licensing.html)、[Chromium 声明](https://doc.qt.io/qt-6.8/qtwebengine-3rdparty-chromium-global.html) 与拼音词典的数据来源。上游网页可能更新，须以实际版本及配置为准。
2. 随二进制按相应许可提供完整对应源代码、修改、构建脚本及必要的安装信息，或采用许可允许的等效方式。下载分发时在同一发布处提供可免费取得对应源码的明确入口。源码线索包括 [Qt 6.8.3](https://download.qt.io/archive/qt/6.8/6.8.3/submodules/) 和 [Qt for Python 6.8.3](https://code.qt.io/cgit/pyside/pyside-setup.git/tree/?h=v6.8.3)。本包未附全部第三方对应源码或 Chromium 各子组件通知，以上链接供核对使用。
3. 向接收者显著说明 LGPL 库的使用和替换方式，保留其修改、替换和调试权。发布前还应复查 Qt WebEngine 安全更新、行情服务条款及数据使用授权。

4. 公开查询涉及东方财富、天天基金、上交所、巨潮资讯等服务。公开可访问不等于允许批量转发或再分发。请核对授权范围和访问频率。应用不附带模型权重、模型账号或 API 密钥，使用者需自行确认模型及服务条款。
