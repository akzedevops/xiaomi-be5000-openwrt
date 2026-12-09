# Xiaomi BE5000 OpenWrt RC5.1

RC5.1 corrects the Ethernet port display in LuCI. Facing the rear sockets with the Mesh button on the right, ports 1, 2 and 3 are the gigabit LAN interfaces `lan1`, `lan2` and `lan3`. The rightmost socket, port 4, is the 2.5 GbE WAN interface `eth1`. The correction changes the display order. Existing bridge and WAN assignments remain in effect. [Firmware downloads](https://github.com/akzedevops/xiaomi-be5000-openwrt/releases/tag/be5000-openwrt-20261209-rc5.1)

## Choose an image

| Profile | Packages | Sysupgrade bytes | Free in 25,165,824-byte slot | Initramfs bytes |
| --- | ---: | ---: | ---: | ---: |
| Plain | 208 | 12,845,357 | 12,320,467 | 12,349,288 |
| Full | 279 | 24,641,842 | 523,982 | 23,559,772 |

Plain includes Wi-Fi, NPU support and LuCI. Full adds the VPN packages and Argon theme documented in the [profile comparison](../../README.md#two-images). Use the corresponding `*-squashfs-sysupgrade.bin` for upgrades from a compatible OpenWrt layout. The `*-initramfs-kernel.bin` files are for RAM boot with a compatible loader. The release includes both package manifests.

## Verification

Full passed `sysupgrade -T` on a BE5000, then booted after a wired upgrade from RC5 Full. All 47 persistent files matched the pre-upgrade backup. The one-time restore script was consumed and the five services it disabled were verified. A browser opened the authenticated LuCI status page and displayed the four ports in case order. The 2.4 GHz AP was enabled on channel 1 and the 5 GHz AP on channel 36.

Both profiles’ sysupgrade and initramfs images passed offline tests of the installed board scripts, Ethernet RPC ranks and LuCI widget. All four images were checked against the release checksums. Plain has not been booted on physical hardware. RC5.1 retains RC5’s kernel, device tree, package versions, signing identity and feed path. This release covers the settings-preserving Full upgrade; a physical power-cycle of RC5.1 was not part of that check.

## Upgrading and rollback

1. Connect by Ethernet. Save an OpenWrt settings backup on your PC and retain the image and checksum for the version you are running. Keep separate copies of any files you manage outside the sysupgrade backup.
2. Download the sysupgrade for your profile and `SHA256SUMS`. Verify the matching entry, then run `sysupgrade -T /tmp/<image>` on the router. Stop if validation fails.
3. In **System → Backup / Flash Firmware**, keep settings when upgrading from a compatible same-profile configuration. Leave Ethernet and power connected through reboot. Reinstall any extra packages you previously added to the overlay. Before switching profiles, compare the manifests for services used in your configuration.
4. If OpenWrt still boots, connect by Ethernet and validate your retained rollback image. Flash it with clean settings, then restore the backup made on that same version. For an unbootable image, use the recovery method supported by your installed bootloader. [Ethernet recovery and loader prerequisites](rc4.md#roll-back-or-recover)

## Packages and source

Both images use Linux 6.18.66 and kernel APK `6.18.66~8ff753b8b00afee23b121556213feb50-r1`. Signed packages for optional modules are hosted in the shared RC5 feed. The shipped ARM APK client in each profile installed `kmod-dummy` version `6.18.66-r1` from the public feed in an isolated copy of its root filesystem. The tests checked the installed module and confirmed that an incorrect signing key was rejected. The release includes a ZIP of the same feed for local hosting. [Public feed install test results](https://github.com/akzedevops/xiaomi-be5000-openwrt/releases/download/be5000-openwrt-20261209-rc5.1/public-kmod-install.json) Independent builders can set their own package URL and signing key. [APK index](https://akzedevops.github.io/xiaomi-be5000-openwrt/rc5/kmods/6.18.66-1-8ff753b8b00afee23b121556213feb50/packages.adb) · [Build your own feed](../../firmware/openwrt/rc5/BUILD-YOUR-FEED.md)

The source archive contains the pinned RC5 base, vendor source archives, public verification key and RC5.1 delta. Use the portable build instructions to create both profiles with your own signing identity. [RC5.1 source archive](https://github.com/akzedevops/xiaomi-be5000-openwrt/releases/download/be5000-openwrt-20261209-rc5.1/be5000-rc5.1-source.tar.gz) · [Build and regression instructions](../../firmware/openwrt/rc5.1/README.md) · [Earlier changes since RC4](rc5.md)
