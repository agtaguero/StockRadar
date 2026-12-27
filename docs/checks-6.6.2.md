# V6.6.2 · 订阅、自主研究与虚拟操盘验证

[功能约定](plan-6.6.2.md) · [上手步骤](USER-GUIDE.md#投研助手--连接-chatgpt-订阅) · [返回版本索引](ROADMAP.md)

## 2026-12-27 · 授权、推理与证据

- 参照 OpenAI 的[本地客户端预览](https://developers.openai.com/siwc/token-sharing-open-source)和[服务限制](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)。校对授权、身份公钥、模型目录、推理、撤销和 [ChatGPT 用量设置](https://chatgpt.com/settings/usage)地址。观潮使用独立授权，不读取其他应用的账号、配置或登录信息。
- 使用本地测试身份、模拟目录与合成回答。通过回环套接字完成随机端口回调，校验缺失权限、拒绝、超时、过期、账号不符、同一会话并发刷新、系统休眠、退出、断开和连接被取消。检查网页消息、数据库、设备登记与脱敏异常。退出后不会自动恢复云端授权。
- 仅采纳完整结束的回答。覆盖拒答、截断、重定向、无依据数值、伪造引用、错误代码、授权过期和用量耗尽。不把部分流式内容当作结论，不触发备用计费。暂停发生在建立连接之后、发送之前时，验证没有发出问题且恢复后只执行原轮次。
- 研究测试包含 5,210 只合成股票、缺报、冲突报价、估值、时效、行业不足、日周月线、技术指标、风险、公告与资讯统计。默认不发私人资料。核对可选自选、持仓和虚拟账户字段的上限，测试策略校验、回测、保存确认和越权工具拒绝。
- 在本机离线回放五个交易日，核对 50 次推理请求及回报、2 笔虚拟成交、资金账和周报。另查获准的投研、问答、自然语言策略、历史操盘和模型对照路径。此处数字属于固定测试场景。
- 相关用例见 [登录与流式协议](https://github.com/agtaguero/StockRadar/blob/main/tests/test_subscription662.py)、[工具数据口径](https://github.com/agtaguero/StockRadar/blob/main/tests/test_tools662.py)、[研究任务](https://github.com/agtaguero/StockRadar/blob/main/tests/test_agent662.py)、[既有业务入口](https://github.com/agtaguero/StockRadar/blob/main/tests/test_pipeline662.py)、[桌面登录](https://github.com/agtaguero/StockRadar/blob/main/tests/desktop_plan662.py)和[助手](https://github.com/agtaguero/StockRadar/blob/main/tests/desktop_agent662.py)。

## 个人账号首次核对

上述离线验证没有使用个人订阅或真实交易账户，不能证明特定账号能获得套餐权限，也不反映模型在真实行情下的收益。首次使用按以下步骤检查。

1. 进入「模型设置 → ChatGPT 订阅」。在本机浏览器确认应用、账号和允许使用套餐的选项，观察授权后的模型列表。只允许登录时不应能发起推理。
2. 选择模型、启用并保存。单独确认一条连接测试，然后到「管理用量」核对账号和限制。服务可能延迟显示用量。切勿在问题反馈中附上地址栏、完整请求、凭据或个人持仓。
3. 在演示库打开「自主研究」。先离线演练，再给已启用的模型一个简短问题。核对发送预览、工具证据、停止和用量。使用演示库选择云端模型仍消耗套餐。
4. 确认「自主操盘」与历史实验仍处于未授权状态。主动断开后，原预览、历史和模拟用途不能继续发起请求。另一台电脑须独立登录。
