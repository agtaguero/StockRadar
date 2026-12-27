# 观潮版本规划索引

[文档首页](README.md) · [更新记录](../CHANGELOG.md) · [开发清单](TODO.md) · [长期决定](DECISIONS.md)

## 当前版本

| 定稿日期 | 版本 | 方案 | 进度与验收 |
| --- | --- | --- | --- |
| 2026-12-28 | V7.0.1 | [工程整理、资料库升级和双端验证](plan-7.0.md) | [正式发布](https://github.com/agtaguero/StockRadar/releases/tag/v7.0.1) · [发行包验收](checks-7.0.md#release-701) · [交付清单](TODO.md) |
| 2026-12-27 | V6.6.2 | [ChatGPT 订阅与自主研究](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.6.2.md) | [正式发布](https://github.com/agtaguero/StockRadar/releases/tag/v6.6.2) · [验收](checks-6.6.2.md) · [交付清单](https://github.com/agtaguero/StockRadar/blob/e8514711575025a0c7b31c5fc72de70a5fb2f77f/docs/TODO.md) |

[7.0.0 候选源码](https://github.com/agtaguero/StockRadar/tree/v7.0.0)保留供追溯。Windows 试装中发现加密窗口测试仍引用旧入口，该候选未作为正式版公开。7.0.1 沿用同一份[实施方案](plan-7.0.md)。

7.0 以 6.6.2 发行包对应的标签 [v6.6.2](https://github.com/agtaguero/StockRadar/tree/v6.6.2) 为起点。[架构改造建议原文](https://github.com/agtaguero/StockRadar/blob/a0111db5431c6a4a5f4664e67caafbaaa4970e40/docs/architecture-7.0.md)记录了讨论时的选项。实施范围以定稿为准，后续变更在方案中追加日期和理由。发布后补充的[连续演练、双端升级和公开下载核对](https://github.com/agtaguero/StockRadar/blob/e8514711575025a0c7b31c5fc72de70a5fb2f77f/docs/checks-6.6.2.md#五个交易日的连续演练)保留在交付确认提交。

## 早期版本

下表按实际交付分组。查单版定稿日期、合并范围或未发布候选时，请看[原版本索引](https://github.com/agtaguero/StockRadar/blob/e8514711575025a0c7b31c5fc72de70a5fb2f77f/docs/ROADMAP.md)和[原验收清单](https://github.com/agtaguero/StockRadar/blob/e8514711575025a0c7b31c5fc72de70a5fb2f77f/docs/TODO.md)。旧文件中的菜单和下载说明只反映当时情况，安装请用[最新正式版](https://github.com/agtaguero/StockRadar/releases/latest)。

| 版本 | 当时解决的问题 | 依据与限制 |
| --- | --- | --- |
| 6.6.1 | [云端模拟的最短等待](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.6.md#v661) | [限流、恢复与桌面验收](checks-6.6.md#qa661) · [正式版](checks-6.6.md#release661) |
| 6.3.1 至 6.6.0 | [盘中修复、推荐检验、日常页面和写入等待](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.6.md#continue) | 随 6.6.0 交付。[样本范围](checks-6.6.md#coverage66) · [桌面对照](checks-6.6.md#paired66) · [逐日复算](checks-6.6.md#recount66) |
| 6.0.6 至 6.3.0 | [交易日历、导航、选股与设置](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.3.md) | [日历](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/checks-6.3.md#release606) · [导航](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/checks-6.3.md#qa61) · [逐笔对照](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/checks-6.3.md#qa62) · [授权与兼容](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/checks-6.3.md#qa63) |
| 6.0.1 至 6.0.5 | [图表](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.0.md#v601)与 [Linux 安装](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.0.md#v605) | 6.0.1、6.0.3、6.0.4 停止发布。改进分别随 [6.0.2](checks-6.0.md#release602) 和 [6.0.5](checks-6.0.md#release605) 交付。 |
| 5.1 至 6.0.0 | [工作台、策略、模拟、推荐和换机](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.0.md) | [逐版验收与提交](checks-6.0.md) · [Linux、原生 Windows 和 Wine 性能记录](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/performance-6.0.md)，各自的硬件和显示比例不同 |
| 5.0 至 5.0.3 | [收盘复盘与五日云端模拟](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-5.0.md) | [5,022 只样本的用量估算](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-5.0.md#exposure503) · [合并交付](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-5.0.md#results503) |
| 4.6 至 4.7.1 | [签名更新](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.6.md)、[盘前快照](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.6.1.md)、[本机模拟](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.7.md) | [中文输入与股票选择](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.7.1.md#results471) |
| 4.2 至 4.5.1 | [监测与推送](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.5.md)、[Windows 适配](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-windows-4.5.md)、[图表交互](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.5.1.md) | [4.5.0 交付与附件摘要](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/checks-4.5.md) · [原下载分支已撤下](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.5.md#archive450)。当时的 20 日合成样本只验证统计逻辑。 |
| 3.3 至 4.1 | [分红复权、交割单、观察记录与资料安全](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-4.1.md) | 九版合并到 4.1.0。[确认记录](https://github.com/agtaguero/StockRadar/blob/e8514711575025a0c7b31c5fc72de70a5fb2f77f/docs/ROADMAP.md#v33-至-v41-确认记录) |
| 3.0 至 3.2 | [历史可见时间](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-3.0.md)、[收盘积累](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-3.1.md)、[股票池与日线版本](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-3.2.md) | [数据状态](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/quality-ui30.md) · [定时更新](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/schedule-ui31.md) · [覆盖日历](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/calendar-ui31.md) · [版本追溯](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/ledger-ui32.md) · [联合回测](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/joint-ui30.md) · [历史池回测](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/replay-ui32.md) |
| 2.8 和 2.9 | [资金与基本面](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-2.8-2.9.md#fundamentals)和[投研助手](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-2.8-2.9.md#research) | 合并到 2.9.0 |
| 2.7 及以前 | [旧版使用说明](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/FEATURES.md) · [升级记录](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/UPGRADING.md) | 仅记录有原文的范围，未留存的建议无法确认。 |
