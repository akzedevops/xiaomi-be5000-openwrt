#!/usr/bin/env python3
"""Stage and exercise the signed package feed for the RC5 plain and full images."""

import argparse
import base64
from functools import partial
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import urlopen


ARCH = "arm_cortex-a7"
EXCLUDE_TARGET = {"base-files", "kernel"}
ADDONS = ("amneziawg-tools", "luci-proto-amneziawg", "luci-app-amneziawg-menu", "luci-theme-argon",
          "luci-app-zapret", "luci-app-pbr", "luci-app-https-dns-proxy", "luci-app-xray")
RC3_FEED_URL = ("https://akzedevops.github.io/xiaomi-be5000-openwrt/kmods/"
                "6.18.66-1-08057b7dc59d005c1a6888c88ecbdc3c/packages.adb")
RC4_FEED = "https://akzedevops.github.io/xiaomi-be5000-openwrt/rc4/kmods"
MANAGED_MARKER = "# Xiaomi BE5000 managed APK feed"
PREVIOUS_CUSTOM_FEED = "https://previous.example.net/packages/kmods/old-ABI/packages.adb"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(*args, check=True):
    result = subprocess.run(args, check=False, capture_output=True, text=True)
    if check and result.returncode:
        raise RuntimeError(f"{args[0]} exited {result.returncode}:\n{result.stdout}{result.stderr}")
    return result


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def unpack(image, root):
    with image.open("rb") as file:
        require(file.read(4) == b"\xd0\x0d\xfe\xed", f"{image.name} has no FIT header")
        fit_size = int.from_bytes(file.read(4), "big")
        offset = (fit_size + 131071) & ~131071
        file.seek(offset)
        require(file.read(4) == b"hsqs", f"{image.name} has no SquashFS at the aligned FIT boundary")
    run("unsquashfs", "-no-progress", "-quiet", "-d", root, "-o", str(offset), "-excludes", image, "dev")


def installed(root):
    result = {}
    for record in (root / "lib/apk/db/installed").read_text().strip().split("\n\n"):
        fields = {}
        for line in record.splitlines():
            key, _, value = line.partition(":")
            fields.setdefault(key, value)
        result[fields["P"]] = fields
    return result


def index(apk, keys, packages, output, signing_key=None, description=None):
    options = []
    if signing_key:
        options.extend(("--sign-key", signing_key, "--description", description))
    run(apk, "--keys-dir", keys, "mkndx", "--output", output, *options, *packages)
    return json.loads(run(apk, "adbdump", "--format", "json", output).stdout)["packages"]


def dependency_name(dependency):
    return re.split(r"[<>=~]", dependency, maxsplit=1)[0]


def choose_packages(apk, keys, target, architecture, work, plain, full):
    target_paths = sorted(target.glob("*.apk"))
    arch_paths = sorted(architecture.glob("*/*.apk"))
    require(target_paths, f"No target packages in {target}")
    require(arch_paths, f"No architecture packages in {architecture}")
    paths = {}
    for path in target_paths + arch_paths:
        other = paths.setdefault(path.name, path)
        require(other == path or sha256(other) == sha256(path), f"Ambiguous APK filename {path.name}")
    eligible = index(apk, keys, sorted(paths.values()), work / "build-catalog.adb")
    by_name = {}
    for package in eligible:
        name = package["name"]
        file = f"{name}-{package['version']}.apk"
        require(file in paths, f"Build index has no corresponding APK for {file}")
        require(name not in by_name, f"Multiple built versions for {name}")
        by_name[name] = (package, paths[file])

    selected = {}
    for name, (_, path) in by_name.items():
        if name.startswith("kmod-"):
            selected[name] = "kernel module"
        elif path.parent == target and name not in EXCLUDE_TARGET:
            selected[name] = "target package"
    built_modules = {path.name for path in target_paths + arch_paths if path.name.startswith("kmod-")}
    selected_modules = {by_name[name][1].name for name in selected if name.startswith("kmod-")}
    require(built_modules == selected_modules, f"Selected APKs omit built modules: {sorted(built_modules - selected_modules)}")
    print(f"Selected every built kmod APK across target and architecture paths ({len(built_modules)})")
    full_only = set(full) - set(plain)
    missing = full_only - by_name.keys()
    require(not missing, f"Build did not retain full-profile APKs: {sorted(missing)}")
    for name in sorted(full_only):
        if name not in EXCLUDE_TARGET:
            selected.setdefault(name, "full-profile package")
    require(set(ADDONS) <= selected.keys(), "One or more expected full-profile add-ons are missing")

    # The architecture feeds stay configured in both images. Copy only local
    # dependencies required by the selected packages and absent in plain.
    available_in_plain = set(plain)
    for entry in plain.values():
        available_in_plain.update(dependency_name(dep) for dep in entry.get("p", "").split())
    providers = {}
    for name, (package, _) in by_name.items():
        for provide in package.get("provides", []):
            providers.setdefault(dependency_name(provide), set()).add(name)
    checked = set()
    while selected.keys() - checked:
        for name in sorted(selected.keys() - checked):
            checked.add(name)
            package = by_name[name][0]
            for dependency in package.get("depends", []):
                dep = dependency_name(dependency)
                if dep.startswith("!") or dep in available_in_plain or dep in selected:
                    continue
                candidates = {dep} if dep in by_name else providers.get(dep, set())
                if candidates & selected.keys():
                    continue
                if len(candidates) == 1:
                    candidate, = candidates
                    if candidate not in EXCLUDE_TARGET:
                        selected[candidate] = f"dependency of {name}"

    return {name: (*by_name[name], reason) for name, reason in sorted(selected.items())}


