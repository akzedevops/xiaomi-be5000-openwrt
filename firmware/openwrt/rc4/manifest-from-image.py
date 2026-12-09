#!/usr/bin/env python3
"""Read the exact installed APK names and versions from a BE5000 sysupgrade image."""
from pathlib import Path
import re
import struct
import subprocess
import sys

image = Path(sys.argv[1])
data = image.read_bytes()
if not data.startswith(bytes.fromhex("d00dfeed")):
    raise ValueError("sysupgrade image does not start with a FIT")
offset = next(i for i in range(0, len(data) - 96, 128 * 1024)
              if data[i:i + 4] == b"hsqs" and struct.unpack_from("<H", data, i + 28)[0] == 4)
database = subprocess.check_output(
    ["unsquashfs", "-cat", "-o", str(offset), str(image), "lib/apk/db/installed"]
)
packages = {}
for entry in database.split(b"\n\n"):
    if not entry.strip():
        continue
    package = re.search(br"^P:(.+)$", entry, re.MULTILINE)
    version = re.search(br"^V:(.+)$", entry, re.MULTILINE)
    if not package or not version or package[1] in packages:
        raise ValueError(f"malformed or duplicate APK records in {image}")
    packages[package[1]] = version[1]
if b"base-files" not in packages or b"kernel" not in packages:
    raise ValueError(f"incomplete APK database in {image}")
for package, version in sorted(packages.items()):
    print(f"{package.decode()} - {version.decode()}")
