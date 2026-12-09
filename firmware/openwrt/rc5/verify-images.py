#!/usr/bin/env python3
"""Verify Xiaomi BE5000 sysupgrade and initramfs images and compare package manifests."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import zlib


def fdt_properties(blob):
    magic, total, offset, strings = struct.unpack_from(">4I", blob)
    if magic != 0xD00DFEED or total > len(blob):
        raise ValueError("Invalid FDT header")
    nodes = []
    properties = {}
    while offset < strings:
        token, = struct.unpack_from(">I", blob, offset)
        offset += 4
        if token == 1:
            end = blob.index(0, offset)
            nodes.append(blob[offset:end].decode("ascii"))
            offset = (end + 4) & ~3
        elif token == 2:
            nodes.pop()
        elif token == 3:
            size, name_offset = struct.unpack_from(">2I", blob, offset)
            offset += 8
            name_start = strings + name_offset
            name = blob[name_start:blob.index(0, name_start)].decode("ascii")
            properties[("/".join(nodes), name)] = blob[offset:offset + size]
            offset = (offset + size + 3) & ~3
        elif token == 9:
            return properties, total
        elif token != 4:
            raise ValueError(f"Unexpected FDT token {token}")
    raise ValueError("FDT has no end token")


def verify_fit(path, blob):
    properties, size = fdt_properties(blob)
    payloads = {}
    for node in ("/images/kernel-1", "/images/fdt-1"):
        payload = properties[node, "data"]
        checks = {
            b"crc32": struct.pack(">I", zlib.crc32(payload)),
            b"sha1": hashlib.sha1(payload).digest(),
        }
        validated = set()
        for (child, property_name), value in properties.items():
            if not child.startswith(node + "/hash") or property_name != "algo":
                continue
            algorithm = value.rstrip(b"\0")
            assert properties[child, "value"] == checks[algorithm], f"{path}: bad {algorithm!r}"
            validated.add(algorithm)
        assert validated == checks.keys(), f"{path}: missing FIT hashes"
        print(f"{path.name} {node.rsplit('/', 1)[1]} crc32, sha1 verified")
        payloads[node.rsplit("/", 1)[1]] = payload
    dtb, _ = fdt_properties(payloads["fdt-1"])
    assert b"xiaomi,be5000" in dtb["", "compatible"].split(b"\0"), f"{path}: wrong board DTB"
    return size, payloads


def read_manifest(path):
    return dict(line.split(" - ", 1) for line in path.read_text().splitlines())


def initramfs_manifest(facts):
    packages = {}
    for record in facts[b"lib/apk/db/installed"].split(b"\n\n"):
        if not record.strip():
            continue
        name = re.search(br"^P:(.+)$", record, re.MULTILINE)
        version = re.search(br"^V:(.+)$", record, re.MULTILINE)
        assert name and version and name[1].decode() not in packages, "Invalid initramfs APK record"
        packages[name[1].decode()] = version[1].decode()
    return packages


def verify_sysupgrade(image, blob, manifest, revision, slot, fit_size, fwtool, feed_script, public_key):
    assert len(blob) <= slot, f"{image.name}: image exceeds the sysupgrade slot"
    offset = next(i for i in range(0, len(blob) - 96, 128 * 1024)
                  if blob[i:i + 4] == b"hsqs" and struct.unpack_from("<H", blob, i + 28)[0] == 4)
    assert fit_size <= offset, "FIT and SquashFS overlap"
    with tempfile.TemporaryDirectory() as temporary:
        metadata = Path(temporary) / "metadata.json"
        subprocess.run([fwtool, "-i", metadata, image], check=True)
        metadata = json.loads(metadata.read_text())
    assert "xiaomi,be5000" in metadata["supported_devices"], "Unexpected sysupgrade supported_devices"
    assert metadata["version"]["revision"] == revision, "Incorrect sysupgrade revision"
    assert metadata["version"]["target"] == "airoha/an7563", "Incorrect sysupgrade target"

    def read_file(path):
        return subprocess.check_output(["unsquashfs", "-cat", "-o", str(offset), image, path])

    assert feed_script.read_bytes() == read_file("etc/uci-defaults/10_xiaomi-be5000-kmod-feed")
    assert public_key.read_bytes() == read_file("etc/apk/keys/public-key.pem")
    assert revision.encode() in read_file("etc/openwrt_release")
    assert b"dropbear -Y" in read_file("lib/preinit/99_10_failsafe_dropbear")
    assert b"wifiRadioOf" in read_file("www/luci-static/resources/network.js")
    assert b"getAssocListWithSecurity" in read_file("www/luci-static/resources/network.js")
    assert {"ip-full", "kmod-mt7996e", "kmod-netconsole", "pciutils"}.issubset(manifest)
    print(f"{image.name}: {len(blob)} bytes, {slot - len(blob)} bytes below slot limit")
    print(f"  FIT sha256={hashlib.sha256(blob[:fit_size]).hexdigest()}, SquashFS offset={offset}")


def verify_release(args):
    initramfs_path = Path(__file__).with_name("verify-initramfs.py")
    spec = importlib.util.spec_from_file_location("verify_initramfs", initramfs_path)
    initramfs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(initramfs)
    sysupgrade_kernels = []
    for profile, suffix in (("plain", ""), ("full", "-full")):
        base = f"openwrt-airoha-an7563-xiaomi_be5000{suffix}"
        manifest_path = args.artifacts / f"{base}.manifest"
        old_manifest = read_manifest(args.baseline / manifest_path.name)
        manifest = read_manifest(manifest_path)
        added = sorted(manifest.keys() - old_manifest.keys())
        removed = sorted(old_manifest.keys() - manifest.keys())
        assert not added and not removed, f"{profile}: unexpected package changes: +{added}, -{removed}"
        assert manifest["kernel"] == args.kernel, f"{profile}: unexpected kernel ABI"
        changes = sorted(name for name in manifest if manifest[name] != old_manifest[name])
        print(f"{profile}: {len(manifest)} packages, {len(changes)} version changes from baseline")
        for name in changes:
            print(f"  {name}: {old_manifest[name]} -> {manifest[name]}")

        sysupgrade = args.artifacts / f"{base}-squashfs-sysupgrade.bin"
        sysupgrade_blob = sysupgrade.read_bytes()
        fit_size, payloads = verify_fit(sysupgrade, sysupgrade_blob)
        sysupgrade_kernels.append(payloads["kernel-1"])
        verify_sysupgrade(sysupgrade, sysupgrade_blob, manifest, args.revision,
                          args.slot, fit_size, args.fwtool, args.feed_script, args.public_key)

        ram = args.artifacts / f"{base}-initramfs-kernel.bin"
        blob = ram.read_bytes()
        _, ram_payloads = verify_fit(ram, blob)
        assert ram_payloads["fdt-1"] == payloads["fdt-1"], f"{profile}: different board DTBs"
        facts = initramfs.initramfs_facts(initramfs.fit_kernel(blob))
        assert args.revision.encode() in facts[b"etc/openwrt_release"], f"{profile}: bad initramfs revision"
        assert initramfs_manifest(facts) == manifest, f"{profile}: initramfs and sysupgrade packages differ"
        assert b"usr/bin/awg" in facts if profile == "full" else b"usr/bin/awg" not in facts
        print(f"{ram.name}: {len(blob)} bytes, sha256={hashlib.sha256(blob).hexdigest()}")
        print(f"  Installed packages and kernel match {profile} sysupgrade")
    assert sysupgrade_kernels[0] == sysupgrade_kernels[1], "Sysupgrade profiles use different kernels"
    print(f"Shared sysupgrade FIT kernel payload sha256={hashlib.sha256(sysupgrade_kernels[0]).hexdigest()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ["artifacts", "baseline", "feed-script", "public-key", "fwtool"]:
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--kernel", required=True)
    parser.add_argument("--slot", default=24576 * 1024, type=int)
    verify_release(parser.parse_args())


if __name__ == "__main__":
    main()
