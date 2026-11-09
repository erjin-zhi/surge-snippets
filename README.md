# Surge Snippets

这是一个 Surge 配置和脚本的集合仓库，包含了各种实用的配置片段和自动化脚本。

## 目录

### 服务器脚本
- [Snell 服务器](/snell-server) - Snell v6.0.0（Beta）服务器一键安装脚本
  - 适用于 Linux amd64，支持 IPv4/IPv6 双栈
  - 自动生成配置
  - 自动输出 Surge `version = 6` 客户端连接参数
  - 支持保留端口和密钥升级，自动迁移旧版配置
  - 完整的服务管理功能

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

MIT License
