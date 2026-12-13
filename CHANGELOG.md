# 更新记录

[最新安装包](https://github.com/agtaguero/StockRadar/releases/latest) · [完整版本索引](docs/ROADMAP.md) · [功能速查](docs/FEATURES.md) · [旧版升级](docs/UPGRADING.md)

## 4.6.0 · 2026-12-14

- 左下角增加软件更新入口。每 24 小时最多自动检查一次正式版，可在更新窗口关闭，也可手动检查或跳过单个版本。
- 按当前系统和使用方式推荐安装版或免安装版。支持后台下载、进度、取消与重试。程序验证发布签名、平台、文件长度和 SHA-256。
- 安装程序启动前会再次校验，检查写入任务并请求确认。免安装包可以直接打开所在文件夹。
- Windows 和 Linux 程序、手册、签名清单和构建源码统一从 [GitHub Releases](https://github.com/agtaguero/StockRadar/releases) 获取。4.5.1 及更早版本需手动升级一次。

[版本设计与验证](docs/plan-4.6.md)

## 4.5.1 · 2026-12-13

- 光标移动时复用 K 线图层。滚轮围绕指针缩放，图外松开鼠标也能结束拖动。
- 优化高分屏读数、复权切换与详情页重复开关，Windows 增加图形兼容启动方式。

[下载 4.5.1](https://github.com/agtaguero/StockRadar/releases/tag/v4.5.1) · [性能对照](docs/plan-4.5.1.md#results451)

## 4.5.0 · 2026-12-13

[交易可靠性、持仓联动、20 日质量与签名](docs/plan-4.5.md)，另提供 [Windows x64 桌面适配](docs/plan-windows-4.5.md)。

## 更早版本

- [3.3 至 4.1](docs/plan-4.1.md)　分红复权、重点监测、交易驾驶舱、交割单、风险日历、分钟回测、交易画像、本机加密。
- [3.2](docs/plan-3.2.md)　历史股票池和行情版本追溯。
- [3.1](docs/plan-3.1.md)　自动维护和历史积累。
- [3.0](docs/plan-3.0.md)　数据质量与历史验证。
- [2.8 至 2.9](docs/plan-2.8-2.9.md)　资金与基本面、AI 辅助研究。
