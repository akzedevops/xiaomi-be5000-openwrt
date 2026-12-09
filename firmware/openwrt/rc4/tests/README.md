# Testing the BE5000 RC4 source and images

Run these checks on a Linux build host. The prepared kernel and mt76 source directories must come from the RC4 build. A host C compiler, GNU Make, Bash, Python 3 and the dependencies of the individual tests are required. The commands below assume the current directory contains this README.

```bash
export OPENWRT=/path/to/built/openwrt
target="$OPENWRT/build_dir/target-arm_cortex-a7_musl_eabi/linux-airoha_an7563"
work=$(mktemp -d)
bash run-mt76-regressions.sh "$target/mt76-2026.12.08~e64dbfa6" \
    "$target/linux-6.18.66" "$OPENWRT/package/kernel/mt76" "$work/mt76"
python3 upgrade-regressions.py "$OPENWRT"
python3 apk-image-regression.py "$OPENWRT/include/image.mk" "$OPENWRT/staging_dir/host/bin/apk"
```

The driver tests compile functions from the supplied source against host models for DMA rings, PCI IRQs, the NPU and mac80211. The runner exercises the normal path and failed native ring restarts. Its two negative controls change temporary copies of the source to check that the tests detect premature radio DMA and a missing L1 abort. The original source trees stay intact. Per-suite output and source digests are in the output directory.

The storage suite uses Bubblewrap, BusyBox and temporary overlays to exercise the upgrade and restore scripts. The APK suite uses the built host APK binary and disposable package roots to exercise the actual OpenWrt image recipe.

For each downloaded RC4 sysupgrade, the following command checks the packaged LuCI JavaScript, access-control rules, Wi-Fi helpers and displayed footer. It requires Node.js and `unsquashfs`.

```bash
set -o pipefail
python3 read-luci.py /path/to/rc4-squashfs-sysupgrade.bin | node luci-regression.cjs
```

The source capsule also includes FIT, initramfs and package feed verification tools. The [release report](../../../../docs/en/rc4.md) records which checks ran on physical hardware.
