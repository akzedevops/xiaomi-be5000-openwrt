#!/usr/bin/env python3
"""Set the BE5000 APK feed URL and optional signing key before OpenWrt builds."""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit


DEFAULT_SITE = "https://akzedevops.github.io/xiaomi-be5000-openwrt/rc5"
FIRSTBOOT = Path("target/linux/airoha/an7563/base-files/etc/uci-defaults/10_xiaomi-be5000-kmod-feed")


def feed_site(value):
    try:
        parts = urlsplit(value)
        valid_port = parts.port is None or 1 <= parts.port <= 65535
    except ValueError:
        valid_port = False
    if (not valid_port or not re.fullmatch(
            r"https?://(?:[A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\])(?::[0-9]+)?(?:/[A-Za-z0-9._~/-]*)?", value)
            or not parts.hostname or any(segment in {".", ".."} for segment in parts.path.split("/"))):
        raise argparse.ArgumentTypeError("use an HTTP(S) feed URL without credentials, query, or fragment")
    return value.rstrip("/")


def install_signing_key(source, tree):
    private = tree / "private-key.pem"
    public = tree / "public-key.pem"
    # Derive the public key before replacing anything in the OpenWrt tree.
    with TemporaryDirectory(prefix=".feed-key-", dir=tree) as work:
        staged = Path(work) / private.name
        shutil.copyfile(source, staged)
        staged.chmod(0o600)
        data = subprocess.run(
            ["openssl", "ec", "-in", staged, "-passin", "pass:", "-pubout"],
            check=True, stdout=subprocess.PIPE,
        ).stdout
        staged_public = Path(work) / public.name
        staged_public.write_bytes(data)
        staged_public.chmod(0o644)
        staged.replace(private)
        staged_public.replace(public)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--openwrt", type=Path, required=True, help="prepared OpenWrt source directory")
    parser.add_argument("--site", type=feed_site, default=os.environ.get("FEED_SITE") or DEFAULT_SITE)
    parser.add_argument("--signing-key", type=Path, default=os.environ.get("SIGNING_KEY") or None)
    args = parser.parse_args()
    firstboot = args.openwrt / FIRSTBOOT
    if not firstboot.is_file():
        parser.error(f"missing BE5000 first-boot script in {args.openwrt}")

    template = Path(__file__).with_name("firstboot-feed.sh").read_text()
    original = f"repository={DEFAULT_SITE}/kmods\n"
    if template.count(original) != 1:
        parser.error("firstboot-feed.sh disagrees with the default feed site")
    if args.signing_key:
        install_signing_key(args.signing_key, args.openwrt)
    firstboot.write_text(template.replace(original, f"repository={args.site}/kmods\n"), newline="\n")
    (args.openwrt / "be5000-feed-site").write_text(args.site + "\n", newline="\n")
    print(f"BE5000 APK feed site {args.site}")


if __name__ == "__main__":
    main()
