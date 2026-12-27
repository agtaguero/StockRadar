# 观潮 StockRadar · 开发与验收 TODO

## 2026-12-27 · [V7.0 工程整理](plan-7.0.md)

沿用 6.6.2 的功能，先保护旧资料，再分批重组。参阅[原建议](https://github.com/agtaguero/StockRadar/blob/a0111db5431c6a4a5f4664e67caafbaaa4970e40/docs/architecture-7.0.md)与[实测](checks-7.0.md)。

- [x] 阶段 1　资料库版本标记、升级范围、护栏测试、开发约定和僵尸清理
- [x] 阶段 2　解开循环与反向依赖
- [x] 阶段 3　按 9 层搬进目录，去掉文件名中的版本号
- [x] 阶段 4　收拢消息调度和数据库读写
  - [x] 单一消息登记、建表顺序、表写入归属与连接访问范围检查
  - [x] 新增的只读入口、旧版兼容分支、双驱动复验
- [x] 阶段 5　整理前端
- [x] 阶段 6　用冻结样本核对逐笔账本，复用相同的计算，保留不同规则

- [x] 多版本升级、手工压力测试、备用名录的行业恢复和个股迟到响应
- [ ] Linux 与 Windows 构建、实际安装、升级、画面与离线手册
- [ ] 两端签名、GitHub Actions、正式发布与公开下载回读

## 2026-12-27 · [V6.6.2 ChatGPT 订阅与自主研究](https://github.com/agtaguero/StockRadar/blob/v6.6.2/docs/plan-6.6.2.md)

- [x] 明确账户、研究、持仓和虚拟交易的授权边界
- [x] 订阅登录、模型目录、会话与撤销，使用本机测试身份验证。个人套餐需本人在浏览器授权
- [x] 订阅推理，覆盖投研、策略、模拟和对照入口，接入合成响应测试
- [x] 可审计的本地研究工具、多步任务与停止控制
- [x] 悬浮助手及仅限虚拟账户的自主操盘
- [x] [数据隔离、异常恢复、旧版兼容和两端流畅性](checks-6.6.2.md)
- [x] [手册、持续集成、签名、安装与公开回读](https://github.com/agtaguero/StockRadar/releases/tag/v6.6.2)

## 历史任务

此前各版的勾选情况见[交付时的清单](https://github.com/agtaguero/StockRadar/blob/e8514711575025a0c7b31c5fc72de70a5fb2f77f/docs/TODO.md)。按版本查找方案、确认记录和实测限制，请看[版本索引](ROADMAP.md)。
