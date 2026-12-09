#!/usr/bin/env bash
set -euo pipefail

source_dir=$(cd "$(dirname "$0")" && pwd)
tree=$(realpath "${1:?usage: stage-build-feed.sh OPENWRT_DIRECTORY NEW_SITE_DIRECTORY STATIC_QEMU_ARM [--verify-public]}")
output=${2:?missing new site directory}
qemu=$(realpath "${3:?missing static ARM userspace emulator}")
shift 3
case "${*}" in
    ''|--verify-public) ;;
    *) printf 'Unexpected option: %s\n' "$*" >&2; exit 2 ;;
esac
target="$tree/bin/targets/airoha/an7563"
prefix="openwrt-airoha-an7563-xiaomi_be5000"

test -s "$tree/be5000-feed-site"
test -s "$tree/version"
test -x "$qemu"
exec python3 -u "$source_dir/stage-feed.py" \
    --plain "$target/$prefix-squashfs-sysupgrade.bin" \
    --full "$target/$prefix-full-squashfs-sysupgrade.bin" \
    --target-apks "$target/packages" \
    --arch-apks "$tree/bin/packages/arm_cortex-a7" \
    --openwrt-config "$tree/.config" \
    --signing-key "$tree/private-key.pem" \
    --host-apk "$tree/staging_dir/host/bin/apk" \
    --qemu "$qemu" \
    --site "$(cat "$tree/be5000-feed-site")" \
    --revision "$(cat "$tree/version")" \
    --output "$output" "$@"
