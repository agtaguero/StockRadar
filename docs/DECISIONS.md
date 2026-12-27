# 需要延续的设计决定

[工程结构](ARCHITECTURE.md) · [版本索引](ROADMAP.md) · [7.0 方案](plan-7.0.md)

这里保留会影响后续实现、迁移或验收的选择。日期对应当时的方案或修订。具体参数属于工程选择，用户确认的范围和未决项以各版定稿为准。

<a id="data"></a>

## 行情必须说明来源、时间和样本

- **2026-12-13**　[资金与基本面](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-2.8-2.9.md#fundamentals)采用有权使用的公开资料或导入记录。保留原值、来源、日期、单位和覆盖数。缺项留空，避免把缺失误读成零，避免把累计财报当作单季数据。
- **2026-12-14 至 15**　[盘前报价](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.6.1.md)分有效前收、买卖同价参考、竞价成交和正式盘中报价。参考价不能触发选股、提醒或模拟成交。零成交不能直接判停牌。[沪深名录](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-5.0.md)与取得有效报价、最终合格的样本分别计数。
- **2026-12-26**　[手动日历](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.6.md#v66)供用户核对后查看。仅已另行启用并授权的两个独立服务可按年获得使用许可。官方核验要求保持原样。官网核验成功后替换手动记录，保留差异供复查。

<a id="history"></a>

## 历史信号只用当时能取得的资料

- **2026-12-13**　[资金与财报](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-3.0.md)受源端披露和本机首次采集双重限制。只知公告日最早次日可用，未知留空。[股票池与日线](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-3.2.md)从真实留档时刻生效，技术预热也受版本约束。旧库在升级时建立基线。更正后的价格与今天的名单可作对照，不能替换当时记录。
- **2026-12-17**　[逐日历史与同场对照](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.0.md#v55)按席位分别授权和记账，最小化提供给模型的历史资料，仍可能被识别。保留失败轮次。训练标签、独立验证和[保留期](ref-backtest.md#validation-57)按退出时间隔开，防止模型见到未来结果。
- **2026-12-26**　[推荐检验](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.6.md#v64)先固定规则、取样、成本与期限。实际保存的名单与事后回放分开。每股 2 万元，拒单留现金，缺价不记零。按信号日等权，仅在名单、同日合格组和指数齐全时配对。至少 60 个有效信号日和 20 段不重叠区间，仍需检查不确定范围与真实成交。短线、波段和长线都保留缺口与不利结果，详见[成绩单](USER-GUIDE.md#个人工作台--怎样读推荐成绩单)与[扩大样本的限制](checks-6.6.md#coverage66)。

<a id="automation"></a>

## 定时任务独立启用，漏过的日期保持缺失

- **2026-12-13**　[桌面更新](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-3.1.md)默认关闭。后续的[独立收盘更新](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.1.md)需单独授权。两种定时方式互斥，锁定、切库、停止和重启后重新核对当前任务与资料库。收盘后补到的旧资料不能伪装成当时已取得。
- **2026-12-13**　[重点监测](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.5.md)采用 45 秒时效，普通报价 120 秒。区分有效观察、断报、明确接收、拒绝和未知送达。20 日质量只用实际观测，不能靠回放重建网络延迟或提醒。

<a id="accounts"></a>

## 各类资金和交易时点分别核算

- **2026-12-13**　[账户与资料隔离](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.1.md)要求示例和联网库分开，手工持仓、交割单、练习与模拟账本独立。覆盖和恢复先预览并确认。只做虚拟交易，不连接券商。可离线查手册与已有资料。
- **2026-12-14**　[本机五日实验](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.7.md)将量化策略与多因子对照分别记账，保留真正采到的报价和缺口。暂停不延长日期，提前结束按最后估值归档。收盘决策后的下一开盘、盘中采价与五日云端委托各有成交限制，不能互相套用。
- **2026-12-27**　[7.0 账本对照](plan-7.0.md)要求先逐笔比较时间、价格、股数、费用、持仓和可用余额。只有相同的规则才共用计算，避免为整理代码改变交易结果。

<a id="models"></a>

## 登录、使用额度和启动任务分别授权

- **2026-12-13 至 15**　[投研解读](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-2.8-2.9.md#research)默认不开云端。发送前核对接收方与证据。[云端五日模拟](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-5.0.md)仅使用公开行情与本轮虚拟账本，要求决策依据和风险说明，决策后的新报价才可撮合。[请求和费用估算](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-5.0.md#exposure503)不代表实际账单。
- **2026-12-26**　[云端等待](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.6.md#v661)遇到 429、503 至少等 90 秒，服务指定更久时遵守更久的要求。退出或换版后任务重新授权，仍遵守原等待截止时刻，不补做中断期成交。
- **2026-12-27**　[个人套餐与自主研究](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.6.2.md)通过系统浏览器逐台设备授权。会话凭据只在本次运行中使用。默认直连，可选可信的系统代理，失败时不自动转 API 计费。研究工具按本次预览限制个人资料和联网范围。登录、研究和历史实验都不能启动云端模拟。[验收记录](checks-6.6.2.md)分开标明模拟身份、真实本机模型、公开服务和个人套餐的核对范围。

<a id="desktop"></a>

## 精简入口仍保留原有记录和使用方式

- **2026-12-13 至 14**　[图表交互](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.5.1.md)同时核对性能、缩放、复权、键盘与精度。[中文输入](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.7.1.md)期间保留组词、选择、焦点和草稿。只有明确保存才改选中股票的记录，筛选和刷新不得泄漏隐藏金额。
- **2026-12-24 至 26**　[入口合并](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.3.md)时保留旧名称搜索和历史记录。[后续决定](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.6.md#continue)取代先等跨年再继续的安排。经典选股、信号检验、策略研究与本机模拟仍保留。撤销功能或删除用户资料需另行决定。
- **2026-12-26**　[桌面操作](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.6.md#v66)拒绝重复登记。确认时复查库、锁定、预览与资源是否变化，防止过期选择或迟到响应写错位置。[诊断](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.6.md#latency66)仅留聚合时间、错误类型和代码位置。写入总耗时含执行与磁盘开销，区分原生系统、兼容环境、并发压力、布局和模型等待。

<a id="release"></a>

## 双端升级和公开交付

- **2026-12-13**　[跨系统适配](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-windows-4.5.md)沿用业务规则和资料格式。程序与用户资料分离，运行环境随安装包提供。验证中文路径、加密、迁移与权限。项目分离签名和 Windows Authenticode 需分别说明。
- **2026-12-13 至 17**　[正式分发](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.6.md)使用 GitHub Releases，保留历史标签与公钥。检查、下载和安装分开确认，核对产品、平台、严格递增的应用版本和签名。签名私钥不进常规 CI。[Linux 安装](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.0.md#v605)使用系统授权，程序不收集系统密码。启动安装器后仍需核对实际版本。
- **2026-12-17 至 27**　[整库迁移与选择性同步](ref-storage.md)分别解决覆盖与合并，模型凭据和独立授权不随资料转移。7.0 从[已交付的 6.6.2](https://github.com/agtaguero/StockRadar/blob/e8514711575025a0c7b31c5fc72de70a5fb2f77f/docs/checks-6.6.2.md#正式标签与发布)继续，应用版本和磁盘格式分别管理。核对旧库、两类后台入口、中断恢复、源码及两端安装内容，再按[发布流程](RELEASING.md)验签和回读。
