# Maintaining the RC5 package feed

The December 9, 2026 audit covers all 1,444 packages in the sealed RC5 feed plus the packages installed by either sysupgrade. Together they contain 1,583 distinct package names. The [package-by-package map](rc5-package-update-map.csv) records each name, version, recipe, presence in each profile, kernel dependencies, update policy and versions in the official indexes. The package manager reads the official ARM user-space indexes for base, LuCI, packages and routing alongside the custom release index. The comparison covers those four signed indexes as served on December 9. A later snapshot can give different results.

## What to update from where

| Update route | In staged RC5 feed | Including installed images | Examples and reason |
| --- | ---: | ---: | --- |
| Use the exact RC5 kernel ABI | 1,235 | 1,235 | Every `kmod-*` APK declares `kernel=6.18.66~8ff753b8b00afee23b121556213feb50-r1`. This includes firmware packaged under a kmod name. Reapply AWG 100–102 for `kmod-amneziawg` and retain the downstream mt76 stack for the MT7992 radio. |
| Consider the official user-space APK | 96 | 190 | Examples include curl, PBR, HTTPS DNS Proxy and their ordinary LuCI interfaces. Check the proposed dependency transaction and preserve the patched packages. |
| Track official sources and rebuild in RC5 | 72 | 72 | The four retained indexes had no matching binary for these unpatched packages. Examples include `jool-tools-netfilter`, `uqmi`, `umbim` and several iptables and xtables packages. Target-specific binaries can have additional kernel dependencies. |
| Preserve the BE5000 recipe | 15 | 38 | Covers board code, patched packages and related split outputs, including Dropbear, fstools, iwinfo, bridger, board LuCI apps, `uboot-envtools`, `luci-base` and `luci-mod-status`. The latter two carry the UI and port-order fixes. |
| Track the vendor and rebuild for RC5 | 15 | 15 | Argon and its translations, Amnezia Xray and its UI, AWG tools and LuCI protocol, and zapret. Keep local recipe changes and the dependency on the matching AWG module. |
| Coordinate with the firmware | 11 | 32 | Toolchain runtimes such as `libc`, core services such as procd, and boot/storage utilities. The update route here is a maintenance decision based on impact. |
| Ship as the firmware kernel | 0 | 1 | The images supply the installed `kernel` package. |

Of the 209 staged user-space packages, 42 declare a direct dependency on at least one kmod. For example, `pbr` can follow a compatible official build while using RC5’s nftables modules. These rows are counted once by their update route in the table. The CSV also gives an example dependency chain where one can be resolved from the signed RC5 index and installed package metadata. Use APK’s solver for the actual profile and candidate version, especially where a package provides a virtual dependency.

## What the official indexes offered

All four indexes passed signature verification with the OpenWrt snapshot public key shipped in RC5. Across the two images and the sealed feed, 216 package names matched official binaries. APK version comparison found 161 equal versions, 47 older and eight newer on the official side. Among the 96 matches in the staged feed, 82 were equal and 14 were older. All eight higher official versions were LuCI packages installed in the images and absent from the staged feed. A higher package version is a candidate for testing and can reflect packaging changes.

The patched RC5 `luci-base` and `luci-mod-status` were both newer than their official counterparts on the audit date. Keep them protected when that ordering eventually reverses. Their exact APKs, the patched iwinfo libraries, `bridger` and `an7552-npu-firmware` are still in the retained RC5 build tree. They are missing from the sealed feed ZIP. Preserve those APKs for repair and rollback before enabling automatic package updates. `base-files` and `kernel` are intentionally excluded by the release staging script. [RC5 staging rules](../../firmware/openwrt/rc5/stage-feed.py)

## Upgrade test

Both extracted profiles used their ARM APK client and the signed official repository index to upgrade `luci-lib-uqr` from `26.335.43354~8a3611e` to `26.340.39259~59a6451`. Exactly one installed package changed on each profile. The other package versions and checksums matched before and after, including the protected LuCI packages, kernel and Full’s AWG module. Package scripts were disabled in the disposable roots; the test establishes repository trust and installation behavior. Router services and UI behavior were outside this test.

In an official-only simulation, explicitly requesting the official `luci-mod-status` version produced a valid **downgrade** on both profiles. APK can satisfy dependencies while replacing the port-order code. An official-only `dnsmasq-full` simulation on Plain also failed to resolve a required target module. These two checks demonstrate why an RC5 updater needs both a protected package list and the matching RC5 index. [Signed index fingerprints and transaction results](rc5-feed-audit-evidence.json)

## Using Pabragin’s approach on this fork

