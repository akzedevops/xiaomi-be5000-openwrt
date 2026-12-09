#!/usr/bin/env python3
"""Read official ARM indexes and vendor release information. Write local RC5 reports."""
import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

OFFICIAL = "https://downloads.openwrt.org/snapshots/packages/arm_cortex-a7"
GITHUB = "https://api.github.com/repos"
INDEXES = ("base", "luci", "packages", "routing")
# Each fixed input identifies the upstream used by the sealed RC5 recipe.
WATCH = {
    "argon": ("jerrykuku/luci-theme-argon", "releases/latest", "v3.1.3"),
    "awg-module": ("amnezia-vpn/amneziawg-linux-kernel-module", "tags?per_page=10", "v3.1.20260906"),
    "awg-tools": ("amnezia-vpn/amneziawg-tools", "releases/latest", "v3.1.20260812"),
    "awg-recipe": ("Slava-Shchipunov/awg-openwrt", "commits/HEAD", "03b62269e2edc168504f057cffaafda11b25ed92"),
    "zapret-recipe": ("remittor/zapret-openwrt", "commits/zap1", "1b04a87558ec7965bfed0ef7fb557997872dd699"),
    "amnezia-xray": ("amnezia-vpn/amnezia-xray-core", "commits/HEAD", "77e5d55a796bafe17c1b5f2a9d9c590fd2a9f5f3"),
    "luci-app-xray": ("yichya/luci-app-xray", "commits/HEAD", None),
}


def fetch(url):
    request = Request(url, headers={"User-Agent": "BE5000-RC5-feed-check/1"})
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith(GITHUB + "/"):
        request.add_unredirected_header("Authorization", "Bearer " + token)
    with urlopen(request, timeout=35) as response:
        return response.read()


def apk(executable, *args):
    result = subprocess.run([executable, *args], text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(f"apk failed: {(result.stderr or result.stdout).strip()}")
    return result.stdout.strip()


def official_candidates(work, baseline, executable, keys):
    updates = {}
    indexes = {}
    for name in INDEXES:
        url = f"{OFFICIAL}/{name}/packages.adb"
        path = work / (name + ".adb")
        payload = fetch(url)
        path.write_bytes(payload)
        apk(executable, "--keys-dir", keys, "verify", path)
        packages = json.loads(apk(executable, "--keys-dir", keys, "adbdump", "--format", "json", path))["packages"]
        if not packages:
            raise ValueError(f"{name} index is empty")
        indexes[name] = {"sha256": hashlib.sha256(payload).hexdigest(), "packages": len(packages), "url": url}
        for pkg in packages:
            local = baseline.get(pkg["name"])
            if local is None or pkg["arch"] not in {"all", "noarch", "arm_cortex-a7"}:
                continue
            if apk(executable, "version", "-t", pkg["version"], local["rc5_version"]) != ">":
                continue
            policy = local["update_policy"]
            updates[f"{name}/{pkg['name']}"] = {
                "installed_or_staged": local["rc5_version"], "available": pkg["version"],
                "policy": policy, "review": "ordinary candidate" if policy == "official userspace candidate" else "hold for maintainer",
                "in_plain": local["plain"] == "yes", "in_full": local["full"] == "yes",
                "in_sealed_feed": local["staged"] == "yes",
            }
    return indexes, updates


def vendor_sources():
    sources = {}
    for name, (repo, endpoint, pinned) in WATCH.items():
        data = json.loads(fetch(f"{GITHUB}/{repo}/{endpoint}"))
        if endpoint.startswith("tags"):
            # The module publishes tags without GitHub releases. Preserve maintenance-suffix tags too.
            tags = [entry["name"] for entry in data if re.fullmatch(r"v\d+\.\d+\.\d{8}(?:-\d+)?", entry["name"])]
            if not tags:
                raise ValueError(f"{repo} returned no recognized release tags")
            observed = tags[0]
        elif endpoint.startswith("commits"):
            observed = data["sha"]
            tags = []
        else:
            observed = data["tag_name"]
            tags = []
        if not observed:
            raise ValueError(f"Missing revision for {repo}")
        sources[name] = {"repository": repo, "upstream": observed, "rc5": pinned, "recent_tags": tags,
                         "status": ("watch upstream changes" if pinned is None else
                                    "matches RC5" if observed == pinned else "review source difference")}
    return sources


def write_json(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as f:
        tmp = Path(f.name)
        try:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    tmp.chmod(0o644)
    os.replace(tmp, path)


def changed(current, previous):
    return sorted(key for key in current.keys() | previous.keys() if current.get(key) != previous.get(key))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--apk", required=True, type=Path)
    parser.add_argument("--keys", required=True, type=Path)
    parser.add_argument("--reports", required=True, type=Path)
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    attempt = args.reports / "last-attempt.json"
    latest = args.reports / "latest.json"
    try:
        prior = json.loads(latest.read_text()) if latest.exists() else {}
        with args.baseline.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        baseline = {r["package"]: r for r in rows}
        if len(rows) != 1583 or len(baseline) != len(rows):
            raise ValueError("Unexpected RC5 baseline size or duplicate package names")
        with tempfile.TemporaryDirectory(prefix="be5000-feed-") as tmp:
            indexes, updates = official_candidates(Path(tmp), baseline, args.apk, args.keys.resolve())
        sources = vendor_sources()
        report = {"checked_utc": now.isoformat(), "release": "RC5", "indexes": indexes,
                  "candidates": updates, "sources": sources, "initial_check": not prior,
                  "changed_candidates": changed(updates, prior.get("candidates", {})),
                  "changed_sources": changed(sources, prior.get("sources", {}))}
        write_json(args.reports / (now.date().isoformat() + ".json"), report)
        write_json(latest, report)
        write_json(attempt, {"checked_utc": now.isoformat(), "status": "ok"})
        print(f"Verified {len(indexes)} indexes, {len(updates)} higher package versions, {len(sources)} vendor sources.")
    except Exception as exc:
        write_json(attempt, {"checked_utc": now.isoformat(), "status": "failed", "error": str(exc)})
        print(f"Daily feed check failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
