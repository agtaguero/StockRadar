# 观潮 StockRadar 7.0.0 · Linux x86-64

文中以 7.0.0 为文件名示例。安装和验签时，请把命令中的版本号换成你下载的正式版本号。

适用于带图形桌面的 64 位 Intel 或 AMD 电脑。目标系统为 Debian 12 及以上或 Ubuntu 22.04 及以上版本。两个程序包都包含 Python、PySide6、Qt WebEngine、拼音词典和本地界面。已有桌面依赖时，解压、启动、使用演示数据均可离线进行。更新行情需要网络。

<a id="update"></a>

## 从旧版升级

已有资料时，先在联网库按 Ctrl + Shift + B 打开「运行状态」。若有独立任务，从「重点监测」点「暂停监测」，从「后台积累」点「暂停积累」。等待写入结束，确认「独立进程」显示「无」。完全退出桌面和托盘后，再备份包含隐藏文件的整个用户数据目录。

两种版本共用用户数据，默认位置为 `~/.local/share/stockradar/`，设置 `XDG_DATA_HOME` 或 `STOCKRADAR_HOME` 后位置会变化。保留升级前的备份。需要回退时，先退出新版，再用备份恢复旧版数据，避免用旧版直接打开升级后的库。卸载安装包会保留用户数据。

