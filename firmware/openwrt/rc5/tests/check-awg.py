#!/usr/bin/env python3
"""Compile AWG's actual batching functions against deterministic kernel stubs."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile


def function(source, name):
    match = re.search(rf"^.*\b{re.escape(name)}\([^;{{]+\)\n\{{[\s\S]*?^\}}", source, re.M)
    if not match:
        raise ValueError(f"missing function definition {name}")
    return match[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="patched kmod-amneziawg's src directory")
    args = parser.parse_args()
    send = (args.source / "send.c").read_text()
    socket = (args.source / "socket.c").read_text()
    option = re.search(r"^bool awg_tx_batch\s*=\s*(?:true|false);$", socket, re.M)
    assert option, "missing default for tx_batch"
    assert "module_param_named(tx_batch, awg_tx_batch, bool, 0644)" in socket
    code = [option[0]]
    code.extend(function(socket, name) for name in
                ("awg_udp_hdr", "send4_batch", "wg_socket_send_list_to_peer"))
    code.append(function(send, "wg_packet_create_data_done"))
    with tempfile.TemporaryDirectory(prefix="rc5-awg-") as scratch:
        scratch = Path(scratch)
        (scratch / "awg-functions.inc").write_text("\n\n".join(code))
        test = scratch / "awg-regression"
        fixture = Path(__file__).resolve().with_name("awg-regression.c")
        subprocess.run([os.getenv("CC", "cc"), "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                        "-I", str(scratch), str(fixture), "-o", str(test)], check=True)
        subprocess.run([test], check=True)


if __name__ == "__main__":
    main()
