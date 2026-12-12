"""Compare published BE5000 feeds with their signed APK indexes."""
import json
import re
import subprocess
import tempfile
from pathlib import Path

PAGES = "https://akzedevops.github.io/xiaomi-be5000-openwrt/rc5/kmods"
CDN = "https://cdn.jsdelivr.net/gh/akzedevops/xiaomi-be5000-openwrt@be5000-feeds/rc5/kmods"
REQUIRED = {"6.18.66-1-8ff753b8b00afee23b121556213feb50"} | {
    f"7.3.8-{rev}-fad26c7efba54ff8dc0711dd4f0344b1" for rev in (4, 5, 6, 11)
}


def apk(*args):
    result = subprocess.run(["apk", "--keys-dir", "/keys", *args], stdout=subprocess.PIPE)
    if result.returncode:
        raise SystemExit(f"apk {args[0]} failed with exit code {result.returncode}")
    return result.stdout


def catalog(index):
    entries = json.loads(apk("adbdump", "--format", "json", index))["packages"]
    result = {p["name"]: p for p in entries}
    if len(result) != len(entries) or "kmod-dummy" not in result:
        raise ValueError(f"Duplicate packages or missing test module in {index}")
    return result


def validate(abi, entries):
    match = re.fullmatch(r"(\d+\.\d+\.\d+)-(\d+)-([a-f0-9]{32})", abi)
    if not match:
        raise ValueError(f"Unexpected ABI directory {abi}")
    version, release, digest = match.groups()
    dep = f"kernel={version}~{digest}-r{release}"
    for name, p in entries.items():
        if p["arch"] not in {"arm_cortex-a7", "noarch", "all"}:
            raise ValueError(f"{abi} wrong architecture for {name}")
        if name.startswith("kmod-"):
            deps = [d for d in p.get("depends", []) if d.startswith("kernel=")]
            if deps != [dep] or p["arch"] != "arm_cortex-a7":
                raise ValueError(f"{abi} wrong kernel for {name} {deps}")


def check(feed):
    print(f"Checking {feed.name}", flush=True)
    index = feed / "packages.adb"
    apk("verify", index)
    entries = catalog(index)
    validate(feed.name, entries)
    files = sorted(feed.glob("*.apk"))
    if len(files) != len(entries):
        raise ValueError(f"{feed} package count mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        rebuilt = Path(tmp) / "local.adb"
        apk("mkndx", "--output", rebuilt, *files)
        actual = catalog(rebuilt)
        if actual.keys() != entries.keys():
            raise ValueError(f"{feed} inconsistent package list")
        for name, p in entries.items():
            if any(actual[name][key] != p[key] for key in ("version", "hashes", "file-size")):
                raise ValueError(f"{feed} package mismatch for {name}")
    dummy = feed / f"kmod-dummy-{entries['kmod-dummy']['version']}.apk"
    for base in (PAGES, CDN):
        for file in (index, dummy):
            url = f"{base}/{feed.name}/{file.name}"
            body = subprocess.check_output(["curl", "-fsSL", "--proto", "=https",
                                            "--retry", "3", "--max-time", "30", url])
            if body != file.read_bytes():
                raise ValueError(f"Published bytes differ at {url}")
    print(f"- {feed.name} passed with {len(entries)} packages, Pages and CDN", flush=True)


if __name__ == "__main__":
    feeds = {d.name: d for d in Path("/feeds").iterdir() if d.is_dir()}
    missing = REQUIRED - feeds.keys()
    if missing:
        raise SystemExit(f"Missing signed feeds {sorted(missing)}")
    for feed in sorted(feeds.values()):
        check(feed)
