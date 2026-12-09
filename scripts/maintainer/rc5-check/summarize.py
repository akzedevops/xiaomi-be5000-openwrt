#!/usr/bin/env python3
"""Render an Actions run summary from the standalone feed checker report."""
from html import escape
import json
from pathlib import Path
import sys

report = json.loads(Path(sys.argv[1]).read_text())
packages = report["candidates"]
held = sum(p["review"] != "ordinary candidate" for p in packages.values())
print("## RC5 feed check\n")
print(f'Verified {len(report["indexes"])} OpenWrt indexes. '
      f'{len(packages)} higher package versions, including {held} held for maintainer review. '
      f'Checked {len(report["sources"])} vendor sources.\n')
if report["initial_check"]:
    print("First GitHub run establishes the comparison baseline.\n")
else:
    print(f'{len(report["changed_candidates"])} package entries and '
          f'{len(report["changed_sources"])} source entries changed since the last successful run.\n')
for name in report["changed_candidates"]:
    entry = packages.get(name)
    detail = f'{entry["available"]} ({entry["review"]})' if entry else "no longer listed as higher"
    print(f"- <code>{escape(name)}</code> — {escape(detail)}")
print("\n### Vendor sources\n")
for name, item in sorted(report["sources"].items()):
    print(f'- {escape(name)} — <code>{escape(item["upstream"])}</code> ({escape(item["status"])})')
print("\nDownload the JSON report from this run for index digests, package policy and source references.")
