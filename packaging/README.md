# 构建和验证 StockRadar 7.0.1 · Linux x86-64 与 Windows x64

以下命令面向维护者，以 7.0.1 为构建目标。Windows 和 Linux 共用应用源码。个人试用请从 [GitHub 正式版](https://github.com/agtaguero/StockRadar/releases/latest) 选择程序包，参阅 [Windows 说明](../docs/WINDOWS.md) 或 [Linux 说明](LINUX.md)。

## Windows x64 交叉构建

在 Linux x86-64 上安装 Python 3.12 和 cryptography、Git、MinGW-w64 的 x86-64 GCC 和 windres、支持 `Target amd64-unicode` 的 NSIS（实测 3.11）、Inkscape、ImageMagick 以及 Debian common-licenses。手册生成另用 PyMuPDF 1.26.6、fontTools 4.61.1 和 Noto CJK 字体。打包的 Windows Python 与 SQLCipher 均来自固定的上游二进制归档，清单见 `packaging/windows/lock.json`。不复用 Linux 虚拟环境里的二进制模块，也不执行依赖的安装脚本。

以下命令从项目根目录执行。选用全新的输出目录。已有合格的当版 Windows 手册时可直接执行第二次构建，首次下载时加 `--download`。缺少归档、SHA-256 不匹配、PE 架构错误或出现未确认的系统动态库依赖都会中止构建。

```sh
export PYTHON=python3.12
cache=../windows-cache
out=../releases/7.0.1-windows-x64
"$PYTHON" packaging/windows/build.py ../windows-stage --stage-for-guide --cache "$cache" --download
```

在隔离 Windows 桌面上用待测应用包自带的解释器制作 1024 × 720 插图。下面的 PowerShell 在源码根目录运行，应用本身从发行目录加载。仅使用测试资料，不选用已有的个人资料目录。

```powershell
$python = "..\windows-stage\StockRadar\runtime\python.exe"
$env:SR_SHOTS = [IO.Path]::GetFullPath((Join-Path $PWD "..\windows-shots"))
$env:SR_TEST_WIDTH = "1024"
$env:SR_TEST_HEIGHT = "720"
$env:SR_TESTS = (Resolve-Path .\tests).Path
& $python -I -B -X utf8 -c "import os,sys,runpy,launch; launch.prepare(); sys.path.append(os.path.dirname(os.environ['SR_TESTS'])); runpy.run_module('tests.desktop.capture_guide41',run_name='__main__')"
```

将插图交回 Linux 构建机。检查慢速渲染页面，逐章核对图文和索引。验证器还会检查页数、字体、重复截图、书签与内部链接。

```sh
python3 packaging/print-guide.py ../windows-shots ../StockRadar-Guide.pdf --platform Windows
"$PYTHON" packaging/windows/build.py "$out" --cache "$cache" --guide ../StockRadar-Guide.pdf
"$PYTHON" packaging/windows/distribute.py audit "$out"
```

Windows 覆盖安装按完整版本号选择允许移除的旧文件。`packaging/windows/legacy.txt` 记录 4.5.0 至 6.6.2 各次 ZIP 首次引入的路径，`ownership.py` 生成 NSIS 指令。发布新版本前，从上版正式 ZIP 验证完整清单。若有删除、改名或分组变化，须保存各版的实际差异，不能简单累加所有路径。更新清单与 `tests/unit/test_layout.py` 中对应的版本和摘要，同时实测额外文件、未知版本和重装。

在独立测试用户下分别试用 ZIP 和安装程序。核对安装前后当前用户目录与登录项，升级、占用拦截和卸载必须保留测试资料。将同一提交的源码与构建出的 ZIP 按上文的相对路径放到 Windows。以下 PowerShell 在源码根目录运行，先解压到全新目录，再调用包内的程序。所有子进程限于测试用户。需要真实联网时，另用 `flow --close YYYY-MM-DD` 核实休市日对应的上次收盘。

```powershell
$zip = Resolve-Path '..\releases\7.0.1-windows-x64\StockRadar-7.0.1-windows-x64.zip' -ErrorAction Stop
$checkDir = Join-Path $env:TEMP ('sr-check-' + [guid]::NewGuid().ToString('N'))
Expand-Archive -LiteralPath $zip.Path -DestinationPath $checkDir -ErrorAction Stop
$app = (Resolve-Path (Join-Path $checkDir 'StockRadar') -ErrorAction Stop).Path
$python = Join-Path $app 'runtime\python.exe'
$result = Start-Process (Join-Path $app 'StockRadar.exe') -ArgumentList '--self-test-quiet' -Wait -PassThru
if ($result.ExitCode -ne 0) { throw "应用自检失败" }
& $python -I -B -X utf8 tests\release\windows_suite45.py
if ($LASTEXITCODE) { throw "业务回归失败" }
foreach ($item in 'login','duplicate','partial','selfcheck','flow','workers') {
    & $python -I -B -X utf8 tests\release\windows_payload45.py $item
    if ($LASTEXITCODE) { throw $item }
}
```

Windows 的离线套件排除由 Linux 主机完成的 DEB 打包和发行工具测试。XDG 登录项由 Linux 覆盖。符号链接需要当前系统允许实际创建。Linux 单元测试要完整覆盖旧式 XLS，请仅在测试环境执行 `python -m pip install --only-binary=:all: --require-hashes -r packaging/requirements-test.txt`。xlwt 只用于写出合成样本，应用只需 xlrd 读取。跨平台验收按顺序分别用 Linux、Windows、Linux 的解释器执行 `tests/upgrade/migrate_windows45.py` 的 `send`、`exchange` 和 `receive`，每步最后一个参数指向同一临时交换目录。该目录包含临时测试口令，不得打包。

发布前在干净提交上比对安装目录与 ZIP 的每个文件。下例的 `installed` 是测试安装目录在构建机上的路径。签名私钥保存在仓库与输出目录之外。核验无需私钥。此过程只在本机写入项目 Ed25519 签名、清单、公钥和校验表，不创建 Authenticode 代码签名，也不上传发行文件。

```sh
"$PYTHON" packaging/windows/distribute.py audit "$out" --installed "$installed"
"$PYTHON" packaging/windows/distribute.py sign "$out" --installed "$installed" --key "$STOCKRADAR_SIGNING_KEY"
"$PYTHON" packaging/windows/distribute.py verify "$out" --installed "$installed"
```

## Linux x86-64 环境

在 Debian 或 Ubuntu 桌面系统上使用带共享库的 CPython 3.12、Bash、GNU coreutils、GNU tar、gzip、binutils、dpkg、base-files、diffutils 和 `dependencies.txt` 中的运行库。建议在最旧的目标系统上构建，随后逐个版本验证。构建和验证都会使用临时目录，建议预留 2 GB 可用空间。

## 构建

在项目根目录执行以下命令。前两步准备依赖。安装完成后，打包脚本无需联网。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r packaging/requirements-build.txt
PYTHON=.venv/bin/python bash packaging/build-linux.sh
```

默认输出到 `../releases/7.0.1/`。同名文件已存在时，脚本会停止并保留原件。再次构建可在脚本后指定新的输出目录，如 `bash packaging/build-linux.sh ../releases/7.0.1-rebuild`。相对路径以项目根目录为准。

| 文件 | 内容 |
| --- | --- |
| `StockRadar-7.0.1-linux-x86_64.tar.gz` | 便携程序，解压到 `StockRadar/` |
| `stockradar_7.0.1_amd64.deb` | 保留原包名和安装路径，使用 xz 压缩 |
| `StockRadar-7.0.1-source.tar.gz` | 本项目的源码、界面、文档、测试、打包配置与脚本，解压到 `StockRadar/` |
| `SHA256SUMS` | 上述三个文件的 SHA-256 校验值 |

脚本把列出的文件复制到空目录并从该副本构建两个程序包。若构建用 CPython 在 `ssl.py` 旁提供 `codex-rejected-cas.pem`，PyInstaller 会将该拒绝列表随包放到 `_internal/`。脚本对实际可执行文件运行 `--check-https`、`--check-guide` 和 `--check-security`。离线检查默认 SSL 上下文和证书验证设置、手册章节和页面覆盖，并在独立临时库导入示例 XLSX、加密、修改密码和迁移恢复，失败即停止。项目内的虚拟环境、数据库、编译缓存、日志和旧发行包不会打包。添加新目录、资源类型或依赖时，请同步检查脚本中的文件清单、PyInstaller 配置、系统依赖及许可。

## 开发检查

在仓库根目录使用装好构建和测试依赖的解释器。用 `python -B -m unittest discover -s tests/unit -t . -q` 单独跑单测。在含有 `v6.6.2` 标签及对应提交的 Git 仓库中，用 `python -B -m tests.release.check_suite` 对照 6.6.2 的测试清单，检查遗漏和重复。完整流程还要准备发布标签，运行离线集成和多代旧库测试。桌面测试会创建独立的临时资料，不需要提供自己的账户。

```sh
export PYTHON=.venv/bin/python RUFF=.venv/bin/ruff
bash packaging/ci-linux.sh test
bash packaging/ci-linux.sh desktop-small
bash packaging/ci-linux.sh desktop-wide
bash packaging/ci-linux.sh build
```

`tests/` 按运行方式组织，`tools/` 单独放性能、容量与连续运行工具。带 `--baseline` 的资料升级验证需要完整仓库，单测和指定旧包的升级检查也可在已解压的源码包运行。实际分发文件见 `packaging/layout.py`。新增业务目录时，请同步更新构建清单和[工程结构](../docs/ARCHITECTURE.md)。

## 验证

在项目根目录运行以下命令。指定了输出目录时，将同一目录传给验证脚本。

```sh
.venv/bin/python -m tests.release.verify_release
```

脚本校验三份文件，解压到临时目录，对比两个程序目录、源码中的界面与文档，检查包名、版本、架构、链接、图标、启动项和许可。若装有 `desktop-file-utils`，还会运行 `desktop-file-validate`。以上步骤不会安装或运行程序。也可在发行目录执行 `sha256sum -c SHA256SUMS` 单独校验下载文件。

仅对可信的本机构建，可加 `--smoke` 分别执行上述三项离线自检，再离屏启动两份程序并检查临时示例库的复盘记录和 SQLite 完整性。需使用允许 Qt WebEngine 沙箱的普通用户环境，临时目录所在磁盘须允许执行程序。完整验收还需在目标桌面验证安装、升级、中文搜索、托盘、文件导入、备份恢复和重启后持久化，并独立测试联网接口与证书校验。

公开发行前核对 `build-linux.sh` 中的 Maintainer 和项目网址，并完成 [第三方软件说明](THIRD-PARTY.md) 中列出的检查。使用公开的项目身份，避免写入私人邮箱。

## 跨版验证

### Linux 安装更新

只有 DEB 提供 `/usr/libexec/stockradar/install-update` 和绑定该路径的 PolicyKit 操作。安装器用系统 Python 的隔离模式运行，复用与客户端完全相同的签名校验源码。按当前桌面的单次授权执行，没有后台服务或免密规则。不要将修改过的程序放在已安装路径试验。

1. 运行 `PYTHONPATH=. python3 -B -m unittest tests.unit.test_update46 tests.unit.test_deb603`。使用临时生成的签名、最小 DEB、独立 dpkg 数据库和不接入软件源的 APT 模拟。测试进程不会调用真实的提权程序。
2. 在隔离环境执行 `QT_QPA_PLATFORM=offscreen python3 -B -m tests.desktop.desktop_deb603`。核对恢复已下载文件、复盘写入期间阻止安装、备份结束后再次点击、等待资料关闭、安装、释放锁、重新打开窗口的顺序。另运行 `QT_QPA_PLATFORM=offscreen python3 -B -m tests.desktop.desktop_update46` 检查下载、取消、备用入口和重试。
3. 上线前用可丢弃的 Debian 桌面实测系统弹窗。先取消再重试，验证授权前后安装版本、签名与本地包摘要。预检只允许 APT 计划更新 `stockradar` 一项。安装只在客户端确认关闭后用 dpkg 对授权端的私有副本执行，完成后再读系统软件包状态。记录哪些步骤使用了替身和降版本号的测试构建。
4. 在备选安装器中单独验证 GDebi。它会在用户点击「安装」时才启动 pkexec，部分会话中调用进程已退出会使授权被拒。用普通用户窗口发起安装并关闭应用窗口，核对数据库已关闭、资料锁已释放。调用进程等待 GDebi 结束，不据此推断安装成功，也不自动重开。取消、完成和错误退出分别核验。其他软件中心可能持久运行，不等待它们退出。

### 旧资料迁移

备齐可信的历次发行文件后，执行 `.venv/bin/python -B -m tests.upgrade.upgrade29 --source`，用当前源码测试升级。省略 `--source` 则测试待验的 DEB。两种方式都在临时目录生成模拟资料。`tests/upgrade/upgrade29.py` 的 `SOURCES` 列出 1.6.0 至 6.6.2 的 28 个来源版本。默认在项目旁的 `releases/` 查找这些源码包与各版校验清单，可用 `--releases` 指定目录。用 `--deb-dir` 指定待测 DEB 和配套 `SHA256SUMS` 所在目录。

本地没有旧包时，可在保留完整 Git 历史和发布标签的仓库中运行 `.venv/bin/python -B -m tests.upgrade.upgrade29 --source --baseline`。这条命令核对 `BASELINES` 中的 12 个固定提交，不需要旧安装包。Linux 持续集成也运行这条命令。

用当前源码验证 6.6.0、6.6.1 和 6.6.2 升级时，还会分别运行 `tests/upgrade/upgrade_cloud66.py` 中的 16 组云端模拟重启检查。每组用两个进程和一个新建的临时库，核对退出或直接关闭数据库之后的授权状态、限流截止时刻、请求次数和交易记录。测试使用合成回答，禁止联网。

6.6.2 的当前源码升级测试还会运行 `tests/upgrade/behavior_parity.py`。用同一 Python 解释器分别启动两个独立的进程，固定演示行情、日期和随机种子。逐字段核对经典选股、多策略、日线回测、收盘推荐及筛选轨迹、复权、交易日历和五日模拟。`tests/upgrade/lot_recovery.py` 还会用旧版建立三批未平仓的合成持仓，比较恢复后卖出 900 股、旧版直接卖出以及冻结账本。使用临时资料，禁止对外请求。出现差异时先查看报错中的字段路径，区分输入和结果的变化。日后有意更改策略或日历时，固定既有场景，单独记录新规则及预期差别。

新版本定稿时请按项目根目录的 AGENTS.md 维护 docs/ROADMAP.md、对应方案和 README.md。所有 docs 目录下的 Markdown 文件会随安装包提供。

## 订阅与助手回归

独立测试使用临时目录、测试身份、合成成交和回环服务。无需在构建机提供个人浏览器、登录凭据或模型余额。完整持续集成包含登录、协议、工具、投研、历史实验、五日模拟以及两种分辨率的悬浮助手测试。以下为单独复查方式。

```sh
export PYTHONPATH=. QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1
python -m unittest tests.unit.test_subscription662 tests.unit.test_tools662 tests.unit.test_agent662 tests.unit.test_pipeline662
python -m tests.desktop.desktop_plan662
python -m tests.desktop.desktop_agent662
python -m tools.assistant_performance662
python -m tools.soak_subscription662 --speed 24 --days 5 --encrypted --lists
python -m tools.soak_subscription662 --speed 30 --days 2 --outages
```

`tools/assistant_performance662.py` 在约 5,900 条行情中让演练任务持续推送进度，切换到问答并模拟中文组合输入。检查焦点、选区、草稿、任务结果及无关状态栏写入，耗时仅供比较。Linux 和 Windows 的源码持续集成都执行此项。

最后两次为独立长测。使用临时 TLS 证书与环回地址，保持桌面事件循环，检查五个交易日、授权续期、回执统计、限流和无效证据。合成时钟会加速交易时段。另见[首次连接](../docs/checks-6.6.2.md)及[当前验收记录](../docs/checks-7.0.md)。

## 数据修复和两种运行方式

在项目根目录执行以下检查，使用临时的空库或合成资料。请勿传入自己的资料目录。Windows 发行检查会使用安装目录内的应用模块。

```sh
export PYTHONPATH=. QT_QPA_PLATFORM=offscreen
.venv/bin/python -B -m unittest tests.unit.test_refresh30 tests.unit.test_schedule31 tests.unit.test_updates63 tests.unit.test_collector41
for page in repair63 quality30 schedule31 collector41 options63 menu61; do
    .venv/bin/python -B -m "tests.desktop.desktop_${page}"
done
```

第一组验证修复范围与读写、已有任务、授权变更、保存失败的回滚和重试。桌面测试实际点击一键修复、撤销、切换收盘更新方式和换机入口。Linux 的 `tests/release/package_workers41.py` 与 Windows 的 `tests/release/windows_payload45.py workers` 还会用已打包的程序，在无证券的加密资料库启动独立进程，检查新心跳，改回窗口内更新并核对进程停止和时间保留。默认不使用外部行情。

## 工作台与云端操盘验证

在 Linux 的项目根目录用隔离的 Python 3.12 环境运行。首先执行 `bash packaging/ci-linux.sh test` 和 `bash packaging/ci-linux.sh desktop`，或为这两条命令指定 `PYTHON` 和 `RUFF`。前者包含临时回环 TLS 服务、测试证书与模拟回答，后者用两种窗口尺寸操作工作台、模拟操盘、历史训练和旧版流程。需允许临时本机端口、当前用户的 Qt WebEngine 子进程和临时文件。

可以单独执行以下可靠性测试。每条命令自行建立临时资料，使用合成行情与可重复的模型回答。无需密钥，不连接券商或真实模型。

```sh
export PYTHONPATH=. QT_QPA_PLATFORM=offscreen
.venv/bin/python -B -u -m tools.soak_cloud50
.venv/bin/python -B -u -m tools.soak_desktop50 --speed 1 --days 1
.venv/bin/python -B -u -m tools.soak_transport50 --speed 24 --days 5
.venv/bin/python -B -u -m tools.soak_ledger50 --count 100
```

第二条测试按正常速度约六小时。可加 `--lists` 同时录入 65 只自选和 6 笔独立持仓，轮流停留在自选和持仓页，逐日检查加快刷新的报价、个人复盘和模型请求隔离。第三条按 24 倍速约 75 分钟。系统繁忙时可以改小倍速，给数据库和页面留出处理时间。第三条只允许连接进程内的 HTTPS 回环服务，轮换普通和分块传输。按日检查 5,210 只样本、模拟成交、请求计数、测试用量、自动收盘与第五日周报。输出中的时间进度按模拟交易日，轮询与页面往返延迟按实际毫秒。不能用测试盈亏、测试用量或受控响应推断真实模型的能力、费用和时延。

第四条仅用内存数据库，按整数分、十进制费率和独立的买入批次队列核算合成账本。针对普通周及跨休市的五个交易日，轮流启用分批调仓。核对成交、拒单总数、回撤、费用、每日归因、周报和匿名练习的原始依据。出现差异时按输出中的 `--start` 和 `--count 1` 重现。不要使用 Python 的 `-O` 参数。

要重现跨年与请求失败的场景，在上述环境中运行以下三条命令。

```sh
.venv/bin/python -B -u -m tools.soak_desktop50 --new-year --lists --encrypted --speed 48
.venv/bin/python -B -u -m tools.soak_transport50 --days 2 --rebalance --encrypted --outages --speed 36
.venv/bin/python -B -u -m tools.soak_transport50 --days 2 --rebalance --encrypted --slow --speed 36
```

跨年测试用固定日期独立核对计划。12 月 28 至 31 日之后，第五个交易日应为 2027 年 1 月 4 日。它会跳过夜间和休市日，约需 39 分钟。`--new-year` 和 `--days` 只能选一个。后两次各约 21 分钟，分别注入限流和不合规的下单依据、延迟和请求超时，检查恢复后的报价与成交。三次都在临时目录创建加密库，结束后重新解锁，核对记录摘要和数据库完整性。

## 中文输入与股票选择验证

运行 `python -B -m tests.desktop.desktop_input471`。在隔离资料库中向 Qt 发送预编辑及汉字提交事件，验证顶栏、选股、监测、持仓、自选、提醒、手册和功能查找。包含约 6 千只股票、报价异步更新、未匹配与标的失效场景。Linux 构建还要检查 IBus 插件及动态库依赖。卡片还要覆盖按提醒内容分页、局部持仓汇总、原值回填、冲突写入、取消和切换行情库。通过桌面输入法实测的步骤见 [Linux 说明](LINUX.md#ime) 和 [Windows 说明](../docs/WINDOWS.md)。

运行 `python -B -m tools.input_performance471` 记录卡片与弹窗的输入、布局和帧回调时间。同机对照时请保持窗口大小、缩放和渲染环境一致。例如，复测 6.6.2 时，在该标签的源码根目录运行 `PYTHONPATH=. python -B tests/input_performance471.py`，使用[该版脚本](https://github.com/agtaguero/StockRadar/blob/v6.6.2/tests/input_performance471.py)及同目录的辅助模块。Linux 桌面检查也在 1024 × 720 的窗口中执行此回放。切换工作台卡片时，先等选中状态实际生效，再核对按钮是否可见。保存偏好的等待时间不计入输入样本，未完成切换会超时失败。

## 图表交互验证

用 `SR_TEST_SCALE=1.5 python -B -m tools.chart_performance451 --profile` 验证个股资料入口的高分屏绘制、按钮排列和返回状态。去掉 `--profile` 可复测原行情入口。两条路径随后都检查分时绘制和退出。可分别设置 1、1.25、1.5、1.75、2。运行器用默认 100% 系统倍率，Qt 在此基础上乘以指定倍率。6.0.2 起专项回放固定 1160 × 760 逻辑像素，核对 Qt、WebEngine 和实际页面缩放。若桌面本身已经缩放，请先核实系统倍率。普通桌面脚本仍使用可调整窗口来验证窄屏适配。

在隔离的模拟资料上运行 `python -B -m tests.desktop.desktop_chart451`，覆盖十字光标、滚轮、按钮、键盘、拖动、复权和分时午休。性能重放使用 `python -B -m tools.chart_performance451`。测 Windows 程序包时，在对应源码根目录用上文的包内解释器执行 `& $python -I -B -X utf8 tools\chart_performance451.py`，脚本会优先加载包里的应用。

用 `SR_TEST_SCALE` 指定 1、1.25 或 1.5，核对结果中的 `scale`。用 `SR_FRAMES` 指定每组测量帧数。保持窗口在前台，一次运行一份。脚本用时与帧间隔分别统计，仅对重绘次数及正确性设断言。

复查 [4.5.1 的历史对照方案](https://github.com/agtaguero/StockRadar/blob/v4.5.1/docs/plan-4.5.1.md)时，把[当时的图表测量脚本](https://github.com/agtaguero/StockRadar/blob/v4.5.1/tests/chart_performance451.py)复制到 4.5.0 源码副本的 `tests/`，配合同目录的 `desktop_kit.py` 和 `--baseline` 运行。

## 个人工作流

下列检查只对本机可信的 DEB 执行。默认使用新的临时资料，不读取个人数据。第一个脚本仅给临时解包的界面追加测试操作，检查引导、默认权限、账本、画像、日历、跟踪、分钟和历史回测。第二个启动包内两个独立进程，检查加密库、心跳、暂停和防重入。

```sh
.venv/bin/python -B -m tests.release.package_flow41
.venv/bin/python -B -m tests.release.package_workers41
```

可将发行目录作为位置参数。仅需要联网验证时，给第一个脚本追加 `--close YYYY-MM-DD`，在客户端显示「上次收盘」的盘前或休市时段指定最近一次已收盘的交易日，先等启动时的自动刷新完成。报价不足 22 份时，脚本会点击顶部工具栏的刷新按钮。随后核对默认股票和指数的报价、时间及确认日线。Windows 包可用同样的日期运行 `tests\release\windows_payload45.py flow --close YYYY-MM-DD`，须使用该版本的 `runtime\python.exe`。第二个可加 `--sample`，仅用合成的 600036 期初账本验证默认排除、授权加入及加密后台的公开行情积累。另加 `--minutes` 会验证当日分钟条数和收盘集合竞价。均不发送手机消息。测试结果取决于行情源、日历与当地网络。

## 首页示例与研究功能验收

在项目根目录用新的临时目录设置 SR_SHOTS，指定 SR_TEST_WIDTH=1440、SR_TEST_HEIGHT=960、QT_QPA_PLATFORM=offscreen 和 PYTHONPATH=. ，再运行 `python -B -m tests.desktop.capture_showcase60`。只使用独立的合成示例库。逐图检查内容，确认无个人数据或错误提示，去掉 demo60- 前缀后放入 docs/images。请勿把日志、临时库和整批截图一起提交。使用 `python -B -m tests.desktop.capture_showcase60 --check` 可在临时目录中演练流程，验证 12 个示例与 README 逐个匹配。

在同一 Python 环境可运行 `python -B -m tools.scale52`、`python -B -m tools.scale57` 和 `python -B -m tools.scale59`，分别测试大股票池的历史体检与因子筛选、滚动验证、收盘复盘和训练翻页。用 `tools/ablation57.py` 比较简化树与岭回归。数据为合成样本，不能用来证明收益。两套桌面脚本新增的历史实验和同场对照均无需真实 API 密钥。

### 跨系统资料往返

两端各自的单元测试包含三次独立打开资料库的加密往返。核对 Linux 源码和 Windows 实际包时，可在同一个空白测试目录先在 Linux 运行 `python -B -m tests.unit.test_portability60 start 目录`，在 Windows 用包内解释器运行 `relay 目录`，最后回 Linux 运行 `finish 目录`。交换顺序再测一轮，换用另一空目录。Windows 从应用目录执行时用 `launch.prepare()`，将与标签对应的仓库根目录追加到模块搜索路径末尾，再用 `runpy.run_module("tests.unit.test_portability60", run_name="__main__")` 执行。具体调用方式见 `tests/release/windows_selection.py` 的 `installed_script`。

这个脚本只用于生成的教学样本。测试口令是公开常量，目录中只能放脚本生成的两个文件。检查中文备注、已有股票、冲突选择、持仓数量、策略指纹、备份以及本机的遮挡设置，禁止使用自己的资料或口令。

## 可选的图文版手册

桌面程序直接读取随包的 `docs/USER-GUIDE.md`，F1 和离线搜索不需要印刷工具。单独生成 PDF 时，在项目根目录使用新的临时截图目录，用构建环境运行离屏桌面，另用安装了 PyMuPDF、fontTools、Inkscape 和 Noto Sans CJK 的环境生成文件。验证版本为 PyMuPDF 1.26.6、fontTools 4.61.1。请勿把私人截图替换进示例目录。

```sh
export SR_SHOTS="$(mktemp -d)"
QT_QPA_PLATFORM=offscreen SR_TEST_WIDTH=1024 SR_TEST_HEIGHT=720 \
  .venv/bin/python -B -m tests.desktop.capture_guide41
python3 -B packaging/print-guide.py "$SR_SHOTS" ../releases/7.0.1/StockRadar-7.0.1-Guide.pdf
```

两端均须用当前版本、独立资料目录和 1024 × 720 窗口。截图脚本关闭自动更新，用合成数据和内置教学案例填充页面，检查没有调用行情及模型接口。每个系统分别核对 70 张插图，不能混用。变更章节顺序时一起核对截图编号和封面入口。

生成器拒绝覆盖原文件。长章按完整段落分页，插图放在所在章节最后一页。完成后会重开 PDF，核对章节、正文、书签、章内跳转、目录、插图像素和图文边界。还须人工查看封面、目录、云端模型授权与同方案、历史训练和售后帮助。Linux 签名步骤会将 PDF 加入 SHA256SUMS。Windows 版随安装包和 ZIP 提供，发布时从 ZIP 同步提取。


## GitHub 与本机自动测试

从 6.0.6 起，工作流也在 Windows 上运行共享的离线测试。当前源码入口为 `python -B -X utf8 tests/release/windows_suite45.py --source`，依赖取自 `packaging/windows/lock.json`。发行包另做安装检查。复验旧标签时，`tests/release/windows_selection.py` 会按该标签的目录结构选择测试入口。

6.6.1 交付时补入两项持续检查。Linux 的 `desktop-wide` 任务使用 Qt 离屏窗口，GitHub 托管的全量 Windows 源码套件通过后另外打开原生窗口。两端在新进程中各运行以下两个脚本，使用临时资料库。Linux 使用 1366×768，Windows 采用托管显示器能完整容纳的 1024×720。

- `python -B -m tools.daily_performance65` 设置 `SR_DAILY_ROUNDS=20`。三次预热后连续测 20 轮，记录打开推荐、复盘、行情和切换量价、估值列的布局时间和下一帧回调时间。
- `python -B -m tools.window_scale64 --quick --trace` 在 320 只、64 日的检验过程中录入，检查焦点、行选择、勾选、取消和结果持久化。用 `--short` 代替 `--quick` 可检查 5,000 只、64 日。两者都去掉则测 5,000 只、250 日。

断言只检查行为和结果，执行超时会报错。不同运行器的速度不能直接横比。Windows 指定单测和安装包内的测试不附加这两项源码检查。手动运行需使用开发环境，并让源码根目录在 Python 导入路径中。

[StockRadar CI](https://github.com/agtaguero/StockRadar/actions/workflows/ci.yml) 在主分支推送、面向主分支的拉取请求以及手动触发时运行，权限只读，不存储凭据，不使用发布私钥，不发布未签名的测试构建。需要启用 Actions，备有可用的 Linux 和 Windows 运行器与额度。Linux 负责单测、集成、两种窗口和打包，Windows 运行共享源码和桌面测试。[StockRadar Windows](https://github.com/agtaguero/StockRadar/actions/workflows/windows.yml) 另行验证签名后的安装程序与 ZIP。运行器未分配时，先到 Actions 的具体任务查看说明。本地离线回归需要完整 Git 历史与 `tests/upgrade/upgrade29.py` 的 `BASELINES` 对应标签，另装 Node.js、OpenSSL 3、Ruff 0.17.7 和中文字体。

```sh
export PYTHON="$PWD/.venv/bin/python"
export RUFF="$PWD/.venv/bin/ruff"
bash packaging/ci-linux.sh test
bash packaging/ci-linux.sh desktop
bash packaging/ci-linux.sh build
```

`test` 检查 Python 和 JavaScript，核对测试清单，执行单元测试、离线集成和 12 个固定提交的资料升级。`desktop` 在 1024 × 720 和 1440 × 960 窗口检查页面、F1、监测、积累、签名和加密交互。GitHub Actions 将它分为 `desktop-small` 和 `desktop-wide`。`build` 在临时目录构建并启动 Linux 便携包与解出的 DEB，运行用户流程、独立进程及升级回归。所有测试只使用临时资料和一次性测试密钥。

### 针对性离线压力测试

在仓库根目录用构建所用的 Python 逐项执行。保留断言，不加 `-O`。这些脚本使用合成资料和临时库，建议在 Linux 上运行。记录对比时应使用同一台机器，避开打包和其他高负载任务。常规提交不执行下列完整负载。

| 入口 | 适合复核的改动 |
| --- | --- |
| `"$PYTHON" -B -m tools.pressure66 --rounds 1000 --long-locks` | 前台自选与后台监测、归档争用。附加两次受控占锁，验证等待和忙超时记录。只复查并发时可去掉 `--long-locks`，最少 100 轮 |
| `"$PYTHON" -B -m tools.scale15` | 5,200 只股票、12 种策略、62,400 条信号，检查入选、分页和同日重复发布 |
| `"$PYTHON" -B -m tools.scale37` | 10,000 行交割单的导入、重开、去重、撤销及超限拦截 |
| `"$PYTHON" -B -m tools.scale41` | 600 只股票、200 个交易日、12 万条历史信号，核对当时可见的资料、归档和回读 |
| `"$PYTHON" -B -m tools.soak_quant47` | 50 只股票与基准的五日模拟，固定评分规则，检查独立连接重开、T+1 与结算 |

额外压力测试可运行 `PYTHONPATH=. "$PYTHON" -B -m tools.scale44`。从合成源逐分钟回放跨国庆的 20 个交易日及 30 只股票，关闭外网连接，检查备用源、断报期间重启、恢复、投递和每日收盘快照。此项不代替真实交易日观察。

## 本机发布与验签

1. 检查 Git 工作区干净、完整历史与签名公钥。正式签名使用与 `radar/base/release_signature.py` 及 `packaging/StockRadar-release.pem` 匹配的 Ed25519 私钥。保存在源码及交付目录外、限本人访问的 0700 目录、0600 文件，使用受保护存储及离线备份。禁止提交或上传到构建系统。
2. 从所选提交构建三个包并生成同版本图文 PDF。先执行上面的离线、升级、冒烟测试，再执行下面的命令。指定的密钥路径由发布者在本机设置。
3. 脚本逐个文件核对源码包与提交，核对前三个构建摘要、DEB 元数据和公钥，签署 DEB 原文、含 PDF 的 SHA256SUMS 与版本清单。清单签名覆盖去掉 signature 字段后按键排序、无空白、ASCII 转义的 JSON。清单记录提交、架构、文件名、字节数、摘要与公钥指纹。
4. 同一目录重复签名会停止。已公开版本不得覆盖。请在空目录重建新版本，再按[正式发布流程](../docs/RELEASING.md)完成标签、附件和公开回读。

```sh
out=../releases/7.0.1
"$PYTHON" packaging/release.py sign "$out" --key "$STOCKRADAR_SIGNING_KEY"
"$PYTHON" packaging/release.py verify "$out"
```

新建独立发行身份时，用 `openssl genpkey -algorithm ED25519 -out "$STOCKRADAR_SIGNING_KEY"` 在新的受保护位置生成密钥。只在首次建立新身份时操作，避免覆盖原密钥。用 `openssl pkey -in "$STOCKRADAR_SIGNING_KEY" -pubout` 导出公钥，更新固定公钥、指纹与升级信任说明。变更签名身份后旧版将拒绝新签名，需另行核验过渡版本。

## GitHub Releases

用户安装包和手册统一放在 [Releases](https://github.com/agtaguero/StockRadar/releases/latest)。本地构建与签名完成后使用 `packaging/publish.py` 和 GitHub CLI，先校验草稿再发布。[发布与回读步骤](../docs/RELEASING.md)包含常规上传、可选中转和 Windows 原生回归。历史 4.5.0 下载分支仅供追溯。请勿在主分支、标签源码或新下载分支提交安装包。
