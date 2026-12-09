#!/bin/bash
set -eu -o pipefail
cd "$(dirname "$0")"
root=$PWD
: "${RC5_BUILD:?path to RC5 build containing openwrt and feeds}"
: "${JOBS:=3}"
dl="$RC5_BUILD/openwrt/dl"
mkdir -p linux awg tools
tar -xf "$dl/linux-6.18.66.tar.xz" -C linux --strip-components=1
tar -xf "$dl/kmod-amneziawg-3.1.20260906.tar.zst" -C awg --strip-components=1
tar -xf "$dl/amneziawg-tools-3.1.20260812.tar.zst" -C tools --strip-components=1
for source_patch in "$RC5_BUILD"/feeds/awg/kmod-amneziawg/patches/*.patch; do
    (cd awg && patch --fuzz=0 --batch -p1 < "$source_patch")
done
# UML runs as an unprivileged process with guest-only network interfaces.
make -C linux ARCH=um allnoconfig
cfg=linux/scripts/config
"$cfg" --file linux/.config -e 64BIT -e EXPERT -e MULTIUSER -e PRINTK -e TTY -e STDIO_CONSOLE -e SSL -e UNIX98_PTYS -e BINFMT_ELF -e BINFMT_SCRIPT -e BLK_DEV_INITRD -e RD_GZIP -e DEVTMPFS -e PROC_FS -e SYSFS -e TMPFS -e SHMEM -e FUTEX -e EPOLL -e EVENTFD -e SIGNALFD -e TIMERFD -e POSIX_TIMERS -e MODULES -e MODULE_UNLOAD -e NET -e UNIX -e PACKET -e INET -e IPV6 -e NETDEVICES -e NET_CORE -e VETH -e NAMESPACES -e NET_NS -e WIREGUARD -e CRYPTO -e KALLSYMS -e DEBUG_KERNEL -e TRACING -e FTRACE -e KPROBES -e KPROBE_EVENTS -e IKCONFIG -e IKCONFIG_PROC
make -C linux ARCH=um olddefconfig
make -C linux ARCH=um -j"$JOBS" linux modules
make -C linux ARCH=um M="$root/awg/src" -j"$JOBS" modules
make -C tools/src -j"$JOBS"
echo UML_BUILD_OK
