# 观潮架构改造建议 · 以最新版为新起点

2026-12-27 写入。依据为 `main` 的提交 40e487d，程序版本 6.6.2，尚在验收。

**状态。** 用户已提出方向：旧版本废弃，以最新版作为新的初版，继续更新。具体做法是建议，待用户逐项确认。文中的行数和次数均由脚本统计。

[版本索引](ROADMAP.md) · [开发清单](TODO.md) · [分阶段任务](#stages) · [僵尸清单](#zombies) · [待用户决定](#decisions)

## 一、先看结论

1. **功能和测试都不错，问题在结构。** 237 个 Python 模块平铺在 `radar/`，95 个脚本和 64 个样式表平铺在 `ui/`。文件名带的是当时的版本号，例如 `quality`、`quality30`、`quality44`，看不出彼此的关系。
2. **能救，不用重写。** 模块间有 1,474 条引用，按下文分成 9 层后只有 64 条方向不对，其中 38 条只是为了取几个常量。文件顶部的导入没有循环，循环都来自写在函数里的导入。
3. **真正没人调用的函数几乎没有。** 僵尸主要是过期文档、没有流程运行的测试、旧版兼容和已被替代的功能。
4. **废弃旧版本有一个前提。** 1.0 之后直到 6.6，资料库版本号一直是 1，程序分不清新库和旧库。必须先加版本标记，才能安全删除旧的升级代码，否则可能悄悄用错旧资料。
5. **结构变乱的根源在规则。** 现在的 `AGENTS.md` 要求每版新增方案和验收文档并永久保留，却没有任何架构约束。只整理一次代码，几个版本后还会变回原样。

## 二、现状

| 问题 | 证据 | 后果 |
| --- | --- | --- |
| 没有分层 | 237 个模块在同一目录，160 个处于同一个循环中 | 改一处难以判断影响范围 |
| `core.py` 是死结 | 它引用 64 个模块，又被 36 个模块引用 | 多数循环经过这里 |
| 总调度分散 | `service16`、`17`、`18`、`20`、`24`、`27`、`services`、`workbench15` 都在分发任务。`Bridge.receive` 圈复杂度 69 | 新增一个功能要改多处登记 |
| 数据库没有边界 | 65 个模块自己建表，83 个模块直接拿主库连接 | 无法统一管理结构、迁移和写入等待 |
| 私有函数到处用 | 跨模块使用下划线开头的名字 684 次，仅 `mood._fen` 就有 123 次 | 名义上的内部实现已经不能随便改 |
| 前端全靠全局变量 | `ui/app.js` 1,824 行。约 170 个 `window.` 全局名，`document` 上挂了 50 个点击监听 | 页面互相影响，加载顺序不能动 |
| 页面有两套接法 | 29 个 `enter…`、29 个 `receive…` 全局函数，与 `Studio.register` 并存 | 同样的事有两种写法 |
| 账本有多套 | `paper16`、`portfolio16`、`ledger47`、`book54`、`engine39` 各自记账。成交规则已统一在 `execution16` | 修正一处现金或持仓计算，其他几处不会跟着变 |
| 文档过多 | `docs/` 有 101 份、9,445 行，其中方案和验收 22 份，全部随安装包发给用户 | 找不到哪份仍然有效 |

## 三、目标结构

```text
main.py                  只负责启动、单实例和命令行参数
radar/
  base/        时间、交易日历、代码格式、平台差异、数据库连接、错误记录
  market/      行情来源、日线、资金、财报、数据质量与更新
  strategy/    选股规则、因子、条件解析、信号
  backtest/    回测、参数检验、组合回放、模拟账本
  portfolio/   持仓、交割单、计划、风险、日志、练习
  research/    收盘复盘、每日推荐、检验、个股资料
  ai/          模型连接、助手、自主研究、云端操盘、模型对照
  workers/     独立监测、独立收盘更新
  app/         窗口、消息分发、设置、备份、加密、软件更新
ui/
  shared/      主题、控件、图表、与程序通信
  pages/       每个页面一个脚本，样式只作用于自己
tests/
  unit/ desktop/ release/
tools/         手动运行的性能和长时间测试
docs/          只放当前有效的文档
```

**依赖只能向上指。** 顺序为 `base`、`market`、`strategy`、`backtest`、`portfolio`、`research`、`ai`、`workers`、`app`，后面的可以引用前面的，反过来不行。每个现有模块的归属见[附录 A](#layers)。这是按现有引用关系试排的结果，个别模块可以调整，但调整后反向引用不得增加。

`portfolio` 排在 `research` 和 `ai` 前面，只表示代码依赖方向。个人持仓仍须经过原有的授权才能交给模型，这条隐私边界不变。

### 必须守住的规则

1. 新代码放进对应目录，**文件名只写用途，不带版本号**。
2. 建表和写入只放在拥有该表的模块里。别的模块通过它的函数读写，不直接写 SQL。
3. 跨模块只使用公开函数。`mood._fen`、`mood._positive`、`feeds._get` 这类已被多处使用的，改成公开名称并移到合适位置。
4. 新增页面只写一个登记项，不新增 `window.` 全局名。
5. 单个文件不超过 800 行。现在超过的 8 个文件只减不增。
6. 新功能优先扩展已有模块。确实要新建时，在提交说明里写明为什么现有模块不合适。

<a id="zombies"></a>

## 四、僵尸清单

### 1. 可以直接删

| 对象 | 数量 | 依据 |
| --- | --- | --- |
| 旧版本方案和验收 | 见[文档处理表](#docs) | 内容保留在 Git 标签中 |
| 6 份界面联测文档 | `quality-ui30`、`schedule-ui31`、`calendar-ui31`、`joint-ui30`、`replay-ui32`、`ledger-ui32` | 描述 12 月 13 日的旧菜单，如「数据与维护」「策略分析」，现已改版 |
| 操作 `saveCollector41`、`saveSchedule31` | 2 个 | 界面已改用 `saveUpdates63`，只剩测试在调用。内部的校验和暂存函数仍在使用，要保留 |
| `tape64.calibrate`、`errorlog.uninstall` | 22 行 | 程序不调用，只有测试使用 |
| 无处引用的样式 | 约 13 条 | 类名在脚本和页面中都找不到，删前逐条确认 |
| 草稿 Release | 6 个，5.0.0 至 5.0.2、6.0.1、6.0.3、6.0.4 | 从未公开，需用户同意 |
| 已并入 `main` 的远端分支 | `development/stockradar-6` 与 5 个 `maintenance/stockradar-6.0.x` | 没有未合并提交，需用户同意 |

`verification/stockradar-6-navigation` 还有 4 个未合并的测试提交，先看是否需要，再决定。

### 2. 没有任何流程运行的测试

49 个脚本、6,775 行，持续集成、发布流程和单元测试都到不了。`tests/verify_release.py` 只是把其中一些文件名列入清单，不会运行它们。

- **旧界面脚本** `desktop14` 至 `desktop20`，删除。
- **页面仍在使用的脚本**，例如 `desktop_assets25`、`desktop_finance28`、`desktop_ledger32`、`desktop_model29`。先运行，仍有价值的并入一个「逐页打开」测试并接入 CI，其余删除。不要只因为没人运行就直接删，这些页面可能因此失去唯一的桌面测试。
- **性能和长时间测试** `scale*`、`soak_*`、`pressure66`、`ablation57`，移到 `tools/`，写明何时手动运行。已经没有对应功能的删除。

核对方法：以 `ci-linux.sh`、工作流、打包脚本和全部 `test_*.py` 为起点，沿引用关系查找，到不了的就是没有流程运行的。

### 3. 旧版本兼容，加上版本标记后再删

| 对象 | 作用 | 何时可以删 |
| --- | --- | --- |
| `Store._migrate` | 1.0 的日线确认字段和峰值修正 | [阶段 1](#stage1)完成并发布之后的下一版 |
| `volume50.py` | 5.0 以前科创板成交量单位修正 | 同上 |
| `history30._legacy` | 2.x 财务和资金资料转存 | 同上 |
| `forward36` 中的 `legacy` 分支 | 早期经典选股记录 | 与经典功能一起决定 |
| `tests/upgrade29.py` 的旧版本 | 27 个历史源码摘要，从 1.6.0 开始 | 阶段 1 就可以收缩为 6.6.1 和 6.6.2 |
| `ui/workspace51.js`、`ui/cockpit35.js` 的旧页面名搜索 | 73 个旧名 | 建议保留一版后删除 |

### 4. 已被替代的功能，需用户决定

| 功能 | 替代 | 可删代码 | 牵连 |
| --- | --- | --- | --- |
| 信号检验 `study22` | 规则回测、每日推荐检验 | `radar/study22.py` 406 行、界面 354 行 | `service24`、`services`、`runtime60` 的登记。`rules21.js` 有一个跳转 |
| AI 自动交易 `quant47` | 云端 AI 操盘、历史操盘 | `radar/quant47.py`、`replay47.py` 511 行、界面 349 行 | `behavior59` 会读取旧记录，`fileops66` 有导出入口 |
| 策略研究 `study` | 内置策略回测 | `strategy.study` 和 `app.js` 中的页面 | 较小 |
| 经典选股 `select` | 内置策略、每日推荐 | `ratings50.py` 和 `app.js` 中的页面 | `strategy.analyze` 还被 `archive`、`lab16`、`multi15`、`core` 使用，**不能整个删除** |

删除时只移除页面和计算，数据表保留。历史记录提供只读查看或导出，并说明保留多久。

### 5. 看起来像僵尸，实际在用

静态检查会误报，以下不要删。

- `sql41.__getattr__`，模块级的动态转发。
- 表 `followed50`、`reminded38`，前者用于清理过期记录，后者靠写入是否成功来避免重复提醒。
- 操作 `file37`、`manual37`、`sample37`、`cancel37`、`importFormula26`、`exportFormula26`、`work50`，名称在脚本里拼接而成。
- `learning47`、`session47`、`ledger47`、`review47`，名字像旧版，但机器学习排名或云端操盘仍在使用。
- `docs/trading.md`，日历依据，程序和手册都引用。

<a id="docs"></a>

## 五、文档处理

目标是从 101 份减到约 16 份。删除前打标签，旧内容随时能从标签找回，不需要在仓库里再建归档目录。

| 处理 | 文件 |
| --- | --- |
| **保留** | `USER-GUIDE`、`WINDOWS`、`RELEASING`、`trading`（并入 `history25`）、`FEATURES` |
| **重写** | `UPGRADING` 只写从 6.6 升级。`TODO` 只留未完成项。`ROADMAP` 只留新基线以后的版本 |
| **新建** | `ARCHITECTURE`，由本文第三节整理而来。`DECISIONS`，每项长期决定写三五行，含日期、决定、原因 |
| **并入 `ref-data`** | `feeds` `sources17` `health25` `center17` `quality` `quality30` `refresh30` `schedule31` `data25` `scanner` `minute18` `assets25` `adjust17` `bars32` `history30` `pool32` `calendar31` `range31` `archive` `finance28` `funds28` `events29` `sectors` `mood` |
| **并入 `ref-strategy`** | `strategy` `multi15` `short15` `swing15` `factors15` `rules21` `formula26` `language29` `lifecycle` `watch18` `alerts26` `cycle27` `journal15` `history15` |
| **并入 `ref-backtest`** | `execution16` `portfolio16` `lab16` `signals16` `sim32` `joint30` `replay32` `replay23` `tester26` `validation20` `validation-57` `study22` `quant47` `paper16` |
| **并入 `ref-research`** | `plan19` `stress24` `diary20` `review20` `brief20` `reports29` |
| **并入 `ref-ai`** | `model29` `local20` `assistant29` `FIVE-DAYS` |
| **并入 `ref-storage`** | `maintenance` |
| **删除** | 其余的 `plan-*`、`checks-*`、`performance-6.0`、6 份 `*-ui3x`。先把仍有效的决定摘到 `DECISIONS`，未完成项摘到 `TODO` |
| **用完即删** | `plan-6.6`、`plan-6.6.2`、`checks-6.6`、`checks-6.6.2` 在 6.6.2 发布后按上一行处理。本文在改造完成后整理成 `ARCHITECTURE` |

合并时只留**当前仍成立**的规则、数据来源、公式和限制，不要整篇拼接。操作步骤一律以用户手册为准，不重复写。

**删除前要同步修改的引用。**

- 代码注释：`tape64.py` 指向 `checks-6.6`，`modelprofile50.py` 指向 `plan-5.0`，`history25.py`、`strategy.py`、`swing15.py` 指向同名文档。
- `tests/verify_release.py` 写死了 26 份文档和许多测试文件名。改为只检查用户真正需要的手册、许可和公钥。
- `packaging/windows/distribute.py` 要求 `plan-windows-4.5.md` 和 `TODO.md` 存在。
- 两端安装包只带用户手册、安装升级说明、隐私和许可，不再带开发文档。这会改变 `AGENTS.md` 第 4 条，须先得到用户确认。

<a id="stages"></a>

## 六、分阶段做

改造期间**暂停新功能**，只接受缺陷修复。每个阶段都可以独立发布，做到哪一步停下都能正常使用。

### 阶段 0　收尾 6.6.2

按原计划验收并发布 6.6.2，作为旧线最后一版。以后需要旧文档和旧代码时，从标签 `v6.6.2` 取回。发布前不要开始搬动文件，以免与正在验收的内容混在一起。

<a id="stage1"></a>

### 阶段 1　新基线 7.0.0

**为什么是 7.0.0，不是 1.0.0。** 软件更新只接受比当前更大的版本号，见 `radar/update46.py` 的 `newer`。改成 1.0.0，已安装的电脑永远收不到更新。

- [ ] A1　**资料库版本标记。** 把旧迁移集中到一个文件。首次打开旧库时先做完整备份，再迁移，最后把 `user_version` 从 1 改为 2。三步任一失败都保持原库不变。
- [ ] A2　检查所有读取 `user_version` 的地方，至少包括 `store.py` 和 `maintenance.py` 的 `_validate`。旧备份恢复后同样走一次迁移。资料库改为 2 以后，6.6.2 不能再可靠使用，升级说明要写清楚：回退须恢复升级前的备份。
- [ ] A3　`tests/upgrade29.py` 只保留从 6.6.1、6.6.2 升级，各测示例库、联网库、加密库和旧备份。
- [ ] A4　加入[附录 A 的护栏测试](#layers)，接入现有单元测试。
- [ ] A5　按[第八节](#agents)更新 `AGENTS.md`。
- [ ] A6　处理第四节第 1、2 类僵尸和第五节文档。经典功能等用户决定。

从 7.1 开始才能删除旧迁移，并拒绝打开版本号仍为 1 的资料库。提示用户先安装 7.0 升级一次，不修改原文件。因此 7.0 的安装包要长期保留。

### 阶段 2　解开循环

仍在原目录里改，不搬文件，便于审查。

- [ ] B1　`core.py` 里的 `STOCK`、`now`、`CST`、`INDICES`、`SECTORS`、`POOLS`、`DEFAULTS`、`numeric`、`tick_bar` 移到低层，`services.BLOCKING` 同样处理。仅此一项消除 38 条反向引用。
- [ ] B2　处理余下 26 条，清单见附录 A 的 `reverse`。多数只需移动一两个小函数，例如 `errorlog` 引用 `feeds.FeedError`、`signin662` 引用 `vault41.write`。
- [ ] B3　把函数里的导入移到文件顶部。只有平台专用模块、独立进程的延迟启动可以例外，并写明原因。
- [ ] B4　解决同层循环。最大的一组有 24 个模块，另有 6 组小的。

**完成标志：** `reverse` 清空，任何两个模块不再互相依赖。

### 阶段 3　搬进目录

- [ ] C1　每次只搬一层，用脚本统一改导入。**搬动和改逻辑不得放在同一个提交里**，便于逐个核对。
- [ ] C2　不留旧路径的转发文件。280 个测试文件导入 `radar`，256 处用字符串指定替换目标，例如 `"radar.core.now"`，脚本要一并处理。替换目标写错时，测试可能照样通过却没有起作用，须抽查。
- [ ] C3　去掉文件名中的版本号。同层重名的有 `quality`、`rights`、`strategy`、`factors`、`learning`、`lab`、`sim`、`evidence`、`trial`、`service`，按用途取名。
- [ ] C4　**只改文件名，不改已保存的名字。** 数据表、设置键、页面键、操作名和 `.focus34.json` 等本机配置文件保持不变，否则用户会丢失设置。

搬动时最容易出错的地方：

| 位置 | 问题 |
| --- | --- |
| `packaging/windows/build.py` | 只收集 `radar/*.py`。搬进子目录后 **Windows 包会缺少模块**，Linux 因为自动分析依赖反而正常 |
| `packaging/build-linux.sh` | 源码清单也写的是 `radar/*.py`、`tests/*.py`、`docs/*.md` 和 `ui/*` |
| `errorlog.py`、`host45.py`、`maintenance.py`、`manual41.py` | 用 `parents[1]` 找程序目录，多一层目录后会指错 |
| `errorlog.py` 的导出规则 | 只承认 `radar/文件名.py`，子目录里的错误位置会被丢掉 |
| `waits66.py` | 用所在目录判断是否为程序代码 |
| `packaging/build-linux.sh` | 用 `-m radar.initials50` 生成首字母索引 |

### 阶段 4　收拢调度和数据库

- [ ] D1　每个功能提供一个登记对象，写明操作名、后台任务名、建表和接收结果的函数。`Bridge.receive` 与各 `service*` 改为查表，仿照已有的 `routes66`。
- [ ] D2　`core.py` 只保留打开资料库、设置和当前行情。建表顺序由登记表决定，保持现有顺序和同一个事务。
- [ ] D3　每张表只有一个模块负责写。先从 `quotes`、`bars`、`watch`、`positions` 做起，再逐个功能处理。
- [ ] D4　拆分 `cloud50.py` 和 `work50.py`，把联网、计算、保存和消息分发分开。

### 阶段 5　整理前端

- [ ] E1　统一使用 `Studio.register` 这一种方式登记页面，包含标题、绘制、进入、离开和接收消息。
- [ ] E2　全局只留一个入口对象。`document` 上每类事件只挂一个监听，再转给当前页面。
- [ ] E3　`app.js` 拆成外壳、导航、行情列表和个股弹窗。
- [ ] E4　样式按页面加前缀，公共部分归到 `shared`。

暂不引入 React、Vue 或打包工具。页面从本地文件直接加载，换用 `type="module"` 可能被浏览器的本地文件限制拦下，须先在两个平台实测。当前问题靠统一登记就能解决大部分。

### 阶段 6　统一账本

风险最大，放在最后，并且单独立项。

- [ ] F1　先为每套账本保存固定输入和逐笔结果，费用、现金、持仓精确到分。
- [ ] F2　比较规则差异并列表。有些差异是有意的，例如盘中账本和收盘账本，不要强行合并。
- [ ] F3　把确实相同的部分收成一套，逐个引擎切换。结果与保存的逐笔记录必须完全一致，不一致就停下说明。

## 七、怎样算做好

| 指标 | 现在 | 7.0.0 | 全部完成 |
| --- | --- | --- | --- |
| 反向引用 | 64 | 不增加 | 0 |
| 最大循环 | 160 个模块 | 不变大 | 没有 |
| 超过 800 行的文件 | 8 个 | 不增加 | 不超过 2 个 |
| 直接拿主库连接的模块 | 83 | 不增加 | 不超过 30 |
| `docs/` 文档 | 101 份 | 约 16 份 | 约 16 份 |
| 没有流程运行的测试 | 49 个 | 0 | 0 |
| 前端 `window.` 全局名 | 约 170 | 不增加 | 不超过 5 |

每个阶段都要满足：

1. 全部单元测试和两种窗口尺寸的桌面测试通过，不删除、跳过或放宽断言。随功能删除的测试逐个列出。
2. 用同一份 6.6.2 资料升级，自选、持仓、历史报告、推荐记录和模拟账户的数量及内容一致。
3. 固定输入下，选股、回测、每日推荐和模拟结果与 6.6.2 逐笔一致。
4. Windows 和 Linux 安装包都实际启动，并打开每个页面一次。
5. 启动时间和每日页面的响应不变慢，用已有的性能测试对比。

<a id="agents"></a>

## 八、建议改写的开发约定

以下替换或补充 `AGENTS.md` 对应内容，**待用户确认后生效**。

```text
1. 开工前读 docs/ARCHITECTURE.md、docs/DECISIONS.md 和 docs/TODO.md。
2. 新代码放入对应层，依赖只能指向更低的层。文件名写用途，不带版本号。
3. 先找已有模块扩展。新建模块要说明现有模块为什么不合适。
4. 改动某个文件时顺手减少它的旧问题，不得增加反向依赖、全局名或超长文件。
5. 结构调整和功能修改分开提交。
6. 每版只在 CHANGELOG 写用户能感受到的变化，在 DECISIONS 写长期有效的决定。
   不再为每个版本新建方案和验收文档。临时计划放在议题或拉取请求里，完成后删除。
7. 功能下线时，同一次改动删除页面、代码、测试、样式和文档。
8. 每次交付报告三项结构数字：反向引用、超长文件、新增或删除的模块。
```

原有的隐私、签名私钥、发布流程和未经同意不推送等要求继续保留。

<a id="decisions"></a>

## 九、待用户决定

| 问题 | 建议 | 未答复时 |
| --- | --- | --- |
| 新基线版本号 | 7.0.0 | 按 7.0.0 准备，不发布 |
| 四个经典功能是否删除 | 删除页面和计算，保留历史只读 | 保留 |
| 旧的公开 Release 和标签 | 保留标签。旧 Release 标明不再维护，不删除。删除后无法恢复，已有链接也会失效 | 不动 |
| 草稿 Release 与已合并分支 | 删除 | 不动 |
| 只支持从 6.6.1、6.6.2 升级 | 同意。更早的版本先装 6.6.2 | 继续测试原有版本 |
| 开发文档不再随安装包发送 | 同意 | 继续发送 |
| 改写 `AGENTS.md` | 同意第八节 | 不改 |

不建议重写 Git 历史或新建仓库。仓库历史约 25 MB，不影响使用，重写反而会让标签、签名清单里的提交和已有下载链接对不上。

## 十、给 Codex 的第一条指令

> 读 `AGENTS.md` 和 `docs/architecture-7.0.md`。先完成 6.6.2 的验收与发布，然后只做阶段 1。每完成 A1 至 A6 中的一项就单独提交，汇报改动、测试结果和三项结构数字。第九节没有得到我答复的事项按「未答复时」处理。阶段 1 完成后停下来等我确认，不要顺便增加功能，也不要提前搬动目录。

<a id="layers"></a>

## 附录 A　模块归属与护栏测试

以下两个文件已在提交 40e487d 的代码上试运行：现状可以通过，故意让 `feeds` 引用 `cloud50` 会报错。`reverse` 是现有的反向引用，解决一条删一条。测试同时检查写在函数里的导入。搬进子目录后，查找模块的方式要相应修改。

`tests/test_architecture.py`

```python
"""模块归属与依赖方向。只许变好，不许变坏。"""

import ast
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULES = json.loads(Path(__file__).with_name("layers.json").read_text("utf-8"))
ORDER = RULES["order"]
OWNER = {m: layer for layer, names in RULES["modules"].items() for m in names}


def links():
    """包含写在函数里的导入。"""
    names = {p.stem for p in (ROOT / "radar").glob("*.py")}
    for path in (ROOT / "radar").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                targets = [node.module.split(".")[0]] if node.module else [a.name for a in node.names]
                yield from ((path.stem, t) for t in targets if t in names)


class ArchitectureTests(unittest.TestCase):
    def test_every_module_has_one_owner(self):
        actual = {p.stem for p in (ROOT / "radar").glob("*.py")} - {"__init__"}
        self.assertEqual(actual, set(OWNER))

    def test_no_new_reverse_dependency(self):
        reverse = {
            f"{a}>{b}"
            for a, b in links()
            if "__init__" not in (a, b) and ORDER.index(OWNER[a]) < ORDER.index(OWNER[b])
        }
        known = set(RULES["reverse"])
        self.assertEqual(reverse - known, set(), "新增了反向依赖")
        self.assertEqual(known - reverse, set(), "已解决的条目请从 layers.json 删除")

    def test_large_files_only_shrink(self):
        for name, limit in RULES["large"].items():
            size = len((ROOT / name).read_text("utf-8").splitlines())
            self.assertLessEqual(size, limit, name)
        for path in [ROOT / "main.py", *(ROOT / "radar").glob("*.py"), *(ROOT / "ui").glob("*.js")]:
            name = path.relative_to(ROOT).as_posix()
            if name not in RULES["large"]:
                self.assertLessEqual(len(path.read_text("utf-8").splitlines()), 800, name)
```

`tests/layers.json`

```json
{
 "order": ["base", "market", "strategy", "backtest", "portfolio", "research", "ai", "workers", "app"],
 "modules": {
  "base": [
   "channels34", "clockcheck", "errorlog", "history25", "holidays66", "host45", "initials50",
   "signature45", "sql41", "symbols", "timing", "trading", "usage50", "waits66", "win45"
  ],
  "market": [
   "adjust17", "annual50", "archive25", "assets25", "bars32", "board50", "calendar17", "center17",
   "crosscheck", "data25", "demo", "events29", "execution16", "facts41", "feeds", "finance28", "flow50",
   "flowfeeds28", "funds28", "gaps43", "health25", "history30", "listings50", "maintenance", "market50",
   "metric18", "minute18", "mood", "news29", "notice50", "opening461", "panorama", "point52", "pool32",
   "press50", "quality", "quality30", "refresh30", "research50", "rights33", "rights42", "scanner",
   "schedule31", "sector50", "sectors", "sources17", "statements28", "store", "value50", "viewport50",
   "volume50"
  ],
  "strategy": [
   "alerts26", "archive", "calendar31", "cycle27", "expr54", "factors15", "factors53", "formula26",
   "history15", "indicators26", "journal15", "ladder27", "language29", "lifecycle", "multi15",
   "parse29", "ratings50", "research52", "rules21", "screen15", "short15", "signals16", "strategy",
   "strategy54", "swing15", "watch18"
  ],
  "backtest": [
   "book54", "depth50", "engine39", "holding50", "joint30", "lab16", "lab39", "learning47",
   "learning57", "ledger47", "liveflow50", "log54", "lots50", "paper16", "portfolio16", "range31",
   "replay32", "review47", "session47", "sim26", "sim30", "sim32", "study22", "tester26",
   "validation20", "workbench15"
  ],
  "portfolio": [
   "account37", "attribution20", "basket50", "broker37", "calendar38", "cockpit35", "coverage43",
   "day59", "diary20", "entries50", "impact50", "ledger37", "lessons50", "personal50", "plan19",
   "practice50", "profile40", "replay23", "risk19", "stress24"
  ],
  "research": [
   "assessment64", "brief20", "closeplan50", "comparison64", "daily50", "dossier50", "evidence58",
   "evidence64", "expand50", "forward36", "history64", "ideas50", "observations50", "recap50",
   "recommend50", "replay64", "reports29", "review20", "shortlist58", "supplement50", "tape64",
   "timeline50", "track50"
  ],
  "ai": [
   "access662", "agent662", "analysis662", "assistant29", "audit50", "batchtrial50", "behavior59",
   "blind55", "cloud50", "contest56", "contrast50", "drill59", "evaluate50", "example50",
   "experiment55", "feedback50", "levels50", "local20", "material662", "model29", "modelprofile50",
   "paper50", "picklesson50", "pilot50", "proof50", "protocol662", "quant47", "repeat50", "replay47",
   "report50", "responses662", "score50", "scout50", "signin662", "study59", "subscription662",
   "thesis50", "tools662", "trace50", "transport29", "trial50", "trial55"
  ],
  "workers": [
   "collector41", "delivery43", "quality44", "sentinel34"
  ],
  "app": [
   "check41", "companion51", "core", "deb603", "exchange60", "fileops66", "filepicker66", "focus34",
   "frames50", "manual41", "merge60", "native41", "portable41", "routes66", "runtime60", "safety41",
   "service16", "service17", "service18", "service20", "service24", "service27", "services", "tray50",
   "update46", "updater46", "updates63", "vault41", "work50"
  ]
 },
 "reverse": [
  "alerts26>core", "alerts26>plan19", "archive25>core", "bars32>core", "bars32>signals16",
  "brief20>core", "broker37>core", "calendar31>sim30", "calendar38>core", "center17>core",
  "channels34>feeds", "cloud50>work50", "cockpit35>focus34", "collector41>core", "contest56>services",
  "coverage43>collector41", "coverage43>sentinel34", "crosscheck>core", "daily50>contrast50",
  "data25>services", "entries50>core", "errorlog>feeds", "experiment55>services", "facts41>core",
  "joint30>core", "joint30>services", "lab16>core", "lab39>broker37", "ladder27>paper16",
  "maintenance>core", "maintenance>portable41", "panorama>core", "paper16>core", "point52>signals16",
  "practice50>supplement50", "quality30>core", "quality>core", "quant47>core", "recommend50>pilot50",
  "refresh30>collector41", "refresh30>core", "refresh30>services", "replay23>ideas50",
  "replay32>services", "reports29>core", "research50>observations50", "research52>learning57",
  "research52>log54", "research52>services", "review20>core", "scanner>core", "schedule31>updates63",
  "screen15>forward36", "sentinel34>core", "signals16>core", "signin662>vault41", "sql41>maintenance",
  "study22>core", "study59>services", "tester26>core", "tester26>services", "validation20>core",
  "watch18>core", "workbench15>core"
 ],
 "large": {"main.py": 1262, "radar/work50.py": 1386, "radar/feeds.py": 993, "radar/pilot50.py": 901, "radar/core.py": 870, "radar/cloud50.py": 1439, "ui/app.js": 1824, "ui/cloud50.js": 1030}
}
```

开始实施时按当时的代码重新生成 `reverse` 和 `large`，不要为了让测试通过而增加条目。
