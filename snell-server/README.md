# Snell Server 安装与升级

安装目标以 [安装脚本](install-snell.sh) 中的 `SNELL_VERSION` 为准。支持使用 systemd 和 glibc 的 Linux amd64、aarch64 和 i386 系统。客户端使用 [Snell 协议版本 6](https://manual.nssurge.com/policies/snell.html)，升级 v5 服务端前请先确认客户端支持 v6。

## 下载和检查

```bash
curl -fsSL --proto '=https' https://raw.githubusercontent.com/erjin-zhi/surge-snippets/main/snell-server/install-snell.sh -o install-snell.sh
bash install-snell.sh check
```

`status` 只查看本机。它分别显示脚本目标版本、磁盘版本、systemd 主进程实际运行版本、服务和开机启动状态。读取进程和配置可能需要 root 权限。状态检查不会安装依赖或打印密钥。

`check` 还会通过 HTTPS 读取官网当前架构的 Linux 下载链接，按版本号比较。官网版本与脚本不一致时返回 2，读取失败返回 1。脚本不会自动运行未核对的新版本。

## 每日版本检查

[检查 Snell Server 更新](https://github.com/erjin-zhi/surge-snippets/actions/workflows/check-snell.yml) 计划每天北京时间 09:37 运行，也可在 Actions 页面选择 `main` 手动运行。

1. 从 [官方发布页](https://kb.nssurge.com/surge-knowledge-base/release-notes/snell) 读取版本和 Linux 下载链接。检查 amd64、aarch64、i386 三个 ZIP 的文件结构、架构和内嵌版本，不运行下载的程序。SHA-256 由工作流对完整 ZIP 计算，不能替代厂商签名。
2. 仅当官网版本高于脚本版本并且全部检查通过时，才通过 `automation/snell-server` 分支创建或更新一个 PR。变更仅涉及安装脚本中的目标版本和三个 SHA-256。缺少构建、版本回退或已收录版本的校验值变化都会导致检查失败。
3. 合并前请确认发布说明和客户端兼容性。官网可能列出测试版，例如 v6.0.0。跨主版本时需另行核对协议版本和配置迁移。工作流不会自动合并、连接服务器或部署。合并后仍需手动更新服务器。

在仓库根目录运行 `python3 scripts/check_snell.py` 可联网只读检查。离线测试使用 `python3 -B -m unittest discover -s tests -p 'test_check_snell.py'` 和 `bash tests/test_snell.sh`。

## 安装与管理

在服务器上用 root 执行所需的一条命令。无参数运行时，新机器会开始安装，已有服务则显示菜单。

| 命令 | 行为 |
| --- | --- |
| `bash install-snell.sh install` | 初次安装，创建服务并设为开机启动。已有配置会沿用。 |
| `bash install-snell.sh update` | 保留原配置升级，服务版本一致且监听正常时跳过下载和重启。 |
| `bash install-snell.sh reinstall` | 强制重新下载脚本固定版本并校验，保留已有配置。 |
| `bash install-snell.sh start` | 启动服务并检查进程和监听。 |
| `bash install-snell.sh client` | 显示包含 PSK 的客户端配置，仅在可信终端执行。 |
| `bash install-snell.sh uninstall` | 需输入 `yes` 确认，默认保留配置，只有输入 `DELETE` 才会删掉当前配置。备份和同目录其他文件保留。 |

脚本使用系统的 apt-get、dnf 或 yum 补装缺少的常用依赖。精简系统需有 Bash、coreutils、awk、sed、grep、util-linux 提供的 flock 和运行中的 systemd。部署前会检查架构、官方包校验值及解压后程序的实际版本。服务管理仍可直接使用 `systemctl status snell-server` 和 `journalctl -u snell-server -n 50 --no-pager`。

## 升级行为

1. 保留原端口和 PSK。已有 v6 配置保持原文，配置文件权限设为 `0600`。脚本只维护使用默认路径和默认运行用户的服务。遇到无法确认的已安装版本时，先检查程序来源。已识别的更高版本不会被降级。
2. 旧脚本生成的配置含 `obfs` 或 `ipv6` 时，首次迁移会在同目录创建 `config.conf.v5.bak`，已有备份不会覆盖。迁移去掉两个旧参数、保留自定义 DNS 和模式，并补齐必要的默认值。原配置的 `ipv6 = false` 保留 IPv4 偏好；支持 IPv6 且原配置允许时，为 IPv4 通配监听补上同端口的 IPv6 监听。
3. 准备好新程序和配置后才停止正在运行的服务。用同目录临时文件替换，保留已有 unit 和自启设置。之前停止的服务在 `update` 或 `reinstall` 后仍保持停止。
4. 启动后会复核同一主进程是否仍在监听所配置的 TCP 地址和端口。失败时尝试恢复原文件和原运行状态。恢复未通过检查时保留现场备份并打印目录，需根据服务日志排查。

## 文件与客户端

- 程序为 `/usr/local/bin/snell-server`
- 配置为 `/etc/snell/config.conf`
- 服务为 `/etc/systemd/system/snell-server.service`

新装会选择空闲端口并用 OpenSSL 生成 32 个字符的随机 PSK。支持 IPv6 时默认双栈监听。下面展示双栈格式，部署时使用实际生成的端口和密钥。

```ini
[snell-server]
listen = 0.0.0.0:8388,[::]:8388
psk = your_psk_here
mode = default
dns-ip-preference = default
```

```ini
[Proxy]
Snell = snell, your_server_ip, 8388, psk=your_psk_here, version=6, mode=default
```

客户端与服务端的 PSK 和模式需一致。脚本只从网卡读取本机地址，不会自动调整防火墙。若服务器位于 NAT 后，需使用外部能访问的地址及映射端口。监听检查仅验证服务器本机，实际连通性还需从客户端测试。
