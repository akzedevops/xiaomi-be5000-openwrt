#!/usr/bin/env python3
"""Read the LuCI files under test directly from a source tree or sysupgrade."""
import json
from pathlib import Path
import struct
import subprocess
import sys


resource = "htdocs/luci-static/resources"
files = {
    "network": ("modules/luci-base", f"{resource}/network.js"),
    "wireless": ("modules/luci-mod-network", f"{resource}/view/network/wireless.js"),
    "status": ("modules/luci-mod-status", f"{resource}/view/status/include/60_wifi.js"),
    "acl": ("modules/luci-mod-status", "root/usr/share/rpcd/acl.d/luci-mod-status-index.json"),
}
location = Path(sys.argv[1])
if location.is_dir():
    contents = {key: (location / module / name).read_text()
                for key, (module, name) in files.items()}
else:
    data = location.read_bytes()
    assert data.startswith(bytes.fromhex("d00dfeed")), "sysupgrade FIT header missing"
    offset = next(i for i in range(0, len(data) - 96, 128 * 1024)
                  if data[i:i + 4] == b"hsqs" and struct.unpack_from("<H", data, i + 28)[0] == 4)
    command = ["unsquashfs", "-cat", "-o", str(offset), str(location)]
    contents = {key: subprocess.check_output([*command, name.replace("htdocs/", "www/", 1).removeprefix("root/")], text=True)
                for key, (_, name) in files.items()}
    contents["version"] = subprocess.check_output(
        [*command, "usr/share/ucode/luci/version.uc"], text=True
    )
print(json.dumps(contents))