Pabragin polls 11 third-party source groups at 03:17 UTC daily, builds changed releases with a matching SDK, and publishes a signed index. Its December feed update included Argon 3.2.1 and steer 2.4.9. Three of those watched groups are present in the RC5 inventory: Argon, AWG and zapret. RC5 Full ships Argon 3.1.3, which makes the newer theme a concrete staging candidate. [Updater workflow](https://github.com/pabragin/xiaomi-be5000-openwrt/blob/dee092ff7fc829e45744aaeec53fe65761233740/.github/workflows/feed-update.yml) · [Published Argon and steer update](https://github.com/pabragin/xiaomi-be5000-openwrt/commit/0abda5bf2d22596cca57ae5ee05d2b9f38d4a728)

The inherited workflow selects the newest `sdk-*` release, expects a different OpenWrt base, checks out an unpatched AWG feed and writes to `gh-pages` under `kmods/`. This fork deploys its feeds from `be5000-feeds` and uses a release-specific `rc5/kmods/` path. The inherited script can publish a successful subset after another package fails and omits RC5’s inventory and SHA-256 regeneration. Enabling it as shipped would bypass the checks used for RC5. [Inherited update script](https://github.com/pabragin/xiaomi-be5000-openwrt/blob/dee092ff7fc829e45744aaeec53fe65761233740/scripts/maintainer/feed-update.sh) · [RC5 pinned sources](../../firmware/openwrt/rc5/local-sources.lock)

1. **Detect changes.** Compare signed official package indexes for ordinary user-space software. Track vendor release tags separately for the fork’s external packages.
2. **Stage selected updates.** Rebuild patched or external packages against the pinned RC5 environment. Sign newly built APKs with the RC5 release key. Give each tested build a distinct package version. A touched driver requires its own regression tests. For a kernel ABI change, build a successor firmware and matching feed in a new release path.
3. **Verify the upgrade.** Run each profile’s ARM APK client against the candidate index. Check installation, upgrade from the installed version, dependent packages, retained protected package identities and rollback. For Argon, also check Full’s active theme, LuCI rendering, settings, and translations, and installation on Plain. For AWG, repeat the two-peer batching suite.
4. **Promote one verified update set.** Keep the sealed RC5 release feed and RC4 backup, and stage a separately versioned update index. Promote it only after every required test passes. Publish matching signatures, inventory and checksums in the same deployment. For ordinary official APKs, the signed official repository already provides distribution.

The 48 files in the retained RC4 backup passed their recorded SHA-256 checks on the PC and on the build server. RC5’s default release feed remains staged locally. This audit did not start a publisher, change the public repositories or access the router.

## Daily review and first staged update

GitHub Actions now runs the read-only review daily at 03:17 UTC (09:47 Yangon). A maintainer can also select **Run workflow**. Each successful run verifies the signatures of four OpenWrt ARM indexes, checks seven vendor sources, and attaches a JSON report for 30 days. The first successful GitHub run found 46 package versions above the RC5 baseline. A second run read the previous report and correctly recorded zero changes. The server timer is disabled. [Daily workflow](https://github.com/akzedevops/xiaomi-be5000-openwrt/actions/workflows/rc5-feed-check.yml) · [Workflow setup](../../scripts/maintainer/rc5-check/README.md)

The maintainers retained two copies of the original signed APK backup. Its 99 APKs include 24 absent from the sealed feed. Both copies passed the checksum manifest. The release public key embedded in the images verified all packages.

The separate Argon staging index contains Argon `3.2.1-r20261210` and seven translations. The adjacent `source/` directory holds the build recipe and RC5-specific patch. The patch enforces whole-string validation on RC5 ucode. The build also preserves read access to stylesheets, scripts and catalogs. The source tests passed, with 108 Node and 84 Python tests.

The integration test ran the RC5 ARM APK and LuCI services in isolated roots extracted from Full and Plain. Full upgraded its installed Argon. Plain tested both an upgrade from the old theme and a fresh install from Bootstrap. Authenticated pages served the theme assets over HTTP, and the upgrade retained custom settings, branding and wallpaper. Both profiles rolled back to the signed original theme and translation packages. Plain also returned to its original Bootstrap setup and 208-package set. Hardware and browser visual testing remain separate from these HTTP and package checks.

## Signed feed verification

The [signed feed workflow](../../.github/workflows/feed-update.yml) replaces the inherited SDK updater. It runs daily at 03:47 UTC, after changes to its inputs on main and on manual dispatch. It reads the rc5/kmods directories on be5000-feeds, verifies the signed indexes with the firmware public key, rebuilds package catalogs in temporary storage and checks module kernel dependencies. GitHub Pages and jsDelivr must serve the same index and kmod-dummy bytes as the published branch.

New ABI directories are checked automatically. Add supported releases to REQUIRED in [the verifier](../../scripts/maintainer/verify-signed-feeds.py) to detect accidental removal. After publishing a feed, run Signed feed verification once Pages has deployed. If delivery differs, compare the branch and both endpoints before republishing.

The separate RC5 feed check tracks upstream versions. Build and sign package changes on the build server with the matching firmware tree. Neither scheduled check needs a private signing key or write access to the feed.