4.6.0 开始默认每日检查 [GitHub 正式版](https://github.com/agtaguero/StockRadar/releases/latest)。左下角版本号可立即检查、关闭自动检查或跳过某一版。4.5.1 和更早版本请先手动升级一次。检查只读取公开清单，下载更新需要你主动点击。安装包和签名清单保存于本机资料目录的 `updates/版本号/`。

需要排查网络时，在终端运行 `stockradar --check-updates`。免安装版可运行 `./StockRadar/StockRadar --check-updates`。命令只核验公开清单，显示当前版本、正式版本和提交号，不下载安装包，也不会改变自动检查设置。

### 当前是 6.0.2 或更早的版本

旧版只需通过系统软件安装器升级一次。请先备份资料，暂停监测、后台积累和云端模拟，无需预先卸载。

- **已关联软件安装器**　如果 6.0.2 下载后显示校验通过，点「退出并安装」。旧版会退出，将 DEB 交给默认程序。这条路径已在 Debian 12 关联 QApt 的环境中验证。
- **不清楚默认程序**　点「打开文件夹」，完全退出旧版（包括托盘）。右键 `stockradar_7.0.0_amd64.deb`，选择「打开方式 → 软件安装」。安装器也可能叫「应用中心」、Discover 或 QApt。也可以在[最新正式版](https://github.com/agtaguero/StockRadar/releases/latest)的附件中下载 DEB。

核对包名 `stockradar` 和下载页列出的版本号，选择安装或升级，按系统提示授权。完成后从应用菜单打开观潮。若看到压缩包内容，请换用软件安装器，切勿解压后覆盖程序文件。若旧版点击「退出并安装」后没有弹出授权窗口，或 GDebi 打开后自动关闭，请用系统软件中心打开同一个 DEB。

### 通过 6.0.5 及以后的安装版更新

1. 备份两个资料库，暂停重点监测、后台积累及运行中的云端模拟。等正在进行的写入完成。
2. 点左下角版本号，选择「检查更新 → 安装版 DEB → 下载更新」。下载时可以继续使用软件。
3. 提示「校验通过」后点「安装并重启」，确认版本，在 Linux 的系统弹窗中授权。观潮不会询问管理员密码。预检通过后会安全关闭观潮。安装期间请勿关机。
4. 安装完成后观潮会自动以原来的账户重新打开。只重启软件，电脑无需重启。核对左下角版本号和资料。如果开启了启动密码，仍需正常解锁。

| 遇到的情况 | 处理方式 |
| --- | --- |
| 取消授权或软件管理器忙 | 观潮和已下载文件会保留。等其他安装结束后点「安装并重启」。下次打开更新窗口也会先核验已下载的 DEB，成功后可直接安装。 |
| 安装空间不足 | 保留已下载的 DEB。清理不需要的个人文件或回收站后，再点「安装并重启」。下载、临时校验和覆盖安装需要额外空间。以本次版本为例，若都在同一分区，建议下载前留出 1 GB。分区独立时也请检查 `/var/tmp` 和 `/opt` 所在分区。 |
| 没有授权弹窗或使用了非标准安装路径 | 请在正常登录的本机桌面运行。可选「其他安装方式 → 使用系统软件安装器」或「打开软件安装器」。若桌面缺少这些程序，可打开文件夹，右键选择其他安装工具。 |
| 选择了 GDebi 备用入口 | 观潮会关闭窗口，保留发起授权的普通用户进程。请在 GDebi 内完成或取消安装，关闭 GDebi 后从应用菜单打开观潮并核对版本。 |
| 更新会改动依赖或系统包不完整 | 退出观潮，用系统软件安装器检查依赖和安装状态。不要删除包管理器锁文件。需要终端时，备用命令在「其他安装方式」中。 |
| 文件复核未通过 | 不要安装该文件。请从正式发布页重新获取。 |
| 使用免安装版 | 选择 tar.gz，解压到新目录，退出旧版再打开新程序。 |

从 4.5.1 及更早版本升级时，可参阅[跨版本资料迁移说明](https://github.com/agtaguero/StockRadar/blob/main/docs/UPGRADING.md)。本地文档位于应用目录下的 `docs/`。需要恢复旧版时，请使用升级前的备份。

## 离线验证发布者和文件

在同一条 [GitHub 发布记录](https://github.com/agtaguero/StockRadar/releases/latest) 下载 DEB 与配套校验包（如 `StockRadar-7.0.0-checks.zip`）。将校验包解压到 DEB 旁边，保留同名 .deb.sig 和 StockRadar-release.pem。请通过独立可信渠道核实以下公钥指纹，不能单凭与安装包放在一起的公钥建立信任。

本版 Ed25519 公钥的 SHA-256 指纹（DER SubjectPublicKeyInfo）为 `e320a6b5a4623474a635ad894046ec9249098676613d98880a0d846637a9555c`。

在下载目录使用 OpenSSL 3 核对指纹，然后检查 DEB 原始字节的分离签名。只有指纹一致、显示 `Signature Verified Successfully` 且命令成功退出后才继续。校验失败时不要安装。

```sh
openssl pkey -pubin -in StockRadar-release.pem -outform DER | sha256sum
openssl pkeyutl -verify -pubin -inkey StockRadar-release.pem -rawin -in stockradar_7.0.0_amd64.deb -sigfile stockradar_7.0.0_amd64.deb.sig
```

核查便携包、源码或手册时，使用校验包内的 SHA256SUMS 与 SHA256SUMS.sig。先验校验表的签名，再检查已下载的文件，每个需要使用的文件都应显示成功。单独的 SHA-256 摘要不能确认发布者。

```sh
openssl pkeyutl -verify -pubin -inkey StockRadar-release.pem -rawin -in SHA256SUMS -sigfile SHA256SUMS.sig
sha256sum --ignore-missing -c SHA256SUMS
```

已安装可信的 4.5.0 及以后版本时，可在「安全与备份 → 安全与加密 → 诊断与更新」选择本机 DEB，也可执行 `stockradar --verify-release stockradar_7.0.0_amd64.deb`。保留同名 .deb.sig、签名版本清单或带签名的校验表其中一组。选择 JSON 文件只核验清单本身。仅读取手动选择的本机文件或经授权的 HTTPS 清单，无后台下载或自动安装。签名为项目自行管理的分离签名，APT 不会在安装本地 DEB 时替你做这一步。

## 启动便携版

用普通用户将压缩包解压到允许执行程序的本地磁盘。选择空目录，保留 `_internal` 目录和其中的符号链接。源码包与便携包都包含 `StockRadar/` 目录，请分开解压。在下载目录执行以下命令，或解压后双击 `StockRadar` 可执行文件。

```sh
mkdir StockRadar-7.0.0
tar -xzf StockRadar-7.0.0-linux-x86_64.tar.gz -C StockRadar-7.0.0
./StockRadar-7.0.0/StockRadar/StockRadar
```

## 使用 Debian 安装包

右键 DEB 用软件安装器打开并按系统提示授权。也可在下载目录执行 `sudo apt install ./stockradar_7.0.0_amd64.deb`。本版沿用 `stockradar` 包名，可直接覆盖升级。安装版的系统更新工具使用 APT、dpkg、系统 Python 3、python3-cryptography 和 PolicyKit。系统缺少依赖时，软件安装器可能需要联网。完成后从应用菜单打开「观潮 StockRadar」，也可在普通用户终端运行 `stockradar`。卸载命令为 `sudo apt remove stockradar`。

升级前从「设置与数据 → 安全与备份 → 备份与恢复」创建本地备份，再从托盘完全退出旧版。联网库和示例库各自保存设置、交易计划、风险记录和分钟监测范围。首次打开后检查「数据中心」里的最新收盘覆盖和来源状态。

## 联网行情自检

1.6.1 修复了 1.6.0 安装包缺少 HTTPS 初始化文件的问题。更新并重启后，在联网行情下点击「获取行情」或右上角的刷新图标。周末和节假日使用上一交易日收盘数据。

安装版可执行 `stockradar --check-https`，便携版可在程序目录执行 `./StockRadar --check-https`。输出 `HTTPS OK` 表示能在本机建立启用证书和主机名校验的 HTTPS 客户端。自检不连接网络，不读写账户库，无法确认外部接口是否可用。

也可执行 `stockradar --check-guide` 检查本地手册，或 `stockradar --check-security` 核对加密组件、Excel 读取和迁移恢复。两项自检不接触用户数据，自检密码随机生成且仅在进程内使用。便携版将命令改为 `./StockRadar`。

<a id="ime"></a>

## 中文输入法

先用桌面的文本编辑器试打中文，再到观潮顶栏输入「中国」。在市场总览「监测动态」和「持仓概览」的搜索框里直接输入名称、代码或首字母。也可点卡片标题旁的添加按钮打开完整表单。先在输入法选字，再选股票。数量和价格栏只接受数字。

- **Fcitx 5**　使用桌面正常的输入法配置。若没有匹配的 Qt 输入插件，程序会尝试随包的 IBus 插件连接 Fcitx 5 的 IBus 前端。请在 Fcitx 5 配置的「附加组件」中检查该前端已启用，先启动输入法，再完整退出并重开观潮。在只有 Fcitx 5、没有安装 `ibus-daemon` 的桌面上，若该前端提供 IBus 门户、会话总线可用，程序会在 Qt 启动期间通过门户连接。保留用户指定的 IBus 地址和门户设置，无需另起一个输入法守护进程。
- **IBus**　确认桌面已启用中文输入源，并切换到中文模式。输入法服务和词库由系统提供。
- **Wayland**　未指定 Qt 输入模块时保留桌面原生文本输入。程序也尊重已配置的 `QT_IM_MODULES` 顺序。若其他程序正常，只有观潮无法输入，可在终端临时执行 `QT_IM_MODULES='fcitx;ibus' stockradar` 验证。免安装版请把命令末尾换成对应的程序路径。只对本次启动生效。不要把其他版本 Qt 的插件目录整体加入应用。

## 排查启动问题

- 缺少中文字体时，可安装 `fonts-noto-cjk`。窗口和托盘显示取决于桌面环境。
- 系统库清单见 `dependencies.txt`。提示缺少 xcb 插件时，先确认系统安装了 `libxcb-cursor0` 和 `libxkbcommon-x11-0`。在便携版程序目录可用下列命令查看缺失的库。
- 若系统策略禁止创建用户命名空间，Qt WebEngine 的进程沙箱可能无法启动。请使用允许该沙箱的普通用户桌面环境，不要用 root 启动或关闭沙箱。

```sh
ldd _internal/PySide6/Qt/libexec/QtWebEngineProcess
ldd _internal/PySide6/Qt/plugins/platforms/libqxcb.so
```

第三方组件和再分发注意事项见同目录的 `THIRD-PARTY.md` 和 `licenses/`。
