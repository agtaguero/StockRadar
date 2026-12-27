# 安全说明

请优先使用 [GitHub 最新正式版](https://github.com/agtaguero/StockRadar/releases/latest)。发布页中的安装程序、免安装包和签名清单都有明确的平台标识。维护以最新版为主。

## 在安装前核验

4.6.0 起，程序只从指定仓库检查正式版，先核验 Ed25519 签名与当前平台，再根据清单校验文件名、长度及 SHA-256。手动填写的 HTTPS 清单只供查看，无法更改更新来源。应用不会在后台自动执行安装程序。

Linux DEB 从 6.0.5 起支持「安装并重启」。系统通过 PolicyKit 请求当前活动桌面的管理员授权。只在系统对话框中授权，观潮不会收集密码。授权仅对应 DEB 安装到 `/usr/libexec/stockradar/install-update` 的更新工具，不写入免密规则。用户取消或检查未通过时不安装。

工具用发行包内置的公钥独立验签，按上限读取清单和数据流，在系统私有临时目录重新计算 SHA-256，检查包名、架构、版本及依赖。只接受比系统已装版本新的正式版。主程序关闭后才向工具发送安装确认，仅替换观潮包。重新启动使用原用户权限。自行选择外部安装器或复制命令时，请在安装前再次核实文件。

手动下载时，请取同一版本的 `StockRadar-版本-checks.zip`，解压到安装包旁，保持原名。在已有的可信观潮中打开「安全与备份 → 安全与加密 → 诊断与更新」，选中安装包核验。选择 JSON 只验证清单。

首次安装请通过原有可信程序或其他独立渠道比对 Ed25519 公钥的 SPKI DER SHA-256。下载包中的公钥、摘要和文件如果来自同一处，无法单独证明发布者身份。

```text
e320a6b5a4623474a635ad894046ec9249098676613d98880a0d846637a9555c
```

使用 OpenSSL 3 在已解压校验包的下载目录中核验 Linux 文件。第一条命令的结果应与上面一致，第三条用于核对下载的 DEB，也可换成压缩包名称。

```sh
openssl pkey -pubin -in StockRadar-release.pem -outform DER | openssl dgst -sha256
openssl pkeyutl -verify -pubin -inkey StockRadar-release.pem -rawin -in SHA256SUMS -sigfile SHA256SUMS.sig
sha256sum stockradar_6.6.2_amd64.deb
```

请将最后一条输出与**已验证签名**的 `SHA256SUMS` 中对应文件逐字比对。Windows 的 ZIP 和 EXE 另有独立签名，详见 [PowerShell 核验步骤](docs/WINDOWS.md)。项目签名与 Windows Authenticode 分开，当前未配置后者。请勿关闭系统安全防护。核验失败请停止安装，并从正式渠道重新获取。

## 连接 ChatGPT 和本机研究工具

请只在由本机系统浏览器打开的 OpenAI 官方登录页确认权限。观潮不要求粘贴浏览器地址、验证码、Cookies、订阅令牌或其他应用的登录文件。切换电脑后重新授权。拒绝授权、登录过期、模型不可用时，应用不会自动转到其他账号或 API 计费。怀疑账号异常请在 ChatGPT 设置中断开相应应用，勿在 Issues 中发布授权页面或请求日志。

研究工具接受固定名称和有界参数。模型不能要求运行终端命令、任意 SQL、脚本、文件操作或指定网络地址。行业和财务等资料可能延迟，公告和新闻只向研究模型提供统计摘要。证据编号用来核对来源，不能代替人工判断。研究不修改持仓，不连接真实交易服务。[发送范围与本机数据](PRIVACY.md)

## 报告安全问题

如仓库已启用 GitHub 私密漏洞报告，请在 [Security](https://github.com/agtaguero/StockRadar/security) 中选择 “Report a vulnerability”。若看不到该入口，请先在公开问题区仅申请私密联系方式，不要公开可利用的细节。

只提供必要的版本、系统、触发条件与影响描述。请使用模拟数据复现。请勿发送密钥、启动密码、令牌、真实交割单、个人数据库或完整日志。如有凭据泄露，请先在相应服务撤销并更新凭据。
