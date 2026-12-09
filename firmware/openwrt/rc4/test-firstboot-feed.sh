#!/bin/bash
set -Eeuo pipefail
input=$(realpath "${1:?usage: test-firstboot-feed.sh SCRIPT}")
testbox=$(mktemp -d)
trap 'rm -f "$testbox"/{script,functions.sh,distfeeds.list,expected,once,log,bin/apk}; rmdir "$testbox/bin" "$testbox"' EXIT
mkdir "$testbox/bin"
export TESTBOX="$testbox" BOARD=xiaomi,be5000
export KERNEL_PACKAGE_OUTPUT='kernel-6.18.66~c560dd87afde9a5896ea222d65519b6b-r1 arm_cortex-a7 {kernel} (GPL-2.0-only) [installed]'
sed -e 's@^\. /lib/functions.sh$@. "$TESTBOX/functions.sh"@' \
	-e 's@^feeds=/etc/apk/repositories.d/distfeeds.list$@feeds="$TESTBOX/distfeeds.list"@' "$input" > "$testbox/script"
cat > "$testbox/functions.sh" <<'FUNCTIONS'
board_name() { printf '%s\n' "$BOARD"; }
FUNCTIONS
cat > "$testbox/bin/apk" <<'APK'
#!/bin/sh
test "$#" -eq 5 &&
[ "$1" = --repositories-file ] &&
[ "$2" = /dev/null ] &&
[ "$3" = list ] &&
[ "$4" = --installed ] &&
[ "$5" = kernel ] &&
[ "${APK_FAIL:-0}" = 0 ] &&
printf '%s\n' "$KERNEL_PACKAGE_OUTPUT"
APK
chmod +x "$testbox/bin/apk"
export PATH="$testbox/bin:$PATH"
cat > "$testbox/distfeeds.list" <<'FEEDS'
# auto-generated
https://downloads.openwrt.org/snapshots/targets/airoha/an7563/packages/packages.adb
https://downloads.openwrt.org/snapshots/targets/airoha/an7563/kmods/6.18.64-r1-some-other-ABI/packages.adb
https://pabragin.github.io/xiaomi-be5000-openwrt/kmods/6.18.64-some-other-ABI/packages.adb
https://akzedevops.github.io/xiaomi-be5000-openwrt/kmods/6.18.55-an-inherited-ABI/packages.adb
https://akzedevops.github.io/xiaomi-be5000-openwrt/rc4/kmods/6.18.55-an-inherited-ABI/packages.adb
https://downloads.openwrt.org/snapshots/packages/arm_cortex-a7/base/packages.adb
https://downloads.openwrt.org/snapshots/packages/arm_cortex-a7/awg/packages.adb
FEEDS
cat > "$testbox/expected" <<'EXPECTED'
# auto-generated
https://downloads.openwrt.org/snapshots/packages/arm_cortex-a7/base/packages.adb
https://akzedevops.github.io/xiaomi-be5000-openwrt/rc4/kmods/6.18.66-1-c560dd87afde9a5896ea222d65519b6b/packages.adb
EXPECTED
cp "$testbox/distfeeds.list" "$testbox/once"
BOARD=airoha,an7563-evb busybox ash "$testbox/script"
cmp "$testbox/distfeeds.list" "$testbox/once"
APK_FAIL=1 busybox ash "$testbox/script" && exit 1
cmp "$testbox/distfeeds.list" "$testbox/once"
KERNEL_PACKAGE_OUTPUT='corrupt kernel metadata' busybox ash "$testbox/script" && exit 1
cmp "$testbox/distfeeds.list" "$testbox/once"
busybox ash "$testbox/script"
cmp "$testbox/distfeeds.list" "$testbox/expected"
busybox ash "$testbox/script"
cmp "$testbox/distfeeds.list" "$testbox/expected"
test "$(stat -c %a "$testbox/distfeeds.list")" = 644
printf 'PASS first-boot ABI URL, previous feed replacement, idempotence, unrelated board guard, and unchanged feeds on APK lookup failure.\n'