def check_catalog(packages, selected, package_sets, kernel):
    require(len(packages) == len(selected) and {entry["name"] for entry in packages} == selected.keys(),
            "The signed index and selected set differ")
    for entry in packages:
        name = entry["name"]
        require(entry.get("arch") in {ARCH, "noarch", "all"}, f"Wrong architecture on {name}")
        if name.startswith("kmod-"):
            require(entry["arch"] == ARCH, f"Wrong kernel module architecture on {name}")
            deps = [dep for dep in entry["depends"] if dep.startswith("kernel=")]
            require(deps == [f"kernel={kernel}"], f"Wrong kernel ABI on {name}: {deps}")
        for profile, package_set in package_sets.items():
            image = package_set.get(name)
            if not image:
                continue
            identity = image["C"]
            require(identity.startswith("Q1"), f"Unknown installed identity format on {profile}/{name}")
            require(entry["version"] == image["V"] and
                    bytes.fromhex(entry["hashes"]).startswith(base64.b64decode(identity[2:], validate=True)),
                    f"APK differs from {profile} image package {name}")
    for profile, package_set in package_sets.items():
        missing = {name for name in package_set if name.startswith("kmod-")} - selected.keys()
        require(not missing, f"Feed is missing installed {profile} kmods: {sorted(missing)}")


def report_module_config(config, selected):
    enabled = {}
    for line in config.read_text().splitlines():
        match = re.fullmatch(r"CONFIG_PACKAGE_(kmod-\S+)=([my])", line)
        if match:
            name, state = match.groups()
            enabled[name] = state
    require(enabled, "No enabled kernel-module symbols in build config")
    published = {name for name in selected if name.startswith("kmod-")}
    print(f"Build config has {len(enabled)} enabled kmod symbols, "
          f"{sum(state == 'm' for state in enabled.values())} modular and "
          f"{sum(state == 'y' for state in enabled.values())} built into the image package set")
    print(f"Enabled modules without a built APK: {', '.join(sorted(enabled.keys() - published)) or 'none'}")
    print(f"Built kmod APKs without a top-level enabled symbol: {', '.join(sorted(published - enabled.keys())) or 'none'}")
    require(enabled.keys() == published, "Feed inventory differs from the selected kernel module packages")


class FeedHandler(SimpleHTTPRequestHandler):
    def log_message(self, format_string, *args):
        self.server.requests.append(args[0])


