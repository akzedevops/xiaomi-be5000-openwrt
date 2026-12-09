# BE5000 RC5.1 port-order correction

Facing the rear Ethernet sockets, with the Mesh button on the right, the case labels run **1, 2, 3, 4**. The BE5000 board script supplies this order to LuCI. Ports 1 through 3 belong to the LAN bridge. Port 4 is the 2.5 GbE WAN.

| Case label | Linux device | Default role |
| --- | --- | --- |
| 1 | `lan1` | LAN |
| 2 | `lan2` | LAN |
| 3 | `lan3` | LAN |
| 4 (2.5G) | `eth1` | WAN |

RC5.1 uses the [RC5 source capsule](../rc5/README.md). The [OpenWrt source delta](rc5-to-rc5.1-openwrt.patch) applies to the pinned fork revision in the RC5 capsule's `local-sources.lock`. It includes the board metadata and the firmware revision marker for both profiles.

The [test delta](port-order-tests.patch) applies from the directory containing the RC5 capsule's `tests/` folder. Run the [RC5 artifact tests](../rc5/tests/README.md) with the updated fixture and the RC5.1 artifacts. The fixture checks the board output, RPC port ranks, fallback behavior when ranks are missing, and the order of the generated LuCI port tiles. A separate case gives the RPC a deliberately different order so it can detect a widget that ignores explicit ranks.

## Build verification

Both sysupgrades fit the 25,165,824-byte firmware slot.

| Profile | Sysupgrade bytes | Free bytes | Sysupgrade SHA-256 |
| --- | ---: | ---: | --- |
| Plain | 12,845,357 | 12,320,467 | `108bfacc3c086d978ab2a2f13c3af522d61e2c1041bae2cb4e00eaaa0b0d451b` |
| Full | 24,641,842 | 523,982 | `425222a9a5c0a1e07c9e538b3a2b23f8368883c6a2baa809da46ab504c6d909b` |

The Plain and Full sysupgrade and initramfs images each passed an offline ARM userspace test. Their installed board scripts generated the expected bridge and WAN assignments. Their RPC reported ranks 0 through 3, and their shipped LuCI widgets rendered the four sockets in photo order. The RC5 sysupgrades retained for comparison still render the previous order. Each RC5.1 sysupgrade also matched the RC5 kernel payload, device tree and profile package versions. Full subsequently booted on a BE5000 over Ethernet and preserved its current settings. In an authenticated browser the live LuCI port tiles showed the four sockets in the order listed above. Both radios started. Plain’s board scripts, RPC and port display were tested in ARM userspace emulation. Its physical boot remains untested.

## Build both profiles

The release source archive and the tagged repository both include the adjacent `rc5/` and `rc5.1/` directories under `firmware/openwrt/`. From the extracted repository root on a Linux host with the [build prerequisites](../rc5/README.md), run:

```sh
set -e
capsule=$(realpath firmware/openwrt/rc5)
work=$(mktemp -d)
export SOURCE_DATE_EPOCH=$(cat "$capsule/source-date-epoch")
export TMPDIR="$work/tmp"
export FEED_SITE='https://packages.example.org/be5000'
# Optional: export SIGNING_KEY to your own PEM private key before preparation.
bash "$capsule/rebuild-rc5.sh" "$work" --prepare-only
git -C "$work/openwrt" apply --check "$capsule/../rc5.1/rc5-to-rc5.1-openwrt.patch"
git -C "$work/openwrt" apply "$capsule/../rc5.1/rc5-to-rc5.1-openwrt.patch"
make -C "$work/openwrt" -j"${JOBS:-14}" world V=s
out="$work/openwrt/bin/targets/airoha/an7563"
for device in xiaomi_be5000 xiaomi_be5000-full; do
    name="openwrt-airoha-an7563-$device"
    python3 "$capsule/manifest-from-image.py" "$out/$name-squashfs-sysupgrade.bin" > "$out/$name.manifest"
done
```

Set `FEED_SITE` to the public base URL for your own build. When `SIGNING_KEY` is omitted OpenWrt generates its own key. Package signatures and image hashes will differ from the project release. [Stage the matching feed](../rc5/BUILD-YOUR-FEED.md)
