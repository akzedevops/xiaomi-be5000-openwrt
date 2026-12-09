#!/usr/bin/env python3
"""Exercise the shipped board, RPC and status widget against fixed fixtures."""

import argparse
import json
from pathlib import Path
import re
import struct
import subprocess
import sys


BOARD_SCRIPT = "etc/board.d/02_network"
RPC = "usr/share/rpcd/ucode/luci"
VIEW = "www/luci-static/resources/view/status/include/29_ports.js"
PHYSICAL_ORDER = ["eth1", "lan3", "lan2", "lan1"]
DEVICES = ["lan1", "lan2", "lan3", "eth1"]


def root_files(root, filenames):
    if root.is_dir():
        return {name: (root / name).read_bytes() for name in filenames if (root / name).is_file()}
    image = root.read_bytes()
    assert image[:4] == bytes.fromhex("d00dfeed"), "sysupgrade FIT header missing"
    offset = next(i for i in range(0, len(image) - 96, 128 * 1024)
                  if image[i:i + 4] == b"hsqs" and struct.unpack_from("<H", image, i + 28)[0] == 4)
    command = ["unsquashfs", "-cat", "-o", str(offset), str(root)]
    found = {}
    for name in filenames:
        result = subprocess.run([*command, name], capture_output=True)
        if result.returncode != 0 and b"no matches for" not in result.stderr.lower():
            raise subprocess.CalledProcessError(result.returncode, result.args, stderr=result.stderr)
        if result.returncode == 0:
            found[name] = result.stdout
    return found


def board_from_script(source, board_id):
    # Stub hardware access and capture the board.json calls from the real 02_network.
    source = re.sub(r"^\. /lib/functions/[^\n]+\n", "", source, flags=re.M)
    shell = """
        board_config_update() { :; }
        board_name() { printf '%s' "$BOARD_ID"; }
        board_config_flush() { :; }
        mtd_get_mac_ascii() { printf '02:11:22:33:44:55'; }
        ucidef_set_interface_lan() { printf 'lan %s\n' "$1"; }
        ucidef_set_interfaces_lan_wan() { printf 'lan %s\nwan %s\n' "$1" "$2"; }
        ucidef_set_interface_macaddr() { :; }
        ucidef_set_label_macaddr() { :; }
        json_add_array() { [ "$1" = port_order ] && printf 'port_order'; }
        json_add_string() { printf ' %s' "$2"; }
        json_close_array() { printf '\n'; }
    """
    out = subprocess.check_output(
        ["sh", "-ec", shell + "\n" + source, "board-test"],
        env={"BOARD_ID": board_id}, text=True,
    )
    fields = {key: values for key, *values in (line.split() for line in out.splitlines())}
    network = {"lan": {"ports": fields["lan"]}}
    if "wan" in fields:
        network["wan"] = {"device": fields["wan"][0]}
    board = {"network": network}
    if "port_order" in fields:
        board["port_order"] = fields["port_order"]
    return board


def rpc_cases(ucode, source, fixtures):
    # Isolate the shipped RPC method and run it in the actual ucode VM.
    port_method = source.split("\n\tgetBuiltinEthernetPorts: {", 1)[1].split(
        "\n\tgetOdhcp6cStats: {", 1
    )[0]
    script = """
        'use strict';
        let current;
        function open(path, mode) { return path == '/etc/board.json' ? current : null; }
        function uname() { return { machine: 'armv7l' }; }
        const methods = { getBuiltinEthernetPorts: {""" + port_method + """
        };
        let boards = JSON_REPLACEMENT;
        let output = [];
        for (let board in boards) {
            current = board == null ? null : sprintf('%J', board);
            push(output, methods.getBuiltinEthernetPorts.call().result);
        }
        print(sprintf('%J', output));
    """
    script = script.replace("JSON_REPLACEMENT", json.dumps(fixtures))
    result = subprocess.check_output([ucode, "-e", script], text=True)
    return json.loads(result)


def render_fixture(files, ucode):
    board_script = files[BOARD_SCRIPT].decode()
    board = board_from_script(board_script, "xiaomi,be5000")
    source = files[RPC].decode()
    view = files[VIEW].decode()
    assert board == {
        "network": {"lan": {"ports": DEVICES[:3]}, "wan": {"device": "eth1"}},
        "port_order": PHYSICAL_ORDER,
    }, board
    evb = board_from_script(board_script, "airoha,an7563-evb")
    assert evb == {"network": {"lan": {"ports": ["eth0"]}}}, evb
    print("PASS board script emits its physical order for BE5000 only", file=sys.stderr)

    generic = {"network": {"lan": {"ports": ["lan10", "lan2", "lan1"]}}}
    partial = {**generic, "port_order": ["lan10", "unlisted"]}
    wrong_type = {**generic, "port_order": "lan10"}
    fixtures = [board, generic, partial, wrong_type, None]
    actual = rpc_cases(ucode, source, fixtures)
    rankings = [dict(zip(PHYSICAL_ORDER, range(4))), {}, {"lan10": 0}, {}, {}]
    for fixture, ports, ranks in zip(fixtures, actual, rankings, strict=True):
        expected = []
        for role, definition in (fixture or {}).get("network", {}).items():
            for dev in definition.get("ports", [definition.get("device")]):
                port = {"role": role, "device": dev}
                if dev in ranks:
                    port["order"] = ranks[dev]
                expected.append(port)
        assert ports == expected, (fixture, ports, expected)
    print("PASS ucode RPC emits ranks, retains roles, and handles missing or incomplete order", file=sys.stderr)

    names = ["BE5000 physical order", "unranked natural order", "partial rank",
             "non-array order", "missing board.json"]
    natural = ["lan1", "lan2", "lan10"]
    orders = [PHYSICAL_ORDER, natural, ["lan10", "lan1", "lan2"], natural, []]
    cases = [dict(name=name, board=fixture or {}, ports=ports, expected=order)
             for name, fixture, ports, order in zip(names, fixtures, actual, orders, strict=True)]
    legacy_ports = [{k: v for k, v in port.items() if k != "order"} for port in actual[0]]
    missing_rank = [legacy if legacy["device"] == "lan3" else ranked
                    for legacy, ranked in zip(legacy_ports, actual[0], strict=True)]
    conflicting = [{**port, "order": i} for i, port in enumerate(legacy_ports)]
    cases.extend([
        dict(name="no RPC uses board order", board=board, ports=[], expected=PHYSICAL_ORDER,
             fallback=True),
        dict(name="no RPC or board order uses natural order", board=generic, ports=[], expected=natural,
             fallback=True),
        dict(name="legacy unranked RPC uses board order", board=board, ports=legacy_ports,
             expected=PHYSICAL_ORDER),
        dict(name="one missing RPC rank uses board order", board=board, ports=missing_rank,
             expected=PHYSICAL_ORDER),
        dict(name="RPC ranks take precedence over board order", board=board, ports=conflicting,
             expected=DEVICES),
    ])
    return {"view": view, "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="extracted root directory or built sysupgrade")
    parser.add_argument("ucode", help="native interpreter from staging_dir/hostpkg/bin")
    args = parser.parse_args()
    files = root_files(args.root, [BOARD_SCRIPT, RPC, VIEW])
    print(json.dumps(render_fixture(files, args.ucode)))


if __name__ == "__main__":
    main()
