# Xiaomi BE5000 OpenWrt RC4

RC4 rebases the existing BE5000 port onto updated OpenWrt and LuCI snapshots and publishes a signed package feed for its new kernel ABI. The Full image booted on a Xiaomi BE5000 after a wired upgrade from RC2 Full with settings preserved. The Plain image and both RAM-boot images passed offline verification. A physical power-cycle boot of RC4 remains open. [RC4 downloads](https://github.com/akzedevops/xiaomi-be5000-openwrt/releases/tag/be5000-openwrt-20261209-rc4)

## Choose an image

Both profiles target `xiaomi,be5000` on `airoha/an7563` and use the same Linux 6.18.66 kernel payload in their sysupgrade images. Both include Wi-Fi, native AN7552 NPU support, HTTPS LuCI, `ip-full` for the WAN shaper, `pciutils` and `kmod-netconsole`. Plain is the smaller image for normal routing and Wi-Fi. Full adds AmneziaWG, Amnezia Xray, zapret, DNS over HTTPS, policy-based routing, dnsmasq-full and the Argon LuCI theme. Choose Full if your existing configuration depends on those packages. Check the relevant manifest before switching profiles.

| Profile | Installed packages | Sysupgrade size | Free in the 25,165,824-byte firmware slot | Initramfs size |
| --- | ---: | ---: | ---: | ---: |
| Plain | 208 | 12,845,355 B | 12,320,469 B | 12,351,180 B |
| Full | 279 | 24,641,840 B | 523,984 B | 23,562,604 B |

The `*-squashfs-sysupgrade.bin` files are for an existing compatible BE5000 OpenWrt layout with the 24 MiB firmware partition. The `*-initramfs-kernel.bin` files are FIT images for RAM boot with a compatible loader. A router still running Xiaomi firmware needs the board-specific installation procedure, including the flash layout and calibration steps. [Board installation guide](install-ssh.md) · [UART and RAM-boot recovery](recovery-uart.md)

| Artifact | SHA-256 |
| --- | --- |
| `openwrt-airoha-an7563-xiaomi_be5000-squashfs-sysupgrade.bin` | `54fc8e6dedeeeb1f1be9777f4f3f4b5016fe13ae2118de65602f443960f0212d` |
| `openwrt-airoha-an7563-xiaomi_be5000-full-squashfs-sysupgrade.bin` | `bfa8e2e52b921809ddb46d466b1143157ad7afc6ae4f0499af404352211c4bb8` |
| `openwrt-airoha-an7563-xiaomi_be5000-initramfs-kernel.bin` | `1ce3ed2250156c04003dda0e70e3a59c837d79a1b40a723c02ac720878cc4f08` |
| `openwrt-airoha-an7563-xiaomi_be5000-full-initramfs-kernel.bin` | `ed06adcc2cfe850864264a1d8ca62abab88b94cfc1c042a5bb00662151988167` |

## What changed since RC3

- **OpenWrt rebase.** OpenWrt moves from `bab613b51d` to `215d0527ca`. Three upstream commits replace RC3's equivalent local APK image-build fixes. The image recipe applies `--no-scripts` to add and delete transactions, filters deletion requests to exact installed package names, and stops the build when package removal fails. [OpenWrt pin](https://github.com/openwrt/openwrt/commit/215d0527ca4076c28a6642446c477515684932df) · [APK script handling](https://github.com/openwrt/openwrt/commit/e6229daf97e7ffd9e24ffb4a0a8cb8c961cc0ab7) · [Package-name filtering](https://github.com/openwrt/openwrt/commit/8ed7fb7166f6bcd16723bedbda8e8430148667a7) · [Error propagation](https://github.com/openwrt/openwrt/commit/b3514a451f64d230196cb691e0ec7c15b7364e04)
- **LuCI rebase.** LuCI moves to `252274ee`. The upstream Wi-Fi client security display replaces its RC3 backport. Both the wireless page and status overview use the common station helper, which can match an MLO link address. The local footer fix and first-configured-radio lookup remain. A deeper LuCI checkout gives packages versions based on their individual last changes, so APK sorts 31 Plain and 45 Full LuCI package versions below their RC3 labels. Both profiles retain all their RC3 package names. Upgrade with the complete image and matching feed. [LuCI pin](https://github.com/openwrt/luci/commit/252274ee7a8ea25750749c0f3511699a24899e60) · [Wi-Fi client security display](https://github.com/openwrt/luci/commit/5bdef07973eb9b1698c0be5166b69fc8bba5b989)
- **New package ABI.** Both profiles move from RC3's `6.18.66~08057b7dc59d005c1a6888c88ecbdc3c-r1` to `6.18.66~8ff753b8b00afee23b121556213feb50-r1`. The feed adds `kmod-tpm-tis` and `kmod-tpm-tis-spi` as optional packages. The published RC4 index contains 1,444 signed APKs, including all 1,235 selected kmods. First boot derives the feed path from the installed kernel package, replaces recognized older target feeds and keeps the unrelated OpenWrt architecture feeds. [Signed RC4 index](https://akzedevops.github.io/xiaomi-be5000-openwrt/rc4/kmods/6.18.66-1-8ff753b8b00afee23b121556213feb50/packages.adb) · [Package inventory](https://akzedevops.github.io/xiaomi-be5000-openwrt/rc4/kmods/6.18.66-1-8ff753b8b00afee23b121556213feb50/inventory.json)

### BE5000 driver changes carried forward

RC4 keeps the mt76 source at `e64dbfa6`, downstream package release 7, and the AN7563 native NPU build configuration. All 17 active downstream mt76 patches from RC3 remain byte for byte. [Pinned mt76 source](https://github.com/openwrt/mt76/tree/e64dbfa64ab35b700e0ebe27f94bcf8392fa0d97) · [Iscle BE5000 patch series](https://github.com/iscle/openwrt/tree/30b833ae5b8a6ba94149268c47a8493308a0ee04/package/kernel/mt76/patches) · [BE5000 technical notes](technical.md)

| Inherited patches | Behavior |
| --- | --- |
| `953`, `954`, `959` | Protect TX link reads with RCU, skip receive reordering offload (RRO) startup when disabled, and validate cross-band RX link lookup. |
| `990`, `991`, `994` | Integrate the native AN7552 NPU, discard continuation buffers from a dropped MPDU, and retain the `npu_enable` module option. |
| `992`, `993`, `999-zz` | Order radio reset and PCI bus mastering so terminal shutdown can drain native NPU DMA ownership before radio reset. |
| `995`, `996`, `999-zzzzz` | Program native TX, TXFREE and RRO rings before restarting radio DMA, notify the NPU when a reset discards radio completions, and escalate a failed native ring restart to full-radio recovery with TX parked. |
| `997`, `998`, `999` | Keep the hardware-RRO RX path in monitor mode, configure station VoW after authorization, and keep MLO replay checks on the host. |
| `999-zzz`, `999-zzzz` | Release PCI IRQs and deferred work before freeing DMA state, and unwind partially initialized DMA resources on probe failure. |

The [patch-by-patch mt76 comparison](rc4-mt76.md) gives each patch's provenance, the upstream equivalent where one exists, and the reason the downstream hunk remains.

### Board fixes inherited from earlier fork builds

| Subsystem | Behavior shipped in RC4 |
| --- | --- |
| Ethernet and native packet offload | The Airoha Ethernet driver accounts for TX completions and coordinates queue teardown with the native NPU. PCI shutdown drains outstanding ownership before radio reset. |
| Pinctrl and GPIO | The AN7563 pin controller uses the upstream driver implementation with the board-specific I²C, LED and Wi-Fi enable wiring. The stack carries bias readback and per-SoC GPIO interrupt limits. |
| Flash and writable overlay | A failed attach during normal boot no longer authorizes formatting the settings volume. Sysupgrade propagates backup and restore errors. The Linux NAND remapping code stages replacements and validates transfers before publishing the new mapping. The corresponding U-Boot changes are in the source package. Flashing RC4 sysupgrade leaves the installed bootloader in place. |
| Boot environment | The initializer defers during RAM boot, checks partition geometry and reads the whole environment before seeding a blank partition. A failed or short operation is an error. |
| CPU and watchdog | The cpufreq fix preserves the 500 MHz reboot handoff while serializing divider transitions. The watchdog handles registration failure and reprobe, and distinguishes a restart from halt or power-off. |
| Administration | The fork keeps the LuCI footer fix, first-boot SSH access controls and full-profile VPN packages. A clean installation supports setting the initial administrator password over wired LuCI. |

RC3 added the two profiles and their broad matching module feed to that board support. RC4 takes the newer upstream bases, drops duplicated changes, gives the new kernel ABI a separate feed, and verifies the Full profile on hardware. The [source capsule and pinned inputs](../../firmware/openwrt/rc4/) cover the cumulative port.

Other inherited board fixes guard the QDMA switch when WAN is down, retain the decoder for recognized NVMEM MAC cells, select the PCIe interrupt controller and retrain populated AN7563 root ports, and propagate thermal register errors. Device-tree binding corrections cover SCU/PBUS, watchdog, the fourth Ethernet register block and the AN7563 thermal block.

A subsequent comparison against Pabragin’s December 5 images found two older features missing throughout RC1–RC4. The Full AWG module lacks the optional IPv4 `tx_batch` parameter. Both profiles export the board’s physical port order but LuCI sorts ports by device name. The ordinary AWG tunnel and Ethernet forwarding are separate from these features. See the [RC5 candidate notes](rc5.md).

## Validation

### On a physical BE5000

- The Full sysupgrade booted from RC2 Full over gigabit Ethernet with settings preserved. Keyed SSH returned and the UBI overlay mounted read-write. All 53 persistent files in the migration archive matched their pre-upgrade hashes. The one-time service-state script ran and all five previously disabled services stayed disabled. LAN, WAN and the configured AmneziaWG interface came up. Both NPU core heartbeats advanced.
- The 2.4 GHz AP came up on channel 1 with an associated client. The 5 GHz AP came up on channel 36 at 160 MHz after its DFS channel-availability check. The 5 GHz captures showed zero associated stations, so they establish AP readiness only. A source-based route lookup selected AmneziaWG for a configured handset reservation. The captures established the route selection only and saw no matching client association or traffic.
- The router fetched the signed public RC4 index and installed `kmod-dummy` through a temporary router-only AmneziaWG route. The test verified the installed module file, removed the package and restored the original package set, APK world file and routing rules. On that connection the ordinary WAN timed out on TCP connections to all four GitHub Pages IPv4 endpoints despite reaching `openwrt.org`. Feed reachability on another network may differ.
- The RC4 Full upgrade reboot is verified. A physical RC4 power cycle, a hardware boot of Plain or either initramfs, and an actual native L1 ring-restart failure on hardware remain open. The earlier RC2 Full release passed a physical power cycle. [RC2 release and hardware results](https://github.com/akzedevops/xiaomi-be5000-openwrt/releases/tag/be5000-openwrt-20261209-rc2)

### Build and offline checks

- Both sysupgrade images passed FIT kernel and device-tree integrity checks, size checks and package-manifest comparison. Each initramfs contains the same kernel package version and package set as the corresponding sysupgrade profile.
- The normal build's prepared driver tree matched the independently replayed source tree. Tests passed 10 L1 recovery cases, 372 partial DMA cases, 26 PCI IRQ cases, eight Ethernet/NPU cases, 12 MLO lookup checks and the RX-fragment regression. Negative controls detected early radio DMA and a missing restart-error abort. ARM syntax checks passed with native NPU support enabled and disabled. These tests exercised the source paths off-router.
- The APK image-build tests covered empty removal, absent or partial package names, exact removal plus addition, and propagation of a failed removal. LuCI fixtures exercised the client security views, hostapd failure handling, MLO link matching and local radio mapping in the extracted images. The live LuCI client-security display remains to be checked with an associated client.
- Both extracted profiles verified the signed feed, installed an absent module over HTTPS and rejected staged tests with an untrusted index or the wrong kernel ABI. The first-boot script passed fresh-root and RC3 feed migration tests, including repeat runs. The Plain package test also installed eight optional add-ons and their dependencies with service scripts disabled. [RC4 source and build inputs](../../firmware/openwrt/rc4/) · [Regression fixtures](../../firmware/openwrt/rc4/tests/)

The source archive records the exact OpenWrt and feed revisions, local changes, build configuration, vendor source checksums and rebuild steps. A fresh capsule import reproduced the six source checkouts and build configuration. The original RC4 build completed a clean OpenWrt world build. An independent build with a newly generated signing key needs its own matching feed and trust key. [RC4 build instructions](../../firmware/openwrt/rc4/)

## Upgrade over Ethernet

The published firmware files have the same hashes as the verified build. APK origin fields and some compiled tools retain build-directory names. Each profile uses distribution defaults for router access and wireless configuration.

1. Confirm you are on a compatible Xiaomi BE5000 OpenWrt layout. Use a computer connected to a gigabit LAN port. Save a settings backup to the computer, including any separately managed keys or configuration files and the list of packages you added. Keep the matching prior image and its checksum available offline.
2. Download the selected RC4 sysupgrade and `SHA256SUMS` from the release. On Linux, `sha256sum -c SHA256SUMS --ignore-missing` checks the downloaded images. On Windows, use `Get-FileHash -Algorithm SHA256` and compare the result with the matching entry.
3. Use **System → Backup / Flash Firmware** in LuCI and upload the selected sysupgrade. Keep settings for a compatible same-profile upgrade such as RC2 Full to RC4 Full. When switching profiles, check package dependencies before restoring settings. Stop if the firmware compatibility check fails. Leave power and Ethernet connected through the reboot.
4. Reconnect over Ethernet and check `ubus call system board` for revision `r39061-215d0527ca-dma-l1-audit-rc4-mt76-e64dbfa6` and `apk list --installed kernel` for `6.18.66~8ff753b8b00afee23b121556213feb50-r1`. Verify LAN, WAN, the writable overlay, Wi-Fi and any configured VPN or routing policies. Give a DFS channel time to complete its channel-availability check. If you start with fresh settings, use LuCI on the wired LAN to set the administrator password. Normal Dropbear startup requires a configured password or authorized key. [Firmware downloads](https://github.com/akzedevops/xiaomi-be5000-openwrt/releases/tag/be5000-openwrt-20261209-rc4)

Run `apk update` after boot to check access to the RC4 feed. Reinstall any extra kmods from the signed RC4 feed with the exact kernel ABI shown above. If the public feed is unreachable from the router, the `be5000-rc4-feed.zip` archive contains the staged `rc4/` site for local hosting. Keep the directory layout and use the relative `rc4/kmods/6.18.66-1-8ff753b8b00afee23b121556213feb50/packages.adb` path under the LAN server's base URL. Keep signature verification enabled with the key already trusted by the RC4 image. [RC4 feed branch](https://github.com/akzedevops/xiaomi-be5000-openwrt/tree/be5000-feeds/rc4)

## Roll back or recover

- **OpenWrt still boots.** Save any RC4 changes, then use Ethernet and the verified RC2 Full sysupgrade for the prior published release. Clear the **Keep settings** option for the rollback and restore the backup made on RC2 after it boots. RC2 uses kernel APK `6.18.66~c560dd87afde9a5896ea222d65519b6b-r1` and its own signed module bundle. [RC2 image, checksums and module bundle](https://github.com/akzedevops/xiaomi-be5000-openwrt/releases/tag/be5000-openwrt-20261209-rc2)
- **OpenWrt is unreachable.** On the compatible bootloader, hold Reset during power-on to enter U-Boot web failsafe. Connect by Ethernet to a gigabit LAN port, set the computer's static IPv4 address as described in the board guide and upload the verified BE5000 sysupgrade image. **A firmware upload through U-Boot web failsafe overwrites the firmware partition and erases the writable settings overlay.** Restore from an offline backup after a successful boot. For a bootloader without working web recovery, use the board's UART recovery instructions. [Ethernet web failsafe steps](install-ssh.md#step-5-firmware-via-web-failsafe) · [UART recovery](recovery-uart.md)
