# Xiaomi BE5000 RC4 source

RC4 uses the exact upstream revisions in [sources.lock](sources.lock) and the downstream OpenWrt and LuCI commits in [local-sources.lock](local-sources.lock). The [OpenWrt patch series](patches/openwrt/) and [LuCI patch](patches/luci.patch) cover the changes between those revisions. The OpenWrt files concatenate in numerical order to the exact binary-capable `openwrt.patch` in the release capsule. Git can apply each project's patch to its pinned upstream checkout.

[config.seed](config.seed) selects the plain and full images, the per-device root filesystems, and the target APK set. The [build environment](build-provenance.txt), [source timestamp](source-date-epoch), [vendor archive checksums](downloads/SHA256SUMS), and [APK signing public key](public-key.pem) are recorded alongside it.

Download `be5000-rc4-source.tar.gz` from the [RC4 release](https://github.com/akzedevops/xiaomi-be5000-openwrt/releases/tag/be5000-openwrt-20261209-rc4). It includes both Git bundles and the four pinned vendor source archives. From the repository root, verify the capsule against this checkout and extract it to a new source directory.

```bash
bash firmware/openwrt/rc4/extract-source.sh ./be5000-rc4-source.tar.gz ./be5000-rc4-source
```

The capsule can also be used directly. Extract it with `tar -xzf be5000-rc4-source.tar.gz`, then run `sha256sum -c SHA256SUMS` from the resulting `be5000-rc4-source` directory. The archive-level digest is in [source-archive.sha256](source-archive.sha256).

Rebuild as an unprivileged user on Linux with the OpenWrt build prerequisites, Clang 21 at `/usr/lib/llvm-21`, Go 1.27 at `/usr/lib/go-1.27`, Python 3, BusyBox, and `unsquashfs`. Run the commands below from the extracted source directory. Use a fresh build directory for each invocation. `DOWNLOAD_CACHE` can point to a trusted local cache, and `JOBS` controls the build parallelism.

```bash
bash test-firstboot-feed.sh firstboot-feed.sh
bash rebuild-rc4.sh "$(mktemp -d)" --prepare-only
JOBS=14 bash rebuild-rc4.sh "$(mktemp -d)"
```

`--prepare-only` imports and verifies the source revisions and generates the OpenWrt `.config`. The full build produces both profiles under `openwrt/bin/targets/airoha/an7563/` inside the build directory. By default OpenWrt generates a local signing key. A local build has its own APK trust, so use packages from its matching feed. The [RC4 feed](https://akzedevops.github.io/xiaomi-be5000-openwrt/rc4/) serves the packages signed for the published firmware.
