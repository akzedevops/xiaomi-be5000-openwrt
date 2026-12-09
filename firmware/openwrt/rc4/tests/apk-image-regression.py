#!/usr/bin/env python3
"""Run the OpenWrt image APK recipe in disposable roots on the build host."""
from pathlib import Path
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile


def checked(*args, **options):
    process = subprocess.run(args, text=True, capture_output=True, **options)
    assert process.returncode == 0, process.stdout + process.stderr
    return process.stdout


image_mk, apk = map(Path, sys.argv[1:3])
source = image_mk.read_text()
block = re.search(r"^apk_target = .*?^else$", source, re.MULTILINE | re.DOTALL)
assert block, "image package selection recipe missing"
recipe = block[0].removesuffix("else")
with tempfile.TemporaryDirectory(prefix="be5000-apk-image-") as temp_dir:
    temp = Path(temp_dir)
    repo = temp / "repo"
    repo.mkdir()
    original = temp / "original"
    original.mkdir()
    root = temp / "result"
    calls = temp / "calls.jsonl"
    wrapper = temp / "apk"
    wrapper.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        f"with open({str(calls)!r}, 'a') as trace:\n"
        "    print(json.dumps(sys.argv[1:]), file=trace)\n"
        "if os.environ.get('FAIL_DEL') and 'del' in sys.argv[1:]:\n"
        "    sys.exit(20)\n"
        f"os.execv({str(apk)!r}, [{str(apk)!r}, *sys.argv[1:]])\n"
    )
    wrapper.chmod(0o700)
    packages = ("sample", "sample-tools", "addition")
    for name in packages:
        checked(apk, "mkpkg", "-I", f"name:{name}", "-I", "version:1.0-r0", "-I",
                "arch:noarch", "-o", repo / f"{name}-1.0-r0.apk")
    index = repo / "packages.adb"
    checked(apk, "--allow-untrusted", "mkndx", "-o", index, *sorted(repo.glob("*.apk")))

    def flags(directory):
        return ("--root", directory, "--allow-untrusted", "--no-logfile", "--no-network",
                "--repositories-file", "/dev/null", "--repository", f"file://{index}")

    checked(apk, *flags(original), "add", "--initdb", "--usermode", "--no-scripts",
            *packages[:2])
    makefile = temp / "image.mk"
    makefile.write_text(
        f"CONFIG_USE_APK = y\nCP = cp -a\nTARGET_DIR_ORIG = {original}\n"
        f"mkfs_cur_target_dir = {root}\nPACKAGE_DIR_ALL = {repo}\n"
        f"apk = {shlex.join(map(str, (wrapper, *flags(root)[:5])))}\n"
        "FORCE:\n" + recipe + "endif\n"
    )

    def run(label, removals, additions, result, expected_calls, fail=False):
        calls.write_text("")
        env = {**os.environ, **({"FAIL_DEL": "1"} if fail else {})}
        process = subprocess.run(
            ["make", "-f", makefile, "target-dir-regression", f"mkfs_packages_remove={removals}",
             f"mkfs_packages_add={additions}"],
            capture_output=True, text=True, env=env,
        )
        assert (process.returncode != 0) == fail, process.stdout + process.stderr
        transactions = [
            json.loads(line)[9:] for line in calls.read_text().splitlines()
        ]
        assert transactions == expected_calls, transactions
        installed = set(checked(apk, *flags(root), "info").splitlines())
        assert installed == set(result), installed
        print(f"PASS {label}: {sorted(installed)}")

    run("skip empty removal request", "", "", packages[:2], [])
    run("ignore absent packages with no exact match", "sam absent", "", packages[:2],
        [["info"], ["del", "--no-scripts"]])
    run("remove only exact installed name and add with scripts disabled", "sample absent",
        "addition", packages[1:],
        [["info"], ["del", "--no-scripts", "sample"], ["add", "--no-scripts", "addition"]])
    run("stop the image recipe when apk del fails", "sample", "addition", packages[:2],
        [["info"], ["del", "--no-scripts", "sample"]], fail=True)
