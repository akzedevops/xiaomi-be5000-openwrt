# Xiaomi BE5000 RC5 source capsule

RC5 builds the plain and full profiles from OpenWrt `215d0527ca4076c28a6642446c477515684932df`, LuCI `252274ee7a8ea25750749c0f3511699a24899e60`, and the other feed revisions in `sources.lock`. The OpenWrt, LuCI, and AWG Git bundles carry the candidate commits over those upstream prerequisites. `local-sources.lock` records all six final source revisions, and the accompanying diffs show the changes over the upstream pins. The downloaded vendor source archives have their own checksum manifest.

Full restores AmneziaWG IPv4 transmit batching in `kmod-amneziawg` release 2. The batching fix preserves the aggregate UDP length until segmentation and uses the per-packet path for packets that already have a fragment list. The per-packet fallback tracks successful data sends separately from keepalives. Both profiles restore the LuCI Ethernet status widget's physical port order for boards that supply `port_order`. The profiles use one kernel ABI and separate root filesystems. The build selects all kmods and nonshared target packages for the matching APK feed.

Use an unprivileged Linux build user with the OpenWrt host prerequisites, Clang 21 under `/usr/lib/llvm-21`, Go 1.27 under `/usr/lib/go-1.27`, Python 3, BusyBox and `unsquashfs`. `DOWNLOAD_CACHE` can point to local downloaded OpenWrt sources. The wrapper copies the cached files into the new build directory and checks the bundled downloads. It defaults to 14 jobs.

```bash
sha256sum -c SHA256SUMS
bash test-firstboot-feed.sh firstboot-feed.sh
JOBS=14 bash rebuild-rc5.sh "$(mktemp -d)"
```

Add `--prepare-only` after the build directory to check the source revisions, patches, feed setting and generated configuration without compiling. The RC5 candidate uses the project signing key whose public half is supplied as `public-key.pem`. On an independent build, OpenWrt generates a key by default. Set `SIGNING_KEY` to the path of your own PEM private key to retain its signing identity across builds, and set `FEED_SITE` to the URL where you will serve packages signed by that build. [Build and host your feed](BUILD-YOUR-FEED.md)
