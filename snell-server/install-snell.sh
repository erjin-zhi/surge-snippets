#!/usr/bin/env bash
# Linux + systemd. Only install a release whose official archives were checked.
# https://kb.nssurge.com/surge-knowledge-base/release-notes/snell
set -euo pipefail
umask 077
export LC_ALL=C

SNELL_VERSION=v6.0.0
SNELL_PROTOCOL_VERSION=6
RELEASE_NOTES=https://kb.nssurge.com/surge-knowledge-base/release-notes/snell.md
SERVICE=snell-server
BIN=/usr/local/bin/snell-server
CONFIG=/etc/snell/config.conf
UNIT=/etc/systemd/system/snell-server.service
work=
pending=0
was_active=0

fail() { printf '错误：%s\n' "$*" >&2; exit 1; }
note() { printf '%s\n' "$*"; }

# SHA-256 of Linux archives downloaded from dl.nssurge.com, not vendor signatures.
select_build() {
    case "$(uname -m)" in
        x86_64|amd64)
            arch=amd64
            sha=8a9c4463ca87cfa5eaa37c6af0d37ab93ea275aa12391985bb2a375ca3abd7f2 ;;
        aarch64|arm64)
            arch=aarch64
            sha=a0b2915cbc77dc3baf8fa069e741c20808d8a10c3a8a93e709a0a580645c3bd7 ;;
        i?86)
            arch=i386
            sha=67060ef79ac4ef0bb64c520302396620b3a06f8f6d5ceb450be283e4fa749335 ;;
        *) fail "没有对应的官方 Linux 构建：$(uname -m)" ;;
    esac
    archive="https://dl.nssurge.com/snell/snell-server-${SNELL_VERSION}-linux-${arch}.zip"
}

fetch() {
    curl -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
        --connect-timeout 10 --max-time 60 --retry 2 "$@"
}

version_of() {
    local text
    [[ -x $1 ]] || return 1
    text=$(timeout 5 "$1" --version 2>&1) || return 1
    [[ $text =~ snell-server[[:space:]]+(v[0-9]+\.[0-9]+\.[0-9]+) ]] || return 1
    printf '%s\n' "${BASH_REMATCH[1]}"
}

