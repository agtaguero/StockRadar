# 观潮 StockRadar 7.0.0 开发版 · 当前正式版 6.6.2

在 Windows 或 Linux 上看沪深 A 股、管理自选和持仓、收盘复盘，也可以用历史行情练习交易。可选的云端实验让大模型管理 10 万元虚拟资金，留下五个交易日的选择、成交依据和盈亏。软件不连接券商。

[![GitHub 正式版](https://img.shields.io/github/v/release/agtaguero/StockRadar?label=Release&color=3079d9)](https://github.com/agtaguero/StockRadar/releases/latest)
[![Linux 检查](https://github.com/agtaguero/StockRadar/actions/workflows/ci.yml/badge.svg)](https://github.com/agtaguero/StockRadar/actions/workflows/ci.yml)
[![Windows 检查](https://github.com/agtaguero/StockRadar/actions/workflows/windows.yml/badge.svg)](https://github.com/agtaguero/StockRadar/actions/workflows/windows.yml)

**[下载最新正式版](https://github.com/agtaguero/StockRadar/releases/latest)**　·　[使用手册](docs/USER-GUIDE.md)　·　[版本变化](CHANGELOG.md)　·　[报告问题](https://github.com/agtaguero/StockRadar/issues/new/choose)

## 下载与安装

选择一个适合电脑的程序包即可。安装版和免安装版都包含运行环境和离线手册，支持 Intel / AMD 64 位处理器。

| 系统 | 日常使用 | 免安装 | 图文手册 |
| --- | --- | --- | --- |
| Ubuntu 22.04+ / Debian 12+ amd64 | [下载 DEB](https://github.com/agtaguero/StockRadar/releases/download/v6.6.2/stockradar_6.6.2_amd64.deb) | [下载 tar.gz](https://github.com/agtaguero/StockRadar/releases/download/v6.6.2/StockRadar-6.6.2-linux-x86_64.tar.gz) | [Linux PDF](https://github.com/agtaguero/StockRadar/releases/download/v6.6.2/StockRadar-6.6.2-Guide.pdf) |
| Windows 10 / 11 x64 | [下载安装程序 EXE](https://github.com/agtaguero/StockRadar/releases/download/v6.6.2/StockRadar-6.6.2-windows-x64-setup.exe) | [下载 ZIP](https://github.com/agtaguero/StockRadar/releases/download/v6.6.2/StockRadar-6.6.2-windows-x64.zip) | [Windows PDF](https://github.com/agtaguero/StockRadar/releases/download/v6.6.2/StockRadar-6.6.2-windows-x64-Guide.pdf) |

- **Linux**　右键 DEB，选择「打开方式 → 软件安装」并按系统提示授权。如果看到压缩包内容，请改用软件安装器。免安装版完整解压后执行 `./StockRadar/StockRadar`。[环境要求与排错](packaging/LINUX.md)
- **Windows**　双击 EXE，按向导安装到当前用户。使用 ZIP 时请选择「全部解压」，再双击 `StockRadar.exe`。安装程序附有项目 Ed25519 签名，未提供 Authenticode 签名。若系统提示未知发布者，请先核实来源。[安装、验签与换机](docs/WINDOWS.md)

[下载签名和校验包](https://github.com/agtaguero/StockRadar/releases/download/v6.6.2/StockRadar-6.6.2-checks.zip)　·　[如何核对文件](SECURITY.md)　·　[所有版本](https://github.com/agtaguero/StockRadar/releases)

### 已经装过旧版

**可以直接升到 6.6.2。** 建议先[备份资料](docs/UPGRADING.md)。升级保留原有自选、持仓、策略、模拟记录和工作台布局。云端模拟运行中建议先等收盘结算，退出后再次操作需要恢复授权。6.0.5 及更早版本的内置交易日历只到 2026 年，跨年五日模拟前请先更新。

- **Linux 系统安装版从 6.0.5 起**，点左下角版本号，选择「检查更新 → 下载更新 → 安装并重启」，按系统提示授权。只会重新打开观潮，无需终端或重启电脑。[图形安装说明](packaging/LINUX.md#update)
- **其他版本**　4.6.0 起也可以点左下角版本号检查、下载并核验更新，按提示安装。4.5.1 及更早版本请手动下载。手动安装前请退出旧程序。免安装版请完整解压到新目录。

## 第一次打开

第一次打开会问从哪里开始。选「看真实行情」联网查看沪深公开行情，选「先看示例」用虚构数据熟悉功能。两种数据分开保存，右上角随时切换。左侧八个入口按用途排列，同组页面在标题下方切换。

![市场总览，示例数据与模拟账户](docs/images/overview.png)

| 你想做什么 | 从哪里开始 |
| --- | --- |
| 盘中看行情 | 「沪深行情」按代码、名称和拼音首字母查找。用鼠标或上下键选中股票，在表格上方看 K 线、加自选或记录持仓。用空格选择多股对比。「日常设置」可调盘中当前页刷新间隔。 |
| 了解一家公司 | 点击股票打开「个股资料」。查走势、分时与盘口、财务估值、资金、公告和资讯。用「仅更新本栏」补单项，按 Alt + ← 返回原列表。 |
| 记录自选和成本 | 点星标，或在「我的自选」「持仓管理」批量添加。手工持仓按每股成本和股数录入，与交割单和模拟账户分开。 |
| 检查资料是否齐全 | 打开「设置与数据 → 数据状态」，先看本机缺项，再按需点「一键修复」。在「更新记录」查看未补齐的项目和原因。 |
| 定时补收盘资料 | 「设置与数据 → 自动更新」默认关闭。选范围与时间后保存。想在完全退出后继续，另行授权独立进程。加密库锁定或退出后会暂停。 |
| 收盘后自动复盘 | 在「收盘复盘」设置。默认于交易日北京时间 15:05 用本地资料生成。需要扩大范围时，选「本地与全市场」并确认。请保持程序运行或驻留托盘。 |
| 查看每日推荐 | 「每日推荐」分短线 1–5 个交易日、波段 2–6 周和长线 6–12 个月。每类至多 5 只，可看评分、风险、原始版本及后续表现。缺少资料时可能没有候选。 |
| 检验推荐有没有帮助 | 点「每日推荐」中的「检验表现」，再点「开始检验」。在本机按次日开盘模拟，比较扣费后的推荐、同日全部合格股和沪深 300。长线只跟踪实际保存的名单。按 F1 查看怎样读成绩单。 |
| 把选股想法变成条件 | 点「选股 → 按条件选」，用表单或输入一句话。两种方式各自保留当前草稿。也可试用内置策略，调好权重后保存到「我的策略」。 |
| 用同一段行情比较策略 | 点「模拟与回测 → 回测」，选策略、范围和时间，运行后看结果。展开「高级」核对费用和滑点，再比较交易明细与回撤。 |
| 用过去的行情训练 | 「盲盘训练」选择单股或组合，按日买入、卖出或观望。可用已有日线或「联网取历史并开局」。结算后查看费用、买卖时机和持有对照。 |
| 查询功能或术语 | 按 **Ctrl + K** 搜索，可输入旧页面名或想做的事。按 **Ctrl + I** 唤出悬浮助手，输入「什么是回撤」或「怎样设置到价提醒」。 |
| 按自己的习惯排列 | 到「市场总览 → 定制工作台」切换预设或拖动卡片。点持仓旁的眼睛隐藏首页金额。 |
| 换一台电脑 | 按 **Ctrl + Shift + B** 查看运行中的任务，用「运行与换机」选择性传递资料。需要保留交易历史时请用整库加密迁移包。 |

按 **F1** 看当前页面的操作说明。行情有疑问时，先看[盘前与休市的报价口径](docs/trading.md)，再到「设置与数据 → 数据状态 → 行情源与日线」检查行情源。[Linux 中文输入法](packaging/LINUX.md#ime)

<details>
<summary>展开界面示例（搜索、悬浮助手、持仓输入、K 线、复盘、推荐与检验、盲盘和多因子选股）</summary>

![按八个入口列出全部功能，也可按原名或日常说法搜索](docs/images/tools.png)

![悬浮助手在自主研究的离线演练中展示合成行情、回测与证据编号](docs/images/assistant.png)

![在首页分别筛选持仓和监测动态，核对匹配的股票代码](docs/images/picker.png)

![日 K、均线与成交量](docs/images/chart.png)

![收盘复盘先读四行摘要，再展开需要的部分](docs/images/review.png)

![每日推荐中同屏查看短线、波段、长线的候选和历史结论](docs/images/ideas.png)

![用合成数据演示如何阅读短线成绩单和同日对照](docs/images/scorecard.png)

![盲盘训练隐藏后续走势，按交易进度记录决定](docs/images/practice.png)

![多因子策略库中的入选、落选和主要依据](docs/images/screener.png)
</details>

## 用 ChatGPT 订阅做一次自主研究

**先试离线演练**　按 Ctrl + I 打开悬浮助手，选择「自主研究 → 离线演练」。先看它如何筛选合成报价、比较趋势、回测突破规则和列出证据。演练按固定步骤运行，不调用模型。

1. 打开「模型设置」，选择「ChatGPT 订阅」，点击「Continue with ChatGPT」。在系统浏览器确认账号和套餐授权。选择可用模型，勾选启用并保存。各台电脑独立登录，无需安装 Codex 或填写 API 密钥。
2. 进入「自主研究」，例如输入「比较 600519 和 002463 的趋势和风险，设计一条带止损的均线规则，用历史行情检验」。核对使用哪个模型、准备用哪些资料、最多问几轮，再确认。模型可以逐步选择工具，筛选、计算和回测都在本机执行。
3. 点击结论后的编号对照原始结果。资料不足时可补充资料重新研究。研究只读，策略草案需要另行确认才能保存。「自主操盘」进入五日虚拟实验，有独立的模型设置和授权。

浏览器能登录，软件却连接失败时，可在「连接选项 → 检查登录网络」核对身份服务，无需登录或消耗模型额度。默认直连，另可选择可信的[系统 HTTPS 代理](docs/model29.md#662-新增个人-chatgpt-订阅)。

套餐接入属于[官方预览](https://developers.openai.com/siwc/token-sharing-open-source)，可用性以账号、地区与工作区权限为准。请求由云端处理，与其他应用共享额度，也可能使用账号余额。可以在 [ChatGPT 用量设置](https://chatgpt.com/settings/usage) 管理。遇到限额或权限问题不会自动使用 API 计费。[操作与隐私](docs/USER-GUIDE.md#投研助手--连接-chatgpt-订阅) · [验证范围](docs/checks-6.6.2.md)

## 用过去的行情检验想法

**每日推荐的排序有用吗？** [固定样本实测](docs/checks-6.6.md#qa64)中，2023 至 2025 年有行情的 142 只股票里，短线 1、3、5 日扣费后每期平均分别落后同日合格组 0.203、0.372、0.413 个百分点。波段未证实优势。样本未含期内退市股，无法代表全市场或未来结果。另对 2026 年的 5,497 个沪深编号[扩大检验范围](docs/checks-6.6.md#coverage66)，因资料缺口分散在许多日期，六个期限均证据不足。规则与门槛保持不变。

1. **从一个问题开始。** 点「设置与数据 → 更多 → 历史数据体检」核对当时能看到的股票池、交易日、价格和财报。只有今天的清单时，先了解退市股票缺失对结果的影响。
2. **把想法写成可核对的规则。** 打开「多因子策略库」，看每只股票为什么入选或被排除。在「我的策略」修改因子、退出条件与资金限制，保存为新版本。机器学习需另看[未参与训练的时段](docs/validation-57.md)。
3. **先试离线演练。** 在「AI 历史操盘」选择「协议演练 · 不联网」，逐日对照决策和成交。再到「同场对照」比较同一时段内的策略和模型，查看费用、回撤与失败轮次。使用云模型需单独授权，发送前可预览临时编号和分档特征。[数据去向与限制](PRIVACY.md)
4. **换自己试一次。** 从已完成的实验进入「实验对照练习」，先记录选择再揭示行情。到「交易行为复盘」分开查看模拟与个人记录。一周的盈亏只说明这个区间内的表现。

## 让云端 AI 模拟操盘五个交易日

[五日试用指南](docs/FIVE-DAYS.md)　·　[为什么还没成交](docs/FIVE-DAYS.md#waiting)　·　[5,022 只股票分批实测和用量估算](docs/plan-5.0.md#exposure503)

**先看示例。** 打开「模拟与回测 → AI 模拟 → 看示例周报」。逐笔对照决策时的报价、下一笔模拟成交和收盘价，看看为什么卖出赚了钱却可能跑输继续持有。示例完全离线，使用虚构数据和人工预设的操作。点「自己选一次 · 示例」可先看匿名候选，提交后再对照结果。已结束的实验也能用原判断快照练习。

![教学案例，成交理由、当日盈亏及不交易的对照](docs/images/week.png)

**先检查股票池。** 在联网库打开「云端 AI 操盘 → 联网检查股票池」，可查看你的网络下实际取得多少报价、多少只符合条件、分几批以及首次判断至少需要多少次请求。无需密钥。休市时核对已确认的收盘数据，正式初选会重新取价。

**用自己的模型开始。**

1. 在联网库打开「云端 AI 操盘 → 配置云端模型」。选择「ChatGPT 订阅」并在浏览器授权，或选择已有 API 服务并按提示提供密钥。选择可用模型、启用并保存。先单独授权一次虚构样本测试，核对套餐和服务商的用量规则。
2. 默认本金 100,000 元，最多持有 5 只。希望模型实际收到至少 5,000 只时，勾选「合格股票达到 5,000 只才初选」。完整清单中还会排除停牌、风险警示和无有效报价的股票。勾选后若达不到数量，模型可能整天都不做初选。
3. 核对五个交易日和请求预算。盘中启动希望从开盘起观察时，勾选「从下一个完整交易日开始」。默认每天扫一轮，每批最多 600 只，每日最多 36 次，五日最多 180 次。**请求次数不等于费用上限。** 在服务商处核对费率和预算，再点「预览本轮授权」，确认后才能启动。
4. 保持电脑唤醒、联网、程序运行及资料库解锁。模型分批初选，再根据新报价和模拟持仓决定买卖、观望和复查时间。每笔委托要写明理由、风险及至少两项数据依据。程序复核后等新的合格报价，按股数、T+1、涨跌停、费用、滑点等规则模拟成交。暂停、断网或退出期间不补单。
5. 到「选股过程」看实际覆盖，在「决策记录」查原始数值、成交和拒单。第五个交易日结束后查看「日报与周报」，对比沪深 300、当天不操作的结果、回撤、已实现与浮动盈亏。期末可能还有持仓。多轮结束后可做「同方案对照」。

<details>
<summary>从示例收益曲线核对一次卖出</summary>

![五日示例曲线，选择成交点查看时间、数量、价格和费用](docs/images/curve.png)
</details>

旧版「AI 自动交易」在「模拟与回测 → 更多 → 经典功能」，运行[本地量化策略](docs/quant47.md)，默认用 18 只样本训练，无需云服务。两个实验彼此独立。

**数据与风险**　截图为合成数据。免费行情可能延迟、限流或缺失。分批选股、模型误判及模拟成交条件都会影响结果。五天只能检验这一段表现，不能证明长期可靠。默认资料留在本机，云端服务默认关闭。授权前请查看[隐私说明](PRIVACY.md)。

## 项目与反馈

[完整功能速查](docs/FEATURES.md) · [6.6.2 双端验收](docs/checks-6.6.2.md) · [云端模拟实测](docs/checks-6.6.md#cloud66) · [中文输入](docs/checks-6.6.md#ime66) · [逐版提交与验收](docs/ROADMAP.md) · [开发清单](docs/TODO.md)

<details>
<summary>查看历次方案与性能实测</summary>

- [7.0 工程整理与资料库升级](docs/plan-7.0.md)
- [6.6.2 ChatGPT 订阅与自主研究计划](docs/plan-6.6.2.md)
- [6.6.1 云端模拟的最短等待](docs/plan-6.6.md#v661) · [锁定和恢复](docs/checks-6.6.md#idle661) · [小屏与桌面缩放](docs/checks-6.6.md#scale661) · [6.6.0 双端验收](docs/checks-6.6.md#release66)
- [6.3.1 至 6.6 迭代计划](docs/plan-6.6.md#continue) · [分阶段验收](docs/checks-6.6.md) · [2026 年扩大样本检验](docs/checks-6.6.md#coverage66) · [日常响应实测](docs/checks-6.6.md#timings66) · [原生 Windows 对照](docs/checks-6.6.md#paired66) · [逐日复算](docs/checks-6.6.md#recount66)
- [6.0.6 至 6.3 简化计划](docs/plan-6.3.md) · [接续开发与交付](docs/plan-6.3.md#relay) · [选股、回测与模拟](docs/plan-6.3.md#v62) · [设置与数据](docs/plan-6.3.md#v63)
- [5.1 至 6.0 界面方案](docs/plan-6.0.md) · [流畅性实测](docs/performance-6.0.md) · [Windows 个股切换与高分屏 K 线](docs/performance-6.0.md#perf601) · [分时图优化](docs/performance-6.0.md#perf602)
- [五日模拟与收盘复盘](docs/plan-5.0.md) · [中文输入与股票选择](docs/plan-4.7.1.md) · [本地自动模拟交易](docs/plan-4.7.md) · [盘前行情](docs/plan-4.6.1.md)

</details>

[本版源码包](https://github.com/agtaguero/StockRadar/releases/download/v6.6.2/StockRadar-6.6.2-source.tar.gz) · [参与开发](CONTRIBUTING.md) · [构建与测试](packaging/README.md) · [发布流程](docs/RELEASING.md) · [安全说明](SECURITY.md)

提交问题时请附版本、系统和可以复现的步骤。请遮盖账号、股票列表和账本金额。项目源码公开可读，尚未指定项目开源许可证。第三方组件保留各自的[许可与声明](packaging/THIRD-PARTY.md)。
