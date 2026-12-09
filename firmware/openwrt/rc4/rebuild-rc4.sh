#!/bin/bash
set -Eeuo pipefail

source_dir=$(cd "$(dirname "$0")" && pwd)
work=$(mkdir -p "${1:?usage: rebuild-rc4.sh EMPTY_BUILD_DIRECTORY [--prepare-only]}" && cd "$1" && pwd)
case "${2:-}" in
    ""|--prepare-only) ;;
    *) echo "Unexpected option: $2" >&2; exit 2 ;;
esac
test -z "$(ls -A "$work")" || { echo 'Use an empty build directory.' >&2; exit 1; }
(cd "$source_dir" && sha256sum -c SHA256SUMS)
export SOURCE_DATE_EPOCH
SOURCE_DATE_EPOCH=$(cat "$source_dir/source-date-epoch")
mkdir "$work/feeds" "$work/tmp"
export TMPDIR="$work/tmp"

while read -r name revision url; do
    case "$name" in
        openwrt) destination=$work/openwrt; depth=122 ;;
        luci) destination=$work/feeds/luci; depth=110 ;;
        *) destination=$work/feeds/$name; depth=1 ;;
    esac
    git init -q "$destination"
    git -C "$destination" remote add origin "$url"
    git -C "$destination" fetch -q --depth="$depth" --no-tags origin "$revision"
    git -C "$destination" checkout -q --detach FETCH_HEAD
    test "$(git -C "$destination" rev-parse HEAD)" = "$revision"
    if test -f "$source_dir/$name.bundle"; then
        git -C "$destination" bundle verify "$source_dir/$name.bundle"
        git -C "$destination" fetch -q "$source_dir/$name.bundle" refs/heads/rc4-source
        git -C "$destination" checkout -q --detach FETCH_HEAD
        expected=$(awk -v name="$name" '$1 == name { print $2 }' "$source_dir/local-sources.lock")
        test "$(git -C "$destination" rev-parse HEAD)" = "$expected"
    fi
done < "$source_dir/sources.lock"

cd "$work/openwrt"
while read -r name revision url; do
    if test "$name" != openwrt; then
        printf 'src-link %s %s\n' "$name" "$work/feeds/$name"
    fi
done < "$source_dir/sources.lock" > feeds.conf
./scripts/feeds update -a
./scripts/feeds install -a

mkdir dl
if test -n "${DOWNLOAD_CACHE:-}"; then
    find "$DOWNLOAD_CACHE" -maxdepth 1 -type f ! -name '*.hash' ! -name '*.dl' ! -name '*.lock' \
        -exec cp --reflink=auto -t dl -- {} +
fi
(cd "$source_dir/downloads" && sha256sum -c SHA256SUMS)
cp "$source_dir"/downloads/*.tar.zst dl/
cp "$source_dir/config.seed" .config
make defconfig
for option in CONFIG_ALL_KMODS CONFIG_ALL_NONSHARED CONFIG_TARGET_MULTI_PROFILE CONFIG_TARGET_PER_DEVICE_ROOTFS; do
    grep -qx "${option}=y" .config
done
if test -n "${SIGNING_KEY:-}"; then
    openssl pkey -in "$SIGNING_KEY" -pubout | cmp - "$source_dir/public-key.pem"
    install -m 0600 "$SIGNING_KEY" private-key.pem
    install -m 0644 "$source_dir/public-key.pem" public-key.pem
fi
test "${2:-}" != --prepare-only || exit 0

make -j"${JOBS:-14}" world V=s
out=bin/targets/airoha/an7563
for device in xiaomi_be5000 xiaomi_be5000-full; do
    base="openwrt-airoha-an7563-$device"
    python3 "$source_dir/manifest-from-image.py" "$out/$base-squashfs-sysupgrade.bin" > "$out/$base.manifest"
done
printf '%s\n' "$work/openwrt/$out"
