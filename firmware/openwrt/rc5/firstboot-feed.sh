# SPDX-License-Identifier: GPL-2.0-only

. /lib/functions.sh

[ "$(board_name)" = xiaomi,be5000 ] || exit 0

feeds=/etc/apk/repositories.d/distfeeds.list
repository=https://akzedevops.github.io/xiaomi-be5000-openwrt/rc5/kmods
kernel_package="$(apk --repositories-file /dev/null list --installed kernel)" || exit 1
kernel_abi="$(printf '%s\n' "$kernel_package" |
	sed -nE 's/^kernel-([0-9]+\.[0-9]+\.[0-9]+)~([0-9a-f]{32})-r([0-9]+)([[:space:]].*)?$/\1-\3-\2/p')"
[ -n "$kernel_abi" ] || exit 1
[ "$(printf '%s\n' "$kernel_abi" | wc -l)" -eq 1 ] || exit 1

updated="$(mktemp "$feeds.XXXXXX")" || exit 1
trap 'rm -f "$updated"' EXIT
marker='# Xiaomi BE5000 managed APK feed'
awk -v repository="$repository/" -v marker="$marker" '
	$0 == marker { managed = 1; next }
	{ line = $0; sub(/^[[:space:]]+/, "", line); sub(/[[:space:]]+$/, "", line) }
	managed {
		managed = 0
		if (line ~ /^https?:\/\/[^[:space:]]+\/kmods\/[^\/]+\/packages\.adb$/)
			next
	}
	line !~ /^#/ {
		if (index(line, repository) == 1 ||
		    line ~ /\/targets\/airoha\/an7563\// ||
		    line ~ /https?:\/\/(pabragin|akzedevops)\.github\.io\/xiaomi-be5000-openwrt\/(rc[45]\/)?kmods\// ||
		    line ~ /\/packages\/[^\/]+\/(awg|zapret|nikki|podkop|youtubeUnblock|passwall|passwall2|passwall_packages|openclash)\/packages\.adb$/)
			next
	}
	{ print }
' "$feeds" > "$updated" || exit 1
printf '%s\n%s/%s/packages.adb\n' "$marker" "$repository" "$kernel_abi" >> "$updated" || exit 1
chmod 0644 "$updated" && mv -f "$updated" "$feeds" || exit 1

exit 0
