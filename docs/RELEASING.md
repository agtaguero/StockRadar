# 正式发布流程

[用户下载](https://github.com/agtaguero/StockRadar/releases/latest) · [构建与验签](../packaging/README.md) · [仓库管理范围](../CONTRIBUTING.md)

正式版使用三段数字标签。每个版本只对应一个源代码提交、两份平台清单与一组确定的程序文件。草稿核验前不要公布下载链接。预发行版不得替换 Latest。已发布的文件有错误时请另发修订版，保留原标签和历史。

## 1. 确认源代码和版本

1. 将计划、范围与待确认项写入版本方案、索引及 TODO。更新版本号、安装程序资源、用户手册、变更记录、下载表和升级测试。只使用可公开的示例截图。
2. 检查 `git status --short` 和待提交内容。使用 `python packaging/check_tree.py` 核对 Git 暂存区和源码白名单。完成提交后保持工作区干净。
3. 依照构建说明执行 Linux 的 test、desktop、build 和 Windows 试装测试。使用临时资料库验证旧版升级、显示和备份。两端由同一提交生成。分别生成图文手册，Windows 手册须嵌入 ZIP 和安装包。
4. 在可信签名环境中运行 `packaging/release.py sign` 与 `packaging/windows/distribute.py sign`。先核实本地安装目录与 ZIP 一致。私钥文件和父目录仅允许本人读写，始终位于仓库及发行目录外。切勿发送给 CI 或提交到 GitHub。

以下命令在 Linux 构建机的项目根目录执行，已安装构建依赖并登录有发布权限的 GitHub CLI。示例变量适用于 7.0.1。替换成下一版和当前实际路径。

```sh
version=7.0.1
linux="../releases/$version"
windows="../releases/$version-windows-x64"
repo=agtaguero/StockRadar
python packaging/release.py verify "$linux"
python packaging/windows/distribute.py verify "$windows"
git tag -a "v$version" -m "观潮 StockRadar $version"
python packaging/publish.py local "$version" "$linux" "$windows"
git push origin "refs/tags/v$version"
```

不得强推或移动旧标签。签名清单中的提交须与标签解引用后的提交一致。构建后的验收说明单独提交到主分支。涉及工作流升级时，先审查并发布兼容的工具，再向主分支发出附件中转请求。

## 2. 只向草稿附加文件

准备一份仓库外的发行说明，包含变更摘要、系统要求、四种程序包、两份手册、校验包链接、升级和实测限制。程序链接用 `https://github.com/agtaguero/StockRadar/releases/download/v版本/原文件名`，保留版本和大小写。

```sh
gh release create "v$version" --repo "$repo" --verify-tag --draft --title "观潮 StockRadar $version" --notes-file "../release-$version.md"
python packaging/publish.py attach "$version" "$linux" "$windows"
```

发布工具读取 Linux 和 Windows 两个已签名目录。验证签名、标签、大小和 SHA-256 后，从受信任的 Windows ZIP 取出手册，合并校验包。重复运行仅追加缺失附件，发现同名不同内容、额外文件或已公布版本将停止。正常流程直接上传，不使用 Git LFS。

### 仅在本地不能直传时使用 GitHub 中转

若身份可创建草稿但无权向 `uploads.github.com` 上传，先确认仓库的 Git LFS 配额和 Actions 可用。下列命令会同时占用存储和传输额度。LFS 对象可能长期保留并计费。不要将此方式用作默认上传路径，避免不必要的存储开支。

```sh
python packaging/publish.py relay "$version" "$linux" "$windows"
```

仅将六个已签名文件以对象摘要送到同仓库的 LFS 存储，不添加 Git 文件、指针、分支或标签。GitHub 接收公开的签名和清单，主分支的 `release.yml` 重新验签并将结果附加到已有草稿。只有该附件任务使用内容写入权限。Windows 临时运行器单独执行原生安装检查。用户最终只需点击 Releases 里的普通附件，不需要 Git 或 Git LFS。

## 3. 核对草稿并公布

- 运行 `python packaging/publish.py verify "$version" "$linux" "$windows"`。要求远端十个附件的名称、状态、长度和 SHA-256 与本地逐项一致。
- 检查 Windows 和 Linux 的实际测试结果。核对当前稳定版、目标标签和版本递增关系，避免将过期标签设为最新版。复读发行说明，尤其是隐私、下载、安装和验证边界。
- 确认准备发布后才执行以下步骤。

```sh
gh release edit "v$version" --repo "$repo" --draft=false --latest
gh release view "v$version" --repo "$repo" --json url,tagName,isDraft,isPrerelease,assets
```

## 4. 从使用者视角验证

最新正式版长期入口为 [releases/latest](https://github.com/agtaguero/StockRadar/releases/latest)。自动检查固定读取其中的 [Windows 签名清单](https://github.com/agtaguero/StockRadar/releases/latest/download/StockRadar-windows-x64.json) 或 [Linux 签名清单](https://github.com/agtaguero/StockRadar/releases/latest/download/StockRadar-linux-amd64.json)。两份文件是对应版本签名清单的原文。客户端只接受稳定版标签到本仓库发布文件域名的 HTTPS 跳转。若 GitHub 改变域名或仓库迁移，须核对信任边界并更新客户端，不能放开任意重定向。

- 使用不带登录凭据的新下载目录回读全部十个附件。对照本地 `publish.py local` 的输出，再解压校验包，分别核验两端签名，确认版本、哈希与标签一致。
- Windows 检查运行在 GitHub 托管的临时环境，公开后还会从 Release 重新下载文件进行安装与桌面测试。可在 Actions 的 StockRadar Windows 页面按版本手动重跑。常规 Linux CI 和 Windows 检查只有读取权限。
- 核验桌面软件的检查入口、跳过、取消、重试、安装和启动后资料保留。首页同步正式版本入口，记录验收链接、验证环境和未实测项。
- Windows 未提供 Microsoft Authenticode 签名。若升级发生异常应停止安装并保留本机资料。需回退时使用可信的旧版与升级前备份。

## 从上一正式版试装 Windows

7.x 的普通 Windows 验收仍按 4.5.1、6.0.0、目标版的顺序检查。为复现从 6.6.2 直接覆盖到 7.x 的升级，另行派发一次独立检查。目标版本应已公开。需要仓库派发权限。

```sh
printf '%s\n' '{"event_type":"stockradar-check-windows","client_payload":{"version":"7.0.1","upgrade_from":"6.6.2"}}' |
  gh api repos/agtaguero/StockRadar/dispatches --input -
```

这次检查只在 GitHub 托管的临时 Windows 桌面运行。先安装 4.5.1 和 6.6.2，在 6.6.2 写入合成自选、持仓和两个策略版本。用目标版本覆盖安装，核验文件、签名、实例退出、用户记录和完整的安装后检查。核对日志中的 `Windows profile 6.6.2 seed OK`、目标版的 `verify OK`、`Windows upgrade cleanup verify OK` 和 `Windows x64 release OK`。两次安装检查都需要通过。

7.x 的两次试装都先检查各版安装标记、合成资料和旧文件的处置，再卸载刚安装的程序。核对 `Windows uninstall OK`，确认安装包中的文件已清理，临时资料库内容和两个额外文件保持原样。此步骤只在本来没有观潮的托管运行器执行。旧标签的 `Windows x64 release OK` 不能单独证明做过卸载检查。

只接受指定的出发版本。请将这次试装与下方的页面计时分开发起。

## 可选的 Windows 桌面对照

正式版公开后，可以通过只读的 `stockradar-check-windows` 检查，对比同一台 GitHub 托管 Windows 运行器上的页面响应。需要有仓库派发权限及可用的 Actions 额度。普通安装、发布和草稿检查仍按原流程执行。

```sh
printf '%s\n' '{"event_type":"stockradar-check-windows","client_payload":{"version":"7.0.1","compare_daily":true}}' |
  gh api repos/agtaguero/StockRadar/dispatches --input -
```

- 7.x 默认按 6.3.0、6.6.2、目标版、目标版、6.6.2、6.3.0 的顺序启动六次。只和一个版本比较时，可在 `client_payload` 中增加 `"daily_baseline":"6.6.2"` 或 `"daily_baseline":"6.3.0"`，按旧、新、新、旧的次序启动四次。支持此脚本的 6.x 目标版仍以 6.3.0 为唯一基线。
- 每份 ZIP 均来自公开附件。检查各版 Windows 签名清单、标签提交和 ZIP 摘要。用每版自己的解释器和客户端运行目标标签中的同一份计时脚本。每次启动使用独立临时资料，核对 1024 × 720 视口和 100% 比例。预热后每项操作 60 轮。7.x 的报告含布局结束和下一帧回调的中位数、第 95 百分位和最大耗时。回调时间不能代表显示器实际呈现的时间。
- 结果以 `Windows ZIP comparison OK` 结束。只有正常安装、升级及启动验证全部通过才会输出 `Windows x64 release OK`。对照过程不修改草稿或发行文件。
