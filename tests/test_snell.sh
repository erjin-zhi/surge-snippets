#!/usr/bin/env bash
# Offline, unprivileged tests. Never call main, install packages or start a service.
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck source=snell-server/install-snell.sh
source snell-server/install-snell.sh
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
CONFIG="$work/previous"
BIN="$work/missing"
ipv6_available() { return 0; }

for machine in x86_64 arm64 i686; do
    uname() { printf '%s\n' "$machine"; }
    select_build
    [[ $archive == "https://dl.nssurge.com/snell/snell-server-$SNELL_VERSION-linux-$arch.zip" ]]
    [[ $sha =~ ^[a-f0-9]{64}$ ]]
done
fetch() { printf '%s\n' "$archive" "https://dl.nssurge.com/snell/snell-server-v5.0.1-linux-$arch.zip"; }
check_release >/dev/null
newer="${SNELL_VERSION%.*}.$((${SNELL_VERSION##*.} + 1))"
fetch() { printf '%s\n' "https://dl.nssurge.com/snell/snell-server-$newer-linux-$arch.zip" "$archive"; }
rc=0
check_release >/dev/null || rc=$?
[[ $rc == 2 ]]
version_of() { echo "$SNELL_VERSION"; }
systemctl() {
    case $1 in
        is-active) echo active ;;
        is-enabled) echo disabled; return 1 ;;
        show) echo MainPID=123 ;;
        *) return 1 ;;
    esac
}

# A v5 file without a trailing newline, including a padded key and custom DNS.
printf '%s\n' '[snell-server]' 'listen = 0.0.0.0:12345' 'psk = example-test-only==' \
    'ipv6 = true' 'obfs = http' > "$CONFIG"
printf 'dns = 192.0.2.1' >> "$CONFIG"
cp "$CONFIG" "$work/original"
prepare_config
cmp "$CONFIG" "$work/original"
[[ $(setting psk "$work/config") == 'example-test-only==' ]]
[[ $(setting dns "$work/config") == '192.0.2.1' ]]
[[ $(setting mode "$work/config") == default ]]
[[ $(setting dns-ip-preference "$work/config") == default ]]
[[ $(setting listen "$work/config") == '0.0.0.0:12345,[::]:12345' ]]
[[ $(wc -l < "$work/targets") -eq 2 ]]
[[ -z $(setting obfs "$work/config") && -z $(setting ipv6 "$work/config") ]]
snapshot_text=$(status)
[[ $snapshot_text != *example-test-only* && $snapshot_text == *disabled* ]]

sed 's/ipv6 = true/ipv6 = false/' "$work/original" > "$CONFIG"
prepare_config
[[ $(setting listen "$work/config") == '0.0.0.0:12345' ]]
[[ $(setting dns-ip-preference "$work/config") == ipv4-only ]]
sed 's/mode = default/mode = unshaped/' "$work/config" > "$CONFIG"
prepare_config
cmp "$CONFIG" "$work/config"
ipv6_available() { return 1; }
cp "$work/original" "$CONFIG"
prepare_config
[[ $(setting listen "$work/config") == '0.0.0.0:12345' ]]

for bad in 's/:12345/:65536/' 's/example-test-only==/too-short/' 's/snell-server/other/'; do
    sed "$bad" "$work/original" > "$CONFIG"
    if (prepare_config) >/dev/null 2>&1; then echo 'Unexpected valid config' >&2; exit 1; fi
done
note 'Snell offline tests passed'
