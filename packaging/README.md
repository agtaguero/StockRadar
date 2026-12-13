# 构建和验证 StockRadar 3.2.0 · Linux x86-64

在 Debian 或 Ubuntu 桌面系统上使用带共享库的 CPython 3.12、Bash、GNU coreutils、GNU tar、gzip、binutils、dpkg、base-files、diffutils 和 `dependencies.txt` 中的运行库。建议在最旧的目标系统上构建，随后逐个版本验证。构建和验证都会使用临时目录，建议预留 2 GB 可用空间。

## 构建

在项目根目录执行以下命令。前两步准备依赖。安装完成后，打包脚本无需联网。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r packaging/requirements-build.txt
PYTHON=.venv/bin/python bash packaging/build-linux.sh
```

默认输出到 `../releases/3.2.0/`。同名文件已存在时，脚本会停止并保留原件。再次构建可在脚本后指定新的输出目录，如 `bash packaging/build-linux.sh ../releases/3.2.0-rebuild`。相对路径以项目根目录为准。

| 文件 | 内容 |
| --- | --- |
| `StockRadar-3.2.0-linux-x86_64.tar.gz` | 便携程序，解压到 `StockRadar/` |
| `stockradar_3.2.0_amd64.deb` | 保留原包名和安装路径，使用 xz 压缩 |
| `StockRadar-3.2.0-source.tar.gz` | 本项目的源码、界面、文档、测试、打包配置与脚本，解压到 `StockRadar/` |
| `SHA256SUMS` | 上述三个文件的 SHA-256 校验值 |

脚本把列出的文件复制到空目录并从该副本构建两个程序包。若构建用 CPython 在 `ssl.py` 旁提供 `codex-rejected-cas.pem`，PyInstaller 会将该拒绝列表随包放到 `_internal/`。打包前脚本对实际可执行文件运行 `--check-https`，在离线状态下检查默认 SSL 上下文和证书验证设置，失败即停止。项目内的虚拟环境、数据库、编译缓存、日志和旧发行包不会打包。添加新目录、资源类型或依赖时，请同步检查脚本中的文件清单、PyInstaller 配置、系统依赖及许可。

## 验证

在项目根目录运行以下命令。指定了输出目录时，将同一目录传给验证脚本。

```sh
.venv/bin/python tests/verify_release.py
```

脚本校验三份文件，解压到临时目录，对比两个程序目录、源码中的界面与文档，检查包名、版本、架构、链接、图标、启动项和许可。若装有 `desktop-file-utils`，还会运行 `desktop-file-validate`。以上步骤不会安装或运行程序。也可在发行目录执行 `sha256sum -c SHA256SUMS` 单独校验下载文件。

仅对可信的本机构建，可加 `--smoke` 分别执行 HTTPS 离线自检，再离屏启动两份程序并检查临时模拟库的复盘记录和 SQLite 完整性。需使用允许 Qt WebEngine 沙箱的普通用户环境，临时目录所在磁盘须允许执行程序。完整验收还需在目标桌面验证安装、升级、中文搜索、托盘、文件导入、备份恢复和重启后持久化，并独立测试联网接口与证书校验。

公开发行前请将 `build-linux.sh` 中的本地 Maintainer 占位地址改为实际维护者信息，并完成 [第三方软件说明](THIRD-PARTY.md) 中列出的检查。

## 跨版验证

在可信的历次发行文件齐全时，执行 `.venv/bin/python -B tests/upgrade29.py --source` 可用当前源码测试升级。省略 `--source` 则从 3.2.0 的 DEB 启动测试。两种方式都在临时目录生成模拟资料。默认在项目旁的 releases 目录查找 1.6.0、1.6.1、1.9.0、2.0.0、2.4.0、2.7.0、2.9.0、3.0.0 和 3.1.0 源码包与校验清单。也可用 `--releases` 指定目录。

新版本定稿时请按项目根目录的 AGENTS.md 维护 docs/ROADMAP.md、对应方案和 README.md。所有 docs 目录下的 Markdown 文件会随安装包提供。
