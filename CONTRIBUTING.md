# 参与观潮开发

欢迎通过 [Issues](https://github.com/agtaguero/StockRadar/issues/new/choose) 提交问题和建议。复现问题时请优先使用模拟行情。涉及安全问题先看[安全说明](SECURITY.md)。

## 仓库结构

| 路径 | 用途 |
| --- | --- |
| `main.py`、`radar/` | Qt 桌面入口、行情、策略、存储和更新逻辑 |
| `ui/` | 离线 HTML、CSS、JavaScript 和图标 |
| `tests/` | 合成数据、单元测试、桌面交互、跨版迁移和发行验证 |
| `tools/` | 持续运行、性能与容量检查 |
| `docs/` | 用户手册、示例截图、功能说明、版本方案与验收记录 |
| `packaging/` | 平台构建、依赖清单与锁定文件、许可声明、发布公钥、签名和发布工具 |
| `.github/` | 持续集成、发布附件核验、问题和拉取请求模板 |

## 哪些内容进 Git

提交人维护的源码、测试、文档、经过核查的演示图片、依赖版本与摘要、构建脚本、公开校验材料及协作配置。版本标签固定到实际构建提交，保留原有发布历史。

以下内容保留在仓库外。

- **发布产物**　EXE、ZIP、DEB、压缩包、PDF、签名及每版的清单和摘要表放到 Releases。
- **本地资料**　自选、数据库、缓存行情、备份、交割单、导出表格、个人截图、诊断日志和本地配置。
- **秘密信息**　发布私钥、口令、访问令牌、模型密钥、通知渠道地址和任何含凭据的文件。
- **开发产物**　虚拟环境、依赖下载缓存、编译输出、临时截图及编辑器状态。

`.gitignore` 只影响未跟踪文件。提交前用 `git add -- 路径` 逐项暂存，查看 `git diff --cached`，在 Linux 构建环境运行 `python packaging/check_tree.py`。新增源码目录或静态资源时同步维护构建白名单和覆盖测试。请检查所有图片，无个人数据后再提交。脚本无法判定业务数据或截图是否敏感。

## 从源码启动

建议使用 Python 3.12 的 Linux 图形桌面。开发时请指定独立空目录，不要让测试或开发版本访问日常资料。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r packaging/requirements-build.txt ruff==0.17.7
export STOCKRADAR_HOME="$(mktemp -d)"
.venv/bin/python main.py
```

在 [构建与验证](packaging/README.md) 中查看系统依赖、Windows 运行库锁定和更详细的测试。Linux 下的常用检查如下。

```sh
export PYTHON="$PWD/.venv/bin/python"
export RUFF="$PWD/.venv/bin/ruff"
bash packaging/ci-linux.sh test
bash packaging/ci-linux.sh desktop
bash packaging/ci-linux.sh build
```

`test` 同时检查 Ruff 规则和格式。修改代码时可运行 `"$RUFF" format 路径` 只整理相关文件。功能名称优先，生产模块和内部的导入别名都不要附加版本号。测试旧发行包时要保持那一版的导入和磁盘名称。

## 提交变更

- 从最新主分支创建主题分支。先按[工程结构](docs/ARCHITECTURE.md)确定所属目录，涉及兼容性和隐私时查阅[设计决定](docs/DECISIONS.md)。保持每次提交聚焦一个问题。附复现步骤、测试结果和使用者可见的影响。
- 数据或算法变更应说明来源、时间口径与缺失数据的处理。不得混用演示资料和联网资料。涉及迁移时验证旧版本、备份和失败恢复。
- 桌面变更要检查小窗口、高分屏、键盘和取消行为。公开截图只用演示资料。
- 方案、实现、限制及后续建议分别记录在[版本索引](docs/ROADMAP.md)和[开发清单](docs/TODO.md)。外部依赖和分发权利先核实来源。仓库公开并不自动授予再分发许可。
- 常规 CI 不读取发布私钥。仅维护者按[发布流程](docs/RELEASING.md)签名、提交标签和正式发布。
