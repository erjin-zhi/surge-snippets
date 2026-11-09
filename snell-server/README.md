# Snell 服务器安装指南

自动安装和配置 Snell v6.0.0（Beta）服务器的脚本，当前下载 Linux amd64 构建。

## 快速安装

在使用 systemd 的 Linux amd64 服务器上，以 root 权限执行以下命令：

```bash
mkdir -p snell-server && cd snell-server && wget -O install.sh https://raw.githubusercontent.com/erjin-zhi/surge-snippets/main/snell-server/install-snell.sh && chmod +x install.sh && ./install.sh
```

## 功能特点

- ✨ 自动安装 Snell v6.0.0（Beta）服务器（[官方更新记录](https://kb.nssurge.com/surge-knowledge-base/release-notes/snell)）
- 🔄 自动生成随机端口和密钥
- 🌐 支持 IPv4/IPv6 双栈
- 🚀 自动配置系统服务
- 📱 自动输出 Surge 客户端连接参数（协议版本 `6`）
- 💻 完整的服务管理功能

## 升级已有安装

重新下载并运行最新的 `install-snell.sh`，然后按以下步骤操作：

1. 选择 `2`「更新/重新安装 v6.0.0」。
2. 在「是否要保留配置文件？」处输入 `y`。
3. 在「是否要重新生成配置？」处输入 `n`，保留现有端口和 PSK。

升级会停止服务并重新安装。默认选项 `1` 只保持当前状态，不会更新程序；脚本显示的「目标安装版本」也不代表当前实际运行版本。

如果保留的旧配置包含 `obfs` 或 `ipv6` 参数，脚本会移除这些参数、将 `0.0.0.0:端口` 扩展为 IPv4/IPv6 双栈监听，并补齐缺失的 `mode` 和 `dns-ip-preference` 默认值。首次迁移前会备份至 `/etc/snell/config.conf.v5.bak`，已有备份不会被覆盖。已有 v6 配置直接保留。

## 使用说明

安装完成后，可以使用以下命令管理服务：

- 查看服务状态：`systemctl status snell-server`
- 启动服务：`systemctl start snell-server`
- 停止服务：`systemctl stop snell-server`
- 重启服务：`systemctl restart snell-server`
- 查看服务日志：`journalctl -u snell-server -f`

## 配置文件

- 配置文件路径：`/etc/snell/config.conf`
- 程序路径：`/usr/local/bin/snell-server`

Snell v6 服务端配置示例（端口和 PSK 需替换为实际值）：

```ini
[snell-server]
listen = 0.0.0.0:8388,[::]:8388
psk = your_psk_here
mode = default
dns-ip-preference = default
```

`listen` 显式指定双栈监听；`mode = default` 启用加密和流量混淆；`dns-ip-preference` 控制 DNS 解析结果的地址族选择。以上配置与 [`dockerfile/config.conf`](dockerfile/config.conf) 一致，安装脚本会生成随机端口和 PSK。

Surge 客户端在 `[Proxy]` 下使用以下格式：

```ini
[Proxy]
Snell = snell, your_server_ip, 8388, psk=your_psk_here, version=6
```

客户端默认使用 `mode=default`；若手动修改服务端模式，客户端也需设置相同的 `mode`。v6 不再使用旧版 `obfs` 参数，也不支持 v5 的 QUIC Proxy Mode，详见[官方 Snell 手册](https://manual.nssurge.com/policies/snell.html)。

## 卸载说明

重新运行安装脚本，选择选项 3 即可卸载服务。卸载时可以选择是否保留配置文件。

## 注意事项

1. 脚本需要 root 权限运行
2. 适用于使用 systemd 的 Debian/Ubuntu 和 CentOS/RHEL 系统，目前脚本仅下载 amd64 版本
3. 自动检查并安装 unzip、wget、curl；系统还需提供 openssl、shuf 和 ip 命令
4. 支持重复运行，可用于升级或重新配置
5. Surge 客户端使用 `version=6`，不要填写服务端发布版本号 `6.0.0`
6. Snell v6 当前仍处于测试阶段，需要 Surge iOS 5.20.0+ 或 Surge Mac 6.7.0+（[官方版本要求](https://manual.nssurge.com/policies/snell.html)）
7. 测试期间协议可能发生不兼容变更，服务端与 Surge 客户端需保持同步更新
