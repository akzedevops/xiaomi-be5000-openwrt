#!/usr/bin/env python3
"""Check BE5000 initramfs profile from the installed packages embedded in its FIT."""
import argparse
import hashlib
import lzma
from pathlib import Path
import re
import struct

FDT_MAGIC = 0xD00DFEED
CPIO_HEADER_SIZE = 110


def align4(offset):
    return (offset + 3) & ~3


def fit_kernel(blob):
    magic, total, offset, strings = struct.unpack_from(">4I", blob)
    if magic != FDT_MAGIC or total > len(blob):
        raise ValueError("bad FIT header")
    nodes = []
    while offset < total:
        (token,) = struct.unpack_from(">I", blob, offset)
        offset += 4
        if token == 1:
            end = blob.index(0, offset)
            nodes.append(blob[offset:end].decode("ascii"))
            offset = align4(end + 1)
        elif token == 2:
            nodes.pop()
        elif token == 3:
            size, name_offset = struct.unpack_from(">II", blob, offset)
            offset += 8
            name_start = strings + name_offset
            name = blob[name_start:blob.index(0, name_start)]
            if name == b"data" and nodes[1:2] == ["images"] and nodes[-1].startswith("kernel"):
                return lzma.decompress(blob[offset:offset + size], format=lzma.FORMAT_ALONE)
            offset = align4(offset + size)
        elif token == 9:
            break
        elif token != 4:
            raise ValueError(f"bad FIT structure token {token}")
    raise ValueError("FIT has no embedded kernel data")


def cpio_records(image, offset):
    alignment_base = offset
    while offset < len(image):
        header = image[offset:offset + CPIO_HEADER_SIZE]
        if len(header) != CPIO_HEADER_SIZE or header[:6] not in (b"070701", b"070702"):
            return
        try:
            size = int(header[54:62], 16)
            name_size = int(header[94:102], 16)
        except ValueError:
            return
        start = offset + CPIO_HEADER_SIZE
        end = start + name_size
        if not 1 < name_size <= 4096 or image[end - 1:end] != b"\x00":
            return
        name = image[start:end - 1].removeprefix(b"./")
        data_start = alignment_base + align4(end - alignment_base)
        data_end = data_start + size
        if data_end > len(image):
            return
        yield name, image[data_start:data_end]
        if name == b"TRAILER!!!":
            return
        offset = alignment_base + align4(data_end - alignment_base)


def initramfs_facts(image):
    required = {b"etc/openwrt_release", b"lib/apk/db/installed"}
    for magic in re.finditer(br"07070[12][0-9a-fA-F]{104}", image):
        facts = {}
        for name, value in cpio_records(image, magic.start()):
            if name in required or name == b"usr/bin/awg":
                facts[name] = value
            if name == b"TRAILER!!!" and required.issubset(facts):
                return facts
    raise ValueError("kernel does not contain an uncompressed initramfs with an APK database")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("profile", choices=["plain", "full"])
    parser.add_argument("revision")
    parser.add_argument("kernel_version")
    args = parser.parse_args()

    blob = args.image.read_bytes()
    facts = initramfs_facts(fit_kernel(blob))
    assert args.revision.encode() in facts[b"etc/openwrt_release"], "revision mismatch"
    packages = {}
    for entry in facts[b"lib/apk/db/installed"].split(b"\n\n"):
        package = re.search(br"^P:(.+)$", entry, re.MULTILINE)
        version = re.search(br"^V:(.+)$", entry, re.MULTILINE)
        if package and version:
            packages[package[1]] = version[1]
    assert packages[b"kernel"] == args.kernel_version.encode(), "kernel package ABI mismatch"
    full_only = {b"kmod-amneziawg", b"amneziawg-tools", b"amnezia-xray-core",
                 b"zapret", b"https-dns-proxy", b"pbr", b"dnsmasq-full"}
    if args.profile == "full":
        assert full_only.issubset(packages), "VPN packages missing from full initramfs"
        assert b"dnsmasq" not in packages, "full initramfs has plain dnsmasq"
        assert facts[b"usr/bin/awg"].startswith(b"\x7fELF"), "AWG client missing from full initramfs"
    else:
        assert not full_only.intersection(packages), "VPN packages in plain initramfs"
        assert b"dnsmasq" in packages, "plain initramfs missing dnsmasq"
        assert b"usr/bin/awg" not in facts, "AWG client in plain initramfs"
    print(f"{args.image.name} {args.profile} {len(blob)} bytes sha256={hashlib.sha256(blob).hexdigest()}")
    print(f"  FIT embedded initramfs revision={args.revision} kernel={args.kernel_version} packages={len(packages)}")


if __name__ == "__main__":
    main()
