# Build and host your own BE5000 APK feed

The RC5 plain and full images use a shared package repository. First boot derives the path from the installed kernel APK and configures `<site>/kmods/<version>-<release>-<vermagic>/packages.adb`. The default build site is `https://akzedevops.github.io/xiaomi-be5000-openwrt/rc5`.

Build with an HTTPS URL you control to use your own repository and signing trust. Include the path under which you will host the staged site, for example `https://packages.example.org/be5000/rc5`. A local HTTP URL also works for a LAN-only host. `FEED_SITE` is a build input and must be set before building the images. Both profiles will use the same configured site and verify APKs with the public key embedded in their root filesystems.

## Build with a signing key

Run these commands from the extracted RC5 source capsule as an unprivileged Linux user, with the same build prerequisites as the capsule README. Create the signing key once if you plan to retain the same trust across compatible builds. Keep the private key under your account with mode `0600` and back it up securely.

```bash
set -euo pipefail
key_dir="$HOME/.config/be5000-signing"
install -d -m 0700 "$key_dir"
key="$key_dir/local-rc5.pem"
if [ ! -e "$key" ]; then
    (umask 077; openssl ecparam -name prime256v1 -genkey -noout -out "$key")
fi

build=$(mktemp -d)
FEED_SITE=https://packages.example.org/be5000/rc5 SIGNING_KEY="$key" \
    bash rebuild-rc5.sh "$build"
```

If `SIGNING_KEY` is omitted, OpenWrt generates a fresh key pair in the build tree. Save `openwrt/private-key.pem` securely if you plan to regenerate the signed index or rebuild with the same trust. The matching public key is installed as `/etc/apk/keys/public-key.pem`. Only the matching private key can sign packages and indexes for the resulting images. Keep it out of the served directory, archives, and source control.

## Stage and verify

Stage from the finished OpenWrt directory. In addition to the build prerequisites, install Bubblewrap, a static BusyBox at `/usr/bin/busybox`, and a static QEMU ARM userspace executable. Replace `/path/to/qemu-arm-static` with the executable supplied by your distribution or local toolchain.

```bash
stage=$(mktemp -d)
bash stage-build-feed.sh "$build/openwrt" "$stage/rc5" /path/to/qemu-arm-static \
    | tee "$stage/stage-verification.log"
cat "$stage/rc5/feed-site.txt"
```

The staging command uses the URL recorded by the build and signs the package index with that build's key. It validates package signatures and ABIs against both images and runs each image's ARM APK client against the staged content over loopback HTTP. It installs and removes an optional module in each extracted root, checks that an untrusted index and mismatched ABI are rejected, and installs the full-profile add-ons in the plain root. The site tree contains the signed index, selected APKs, inventory and checksums. The verification log is beside the site tree.

Upload the contents of `$stage/rc5` to the directory backing your chosen site URL. Serve the `.apk` and `packages.adb` files unchanged. Once online, rerun the staging command with `--verify-public` appended to confirm that the configured HTTPS URL serves the staged bytes and both image clients can use it. Give each kernel ABI its own retained directory so existing images can still install matching packages.
