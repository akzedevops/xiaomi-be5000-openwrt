#!/usr/bin/env python3
"""Compile and exercise the actual mt7996_rx_get_wcid function on the host."""

import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile


MOCKS = r"""
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t u16;

#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define container_of(ptr, type, member) \
    ((type *)((char *)(ptr) - offsetof(type, member)))
#define rcu_dereference(ptr) __atomic_load_n(&(ptr), __ATOMIC_ACQUIRE)
#define IEEE80211_MLD_MAX_NUM_LINKS 15
#define WCID_COUNT 16

struct mt76_wcid { bool sta; u8 phy_idx; };
struct mt76_vif_link { u8 band_idx; };
struct mt76_vif_data {
    struct mt76_vif_link *link[IEEE80211_MLD_MAX_NUM_LINKS];
};
struct mt7996_vif { struct mt76_vif_data mt76; };
struct mt7996_sta;
struct mt7996_sta_link {
    struct mt76_wcid wcid;
    struct mt7996_sta *sta;
};
struct mt7996_sta {
    struct mt7996_sta_link *link[IEEE80211_MLD_MAX_NUM_LINKS];
    struct mt7996_vif *vif;
};
struct mt7996_dev {
    struct mt76_wcid *wcid[WCID_COUNT];
    bool tri_band;
};

static struct mt76_wcid *mt76_wcid_ptr(struct mt7996_dev *dev, u16 idx)
{
    if (idx >= ARRAY_SIZE(dev->wcid))
        return NULL;
    return rcu_dereference(dev->wcid[idx]);
}

static bool mt7996_band_valid(struct mt7996_dev *dev, u8 band)
{
    return band <= (dev->tri_band ? 2 : 1);
}

static struct mt7996_sta_link *mt7996_sta_link(struct mt7996_sta *msta, u8 id)
{
    if (id >= ARRAY_SIZE(msta->link))
        return NULL;
    return rcu_dereference(msta->link[id]);
}
"""


CASES = {
    "match-first-link": ("", "&rx.wcid"),
    "match-sparse-link-14": (
        "vif.mt76.link[0] = &other_vif; vif.mt76.link[14] = &rx_vif; "
        "peer.link[0] = &source; peer.link[14] = &rx;",
        "&rx.wcid",
    ),
    "same-band-source": ("band = 0;", "&source.wcid"),
    "missing-vif-link": ("vif.mt76.link[0] = &other_vif;", "NULL"),
    "missing-peer-link": ("peer.link[0] = NULL; peer.link[14] = &rx;", "NULL"),
    "invalid-band": ("band = 3;", "NULL"),
    "unsupported-band": ("dev.tri_band = false;", "NULL"),
    "non-station-wcid": ("source.wcid.sta = false; band = 0;", "NULL"),
    "removed-wcid": ("dev.wcid[idx] = NULL;", "NULL"),
    "out-of-range-wcid": ("idx = WCID_COUNT;", "NULL"),
    "missing-station": ("source.sta = NULL;", "NULL"),
    "missing-station-vif": ("peer.vif = NULL;", "NULL"),
}


def extract(source):
    match = re.search(
        r"^static struct mt76_wcid \*mt7996_rx_get_wcid\([^;{]+\n\{.*?^\}",
        source,
        flags=re.MULTILINE | re.DOTALL,
    )
    if not match:
        raise ValueError("Could not extract mt7996_rx_get_wcid")
    return match.group()


def make_main():
    lines = [r"""
int main(int argc, char **argv)
{
    struct mt76_vif_link rx_vif = { .band_idx = 2 };
    struct mt76_vif_link other_vif = { .band_idx = 1 };
    struct mt7996_vif vif = { .mt76.link[0] = &rx_vif };
    struct mt7996_sta peer = { .vif = &vif };
    struct mt7996_sta_link source = { .wcid = { true, 0 }, .sta = &peer };
    struct mt7996_sta_link rx = { .wcid = { true, 2 }, .sta = &peer };
    struct mt7996_dev dev = { .wcid[5] = &source.wcid, .tri_band = true };
    struct mt76_wcid *actual;
    struct mt76_wcid *expected;
    u16 idx = 5;
    u8 band = 2;

    if (argc != 2)
        return 2;
    peer.link[0] = &rx;
"""]
    for case, (setup, expected) in CASES.items():
        lines.extend([
            f'    if (!strcmp(argv[1], "{case}")) {{',
            f"        {setup}" if setup else "",
            f"        expected = {expected};",
            "    } else",
        ])
    lines.append(r"""
    {
        return 2;
    }
    actual = mt7996_rx_get_wcid(&dev, idx, band);
    if (actual != expected) {
        fprintf(stderr, "returned %s WCID, expected %s WCID\n",
                actual == &source.wcid ? "source" :
                actual == &rx.wcid ? "RX" : actual ? "unknown" : "NULL",
                expected == &source.wcid ? "source" :
                expected == &rx.wcid ? "RX" : "NULL");
        return 1;
    }
    return 0;
}
""")
    return "\n".join(lines)


def run(source, compiler, legacy):
    raw_source = source.read_bytes()
    function = extract(raw_source.decode())
    print(f"Source {source.resolve()}")
    print(f"SHA256 source {hashlib.sha256(raw_source).hexdigest()}")
    print(f"SHA256 function {hashlib.sha256(function.encode()).hexdigest()}")
    print("Compiler " + subprocess.check_output(
        [compiler, "--version"], text=True
    ).splitlines()[0])
    print("ASan and UBSan enabled")
    results = {}
    with tempfile.TemporaryDirectory(prefix="mt7996-rx-test-") as temp:
        harness, binary = (Path(temp) / name for name in ("rx.c", "rx"))
        harness.write_text(MOCKS + "\n" + function + "\n" + make_main())
        subprocess.run([
            compiler, "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror", "-Wno-sign-compare",
            "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
            "-fno-omit-frame-pointer", "-no-pie", str(harness), "-o", str(binary),
        ], check=True)
        for case in CASES:
            result = subprocess.run([binary, case], text=True, capture_output=True)
            results[case] = result
            print(f"{'PASS' if not result.returncode else 'FAIL'} {case}")
            if result.returncode:
                print(result.stderr.splitlines()[0] if result.stderr else
                      f"process exited {result.returncode}")

    failures = {case for case, result in results.items() if result.returncode}
    if legacy:
        negative_controls = {"missing-vif-link", "missing-peer-link"}
        if (failures == negative_controls
                and "returned source WCID, expected NULL" in results[
                    "missing-vif-link"
                ].stderr
                and "runtime error: member access within null pointer" in results[
                    "missing-peer-link"
                ].stderr):
            print("PASS legacy reproduced both regressions")
            return 0
        print("FAIL legacy did not reproduce the expected pair of regressions")
        return 1
    print(f"{len(CASES) - len(failures)}/{len(CASES)} checks passed")
    return int(bool(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="prepared mt7996/mac.c")
    parser.add_argument("--cc", default="gcc", help="host C compiler")
    parser.add_argument("--legacy", action="store_true", help="expect known regressions")
    args = parser.parse_args()
    raise SystemExit(run(args.source, args.cc, args.legacy))