def configure_feed(qemu, root, profile, expected_url):
    script = "/etc/uci-defaults/10_xiaomi-be5000-kmod-feed"
    require((root / script.lstrip("/")).is_file(), "Firmware is missing its first-boot feed setup")
    (root / "dev").mkdir(exist_ok=True)
    (root / "proc").mkdir(exist_ok=True)
    temp = root / "tmp"
    (temp / "sysinfo").mkdir(parents=True, exist_ok=True)
    (temp / "sysinfo/board_name").write_text("xiaomi,be5000\n")
    tools = temp / "rc5-firstboot"
    tools.mkdir()
    shutil.copyfile("/usr/bin/busybox", tools / "busybox")
    shutil.copyfile(qemu, tools / "qemu-arm")
    for applet in ("awk", "cat", "chmod", "mktemp", "mv", "rm", "sed", "wc"):
        (tools / applet).symlink_to("busybox")
    apk = tools / "apk"
    apk.write_text("#!/tmp/rc5-firstboot/busybox sh\nexec /tmp/rc5-firstboot/qemu-arm -L / /usr/bin/apk \"$@\"\n")
    for executable in (apk, tools / "busybox", tools / "qemu-arm"):
        executable.chmod(0o755)
    wrapped = ("bwrap", "--unshare-all", "--ro-bind", root, "/", "--bind", root / "etc/apk", "/etc/apk",
               "--dev", "/dev", "--proc", "/proc", "--setenv", "PATH", "/tmp/rc5-firstboot", "--",
               "/tmp/rc5-firstboot/busybox", "sh", script)
    feeds = root / "etc/apk/repositories.d/distfeeds.list"
    shipped = feeds.read_bytes()
    # Local AWG and zapret packages also get generated OpenWrt URLs. The
    # firmware intentionally removes those URLs and keeps the official feeds.
    unrelated = {f"https://downloads.openwrt.org/snapshots/packages/{ARCH}/{name}/packages.adb"
                 for name in ("base", "luci", "packages", "routing")}
    require(unrelated <= set(shipped.decode().splitlines()), f"{profile}: missing official feeds in image")

    def exercise(label, initial):
        feeds.write_bytes(initial)
        run(*wrapped)
        configured = feeds.read_bytes()
        run(*wrapped)
        require(feeds.read_bytes() == configured, f"{label}: first-boot feed setup is not idempotent")
        active = [line.strip() for line in configured.decode().splitlines()
                  if line.strip() and not line.lstrip().startswith("#")]
        require(active.count(expected_url) == 1, f"{label}: expected exactly one {expected_url}")
        stale = [line for line in active if line != expected_url and
                 (line == PREVIOUS_CUSTOM_FEED or ("xiaomi-be5000-openwrt/" in line and "/kmods/" in line))]
        require(not stale, f"{label}: stale project kmods feeds remain: {stale}")
        require(configured.decode().splitlines().count(MANAGED_MARKER) == 1,
                f"{label}: expected exactly one managed feed marker")
        require(unrelated <= set(active), f"{label}: first-boot feed setup dropped unrelated OpenWrt feeds")
        print(f"{label}: two first-boot runs kept one project feed and {len(unrelated)} unrelated OpenWrt feeds")
        return configured

    clean = exercise(f"{profile} clean install", shipped)
    # Sysupgrade can preserve distfeeds.list with the legacy feed or a managed RC5 feed.
    for previous, lines in (
        ("RC3", (RC3_FEED_URL,)),
        ("RC4", (f"{RC4_FEED}/old-ABI/packages.adb",)),
        ("previous RC5 site", (MANAGED_MARKER, PREVIOUS_CUSTOM_FEED)),
    ):
        upgraded = exercise(f"{profile} {previous} upgrade", shipped + ("\n".join(lines) + "\n").encode())
        require(upgraded == clean, f"{profile}: {previous} upgrade and clean install configure different feeds")


