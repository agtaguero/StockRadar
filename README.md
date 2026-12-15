# 观潮 StockRadar 4.7.1

面向沪深 A 股的本地桌面研究工具。在同一台电脑上看行情、设提醒、筛选股票、验证策略和复盘交易。支持 Windows 与 Linux，核心功能无需注册。

[![GitHub 正式版](https://img.shields.io/github/v/release/agtaguero/StockRadar?label=Release&color=3079d9)](https://github.com/agtaguero/StockRadar/releases/latest)
[![Linux 检查](https://github.com/agtaguero/StockRadar/actions/workflows/ci.yml/badge.svg)](https://github.com/agtaguero/StockRadar/actions/workflows/ci.yml)
[![Windows 检查](https://github.com/agtaguero/StockRadar/actions/workflows/windows.yml/badge.svg)](https://github.com/agtaguero/StockRadar/actions/workflows/windows.yml)

**[下载最新正式版](https://github.com/agtaguero/StockRadar/releases/latest)**　·　[使用手册](docs/USER-GUIDE.md)　·　[版本变化](CHANGELOG.md)　·　[报告问题](https://github.com/agtaguero/StockRadar/issues/new/choose)

## 下载与安装

正在开发 [5.0 个人投资工作台与云端 AI 模拟操盘](docs/plan-5.0.md)，进度见[开发清单](docs/TODO.md)。以下下载为当前稳定版。

选择一个与电脑匹配的程序包即可。内含运行环境和离线手册，支持 Intel / AMD 64 位处理器。

| 系统 | 日常使用 | 免安装 | 图文手册 |
| --- | --- | --- | --- |
| Windows 10 / 11 x64 | [下载安装程序 EXE](https://github.com/agtaguero/StockRadar/releases/download/v4.7.1/StockRadar-4.7.1-windows-x64-setup.exe) | [下载 ZIP](https://github.com/agtaguero/StockRadar/releases/download/v4.7.1/StockRadar-4.7.1-windows-x64.zip) | [Windows PDF](https://github.com/agtaguero/StockRadar/releases/download/v4.7.1/StockRadar-4.7.1-windows-x64-Guide.pdf) |
| Ubuntu 22.04+ / Debian 12+ amd64 | [下载 DEB](https://github.com/agtaguero/StockRadar/releases/download/v4.7.1/stockradar_4.7.1_amd64.deb) | [下载 tar.gz](https://github.com/agtaguero/StockRadar/releases/download/v4.7.1/StockRadar-4.7.1-linux-x86_64.tar.gz) | [Linux PDF](https://github.com/agtaguero/StockRadar/releases/download/v4.7.1/StockRadar-4.7.1-Guide.pdf) |

- **Windows**　双击 EXE，按向导为当前用户安装。用 ZIP 时请选择「全部解压」，再双击 `StockRadar.exe`。安装程序采用项目 Ed25519 签名，Windows 可能提示未知发布者。请核实来源后再运行。[安装、验签与换机](docs/WINDOWS.md)
- **Linux**　在下载目录运行 `sudo apt install ./stockradar_4.7.1_amd64.deb`，从应用菜单打开观潮。免安装版完整解压后执行 `./StockRadar/StockRadar`。[环境要求与排错](packaging/LINUX.md)
- **[已有旧版](docs/UPGRADING.md)**　先备份资料并退出旧程序。4.5.1 及更早版本需手动升级一次。4.6.0 起，点左下角版本号即可检查、下载并核验更新。支持跳过单个版本和关闭每日检查，安装前需要确认。

[下载签名和校验包](https://github.com/agtaguero/StockRadar/releases/download/v4.7.1/StockRadar-4.7.1-checks.zip)　·　[如何核对文件](SECURITY.md)　·　[所有版本](https://github.com/agtaguero/StockRadar/releases)

## 第一次打开

1. **先试模拟行情**　搜索一只股票，点开日 K。滚轮在指针位置缩放，按住左键平移，双击复位。
2. **切换到联网行情**　点右上角行情模式，获取行情，核对报价时间与来源。两种模式的自选、账本和提醒互相独立。
3. **建立自己的观察列表**　把候选加入自选，按需开启重点监测。随时按 **Ctrl + K** 找功能，按 **F1** 看当前页面的说明。

在「市场总览」的「监测动态」或「持仓概览」卡片中直接输入「平安银行」、`000001` 或 `PAYH`，即可筛选记录或选择股票录入。核对代码和数值后再保存。[Linux 中文输入法排查](packaging/LINUX.md#ime)

**早上打开时**，在市场总览核对上次收盘日期。09:15 起可查看集合竞价参考，09:25 起显示已核验的开盘成交。已开启自动刷新的联网库会在 09:30 后同步报价和日线。参考数据不触发交易信号。[查看时段和数据口径](docs/trading.md)

![观潮市场总览，使用模拟行情](docs/images/overview.png)

<details>
<summary>查看中文选股、个股图表和多策略选股示例</summary>

![两张卡片可独立筛选。持仓概览输入“平安”，核对股票代码再录入](docs/images/picker.png)

![日 K、均线与选股依据](docs/images/chart.png)

![按短线和波段策略筛选候选](docs/images/screener.png)
</details>

## 用 10 万元虚拟资金试运行一周

1. 切换到「联网行情」，打开「我的投资 → AI 自动交易」。也可按 Ctrl + K 搜索「量化」。
2. 选择股票池。默认使用 18 只沪深股票的内置样本，每天用截至上个交易日的日线训练本机模型。点「预览五日计划」，核对日期和参数后确认。
3. 保持应用运行或驻留托盘。第五个交易日收盘后回到「日报与复盘」，查看净盈亏、费用、浮动持仓及相对多因子组合和沪深 300 的表现。

想先看完整流程，可在模拟行情中回放五个合成交易日。实际运行时断网、退出、锁屏保护或暂停不会补单，最后一天也可能有未卖出的持仓。只做模拟，无需券商账户或 API 密钥。[查看规则与结果口径](docs/quant47.md)

## 能做什么

| 任务 | 功能 |
| --- | --- |
| 盘前筛选 | [交易驾驶舱](docs/FEATURES.md)、短线与波段策略、资金与基本面、风险日历 |
| 盘中观察 | 自选、K 线与分时、重点监测、提醒送达记录和数据质量 |
| 验证策略 | [历史股票池](docs/pool32.md)、行情版本追溯、日线与分钟回测、样本外验证、模拟交易 |
| 盘后复盘 | 交割单导入、持仓与费用核对、交易画像、推荐跟踪、盲盘训练 |
| 辅助研究 | [投研报告与证据](docs/assistant29.md)、自然语言选股、本地模型及可选云端模型 |

**数据与风险**　截图为模拟数据。免费行情可能延迟、限流或缺失，选股评分和回测结果不保证收益。观潮不连接券商下单。资料默认保存在本机，换电脑请用加密迁移包。云端模型默认关闭。[隐私说明](PRIVACY.md)

## 项目与反馈

[完整功能速查](docs/FEATURES.md) · [规划与验收](docs/ROADMAP.md) · [开发清单](docs/TODO.md) · [4.7.1 中文输入与股票选择](docs/plan-4.7.1.md) · [4.7 自动模拟交易](docs/plan-4.7.md) · [4.6.1 盘前行情](docs/plan-4.6.1.md)

[参与开发](CONTRIBUTING.md) · [构建与测试](packaging/README.md) · [发布流程](docs/RELEASING.md) · [安全说明](SECURITY.md)

提交问题时请附版本、系统和可以复现的步骤。请遮盖账号、股票列表和账本金额。项目源码公开可读，尚未指定项目开源许可证。第三方组件保留各自的[许可与声明](packaging/THIRD-PARTY.md)。
