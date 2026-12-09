#!/usr/bin/env python3
"""Check signed AmneziaWG APK and LuCI in the four BE5000 candidate images."""

import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile

from elftools.elf.elffile import ELFFile


LUCI = runpy.run_path(str(Path(__file__).with_name("check-luci.py")))
LUCI_PATHS = [LUCI[key] for key in ("BOARD_SCRIPT", "RPC", "VIEW")]
APK_DB = "lib/apk/db/installed"
KEY = "etc/apk/keys/public-key.pem"
PREFIX = "openwrt-airoha-an7563-xiaomi_be5000"


def initramfs_files(verifier, artifact, paths):
    image = verifier["fit_kernel"](artifact.read_bytes())
    for magic in re.finditer(br"07070[12][0-9a-fA-F]{104}", image):
        contents = {}
        for name, data in verifier["cpio_records"](image, magic.start()):
            path = name.decode("utf-8", errors="replace")
            if path in paths:
                contents[path] = data
            if path == "TRAILER!!!" and APK_DB in contents:
                return contents
    raise ValueError("no initramfs with APK DB in " + str(artifact))


def installed_version(db, package):
    for entry in db.decode().split("\n\n"):
        fields = dict(line.split(":", 1) for line in entry.splitlines() if ":" in line)
        if fields.get("P") == package:
            return fields["V"]
    return None


def verify_module(data):
    elf = ELFFile(io.BytesIO(data))
    assert elf["e_machine"] == "EM_ARM" and elf["e_type"] == "ET_REL"
    modinfo = elf.get_section_by_name(".modinfo").data().split(b"\x00")
    assert b"parmtype=tx_batch:bool" in modinfo, "missing tx_batch:bool parameter"
    table = elf.get_section_by_name(".symtab")
    symbols = table.get_symbol_by_name("awg_tx_batch")
    assert symbols and len(symbols) == 1, "missing awg_tx_batch storage"
    symbol = symbols[0]
    assert symbol["st_size"] == 1
    section = elf.get_section(symbol["st_shndx"])
    assert section.data()[symbol["st_value"]] == 1, "ELF initial state is not default on"
    assert table.get_symbol_by_name("wg_socket_send_list_to_peer"), "missing batching code"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", type=Path)
    parser.add_argument("apk", type=Path, help="candidate kmod-amneziawg APK")
    parser.add_argument("apk_tool", type=Path)
    parser.add_argument("ucode", type=Path)
    parser.add_argument("initramfs_verifier", type=Path, help="capsule's verify-initramfs.py")
    parser.add_argument("--kernel-release", default="6.18.66")
    args = parser.parse_args()
    verifier = runpy.run_path(str(args.initramfs_verifier))
    module = f"lib/modules/{args.kernel_release}/amneziawg.ko"
    paths = [*LUCI_PATHS, APK_DB, KEY, module]
    modules, keys, abis, fixtures = [], [], set(), {}
    version = args.apk.stem.removeprefix("kmod-amneziawg-")
    assert version.endswith("-r2"), "expected restored packaging release r2"

    for profile in ("plain", "full"):
        stem = PREFIX + ("-full" if profile == "full" else "")
        for image_type, ext in (("sysupgrade", "-squashfs-sysupgrade.bin"),
                                ("initramfs", "-initramfs-kernel.bin")):
            image = args.images / (stem + ext)
            files = (LUCI["root_files"](image, paths) if image_type == "sysupgrade"
                     else initramfs_files(verifier, image, paths))
            label = f"{profile} {image_type}"
            print(f"Checking {label}: {image.name}", file=sys.stderr)
            fixtures[label] = LUCI["render_fixture"](files, args.ucode)
            abis.add(installed_version(files[APK_DB], "kernel"))
            actual = installed_version(files[APK_DB], "kmod-amneziawg")
            assert actual == (version if profile == "full" else None), (label, actual)
            keys.append(files[KEY])
            if profile == "full":
                verify_module(files[module])
                modules.append(files[module])
            else:
                assert module not in files, f"unexpected AWG module in {label}"

    assert len(set(keys)) == 1, "packaging key differs between images"
    assert len(abis) == 1 and None not in abis, f"different image kernel ABIs: {abis}"
    with tempfile.TemporaryDirectory(prefix="rc5-apk-") as scratch:
        scratch = Path(scratch)
        (scratch / "keys").mkdir()
        (scratch / "root").mkdir()
        command = [args.apk_tool, "--keys-dir", scratch / "keys", "extract", "--no-chown",
                   "--destination", scratch / "root", args.apk]
        untrusted = subprocess.run(command, capture_output=True, text=True)
        assert untrusted.returncode and "UNTRUSTED signature" in untrusted.stderr, untrusted
        (scratch / "keys" / "public-key.pem").write_bytes(keys[0])
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
        packaged_module = (scratch / "root" / module).read_bytes()
        metadata = subprocess.check_output([args.apk_tool, "adbdump", args.apk], text=True)
    assert f"version: {version}" in metadata
    assert f"kernel={abis.pop()}" in metadata, "APK kernel dependency differs from images"
    verify_module(packaged_module)
    assert all(installed == packaged_module for installed in modules), "APK and full images differ"
    digest = hashlib.sha256(packaged_module).hexdigest()
    print(f"PASS signed AWG {version} verified with embedded image key and rejected without it",
          file=sys.stderr)
    print("PASS identical module in full sysupgrade and initramfs, absent from both plain images. "
          f"ELF tx_batch defaults to 1. Module SHA-256 {digest}", file=sys.stderr)
    print(json.dumps(fixtures))


if __name__ == "__main__":
    main()
