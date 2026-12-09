# RC5 candidate for Xiaomi BE5000

RC5 restores the two features found in Pabragin’s December 5 images and missing throughout RC1–RC4. It keeps RC4’s OpenWrt base at `215d0527ca`, Linux at 6.18.66 and upstream LuCI at `252274ee`. The local LuCI and AmneziaWG feed revisions change. Both images target `xiaomi,be5000` on `airoha/an7563`. RC5 supplied the baseline for the [RC5.1 release](rc5.1.md). [RC4 release and rollback instructions](rc4.md) · [RC5 source and feed pins](../../firmware/openwrt/rc5/local-sources.lock)

| Change since RC4 | Plain | Full |
| --- | --- | --- |
| AmneziaWG IPv4 transmit batching | Available in the matching feed as `kmod-amneziawg` r2 | Built in as r2. The boolean `tx_batch` parameter defaults to on. |
| Ethernet port display | LuCI shows `eth1`, `lan3`, `lan2`, `lan1` in the order supplied by RC5 board metadata. RC5.1 corrects the reversed order | Same |
| Builder-selected package URL and signing key | Set when building the image | Same site and trust as Plain from the same build |

### Build and image fit

The clean build produced two sysupgrade images and two initramfs recovery images. Both sysupgrades fit the 25,165,824-byte firmware partition.

| Sysupgrade | Size in bytes | Free in slot | SHA-256 |
| --- | ---: | ---: | --- |
| Plain | 12,845,355 | 12,320,469 | `714f7385bd22dca1207667943d474bfedfbf9a88dce3b8cdae936c4a4ef306a5` |
| Full | 24,641,840 | 523,984 | `4b7f92bde593dd086912b74d1af07389ba7b3bc4e4b0d1909436d01cd373a4bd` |

The RC4 and RC5 sysupgrades occupy the same number of bytes after padding. Their hashes differ. The image manifests retain all 208 Plain packages and all 279 Full packages. Only `luci-base` and `luci-mod-status` changed package versions on Plain. Full also moved `kmod-amneziawg` from r1 to r2. The kernel package remains `6.18.66~8ff753b8b00afee23b121556213feb50-r1`. RC5 has a separate feed location so RC4 users retain their original packages and signatures.

The build checked kernel and device-tree integrity, and verified each initramfs against the package set in its corresponding sysupgrade. Tests ran the extracted board script, LuCI RPC and status view in all four images. The ARM AWG module in both Full images matched the signed optional APK byte for byte. Both Plain images omitted it. The two extracted ARM APK clients installed an optional module from the staged feed over loopback HTTP and rejected an untrusted index and a mismatched kernel dependency. The feed contains 1,444 signed APKs, including 1,235 kernel modules. RC5.1 uses that feed. [Regression tests](../../firmware/openwrt/rc5/tests/)

### AmneziaWG

The RC4 source contained a copy of Pabragin’s batching patch, but its active AWG feed still built r1. RC5 pins the changed feed and includes it in the reproducible source capsule. Patch 100 batches eligible encrypted messages to an IPv4 peer. Separate UDP datagrams keep their own lengths. IPv6 endpoints, individual packets and route-cache misses use the ordinary send path. Check the current setting with `cat /sys/module/amneziawg/parameters/tx_batch` when the module is loaded. [AWG source changes](../../firmware/openwrt/rc5/awg.patch)

The original patch produced 993 UDP input errors in a Linux 6.18.66 virtual two-peer test with batching enabled. The receiver read the outer UDP header length and trimmed the batched packet to the first message before software segmentation. TCP retransmissions concealed the losses from a simple file-integrity test. Patch 101 keeps the aggregate UDP length until segmentation and retains the checksum seed for the first datagram. It also sends the packets individually when one already owns a fragment list or the largest encrypted datagram needs IP fragmentation on the cached route. Patch 102 groups keepalives separately from data, so a successful keepalive cannot mark a failed data transmission as sent.

Both virtual peers received all 4,194,377 test bytes in each direction for each of six cases. Batching was toggled on and off with segmentation deferred to the peer, forced in software and with a reduced 1,100-byte outer MTU. Both peers recorded zero UDP input errors throughout. On the deferred path the capture saw 187 aggregates above the 1,500-byte link MTU with batching enabled, up to 58,248 bytes before segmentation. With batching disabled it saw none. These results cover a virtual Linux network. Physical BE5000 throughput, the NPU path and phone traffic require a hardware test. [Guest test and results](../../firmware/openwrt/rc5/tests/uml/)

### LuCI port display

RC5 used the board script’s port list, which was later found to be reversed when facing the rear sockets. RC1–RC4’s effective LuCI RPC and view ignored it. RC5 maps board port names to ranks in the RPC and displays the four jacks in order on the status page. With an older or unavailable ports RPC the view reads the order from `/etc/board.json` directly. Where there is no board rank, LuCI sorts unranked devices naturally. The display code does not reconfigure the switch, WAN, LAN or VLANs. [LuCI source changes](../../firmware/openwrt/rc5/luci.patch)

### Package feeds for users and builders

Installed drivers work offline. A release’s signed index lets APK find and verify additional packages, including modules built for that exact kernel ABI. Users of a published image use the feed configured by its maintainer. RC3 and RC4 each have their own published feed. RC5.1 uses the [RC5 feed](https://akzedevops.github.io/xiaomi-be5000-openwrt/rc5/). [RC3 feed](https://akzedevops.github.io/xiaomi-be5000-openwrt/) · [RC4 feed](https://akzedevops.github.io/xiaomi-be5000-openwrt/rc4/)

For your own distribution, set `FEED_SITE` to a base URL you control and `SIGNING_KEY` to your private build key **before building**. Both images will use that URL and trust the corresponding public key. Stage the signed index from the same build and publish the contents of the staged directory under that base. The first-boot script derives `kmods/<kernel-ABI>/packages.adb`. Keep the private key on the build host. [Builder commands and signed-feed verification](../../firmware/openwrt/rc5/BUILD-YOUR-FEED.md)

### Keeping the feed current

`apk update` refreshes the list of packages already published at each configured URL. The BE5000 first-boot script keeps the official rolling ARM user-space indexes for base, LuCI, packages and routing. It replaces the Airoha target and fork-specific entries with the matching release feed. Publishing newer software in that release feed requires a maintainer to rebuild and sign it. For an individual user-space update, check the architecture and dependencies against the release. An upstream replacement for a fork-patched package such as `luci-mod-status` can also replace the BE5000-specific behavior. Rebuild those packages with their downstream patches when moving to a newer LuCI revision. For a kernel or driver rebase, build and test a new firmware and matching module feed, then publish them under a new release path. Retaining older indexes lets an installed router fetch optional modules after the rolling snapshot has moved on.

On December 9 the upstream packages branch had 18 commits beyond RC5’s pin, including AdGuard Home 1.0.2 and Syncthing 2.2.0. OpenWrt main was five commits ahead, all for Broadcom or Realtek targets. The pinned upstream LuCI and routing revisions still matched their branch heads. These are source-tree comparisons. The router downloads compatible packages according to the indexes configured on that particular image. [OpenWrt comparison](https://github.com/openwrt/openwrt/compare/215d0527ca...3d292e894e) · [Packages comparison](https://github.com/openwrt/packages/compare/36c97e9800...07c0d45837)

The [RC5 feed maintenance audit](rc5-feed-updates.md) includes the package-by-package update map, the comparison with Pabragin’s updater and tests against the official signed indexes.