main_pid() {
    local pid
    pid=$(systemctl show -p MainPID "$SERVICE") || return 1
    pid=${pid#MainPID=}
    [[ $pid =~ ^[1-9][0-9]*$ ]] || return 1
    printf '%s\n' "$pid"
}

# The part after the first '=' may itself contain '='.
setting() {
    awk -v key="$1" '
        /^[[:space:]]*\[/ { section = ($0 ~ /^[[:space:]]*\[snell-server\][[:space:]]*$/) }
        section && $0 ~ "^[[:space:]]*" key "[[:space:]]*=" {
            sub(/^[^=]*=[[:space:]]*/, ""); sub(/[[:space:]]+$/, ""); print; exit
        }
    ' "$2"
}

status() {
    local pid disk=未安装 running=未运行 enabled state
    if [[ -e $BIN ]]; then disk=$(version_of "$BIN" || echo 未识别); fi
    state=$(systemctl is-active "$SERVICE" 2>/dev/null) || :
    enabled=$(systemctl is-enabled "$SERVICE" 2>/dev/null) || :
    if pid=$(main_pid 2>/dev/null); then
        running=$(version_of "/proc/$pid/exe" || echo 未识别)
    fi
    printf '架构 %s   脚本目标 %s (Beta)\n磁盘版本 %s   运行版本 %s\n' "$arch" "$SNELL_VERSION" "$disk" "$running"
    printf '服务状态 %s   开机自启 %s\n' "${state:-未知}" "${enabled:-未知}"
    if [[ -r $CONFIG ]]; then printf '监听地址 %s\n' "$(setting listen "$CONFIG")"; fi
}

check_release() {
    local latest body installed
    command -v curl >/dev/null || fail '检查官网需要 curl'
    body=$(fetch "$RELEASE_NOTES") || fail '读取官方发布页失败'
    latest=$(printf '%s\n' "$body" | sed -nE \
        "s|^https://dl\\.nssurge\\.com/snell/snell-server-(v[0-9]+\\.[0-9]+\\.[0-9]+)-linux-${arch}\\.zip[[:space:]]*$|\\1|p" |
        sort -Vu | tail -n 1)
    [[ -n $latest ]] || fail "未找到 $arch 对应的官方版本，请检查 $RELEASE_NOTES"
    note "官网最新版本 $latest"
    if [[ $latest != "$SNELL_VERSION" ]]; then
        note '官网版本与脚本不同。更新前请核实发布说明及下载包校验值。'
        return 2
    fi
    if [[ ! -e $BIN ]]; then
        note '当前尚未安装。'
    elif installed=$(version_of "$BIN"); then
        if [[ $installed == "$latest" ]]; then note '磁盘版本与官网一致。'
        else note "磁盘版本 $installed 与官网不同，请核对后执行 update。"; fi
    else
        fail '无法识别磁盘版本'
    fi
}

dependencies() {
    local packages=() cmd mgr
    if command -v apt-get >/dev/null; then mgr=apt-get
    elif command -v dnf >/dev/null; then mgr=dnf
    elif command -v yum >/dev/null; then mgr=yum
    else mgr=; fi
    for cmd in curl unzip openssl; do
        command -v "$cmd" >/dev/null || packages+=("$cmd")
    done
    command -v cmp >/dev/null || packages+=(diffutils)
    if ! command -v ss >/dev/null || ! command -v ip >/dev/null; then
        if [[ $mgr == apt-get ]]; then packages+=(iproute2); else packages+=(iproute); fi
    fi
    if command -v ldconfig >/dev/null && ! ldconfig -p | grep -F 'libstdc++.so.6' >/dev/null; then
        if [[ $mgr == apt-get ]]; then packages+=(libstdc++6); else packages+=(libstdc++); fi
    fi
    if (( ${#packages[@]} )); then
        [[ -n $mgr ]] || fail "请先安装依赖：${packages[*]}"
        if [[ $mgr == apt-get ]]; then apt-get update -qq; fi
        "$mgr" install -y "${packages[@]}"
    fi
    for cmd in curl unzip openssl shuf sha256sum ss ip timeout awk cmp; do
        command -v "$cmd" >/dev/null || fail "缺少命令 $cmd"
    done
}

ipv6_available() { grep -q . /proc/net/if_inet6 2>/dev/null; }

new_config() {
    local port key listen used attempt
    for ((attempt=0; attempt<32; ++attempt)); do
        port=$(shuf -i 10000-65535 -n 1)
        used=$(ss -H -ltn "sport = :$port")
        [[ -n $used ]] || break
    done
    [[ -z $used ]] || fail '无法找到空闲端口'
    key=$(openssl rand -hex 16)
    [[ ${#key} == 32 ]] || fail '随机密钥生成失败'
    listen="0.0.0.0:$port"
    if ipv6_available; then listen+=",[::]:$port"; fi
    cat > "$work/config" <<EOF
[snell-server]
listen = $listen
psk = $key
mode = default
dns-ip-preference = default
EOF
}

# Only transform old single-section files. Existing v6 files are kept byte-for-byte.
prepare_config() {
    local dual=0 key mode
    if [[ ! -f $CONFIG ]]; then
        new_config
    elif grep -Eq '^[[:space:]]*(obfs|ipv6)[[:space:]]*=' "$CONFIG"; then
        if ipv6_available; then dual=1; fi
        awk -v dual="$dual" '
            /^[[:space:]]*\[/ {
                if ($0 !~ /^[[:space:]]*\[snell-server\][[:space:]]*$/ || ++sections>1) exit 1
            }
            /^[[:space:]]*ipv6[[:space:]]*=/ {
                if ($0 ~ /=[[:space:]]*(false|0|no)[[:space:]]*$/) v4only=1
                next
            }
            /^[[:space:]]*obfs[[:space:]]*=/ { next }
            /^[[:space:]]*mode[[:space:]]*=/ { mode=1 }
            /^[[:space:]]*(dns-ip-preference|ipv-preference)[[:space:]]*=/ { dns=1 }
            /^[[:space:]]*listen[[:space:]]*=[[:space:]]*0\.0\.0\.0:[0-9]+[[:space:]]*$/ {
                port=$0; sub(/^.*:/,"",port); sub(/[[:space:]]+$/,"",port); line=n+1
            }
            { lines[++n]=$0 }
            END {
                if (sections!=1) exit 1
                for (i=1;i<=n;i++) {
                    if (i==line && dual && !v4only) print "listen = 0.0.0.0:" port ",[::]:" port
                    else print lines[i]
                }
                if (!mode) print "mode = default"
                if (!dns) print "dns-ip-preference = " (v4only ? "ipv4-only" : "default")
            }
        ' "$CONFIG" > "$work/config" || fail '无法安全迁移旧配置，请检查配置段'
    else
        cp "$CONFIG" "$work/config"
    fi
    key=$(setting psk "$work/config")
    (( ${#key} >= 12 && ${#key} <= 255 )) || fail 'PSK 应为 12 至 255 字节，请检查配置'
    mode=$(setting mode "$work/config")
    case $mode in
        ''|default|unshaped|unsafe-raw) ;;
        *) fail '无法识别当前 mode，请检查配置' ;;
    esac
    listen_targets "$work/config" > "$work/targets"
}

listen_targets() {
    local endpoint port list host family
    local -a endpoints
    list=$(setting listen "$1")
    [[ -n $list ]] || fail '缺少 listen 地址'
    [[ $list != ,* && $list != *, && $list != *,,* ]] || fail '监听地址为空'
    IFS=, read -r -a endpoints <<< "$list"
    for endpoint in "${endpoints[@]}"; do
        [[ $endpoint =~ :([0-9]{1,5})[[:space:]]*$ ]] || fail '监听地址缺少正确的端口'
        port=$((10#${BASH_REMATCH[1]}))
        (( port >= 1 && port <= 65535 )) || fail '监听端口超出范围'
        host=${endpoint%:*}
        host=${host//[[:space:]]/}
        [[ -n $host ]] || fail '监听地址为空'
        case $host in
            \[*\]) family=6 ;;
            *[!0-9.]*) family=any ;;
            *) family=4 ;;
        esac
        printf '%s %s %s\n' "$family" "$port" "$host"
    done
}

# Confirm the same systemd main process owns each configured TCP port.
healthy() {
    local pid port family host sockets opts
    pid=$(main_pid) || return 1
    [[ -z ${1:-} || $1 == "$pid" ]] || return 1
    systemctl is-active --quiet "$SERVICE" || return 1
    [[ /proc/$pid/exe -ef $BIN ]] || return 1
    while read -r family port host; do
        opts=(-H -ltnp)
        if [[ $family != any ]]; then opts+=("-$family"); fi
        sockets=$(ss "${opts[@]}" "sport = :$port") || return 1
        awk -v pid="$pid" -v host="$host" -v family="$family" '
            index($0,"pid=" pid ",") {
                addr=$4; sub(/:[0-9]+$/,"",addr)
                if (family=="any" || host==addr ||
                    (addr=="*" && (host=="0.0.0.0" || host=="[::]"))) found=1
            }
            END { exit !found }
        ' <<< "$sockets" || return 1
    done < "$work/targets"
}

wait_ready() {
    local tries pid
    for ((tries=0; tries<10; ++tries)); do
        if pid=$(main_pid) && healthy "$pid"; then
            sleep 4
            healthy "$pid" && return 0
            return 1
        fi
        sleep 1
    done
    return 1
}

write_unit() {
    cat > "$work/service" <<EOF
[Unit]
Description=Snell Server
After=network.target

[Service]
Type=simple
ExecStart=$BIN -c $CONFIG
LimitNOFILE=32768
Restart=on-failure
RestartSec=3
UMask=0077

[Install]
WantedBy=multi-user.target
EOF
}

# Rename within the destination directory, including when /etc lives on a separate mount.
replace_file() {
    local src=$1 dst=$2 mode=$3 tmp
    tmp=$(mktemp "$dst.XXXXXX") || return 1
    if ! install -m "$mode" "$src" "$tmp" || ! mv -fT "$tmp" "$dst"; then
        rm -f "$tmp"
        return 1
    fi
}

restore_file() {
    local old=$1 dst=$2 tmp
    if [[ ! -f $old ]]; then rm -f "$dst"; return; fi
    tmp=$(mktemp "$dst.XXXXXX") || return 1
    cp -p "$old" "$tmp" && mv -fT "$tmp" "$dst"
}

cleanup() {
    local rc=$? failed=0
    trap - EXIT
    trap '' INT TERM HUP
    set +e
    if (( pending )); then
        note '部署未成功，正在恢复原有文件和服务状态。' >&2
        systemctl stop "$SERVICE" >/dev/null 2>&1
        if [[ ! -f $work/old-unit && -f $UNIT ]]; then
            systemctl disable "$SERVICE" >/dev/null 2>&1 || failed=1
        fi
        restore_file "$work/old-bin" "$BIN" || failed=1
        restore_file "$work/old-config" "$CONFIG" || failed=1
        restore_file "$work/old-unit" "$UNIT" || failed=1
        systemctl daemon-reload || failed=1
        if (( was_active )); then
            systemctl reset-failed "$SERVICE" >/dev/null 2>&1
            if ! systemctl start "$SERVICE" || ! cp "$work/old-targets" "$work/targets" || ! wait_ready; then
                failed=1
            fi
        fi
        if (( failed )); then
            note "自动恢复不完整，请检查 $work 下的备份及 systemctl status $SERVICE" >&2
            exit 1
        fi
        note '已恢复原有文件和服务状态。' >&2
        rc=1
    fi
    if [[ -n $work ]]; then rm -rf -- "$work"; fi
    exit "$rc"
}

prepare_binary() {
    note "正在下载 $SNELL_VERSION / $arch"
    fetch --output "$work/server.zip" "$archive"
    printf '%s  %s\n' "$sha" "$work/server.zip" | sha256sum -c - >/dev/null || fail '下载包校验失败'
    unzip -p "$work/server.zip" snell-server > "$work/server"
    chmod 0755 "$work/server"
    [[ $(version_of "$work/server") == "$SNELL_VERSION" ]] || fail '构建无法运行或版本不符，请检查架构及 glibc、libstdc++'
}

snapshot() {
    if [[ -f $BIN ]]; then cp -p "$BIN" "$work/old-bin"; fi
    if [[ -f $CONFIG ]]; then cp -p "$CONFIG" "$work/old-config"; fi
    if [[ -f $UNIT ]]; then cp -p "$UNIT" "$work/old-unit"; fi
    if [[ -f $UNIT ]]; then
        local state
        state=$(systemctl show -p ActiveState "$SERVICE")
        case $state in
            ActiveState=active)
                was_active=1
                [[ -f $BIN && -f $CONFIG ]] || fail '运行中的服务缺少文件，请手动核对'
                listen_targets "$CONFIG" > "$work/old-targets" ;;
            ActiveState=inactive|ActiveState=failed) ;;
            *) fail '服务处于过渡状态，稍后再试' ;;
        esac
    fi
}

check_managed_unit() {
    local fragment user
    fragment=$(systemctl show -p FragmentPath "$SERVICE" 2>/dev/null || :)
    [[ -z ${fragment#FragmentPath=} || ${fragment#FragmentPath=} == "$UNIT" ]] || fail '检测到其他来源的 systemd 服务，请先核对'
    if [[ -f $UNIT ]] && ! grep -Fxq "ExecStart=$BIN -c $CONFIG" "$UNIT"; then
        fail "服务使用自定义启动命令，请先检查 $UNIT"
    fi
    if [[ -f $UNIT ]]; then
        user=$(systemctl show -p User "$SERVICE")
        case $user in
            User=|User=root|User=0) ;;
            *) fail '服务使用自定义运行用户，请核对配置权限后手动维护' ;;
        esac
    fi
}

deploy() {
    local action=$1 current change_config=1
    if [[ $action == update && ! -f $CONFIG ]]; then fail '没有原配置，首次部署请用 install'; fi
    current=$(version_of "$BIN" || :)
    if [[ -e $BIN && -z $current && $action != reinstall ]]; then
        fail '本机程序版本未知，请确认文件来源后使用 reinstall'
    fi
    if [[ -n $current && $(printf '%s\n' "$current" "$SNELL_VERSION" | sort -V | tail -n 1) != "$SNELL_VERSION" ]]; then
        fail "本机版本 $current 高于脚本目标版本，拒绝降级"
    fi
    dependencies
    prepare_config
    if [[ -f $CONFIG ]]; then
        chmod 0600 "$CONFIG"
        if cmp -s "$CONFIG" "$work/config"; then change_config=0; fi
    fi
    if [[ $action != reinstall && $current == "$SNELL_VERSION" && -f $UNIT && $change_config == 0 ]] && healthy; then
        note '当前版本已运行且监听正常，跳过下载和重启。'
        return 0
    fi
    prepare_binary
    if [[ ! -f $UNIT ]]; then write_unit; fi
    snapshot
    if (( change_config )) && [[ -f $CONFIG && ! -e $CONFIG.v5.bak ]]; then
        local backup
        backup=$(mktemp "$CONFIG.backup.XXXXXX")
        if ! cp "$CONFIG" "$backup" || ! ln -T "$backup" "$CONFIG.v5.bak"; then
            rm -f "$backup"
            fail '无法安全创建旧配置备份'
        fi
        rm -f "$backup"
        note "旧配置已备份至 $CONFIG.v5.bak"
    fi
    mkdir -p "${CONFIG%/*}" "${UNIT%/*}"
    pending=1
    if (( was_active )); then systemctl stop "$SERVICE"; fi
    replace_file "$work/server" "$BIN" 0755
    if (( change_config )); then
        replace_file "$work/config" "$CONFIG" 0600
    fi
    if [[ ! -f $UNIT ]]; then replace_file "$work/service" "$UNIT" 0644; fi
    systemctl daemon-reload
    if [[ ! -f $work/old-unit ]]; then systemctl enable "$SERVICE"; fi
    if [[ ! -f $work/old-unit || $was_active == 1 || $action == install ]]; then
        systemctl start "$SERVICE"
        wait_ready || fail "服务进程或监听检查失败，请检查 journalctl -u $SERVICE"
        note "已启动 $SNELL_VERSION，监听检查通过。"
    else
        note '已更新文件。原服务处于停止状态，已保持停止，未验证监听。'
    fi
    pending=0
    note "查看客户端参数请运行：bash $0 client"
}

client() {
    local v mode port key ip4 ip6 endpoint
    [[ -r $CONFIG ]] || fail '找不到配置文件'
    v=$(version_of "$BIN") || fail '无法确定服务版本'
    [[ $v == v6.* ]] || fail '旧版服务请使用对应版本的客户端配置'
    key=$(setting psk "$CONFIG")
    mode=$(setting mode "$CONFIG")
    port=$(listen_targets "$CONFIG" | awk 'NR==1 {print $2}')
    ip4=$(ip -o -4 addr show scope global | awk 'NR==1 {split($4,a,"/"); print a[1]}')
    ip6=$(ip -o -6 addr show scope global | awk 'NR==1 {split($4,a,"/"); print a[1]}')
    endpoint=${ip4:-${ip6:-your_server_ip}}
    note "本机 IPv4 ${ip4:-无}   IPv6 ${ip6:-无}。如有 NAT 或指定监听地址，请替换为可达的服务器地址。"
    printf 'Snell = snell, %s, %s, psk=%s, version=%s, mode=%s\n' "$endpoint" "$port" "$key" "$SNELL_PROTOCOL_VERSION" "${mode:-default}"
}

uninstall() {
    local answer
    read -r -p '确认卸载服务？输入 yes 继续，默认取消：' answer || return 1
    [[ $answer == yes ]] || return 0
    read -r -p '默认保留配置。仅输入 DELETE 会删除当前配置，备份始终保留：' answer || return 1
    if systemctl is-active --quiet "$SERVICE"; then systemctl stop "$SERVICE"; fi
    if systemctl is-enabled --quiet "$SERVICE" 2>/dev/null; then systemctl disable "$SERVICE"; fi
    rm -f "$UNIT" "$BIN"
    systemctl daemon-reload
    if [[ $answer == DELETE ]]; then rm -f "$CONFIG"; fi
    note '卸载完成。'
}

main() {
    local action=${1:-menu} choice
    case $action in
        -h|--help|help)
            note "用法：bash $0 [status|check|install|update|reinstall|start|client|uninstall]"
            return ;;
        --check) action=check ;;
        --status) action=status ;;
    esac
    [[ $(uname -s) == Linux ]] || fail '仅支持 Linux'
    select_build
    if [[ $action == check || $action == status ]]; then
        status
        if [[ $action == check ]]; then check_release; fi
        return
    fi
    (( EUID == 0 )) || fail '部署及读取密钥需要 root 权限'
    if [[ ! -d /run/systemd/system ]] || ! command -v systemctl >/dev/null; then fail '需要运行中的 systemd'; fi
    if [[ $action == menu ]]; then
        if [[ -f $BIN || -f $UNIT ]]; then
            status
            note '1 保持当前状态   2 保留配置升级   3 卸载   4 查看客户端密钥   5 检查官网   6 启动服务   7 强制重装'
            read -r -p '请选择 [默认 1]：' choice || return 1
            case $choice in
                ''|1) return ;;
                2) action=update ;;
                3) action=uninstall ;;
                4) action=client ;;
                5) check_release; return ;;
                6) action=start ;;
                7) action=reinstall ;;
                *) fail '无效选择' ;;
            esac
        else
            action=install
        fi
    fi
    if [[ $action == client ]]; then client; return; fi
    command -v flock >/dev/null || fail '需要 util-linux 提供的 flock'
    exec 9>/run/snell-server-install.lock
    flock -n 9 || fail '其他部署任务正在运行'
    local path
    for path in "$BIN" "$CONFIG" "$UNIT"; do
        [[ ! -L $path && ( ! -e $path || -f $path ) ]] || fail "请先检查非常规路径 $path"
    done
    check_managed_unit
    case $action in
        uninstall) uninstall; return ;;
        install|update|reinstall|start) ;;
        *) fail "未知操作 $action，使用 --help 查看帮助" ;;
    esac
    mkdir -p "${BIN%/*}"
    work=$(mktemp -d "${BIN%/*}/.snell.XXXXXXXX")
    trap cleanup EXIT
    trap 'exit 130' INT TERM HUP
    if [[ $action == start ]]; then
        listen_targets "$CONFIG" > "$work/targets"
        systemctl start "$SERVICE"
        wait_ready || fail '启动后监听检查失败'
        note '服务已启动。'
    else
        deploy "$action"
    fi
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then main "$@"; fi
