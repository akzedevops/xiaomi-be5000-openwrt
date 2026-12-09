## Xiaomi BE5000 full firmware RC2

For a Xiaomi BE5000 already running compatible OpenWrt on the 24 MiB firmware partition. The sysupgrade is 24,379,696 bytes and leaves 786,128 bytes of headroom. Linux 6.18.66, mt76 e64dbfa6-r7, and the combined LuCI, Argon, AWG, and NPU support are included.

### Changes

- Dropbear 2026.94-r5 rejects empty root SSH authentication on normal startup. Set the first password in LuCI over a trusted wired LAN. Existing administrator keys continue to work. Deliberately entered failsafe retains recovery access.
- The signed kmod ZIP contains the 64 modules shipped with this build. See the attached KMOD-FEED.md for local Ethernet hosting instructions.

### Validation and limits

The exact sysupgrade was installed over Ethernet with settings preserved. Keyed SSH returned after the upgrade reboot. The settings overlay mounted read-write, both wireless bands came up, both NPU core heartbeats advanced, and a probe sent through the configured AWG tunnel succeeded. After a physical power cycle, the board returned with a new boot ID and passed the same checks. LuCI served the corrected footer.

Before flashing, the factory-state SSH and LuCI password setup flow was exercised with the candidate userspace. A separate virtual Ethernet client obtained a DHCP lease and reached LuCI. The target APK client verified the signed kmod feed and reinstalled the netconsole package in a disposable filesystem.

### Files

Use the squashfs-sysupgrade image to upgrade compatible OpenWrt. The initramfs FIT is for RAM boot with a compatible loader. Neither file is a stock Xiaomi installer. Back up settings before upgrading and check the download against SHA256SUMS. The attached source archive contains the locked upstream revisions, build configuration, and BE5000 changes. The Git tag records the release inputs in the firmware repository.
