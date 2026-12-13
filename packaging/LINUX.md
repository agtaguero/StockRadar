# 观潮 StockRadar 4.6.0 · Linux x86-64

适用于带图形桌面的 64 位 Intel 或 AMD 电脑。目标系统为 Debian 12 及以上或 Ubuntu 22.04 及以上版本。两个程序包都包含 Python、PySide6、Qt WebEngine、拼音词典和本地界面。已有桌面依赖时，解压、启动、使用演示数据均可离线进行。更新行情需要网络。

## 从旧版升级

先从托盘完全退出旧版，再备份整个用户数据目录。两种版本共用用户数据，默认位置为 `~/.local/share/stockradar/`，设置 `XDG_DATA_HOME` 或 `STOCKRADAR_HOME` 后位置会变化。保留升级前的备份。需要回退时，先退出新版，再用备份恢复旧版数据，避免用旧版直接打开升级后的库。卸载安装包会保留用户数据。

4.6.0 开始默认每日检查 [GitHub 正式版](https://github.com/agtaguero/StockRadar/releases/latest)。左下角版本号可立即检查、关闭自动检查或跳过某一版。4.5.1 和更早版本请先手动升级一次。检查只读取公开清单，下载更新需要你主动点击。安装包和签名清单保存于本机资料目录的 `updates/版本号/`。

需要排查网络时，在终端运行 `stockradar --check-updates`。免安装版可运行 `./StockRadar/StockRadar --check-updates`。命令只核验公开清单，显示当前版本、正式版本和提交号，不下载安装包，也不会改变自动检查设置。

安装版在签名和摘要通过后选择「退出并安装」。也可选「复制安装命令」，退出程序后核对命令再执行。若系统将 DEB 当作压缩包打开，关闭归档工具，在下载目录执行 `sudo apt install ./stockradar_4.6.0_amd64.deb`，以后将文件名换成实际版本。程序不会自行提权。免安装包请解压到新目录。升级前请先备份，暂停监测及后台积累。

4.5.1 改进高分屏下的 K 线缩放、拖动与十字光标显示。双击图表复位，分时、日 K 和周 K 各自保留查看区间。无需修改数据源或重新导入历史行情。

4.5.0 合并 V4.2 至 V4.5。重点监测和后台积累可分别选择是否纳入交割单持仓，两项初始均不加入。已有用户请核对重点范围、黑名单和推送渠道。「20 日质量」从启用后开始实际采样，不倒填过去的观测。

4.1.0 合并 V3.3 至 V4.1。左下角「用户手册」内置[快速上手与常见问题](docs/USER-GUIDE.md)，F1 可看当前页说明。建议先在演示库体验「交割单账本 → 预览演示账单 → 交易画像」。新版默认不启用密码、加密、独立进程或手机推送，不自动上传账单或连接券商。

启用加密前，先把两种行情库各自导出为独立密码的加密迁移包，保存在其他安全位置。可从「安全与偏好」设置密码、锁定时间与外部备份目录。请妥善保管密码。遗忘启动密码后无法用普通库副本找回，需使用另存且知道独立密码的迁移包。旧导出文件和外部副本不随设置变化。再升级时先暂停后台积累和独立监测，并完全退出窗口和托盘。

3.2.0 首次打开旧库时为已有确认日线建立版本基线。该过程耗时和新增磁盘占用与日线数量有关，请预留足够空间并等待启动完成。升级前缺失的成员和版本无法倒推。联网库在已核验交易日 15:00 后运行时，自动留存本机范围，不额外联网。到「数据与维护 → [股票池与日线](docs/ledger-ui32.md)」查留档，到「策略分析 → [历史池回测](docs/replay32.md)」核对信号。刚升级时可先用模拟库演练。

3.1.0 新增收盘归档任务表，保留原有的行情和日线维护设置。[自动维护](docs/schedule31.md)及自动重试默认关闭。在联网库自行启用后，需让软件在已核验交易日的设定时间保持运行。使用[覆盖日历](docs/calendar31.md)看缺口与趋势，回测前可[检查可用区间](docs/range31.md)。

3.0.0 首次打开对应数据库时增加历史档案、更新记录和联合回测表。原有资金与财务缓存保留，并以升级时刻作为可核验的首次观察时间。联网行情下点[数据质量](docs/quality30.md)中的[一键更新](docs/refresh30.md)，在[历史档案](docs/history30.md)核对日期。新采集的记录不会用于更早的交易日。可先在模拟行情试用[联合回测](docs/joint30.md)，查看示例信号和成本。

2.9.0 同时包含 2.8 和 2.9，首次打开会添加资金、财务、公告、模型设置和投研报告表。先看[版本索引](docs/ROADMAP.md)，再在模拟行情试用[投研报告](docs/assistant29.md)、[自然语言选股](docs/language29.md)和[公告与新闻](docs/events29.md)。联网库的[资金](docs/funds28.md)和[财务](docs/finance28.md)资料需手动更新。普通报告不依赖模型。[云端模型](docs/model29.md)默认关闭，用前核对接收方、内容和费用。数据库和导出文件可能包含私人资料。

2.7.0 已合并 2.5、2.6 和 2.7，无需安装中间版本。可直接使用[行情增强](docs/data25.md)、[ETF 与北交所](docs/assets25.md)、[策略工坊](docs/formula26.md)、[自定义策略提醒](docs/alerts26.md)、[自定义回测](docs/tester26.md)和[情绪周期](docs/cycle27.md)。行情增强的自动维护需要手动开启，运行时请保持软件开启和联网。

2.1 至 2.4 的更新一并保留。首次打开对应行情库时增加[条件选股](docs/rules21.md)、[信号检验](docs/study22.md)和[盲盘训练](docs/replay23.md)的数据表。[压力测试](docs/stress24.md)只读已有账户。原有自选、持仓、交易日志和模拟账本继续使用。

2.0 首次打开每个行情库时增加复盘快照、交易日志和样本外验证表。可先在模拟行情练习[复盘助手](docs/review20.md)、[交易日志](docs/diary20.md)和[样本外验证](docs/validation20.md)。不需要安装模型。

1.6 首次打开各行情库时自动创建回测和模拟账户表。原持仓和模拟交易分别记账。初次使用可在模拟行情中打开「策略回测」或「模拟交易」。详细步骤见随包的 [1.6 使用说明](docs/lab16.md)。

## 离线验证发布者和文件

从本次交付中下载同版 DEB、同名 .deb.sig 和 StockRadar-release.pem。请通过独立可信渠道核实以下公钥指纹，不能单凭与安装包放在一起的公钥建立信任。

本版 Ed25519 公钥的 SHA-256 指纹（DER SubjectPublicKeyInfo）为 `e320a6b5a4623474a635ad894046ec9249098676613d98880a0d846637a9555c`。

在下载目录使用 OpenSSL 3 核对指纹，然后检查 DEB 原始字节的分离签名。只有指纹一致、显示 `Signature Verified Successfully` 且命令成功退出后才继续。校验失败时不要安装。

```sh
openssl pkey -pubin -in StockRadar-release.pem -outform DER | sha256sum
openssl pkeyutl -verify -pubin -inkey StockRadar-release.pem -rawin -in stockradar_4.6.0_amd64.deb -sigfile stockradar_4.6.0_amd64.deb.sig
```

核查便携包、源码或手册时，另下载 SHA256SUMS 与 SHA256SUMS.sig。先验校验表的签名，再检查已下载的文件，每个需要使用的文件都应显示成功。单独的 SHA-256 摘要不能确认发布者。

```sh
openssl pkeyutl -verify -pubin -inkey StockRadar-release.pem -rawin -in SHA256SUMS -sigfile SHA256SUMS.sig
sha256sum --ignore-missing -c SHA256SUMS
```

已安装可信的 4.5.0 及以后版本时，可在「安全与偏好 → 诊断与更新」选择本机 DEB，也可执行 `stockradar --verify-release stockradar_4.6.0_amd64.deb`。保留同名 .deb.sig、签名版本清单或带签名的校验表其中一组。选择 JSON 文件只核验清单本身。仅读取手动选择的本机文件或经授权的 HTTPS 清单，无后台下载或自动安装。签名为项目自行管理的分离签名，APT 不会在安装本地 DEB 时替你做这一步。

## 启动便携版

用普通用户将压缩包解压到允许执行程序的本地磁盘。选择空目录，保留 `_internal` 目录和其中的符号链接。源码包与便携包都包含 `StockRadar/` 目录，请分开解压。在下载目录执行以下命令，或解压后双击 `StockRadar` 可执行文件。

```sh
mkdir StockRadar-4.6.0
tar -xzf StockRadar-4.6.0-linux-x86_64.tar.gz -C StockRadar-4.6.0
./StockRadar-4.6.0/StockRadar/StockRadar
```

## 使用 Debian 安装包

在下载目录执行 `sudo apt install ./stockradar_4.6.0_amd64.deb`。本版沿用 `stockradar` 包名，可升级原先安装的 1.0 至 4.5.0 版本。系统缺少依赖时，APT 可能需要联网。完成后从应用菜单打开“观潮 StockRadar”，也可在普通用户终端运行 `stockradar`。卸载命令为 `sudo apt remove stockradar`。

升级前从「数据管理」创建本地备份，再从托盘完全退出旧版。联网库和模拟库各自保存设置、交易计划、风险记录和分钟监测范围。首次打开后检查「数据中心」里的最新收盘覆盖和来源状态。

## 联网行情自检

1.6.1 修复了 1.6.0 安装包缺少 HTTPS 初始化文件的问题。更新并重启后，在联网行情下点击「获取行情」或右上角的刷新图标。周末和节假日使用上一交易日收盘数据。

安装版可执行 `stockradar --check-https`，便携版可在程序目录执行 `./StockRadar --check-https`。输出 `HTTPS OK` 表示能在本机建立启用证书和主机名校验的 HTTPS 客户端。自检不连接网络，不读写账户库，无法确认外部接口是否可用。

也可执行 `stockradar --check-guide` 检查本地手册，或 `stockradar --check-security` 核对加密组件、Excel 读取和迁移恢复。两项自检不接触用户数据，自检密码随机生成且仅在进程内使用。便携版将命令改为 `./StockRadar`。

## 排查启动问题

- 缺少中文字体时，可安装 `fonts-noto-cjk`。窗口和托盘显示取决于桌面环境。
- 系统库清单见 `dependencies.txt`。提示缺少 xcb 插件时，先确认系统安装了 `libxcb-cursor0` 和 `libxkbcommon-x11-0`。在便携版程序目录可用下列命令查看缺失的库。
- 若系统策略禁止创建用户命名空间，Qt WebEngine 的进程沙箱可能无法启动。请使用允许该沙箱的普通用户桌面环境，不要用 root 启动或关闭沙箱。

```sh
ldd _internal/PySide6/Qt/libexec/QtWebEngineProcess
ldd _internal/PySide6/Qt/plugins/platforms/libqxcb.so
```

第三方组件和再分发注意事项见同目录的 `THIRD-PARTY.md` 和 `licenses/`。
