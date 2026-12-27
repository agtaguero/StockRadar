# 观潮工程结构

[文档首页](README.md) · [从源码启动](../CONTRIBUTING.md#从源码启动) · [设计决定](DECISIONS.md) · [构建与测试](../packaging/README.md)

本文对应开发中的 [7.0](plan-7.0.md)。从隔离的 `STOCKRADAR_HOME` 启动 `main.py`，用示例库复现问题。查当前进度和已验证范围，请看[开发清单](TODO.md)和[验收记录](checks-7.0.md)。

<a id="跟踪一次桌面操作"></a>

## 从页面追到后端

`radar/app/desktop_window.py` 在 Qt WebChannel 中注册 `radar` 对象，窗口加载本地 `ui/index.html`。共用控件在 `ui/shared/`，十二组业务页面在 `ui/pages/`。先在 `ui/shared/navigation.js` 查菜单和页面标识，再按标识搜索 `RadarUI.Studio.register`。`ui/shared/registry.js` 检查重复登记，`ui/shared/events.js` 把事件交给触发时所在的页面。新增脚本或样式时，在入口页引用一次，保持 Qt 脚本最先加载、`ui/shared/app.js` 最后启动。

以「数据状态」的「一键修复」为例。排查一次点击时，分别跟踪页面标识、桌面操作名和后台任务名。

1. **页面**　`ui/pages/data/data-quality.js` 用 `quality30` 查询当前范围的缺项。确认后发送 `repair63`，带上范围和预览时收到的修复计划标识 `repairPlan`。`ui/shared/app.js` 中的 `call` 把操作名与参数交给 Qt。
2. **请求**　`radar/app/web_bridge.py` 的 `Bridge.request` 检查锁定和维护状态，在 `REQUESTS` 中查找处理函数。这组操作由 `radar/app/dispatch.py` 分派给当前资料库对应的服务。`radar/app/routes.py` 会拒绝重复登记。
3. **执行**　`radar/market/watchlist_refresh.py` 的 `Desk` 再次检查联网库、任务冲突和修复范围。`_approved` 比较所属库和[待修复项目](ref-data.md#refresh30)。范围扩大后，用户需要重新预览。任务以 `refresh30` 运行。
4. **回传**　`radar/app/job_results.py` 按任务名和令牌核对结果，再经 `radar/app/dispatch.py` 的 `RESULTS` 找到接收方。写入前，接收方检查任务所属库是否仍为当前库、股票是否仍在所选范围内。复测时覆盖中途切库、停止后重试，以及完成消息先于启动回执到达的情况。

## 按问题找代码

`radar/base/launch_paths.py` 的 `LAYERS` 定义九层依赖顺序。下表从底层到上层排列。模块只能引用同层或更低层的公开接口，禁止循环依赖。目录和文件名可调整，页面标识、操作名、表名与设置键仍需兼容旧数据。

| 在 `radar/` 下查找 | 常见改动 | 规则依据 |
| --- | --- | --- |
| `base/` | 时钟、交易日、证券代码、平台路径和数据库连接 | [交易日历](trading.md#sources) |
| `market/` | 行情源、日线、财报、质量与批量修复 | [历史资料的可见时间](ref-data.md#history30) |
| `strategy/` | 指标、选股表达式、信号与订阅提醒 | [选股与提醒](ref-strategy.md) |
| `backtest/` | 回测、样本外验证、撮合与费用 | [成交规则](ref-backtest.md#execution16) |
| `portfolio/` | 交割单、持仓、现金账、风险与练习 | [账户与风险](ref-research.md#plan19) |
| `research/` | 个股资料、每日推荐、复盘与跟踪 | [推荐成绩单](USER-GUIDE.md#个人工作台--怎样读推荐成绩单) |
| `ai/` | 模型连接、研究、模拟决策和结果核验 | [模型与授权](ref-ai.md) |
| `workers/` | 独立监测、消息投递和收盘积累 | [自动更新](ref-data.md#schedule31) |
| `app/` | 窗口、任务、资料库切换、导入与更新 | [恢复和换机](ref-storage.md) |

## 打开和升级资料库

- **选择资料库**　`radar/app/core.py` 的 `Core.switch` 先加载目标库并保存选择，成功后才关闭原连接。`radar/base/database.py` 负责 SQLite 和 SQLCipher 连接。示例库与联网库各有自己的文件。
- **判断是否可用**　`radar/base/schema.py` 读取 `PRAGMA user_version`。当前磁盘格式为 2，和应用版本分开管理。桌面可升级格式 0、1，遇到未知格式会拒绝打开。独立后台进程只接受当前格式且必需表齐全的库。
- **保护旧资料**　`radar/market/store.py` 通过 `radar/market/migrations.py` 的 `opening` 启动写事务，取得写锁后重查版本。升级非空旧库时先暂停其他写入并保留安全副本。恢复流程在已核验的临时副本上试开，原件另有保留。
- **提交变更**　业务表由所属模块维护。`radar/app/library_setup.py` 按顺序初始化各模块，和基础表变更共用事务。升级检查通过后才写入新版本号。新增步骤不要在中途提交，失败时应能回滚并重新打开。回退操作见[升级与恢复](UPGRADING.md)。

### 业务代码怎样读写

`radar/base/data_access.py` 给业务提供限时使用的接口。直接拿到连接的旧模块名单由 `tests/unit/test_architecture.py` 核对。每次收拢一处，删除相应的名单项。写入归属由 `tests/unit/test_table_ownership.py` 检查。

| 操作 | 建议调用 | 事务约定 |
| --- | --- | --- |
| 读取一行或有上限的多行 | `store.one(sql, args)` 和 `store.rows(sql, args)` | 只接受 SELECT，不提交已有改动 |
| 一组关联查询 | `store.read(query, *args)` 或 `with store.reading() as db` | 返回结果在作用域内取完，不能把游标留给下一次操作 |
| 单个写入单元 | `with store.writing() as db` | 使用原来的驱动提交或回滚边界 |
| 命令已有独立写入段 | `store.run(command, *args)` 或 `with store.session() as db` | 仅在命令自己的 `with db` 中执行增删改 |
| 一次操作需要局部回滚 | `with store.savepoint() as db` | 保留外层事务，不提前提交 |

这些接口只传给受信任的业务函数。表名和查询语句由代码定义，输入用参数绑定。不得让模型、界面或导入文件指定 SQL。后台任务使用自己的连接或冻结的值，切库后先检查任务归属再处理结果。

## 核对本地和后台授权

- **前台与切库**　`radar/app/native_dialogs.py` 的 `Guard` 管理窗口锁定，`radar/app/dispatch.py` 负责服务的接入和退出。操作登记表保存处理方式，调用时才取得当前服务。切库后不要把旧连接、预览或迟到的任务结果交给新库。
- **模型请求**　登录和任务授权分别检查。`radar/ai/session_controller.py` 在云端模拟启动或恢复时复核预览、费用确认、模型与实验状态。`radar/ai/cloud_jobs.py` 在发出任务前预留调用额度，`radar/ai/cloud_results.py` 在接收时核对归属。只做虚拟交易，资料范围见[隐私说明](../PRIVACY.md)。
- **独立进程**　`main.py` 通过 `--monitor` 启动 `radar/workers/monitor_worker.py`，通过 `--archive` 启动 `radar/workers/collector.py`。`radar/market/worker_scope.py` 分别计算监测和收盘积累的股票范围，加入账本持仓需单独授权。测试暂停或撤销时，检查取数期间范围变化、写入前复核和 `radar/workers/outbox.py` 中已排队消息的发送条件。

## 模拟账本的成交和结算

本金、股数和费用以各引擎的接口约定为准。回放把可精确到分的金额统一换成整数分，单价、比例和资金流的量纲另行保留。不能把外部显示的元直接作为内部的分入账。

| 业务入口 | 何时记账 | 必须单独保留的规则 |
| --- | --- | --- |
| `backtest.daily_account` | 收盘后预约，取得下一交易日的收盘资料后，以该日开盘价模拟成交 | 冻结资金和可卖股数，允许撤单，重开后保留预约 |
| `backtest.daily_portfolio` | 收盘信号用于后续开盘 | 交易日历、卖单重试、缺失收盘价的估值标记，期末持仓不算平仓 |
| `backtest.portfolio_book` | 当日排队的策略指令在下一开盘处理 | 组合预算与持仓限制，股息到账日和送股上市日分开核对 |
| `backtest.minute_engine` | 已结束的分钟线产生信号，后续分钟尝试成交 | 单分钟可成交数量、部分成交和未能退出的风险卖单 |
| `portfolio.cash_ledger` | 按交割单的事件次序入账 | 沿用实际导入费用、股息、税费与出入金，核对当日可卖数量 |
| `backtest.five_sessions` | 收到合格的新报价后，本地策略与对照分别撮合 | 独立的现金和持仓，各自保留交易与拦截记录 |
| `ai.cloud_engine` | 接受模型决定后，等下一笔符合时间要求的报价 | 分批模式逐笔处理可卖日期、先进先出成本及卖出费用，冻结、暂停、恢复和结算分别核对 |

开盘撮合见 `market.execution`。盘中记账共用 `backtest.execution_ledger` 的成交记录与持仓初始化，分批卖出分配见 `backtest.lots`。调整前先重跑固定样本，核对成交、拒单及余额。发现差异时应定位第一笔变化并检查其输入。不要用新版运行结果改写 6.6.2 的预期值。

<a id="怎样验证改动"></a>

## 选择测试和检查交付内容

在项目根目录按模块运行。改名后运行 `python -B -m tests.release.check_suite`，核对 6.6.2 的用例、Windows 选择范围和测试替换目标。补丁尽量用 `patch.object` 直接引用对象。用字符串指定的应用路径应能在本机解析。Linux 上的 Windows 专用函数按源码声明核对。单测可用 `python -B -m unittest tests.unit.test_schema`，桌面检查可用 `python -B -m tests.desktop.desktop_tour41`。

| 改动 | 先运行或检查 |
| --- | --- |
| 模块移动、页面和操作登记 | `tests/unit/test_architecture.py` 检查依赖、入口可达性和文件边界。`tests/unit/test_requests66.py`、`tests/unit/test_job_routes.py` 核对请求与任务。 |
| 页面加载和导航 | `tests/desktop/desktop_registry.py` 核对登记与事件，`desktop_tour41.py` 逐页检查示例库和空联网库，`desktop_menu61.py` 走实际点击路径。每个脚本独立启动。 |
| 账本与费用 | `tests/unit/test_ledger_parity.py` 对照 6.6.2 的固定样本，`tests/unit/test_financial_contracts.py` 验证交易规则。合成输入与辅助函数在 `tests/fixtures/` 和 `tests/support/`。 |
| 资料库、后台或跨进程行为 | `tests/unit/test_schema.py` 检查格式与回滚，`tests/upgrade/` 验证历史版本，`tests/integration/` 验证跨进程交互。耗时和连续运行工具在 `tools/`。 |

`packaging/layout.py` 列出源码包和桌面包的收录范围。暂存后用 `python -IB packaging/check_tree.py` 核对 Git 索引。`tests/release/` 检查实际交付物，Windows 测试按标签选择脚本，优先加载安装目录中的应用。旧版清理范围由 `packaging/windows/legacy.txt` 限定，移动新文件时保留这份历史清单。签名和公开下载核对见[发布流程](RELEASING.md)。