def verify_target(qemu, root, profile, packages, expected_url, served_url, requests, kernel):
    configure_feed(qemu, root, profile, expected_url)
    feeds = root / "etc/apk/repositories.d/distfeeds.list"
    original = feeds.read_text()
    active = [line.strip() for line in original.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    require(active.count(expected_url) == 1, f"{profile} firmware does not contain exactly one {expected_url}")
    require(any("downloads.openwrt.org" in line and f"/packages/{ARCH}/" in line for line in active),
            f"{profile} firmware does not retain OpenWrt architecture repositories")

    apk = [qemu, "-L", root, root / "usr/bin/apk", "--root", root, "--timeout", "15", "--cache=no"]
    print(f"{profile}: {run(*apk, '--version').stdout.strip()}")
    if requests is None:
        print(f"{profile}: normal repositories.d HTTPS update passed. {run(*apk, 'update').stdout.strip()}")

    # Use APK's normal repository discovery and image keys. Limit the copy of
    # distfeeds.list to this feed so a failure identifies its status independently.
    feeds.write_text(served_url + "\n")
    print(f"{profile}: {run(*apk, 'update').stdout.strip()}")
    keys = root / "tmp/rc5-empty-keys"
    keys.mkdir(parents=True)
    untrusted = run(*apk, "--keys-dir", "/tmp/rc5-empty-keys", "update", check=False)
    require(untrusted.returncode and "untrusted signature" in untrusted.stderr.lower(),
            f"{profile} did not reject an untrusted index: {untrusted.stdout}{untrusted.stderr}")

    package_set = installed(root)
    options = ("dummy", "netconsole", "veth", "ifb", "tun")
    module = next((candidate for candidate in options if f"kmod-{candidate}" in packages
                   and f"kmod-{candidate}" not in package_set), None)
    name = f"kmod-{module}"
    require(module, f"No optional module to test for {profile}")
    package, path, _ = packages[name]
    require(not list((root / "lib/modules").glob(f"*/{module}.ko*")), f"{profile} already contains {module}.ko")
    test = run(*apk, "add", "--no-scripts", name)
    require(installed(root)[name]["V"] == package["version"], f"{profile} did not install {name}")
    require(list((root / "lib/modules").glob(f"*/{module}.ko*")), f"{profile} did not install {module}.ko")
    if requests is not None:
        require(any(f"/{path.name} HTTP/" in request for request in requests),
                f"{profile} APK did not fetch {path.name} over HTTP")
    else:
        package_url = served_url.rsplit("/", 1)[0] + "/" + path.name
        compare_public(path, package_url)
    print(f"{profile}: installed optional {name} from {served_url}. {test.stdout.strip()}")

    run(*apk, "del", "--no-scripts", name)
    db = root / "lib/apk/db/installed"
    saved = db.read_text()
    wrong_kernel = re.sub(r"~[0-9a-f]{32}-", "~00000000000000000000000000000000-", kernel)
    db.write_text(saved.replace(f"P:kernel\nV:{kernel}\n", f"P:kernel\nV:{wrong_kernel}\n"))
    require(installed(root)["kernel"]["V"] != kernel, f"Could not set mismatched kernel ABI for {profile}")
    rejected = run(*apk, "add", "--simulate", "--no-scripts", name, check=False)
    diagnostic = rejected.stdout + rejected.stderr
    require(rejected.returncode and f"{name}-{package['version']}[kernel={kernel}]" in diagnostic,
            f"{profile} did not reject {name} for the mismatched kernel ABI: {diagnostic}")
    db.write_text(saved)
    print(f"{profile}: untrusted index and wrong installed kernel ABI rejected")

    if profile == "plain":
        test = run(*apk, "add", "--no-scripts", *ADDONS)
        require(set(ADDONS) <= installed(root).keys(), "Plain APK did not install every tested full-profile add-on")
        print(f"plain: installed all {len(ADDONS)} tested full-profile add-ons. {test.stdout.strip()}")
    feeds.write_text(original)


def compare_public(path, url):
    with urlopen(url, timeout=30) as response:
        observed = hashlib.file_digest(response, "sha256").hexdigest()
    require(observed == sha256(path), f"Public bytes differ from staged artifact: {url}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("plain", "full", "host-apk", "qemu", "output"):
        parser.add_argument(f"--{option}", required=True, type=Path)
    for option in ("target-apks", "arch-apks", "signing-key", "openwrt-config"):
        parser.add_argument(f"--{option}", type=Path)
    parser.add_argument("--site", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--verify-public", action="store_true", help="Verify an already-published site against the staged files")
    args = parser.parse_args()

    if args.verify_public:
        require(args.output.is_dir(), f"Staged file tree missing: {args.output}")
    else:
        require(all((args.target_apks, args.arch_apks, args.signing_key, args.openwrt_config)),
                "Staging requires --target-apks, --arch-apks, --signing-key, and --openwrt-config")
        require(not args.output.exists(), f"Immutable feed site already exists: {args.output}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".rc5-feed-", dir=args.output.parent) as directory:
        work = Path(directory)
        roots, package_sets = {}, {}
        for profile in ("plain", "full"):
            image = getattr(args, profile)
            root = work / profile
            print(f"{profile}: {image.name} sha256={sha256(image)}")
            unpack(image, root)
            require(f"DISTRIB_REVISION='{args.revision}'" in (root / "etc/openwrt_release").read_text().splitlines(),
                    f"{profile} revision differs from {args.revision}")
            roots[profile] = root
            package_sets[profile] = installed(root)
        kernel = package_sets["plain"]["kernel"]["V"]
        require(package_sets["full"]["kernel"]["V"] == kernel, "Plain and full ABI mismatch")
        abi = re.fullmatch(r"([a-zA-Z0-9._]+)~([0-9a-f]{32})-r([0-9]+)", kernel)
        require(abi, f"Unexpected kernel ABI format: {kernel}")
        version, vermagic, release = abi.groups()
        site = work / "site"
        relative = f"kmods/{version}-{release}-{vermagic}"
        expected_url = f"{args.site.rstrip('/')}/{relative}/packages.adb"
        if args.verify_public:
            require(expected_url.startswith("https://"), "Public feed checks require HTTPS")
            require((args.output / "feed-site.txt").read_text().strip() == expected_url,
                    "Staged feed URL differs from the requested public URL")
            repository = args.output / relative
            package_index = repository / "packages.adb"
            compare_public(package_index, expected_url)
            inventory = json.loads((repository / "inventory.json").read_text())
            selected = {entry["name"]: (entry, repository / entry["file"], entry["selection"]) for entry in inventory}
            for profile, root in roots.items():
                verify_target(args.qemu, root, profile, selected, expected_url, expected_url, None, kernel)
            print(f"Public HTTPS feed verified at {expected_url}")
            return

        repository = site / relative
        repository.mkdir(parents=True)
        keys = roots["plain"] / "etc/apk/keys"
        selected = choose_packages(args.host_apk, keys, args.target_apks, args.arch_apks, work,
                                   package_sets["plain"], package_sets["full"])
        report_module_config(args.openwrt_config, selected)
        for _, path, _ in selected.values():
            shutil.copyfile(path, repository / path.name)
        apks = sorted(repository.glob("*.apk"))
        for profile, root in roots.items():
            run(args.host_apk, "--keys-dir", root / "etc/apk/keys", "verify", *apks)
            print(f"{profile}: verified signatures of {len(apks)} APKs with image trust store")
        package_index = repository / "packages.adb"
        catalog = index(args.host_apk, keys, apks, package_index, args.signing_key,
                        f"Xiaomi BE5000 {args.revision} ({kernel})")
        check_catalog(catalog, selected, package_sets, kernel)
        print(f"Verified required kernel ABI {kernel} and installed image APK identities")
        inventory = []
        for name, (package, path, reason) in selected.items():
            inventory.append({"name": name, "version": package["version"], "arch": package["arch"],
                              "origin": package.get("origin"), "file": path.name,
                              "bytes": path.stat().st_size, "selection": reason})
        inventory_path = repository / "inventory.json"
        inventory_path.write_text(json.dumps(inventory, indent=2) + "\n")
        (repository / "SHA256SUMS").write_text("".join(
            f"{sha256(path)}  {path.name}\n" for path in [package_index, inventory_path, *apks]))

        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(FeedHandler, directory=site))
        server.requests = []
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            local_url = f"http://127.0.0.1:{server.server_port}/{relative}/packages.adb"
            for profile, root in roots.items():
                server.requests.clear()
                verify_target(args.qemu, root, profile, selected, expected_url, local_url, server.requests, kernel)
        finally:
            server.shutdown()
            worker.join()
            server.server_close()

        (site / ".nojekyll").touch()
        (site / "feed-site.txt").write_text(expected_url + "\n")
        (site / "index.html").write_text(
            "<!doctype html>\n<meta charset=utf-8>\n<title>Xiaomi BE5000 RC5 APK feed</title>\n"
            "<h1>Xiaomi BE5000 RC5 APK feed</h1>\n"
            f"<p>RC5 plain and full (VPN) profiles use this feed. Firmware revision "
            f"<code>{args.revision}</code>, kernel <code>{kernel}</code>.</p>\n"
            f'<p><a href="{relative}/packages.adb">APK index</a> · '
            f'<a href="{relative}/inventory.json">Package inventory</a> · '
            f'<a href="{relative}/SHA256SUMS">SHA-256 checksums</a></p>\n', encoding="utf-8")
        os.rename(site, args.output)
        kmods = sum(name.startswith("kmod-") for name in selected)
        size = sum(path.stat().st_size for path in args.output.rglob("*") if path.is_file())
        print(f"Staged {len(selected)} signed APKs ({kmods} kmods), {size} site bytes, at {args.output}")
        print(f"Expected public index {expected_url}")


if __name__ == "__main__":
    main()
