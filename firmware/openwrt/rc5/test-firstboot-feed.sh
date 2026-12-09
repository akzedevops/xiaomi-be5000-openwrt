#!/usr/bin/env bash
set -Eeuo pipefail

source_dir=$(cd "$(dirname "$0")" && pwd)
testbox=$(mktemp -d)
trap 'rm -rf -- "$testbox"' EXIT
export TESTBOX="$testbox" BOARD=xiaomi,be5000
export KERNEL_PACKAGE_OUTPUT='kernel-6.18.66~c560dd87afde9a5896ea222d65519b6b-r1 arm_cortex-a7 {kernel} (GPL-2.0-only) [installed]'
abi=6.18.66-1-c560dd87afde9a5896ea222d65519b6b
default=https://akzedevops.github.io/xiaomi-be5000-openwrt/rc5
custom=https://packages.example.net:8443/firmware/be5000
marker='# Xiaomi BE5000 managed APK feed'
unset FEED_SITE SIGNING_KEY

tree="$testbox/openwrt"
firstboot="$tree/target/linux/airoha/an7563/base-files/etc/uci-defaults/10_xiaomi-be5000-kmod-feed"
mkdir -p "$(dirname "$firstboot")" "$testbox/bin"
cp "$source_dir/firstboot-feed.sh" "$firstboot"
cat > "$testbox/functions.sh" <<'FUNCTIONS'
board_name() { printf '%s\n' "$BOARD"; }
FUNCTIONS
cat > "$testbox/bin/apk" <<'APK'
#!/bin/sh
test "$#" -eq 5 &&
[ "$1" = --repositories-file ] && [ "$2" = /dev/null ] &&
[ "$3" = list ] && [ "$4" = --installed ] && [ "$5" = kernel ] &&
[ "${APK_FAIL:-0}" = 0 ] && printf '%s\n' "$KERNEL_PACKAGE_OUTPUT"
APK
chmod +x "$testbox/bin/apk"
export PATH="$testbox/bin:$PATH"
cat > "$testbox/unrelated" <<'FEEDS'
# auto-generated
https://downloads.openwrt.org/snapshots/packages/arm_cortex-a7/base/packages.adb
https://operator.example.net/special/kmods/keep/packages.adb
FEEDS
cat > "$testbox/inherited" <<'FEEDS'
https://downloads.openwrt.org/snapshots/targets/airoha/an7563/packages/packages.adb
https://downloads.openwrt.org/snapshots/targets/airoha/an7563/kmods/6.18.64-r1-some-other-ABI/packages.adb
https://pabragin.github.io/xiaomi-be5000-openwrt/kmods/6.18.64-some-other-ABI/packages.adb
https://akzedevops.github.io/xiaomi-be5000-openwrt/kmods/6.18.55-an-inherited-ABI/packages.adb
https://akzedevops.github.io/xiaomi-be5000-openwrt/rc4/kmods/6.18.55-an-inherited-ABI/packages.adb
https://downloads.openwrt.org/snapshots/packages/arm_cortex-a7/awg/packages.adb
# Xiaomi BE5000 managed APK feed
https://previous.example.net/qualifier/kmods/old-abi/packages.adb
FEEDS

configure() {
    python3 "$source_dir/configure-feed.py" --openwrt "$tree" "$@" || return
    sed -e 's@^\. /lib/functions.sh$@. "$TESTBOX/functions.sh"@' \
        -e 's@^feeds=/etc/apk/repositories.d/distfeeds.list$@feeds="$TESTBOX/distfeeds.list"@' \
        "$firstboot" > "$testbox/script"
}

exercise() {
    local expected_site=$1
    test "$(cat "$tree/be5000-feed-site")" = "$expected_site"
    cat "$testbox/unrelated" "$testbox/inherited" > "$testbox/initial"
    cp "$testbox/unrelated" "$testbox/expected"
    printf '%s\n%s/kmods/%s/packages.adb\n' "$marker" "$expected_site" "$abi" >> "$testbox/expected"
    cp "$testbox/initial" "$testbox/distfeeds.list"
    BOARD=airoha,an7563-evb busybox ash "$testbox/script"
    cmp "$testbox/distfeeds.list" "$testbox/initial"
    if APK_FAIL=1 busybox ash "$testbox/script"; then exit 1; fi
    if KERNEL_PACKAGE_OUTPUT='corrupt kernel metadata' busybox ash "$testbox/script"; then exit 1; fi
    if KERNEL_PACKAGE_OUTPUT="$KERNEL_PACKAGE_OUTPUT"$'\n'"$KERNEL_PACKAGE_OUTPUT" \
        busybox ash "$testbox/script"; then exit 1; fi
    cmp "$testbox/distfeeds.list" "$testbox/initial"
    for attempt in 1 2; do
        busybox ash "$testbox/script"
        cmp "$testbox/distfeeds.list" "$testbox/expected"
    done
    test "$(stat -c %a "$testbox/distfeeds.list")" = 644
}

configure
cmp "$source_dir/firstboot-feed.sh" "$firstboot"
exercise "$default"
test ! -e "$tree/private-key.pem"

(umask 077; openssl ecparam -name prime256v1 -genkey -noout -out "$testbox/signer.pem")
FEED_SITE="$custom/" SIGNING_KEY="$testbox/signer.pem" configure
exercise "$custom"
cmp "$testbox/signer.pem" "$tree/private-key.pem"
openssl ec -in "$testbox/signer.pem" -pubout 2>/dev/null | cmp - "$tree/public-key.pem"
test "$(stat -c %a "$tree/private-key.pem")" = 600
test "$(stat -c %a "$tree/public-key.pem")" = 644

lan=http://[::1]:8080/site-v1.0/~be5000
configure --site "$lan"
exercise "$lan"

if configure --site 'https://packages.example.net/path?bad'; then exit 1; fi
if configure --site 'https://packages.example.net/a/../b'; then exit 1; fi
if configure --site 'https://user:password@packages.example.net'; then exit 1; fi
test "$(cat "$tree/be5000-feed-site")" = "$lan"
printf 'PASS default and custom feeds, previous feed replacement, idempotence, failure guards, and separate signing trust.\n'
