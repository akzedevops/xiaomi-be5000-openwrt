#!/bin/bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
    printf 'Usage: %s RELEASE_SOURCE_ARCHIVE EMPTY_SOURCE_DIRECTORY\n' "$0" >&2
    exit 2
fi

source_dir=$(cd -- "$(dirname -- "$0")" && pwd)
read -r expected _ < "$source_dir/source-archive.sha256"
actual=$(sha256sum < "$1")
if [[ "${actual%% *}" != "$expected" ]]; then
    printf 'Unexpected SHA-256 for %s\n' "$1" >&2
    exit 1
fi

mkdir -p -- "$2"
destination=$(cd -- "$2" && pwd)
if [[ -n "$(ls -A -- "$destination")" ]]; then
    printf 'Use an empty source directory.\n' >&2
    exit 1
fi

tar -xzf "$1" --strip-components=1 -C "$destination"
(cd -- "$destination" && sha256sum -c SHA256SUMS)

for name in config.seed downloads/SHA256SUMS firstboot-feed.sh local-sources.lock \
    manifest-from-image.py public-key.pem rebuild-rc4.sh source-date-epoch \
    sources.lock stage-feed.py test-firstboot-feed.sh verify-images.py verify-initramfs.py; do
    cmp "$source_dir/$name" "$destination/$name"
done
cmp "$source_dir/patches/luci.patch" "$destination/luci.patch"
LC_ALL=C cat "$source_dir"/patches/openwrt/*.patch | cmp - "$destination/openwrt.patch"
printf 'Verified RC4 source in %s\n' "$destination"
