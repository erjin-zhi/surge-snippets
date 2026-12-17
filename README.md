# Surge Snippets

这里维护 Surge 规则集、模块和脚本，以及 Snell Server 的安装与升级工具。

## 目录

### 服务器脚本
- [Snell 服务器](/snell-server) - Linux 安装与升级脚本
  - 支持 Linux amd64、aarch64、i386 和 IPv4/IPv6 双栈
  - 自动生成配置
  - 按需显示 Surge 客户端连接参数，状态检查不输出密钥
  - 支持保留端口和密钥升级，自动迁移旧版配置
  - 检查官网和运行版本，校验安装包并在升级失败时尝试回滚

[Snell 版本检查](https://github.com/erjin-zhi/surge-snippets/actions/workflows/check-snell.yml) 计划每天北京时间 09:37 运行。发现新版并核对三个 Linux 安装包后，会创建或更新一个待审核的 PR，修改安装脚本的版本号和 SHA-256。工作流不会自动合并或部署。

### AI 规则集

[自维护的规则集](surge/conf/ai.conf) 包含海外 AI 服务、模型平台和开发工具。将以下规则放在通用 Google、GitHub 规则之前，并将策略名换成自己的策略组名称。国内 AI 沿用单独的直连规则。

```ini
RULE-SET,https://raw.githubusercontent.com/erjin-zhi/surge-snippets/main/surge/conf/ai.conf,"🤖 AI"
```

[AI 规则检查](https://github.com/erjin-zhi/surge-snippets/actions/workflows/check-ai-rules.yml) 每天北京时间 09:17 计划运行，也支持在 Actions 页面手动触发。它对照 [Sukka AI 规则集](https://ruleset.skk.moe/List/non_ip/ai.conf)，只为尚未覆盖的域名和域名后缀创建或更新一个待审核的 PR。合并后订阅才会变化。

- 仅追加候选，不会删除自维护规则。上游尚未收录的服务仍需手动补充。
- 已保护的国内 AI 和共享域名、关键词、正则和通配符等变更仅在检查摘要中提示。请在合并前核实域名归属与匹配范围。
- 机器人维护 `automation/ai-rules` 分支。工作流不自动审批或合并，也不需要个人令牌。
- 可离线运行 `python3 scripts/check_ai_rules.py --upstream /path/to/ai.conf` 查看差异，运行 `python3 -B -m unittest discover -s tests` 和 `bash tests/test_snell.sh` 检查本地改动。

### 配置片段
- [Google 重定向](/surge/modules/Google_Rewrite.sgmodule) - 将 Google CN 重定向到 Google.com
  - 支持 www.g.cn 和 www.google.cn
  - 自动 MITM 处理

## 贡献指南

欢迎提交 Pull Request 来完善这个仓库。在提交之前，请确保：

1. 代码经过测试
2. 提供清晰的文档说明
3. 遵循项目的目录结构

## 许可证

除单独注明许可的文件外使用 MIT License。AI 规则集的来源和 AGPL-3.0 许可见 [ai.conf](surge/conf/ai.conf)。
