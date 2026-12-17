# 观潮 StockRadar 5.9.0 开发版 · 当前正式版 5.0.3

在 Windows 或 Linux 上看沪深 A 股、管理自选和持仓、收盘复盘，也可以用历史行情练习交易。可选的云端实验让大模型管理 10 万元虚拟资金，留下五个交易日的选择、成交依据和盈亏。软件不连接券商。

[![GitHub 正式版](https://img.shields.io/github/v/release/agtaguero/StockRadar?label=Release&color=3079d9)](https://github.com/agtaguero/StockRadar/releases/latest)
[![Linux 检查](https://github.com/agtaguero/StockRadar/actions/workflows/ci.yml/badge.svg)](https://github.com/agtaguero/StockRadar/actions/workflows/ci.yml)
[![Windows 检查](https://github.com/agtaguero/StockRadar/actions/workflows/windows.yml/badge.svg)](https://github.com/agtaguero/StockRadar/actions/workflows/windows.yml)

**[下载最新正式版](https://github.com/agtaguero/StockRadar/releases/latest)**　·　[使用手册](docs/USER-GUIDE.md)　·　[版本变化](CHANGELOG.md)　·　[报告问题](https://github.com/agtaguero/StockRadar/issues/new/choose)

[V5.1 至 V6.0 开发计划与界面方案](docs/plan-6.0.md) · [每版验收](docs/checks-6.0.md)

## 下载与安装

[5.0 个人投资工作台与云端 AI 模拟操盘](docs/plan-5.0.md) 包含[首次启动优化](docs/plan-5.0.md#startup501)、[首次进入联网的改进](docs/plan-5.0.md#switch502)和[全市场复盘读取与安全退出](docs/plan-5.0.md#close503)，支持自动收盘复盘、不同周期的每日推荐和五个交易日的独立模拟账户。

选择一个与电脑匹配的程序包即可。内含运行环境和离线手册，支持 Intel / AMD 64 位处理器。

| 系统 | 日常使用 | 免安装 | 图文手册 |
| --- | --- | --- | --- |
| Windows 10 / 11 x64 | [下载安装程序 EXE](https://github.com/agtaguero/StockRadar/releases/download/v5.0.3/StockRadar-5.0.3-windows-x64-setup.exe) | [下载 ZIP](https://github.com/agtaguero/StockRadar/releases/download/v5.0.3/StockRadar-5.0.3-windows-x64.zip) | [Windows PDF](https://github.com/agtaguero/StockRadar/releases/download/v5.0.3/StockRadar-5.0.3-windows-x64-Guide.pdf) |
| Ubuntu 22.04+ / Debian 12+ amd64 | [下载 DEB](https://github.com/agtaguero/StockRadar/releases/download/v5.0.3/stockradar_5.0.3_amd64.deb) | [下载 tar.gz](https://github.com/agtaguero/StockRadar/releases/download/v5.0.3/StockRadar-5.0.3-linux-x86_64.tar.gz) | [Linux PDF](https://github.com/agtaguero/StockRadar/releases/download/v5.0.3/StockRadar-5.0.3-Guide.pdf) |

- **Windows**　双击 EXE，按向导为当前用户安装。用 ZIP 时请选择「全部解压」，再双击 `StockRadar.exe`。安装程序采用项目 Ed25519 签名，Windows 可能提示未知发布者。请核实来源后再运行。[安装、验签与换机](docs/WINDOWS.md)
- **Linux**　在下载目录运行 `sudo apt install ./stockradar_5.0.3_amd64.deb`，从应用菜单打开观潮。免安装版完整解压后执行 `./StockRadar/StockRadar`。[环境要求与排错](packaging/LINUX.md)
- **[已有旧版](docs/UPGRADING.md)**　先备份资料并退出旧程序。4.5.1 及更早版本需手动升级一次。4.6.0 起，点左下角版本号即可检查、下载并核验更新。支持跳过单个版本和关闭每日检查，安装前需要确认。

[下载签名和校验包](https://github.com/agtaguero/StockRadar/releases/download/v5.0.3/StockRadar-5.0.3-checks.zip)　·　[如何核对文件](SECURITY.md)　·　[所有版本](https://github.com/agtaguero/StockRadar/releases)

## 第一次打开

初次进入是**模拟行情**。点击首页的「切换联网」，选择「获取行情」先看指数和关注的股票，或点「更新全市场」查看沪深清单。两种行情库分开保存。右上角能切换，左侧「工作台」保留日常入口。

![市场总览，演示行情与模拟账户](docs/images/overview.png)

| 你想做什么 | 从哪里开始 |
| --- | --- |
| 盘中看行情 | 「沪深行情」可按代码、名称和拼音首字母查找。核对报价时间、来源和实际覆盖。「日常设置」里可把盘中当前页刷新调到约 5 或 10 秒。全市场排行单独更新。 |
| 了解一家公司 | 点击股票打开「个股资料」。查走势、分时与盘口、财务估值、资金、公告和资讯。用「仅更新本栏」补单项，按 Alt + ← 返回原列表。 |
| 记录自选和成本 | 点星标，或在「我的自选」「持仓管理」批量添加。手工持仓按每股成本和股数录入，与交割单和模拟账户分开。 |
| 收盘后自动复盘 | 在「收盘复盘」设置。默认于交易日北京时间 15:05 用本地资料生成。需要扩大范围时，选「本地与全市场」并确认。请保持程序运行或驻留托盘。 |
| 查看每日推荐 | 「每日推荐」分短线 1–5 个交易日、波段 2–6 周和长线 6–12 个月。每类至多 5 只，可看评分、风险、原始版本及后续表现。缺少资料时可能没有候选。 |
| 用过去的行情训练 | 「盲盘训练」选择单股或组合，按日买入、卖出或观望。可用已有日线或「联网取历史并开局」。结算后查看费用、买卖时机和持有对照。 |

按 **F1** 看当前页面的操作说明，按 **Ctrl + K** 查找其他功能。行情有疑问时，先看[盘前与休市的报价口径](docs/trading.md)，再到「数据中心」检查行情源。[Linux 中文输入法](packaging/LINUX.md#ime)

<details>
<summary>查看持仓输入、K 线、每日推荐、盲盘训练和多策略选股</summary>

![在首页分别筛选监测动态和持仓，核对同名股票的代码](docs/images/picker.png)

![日 K、均线与成交量](docs/images/chart.png)

![长线推荐的业绩、现金流、估值和风险，均为合成数据](docs/images/ideas.png)

![盲盘训练隐藏后续走势，按交易进度记录决定](docs/images/practice.png)

![按短线和波段策略筛选候选](docs/images/screener.png)
</details>

## 让云端 AI 模拟操盘五个交易日

[五日试用指南](docs/FIVE-DAYS.md)　·　[5,022 只股票分批实测和用量估算](docs/plan-5.0.md#exposure503)

**先看示例。** 打开「云端 AI 操盘 → 看示例周报」。逐笔对照决策时的报价、下一笔模拟成交和收盘价，看看为什么卖出赚了钱却可能跑输继续持有。示例完全离线，使用虚构数据和人工预设的操作。点「自己选一次 · 示例」可先看匿名候选，提交后再对照结果。已结束的实验也能用原判断快照练习。

![教学案例，成交理由、当日盈亏及不交易的对照](docs/images/week.png)

**先检查股票池。** 在联网库打开「云端 AI 操盘 → 联网检查股票池」，可查看你的网络下实际取得多少报价、多少只符合条件、分几批以及首次判断至少需要多少次请求。无需密钥。休市时核对已确认的收盘数据，正式初选会重新取价。

**用自己的模型开始。**

1. 在联网库打开「云端 AI 操盘 → 配置云端模型」。选择 OpenAI 或支持的云端服务，填写账号可用的模型 ID 和本次会话的 API 密钥，启用并保存。可以先单独授权一次虚构样本测试。云端按服务商规则计费，连接和测试也可能收费。
2. 默认本金 100,000 元，最多持有 5 只。希望模型实际收到至少 5,000 只时，勾选「合格股票达到 5,000 只才初选」。完整清单中还会排除停牌、风险警示和无有效报价的股票。勾选后若达不到数量，模型可能整天都不做初选。
3. 核对五个交易日和请求预算。盘中启动希望从开盘起观察时，勾选「从下一个完整交易日开始」。默认每天扫一轮，每批最多 600 只，每日最多 36 次，五日最多 180 次。**请求次数不等于费用上限。** 在服务商处核对费率和预算，再点「预览本轮授权」，确认后才能启动。
4. 保持电脑唤醒、联网、程序运行及资料库解锁。模型分批初选，再根据新报价和模拟持仓决定买卖、观望和复查时间。每笔委托要写明理由、风险及至少两项数据依据。程序复核后等新的合格报价，按股数、T+1、涨跌停、费用、滑点等规则模拟成交。暂停、断网或退出期间不补单。
5. 到「选股过程」看实际覆盖，在「决策记录」查原始数值、成交和拒单。第五个交易日结束后查看「日报与周报」，对比沪深 300、当天不操作的结果、回撤、已实现与浮动盈亏。期末可能还有持仓。多轮结束后可做「同方案对照」。

<details>
<summary>从示例收益曲线核对一次卖出</summary>

![五日示例曲线，选择成交点查看时间、数量、价格和费用](docs/images/curve.png)
</details>

旧版「AI 自动交易」仍可从「全部功能」找到，运行[本地量化策略](docs/quant47.md)，默认用 18 只样本训练，无需云服务。两个实验彼此独立。

**数据与风险**　截图为合成数据。免费行情可能延迟、限流或缺失。分批选股、模型误判及模拟成交条件都会影响结果。五天只能检验这一段表现，不能证明长期可靠。默认资料留在本机，云端服务默认关闭。授权前请查看[隐私说明](PRIVACY.md)。

## 项目与反馈

[完整功能速查](docs/FEATURES.md) · [规划与验收](docs/ROADMAP.md) · [开发清单](docs/TODO.md) · [4.7.1 中文输入与股票选择](docs/plan-4.7.1.md) · [4.7 自动模拟交易](docs/plan-4.7.md) · [4.6.1 盘前行情](docs/plan-4.6.1.md)

[参与开发](CONTRIBUTING.md) · [构建与测试](packaging/README.md) · [发布流程](docs/RELEASING.md) · [安全说明](SECURITY.md)

提交问题时请附版本、系统和可以复现的步骤。请遮盖账号、股票列表和账本金额。项目源码公开可读，尚未指定项目开源许可证。第三方组件保留各自的[许可与声明](packaging/THIRD-PARTY.md)。
