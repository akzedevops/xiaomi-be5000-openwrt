# SPDX-License-Identifier: GPL-2.0-only

. /lib/functions.sh

[ "$(board_name)" = xiaomi,be5000 ] || exit 0

feeds=/etc/apk/repositories.d/distfeeds.list
repository=https://akzedevops.github.io/xiaomi-be5000-openwrt/rc4/kmods
kernel_package="$(apk --repositories-file /dev/null list --installed kernel)" || exit 1
kernel_abi="$(printf '%s\n' "$kernel_package" |
	sed -nE 's/^kernel-([0-9]+\.[0-9]+\.[0-9]+)~([0-9a-f]{32})-r([0-9]+)([[:space:]].*)?$/\1-\3-\2/p')"
[ -n "$kernel_abi" ] || exit 1
[ "$(printf '%s\n' "$kernel_abi" | wc -l)" -eq 1 ] || exit 1

updated="$(mktemp "$feeds.XXXXXX")" || exit 1
trap 'rm -f "$updated"' EXIT
sed -e '\,/targets/airoha/an7563/,d' \
	-e '\,pabragin\.github\.io/xiaomi-be5000-openwrt/kmods/,d' \
	-e '\,akzedevops\.github\.io/xiaomi-be5000-openwrt/kmods/,d' \
	-e '\,akzedevops\.github\.io/xiaomi-be5000-openwrt/rc4/kmods/,d' \
	-e '\,/packages/[^/]*/\(awg\|zapret\|nikki\|podkop\|youtubeUnblock\|passwall\|passwall2\|passwall_packages\|openclash\)/packages.adb$,d' \
	"$feeds" > "$updated" || exit 1
printf '%s/%s/packages.adb\n' "$repository" "$kernel_abi" >> "$updated" || exit 1
chmod 0644 "$updated" && mv -f "$updated" "$feeds" || exit 1

exit 0
