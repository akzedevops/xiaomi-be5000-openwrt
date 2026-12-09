#!/usr/bin/env python3
"""Replay the BE5000 OpenWrt scripts with fake storage and modules.

Usage: python3 upgrade-regressions.py OPENWRT_TREE
Requires x86-64 Linux, BusyBox, bubblewrap, hexdump and unprivileged user namespaces.
No MTD device, UBI device, process, network or module from the host is exposed.
"""

import argparse
from io import BytesIO
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest

BOARD = "target/linux/airoha/an7563/base-files"
BASE = "package/base-files/files"
SOURCE_FILES = {
    **{name: BASE for name in (
        "lib/functions.sh", "lib/functions/preinit.sh", "lib/functions/system.sh",
        "lib/preinit/80_mount_root", "lib/upgrade/common.sh", "lib/upgrade/nand.sh",
        "lib/upgrade/stage2", "lib/upgrade/do_stage2",
    )},
    **{name: BOARD for name in (
        "lib/preinit/75_ubi_rootfs_data", "lib/upgrade/be5000-ubi.sh",
        "lib/upgrade/be5000-overlay.sh", "lib/upgrade/platform.sh",
    )},
}
JOURNAL = "storage/.be5000-upgrade"
ARCHIVE = f"{JOURNAL}/sysupgrade.tgz"
OLD = "storage/upper/unselected"
BACKUP = b"option hostname recovered\n"
FILES = {
    "etc/passwd": "root:x:0:0:root:/root:/bin/ash\nnew:x:201:201:new:/tmp:/bin/false\n",
    "etc/group": "root:x:0:\nnew:x:201:\n",
    "etc/shadow": "root:*:0:0:99999:7:::\nnew:*:0:0:99999:7:::\n",
    "etc/profile": "echo image-default-profile\n",
    "etc/init.d/dnsmasq": "",
    "etc/board-default": "image default\n",
}
SETUP = """ln -s /dev/null /dev/mtd8
ln -s /dev/null /dev/mtd9
ln -s /dev/null /dev/ubi0
ln -s /dev/null /dev/ubi0_0
ln -s /dev/null /dev/kmsg
. /state/shims
mkdir -p "/proc/$$"
echo "1 (ash) S 1" > "/proc/$$/stat"
"""
UPGRADE = """. /lib/upgrade/stage2 /tmp/image '. /state/shims; . /lib/upgrade/do_stage2'
"""
DIRECT = """IMAGE=/tmp/image
. /lib/upgrade/do_stage2
"""
BOOT = """. /lib/functions.sh
. /lib/functions/preinit.sh
boot_hook_init preinit_main
boot_hook_init preinit_mount_root
boot_hook_init initramfs
. /lib/preinit/75_ubi_rootfs_data
. /lib/preinit/80_mount_root
boot_run_hook preinit_main
:
"""

# Failures are injected in external commands. Directory moves, hashing,
# fsync, archive extraction and branch decisions otherwise use real tools.
MOCK = r"""#!/usr/bin/busybox ash
set -eu

name="${0##*/}"
emit() { echo "$*" >> /state/log; }
fault() { /usr/bin/grep -qx "$1" /state/faults; }
real() { exec /usr/bin/busybox "$name" "$@"; }

case "$name" in
    ubus|sleep|killall|logger) exit 0 ;;
    sync)
        fault sync && exit 1
        exit 0
        ;;
    reboot) emit 'reboot'; exit 0 ;;
    rmmod)
        emit "rmmod $*"
        fault rmmod && exit 1
        if ! fault module_still_loaded; then
            : > /proc/modules
            /usr/bin/rmdir /sys/module/mt7996e
        fi
        ;;
    mtd)
        emit "mtd $*"
        if [ -d /storage/.be5000-upgrade ]; then
            [ -d /storage/.be5000-upgrade/armed ]
            /usr/bin/cmp -s /tmp/backup /storage/.be5000-upgrade/sysupgrade.tgz
            emit 'writer saw intact armed archive'
        fi
        cat > /state/written-image
        fault writer && exit 1
        exit 0
        ;;
    mount)
        [ "$1" = -t ] && [ "$3" = -o ]
        if [ "$2" = overlay ]; then
            emit 'mount trial'
            fault trial_mount && exit 1
            /usr/bin/mkdir "$6/etc"
            /usr/bin/cp -a /etc/. "$6/etc/"
            exit 0
        fi
        [ "$2" = ubifs ]
        emit "mount $4"
        fault mount && exit 1
        /usr/bin/rmdir "$6"
        ln -s /storage "$6"
        if [ "$4" = ro ] && fault corrupt_after_stage && [ -f /storage/.be5000-upgrade/sysupgrade.tgz ]; then
            echo corruption >> /storage/.be5000-upgrade/sysupgrade.tgz
        fi
        ;;
    umount)
        [ "$1" = -a ] && exit 0
        emit "unmount $*"
        fault unmount && exit 1
        if [ "$1" = /tmp/be5000-restore-root ]; then
            /usr/bin/cp -a "$1/etc" /storage/upper/
            /usr/bin/rm -rf "$1/etc"
            exit 0
        fi
        /usr/bin/unlink "$1"
        /usr/bin/mkdir "$1"
        ;;
    ubimkvol)
        emit 'ubimkvol'
        fault ubimkvol && exit 1
        /usr/bin/mkdir -p /sys/class/ubi/ubi0_0
        echo 1 > /sys/class/ubi/ubi0/volumes_count
        echo rootfs_data > /sys/class/ubi/ubi0_0/name
        echo dynamic > /sys/class/ubi/ubi0_0/type
        echo 0 > /sys/class/ubi/ubi0_0/corrupted
        echo 0 > /sys/class/ubi/ubi0_0/upd_marker
        echo 'Volume ID 0, name rootfs_data'
        ;;
    ubirmvol)
        emit 'ubirmvol'
        fault ubirmvol && exit 1
        /usr/bin/rm -rf /sys/class/ubi/ubi0_0 /storage
        mkdir /storage
        echo 0 > /sys/class/ubi/ubi0/volumes_count
        ;;
    dd)
        case "$*" in
            *conv=fsync*)
                emit 'archive fsync'
                if fault stage_dd; then
                    for arg in "$@"; do
                        case "$arg" in
                            of=*) echo partial > "${arg#of=}" ;;
                        esac
                    done
                    exit 1
                fi
                ;;
        esac
        real "$@"
        ;;
    mv)
        case "$*" in
            */.be5000-upgrade-staging*) emit 'publish archive'; fault publish && exit 1 ;;
            */.be5000-upgrade/work*) emit 'rotate work'; fault rotate_work && exit 1 ;;
            *'/.be5000-upgrade-completed') emit 'commit restore'; fault commit && exit 1 ;;
        esac
        real "$@"
        ;;
    rm)
        case "$*" in
            *'/.be5000-upgrade-completed') fault cleanup && exit 1 ;;
        esac
        real "$@"
        ;;
    chroot)
        [ "$1" = /tmp/be5000-restore-root ]
        [ "$2" = /bin/ash ] && [ "$3" = -c ]
        case "$4" in *be5000_extract_config*) ;; *) exit 1 ;; esac
        emit 'extract archive'
        if fault restore; then
            echo partial > "$1/etc/failed-partial"
            exit 1
        fi
        /usr/bin/busybox tar xzf - -C "$1"
        ;;
    tar) real "$@" ;;
    mount_root)
        emit "mount_root $1"
        if [ "$1" = start ] && ! fault mount_root_fallback; then
            echo '/dev/ubi0_0 /overlay ubifs rw,noatime 0 0' > /proc/mounts
            echo 'overlayfs:/overlay / overlay rw,noatime 0 0' >> /proc/mounts
            /usr/bin/mkdir -p /storage/upper /storage/work
            if [ -d /storage/upper/etc ]; then
                /usr/bin/cp -a /storage/upper/etc/. /etc/
            fi
        fi
        ;;
    *) exit 2 ;;
esac
"""


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for directory in ("usr", "lib/x86_64-linux-gnu", "dev", "proc", "sys/module", "tmp",
                          "storage", "state", "mock"):
            (self.root / directory).mkdir(parents=True)
        (self.root / "bin").symlink_to("usr/bin")
        (self.root / "lib64").symlink_to("usr/lib64")
        (self.root / "overlay").symlink_to("storage")
        for name, parent in SOURCE_FILES.items():
            destination = self.root / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(TREE / parent / name, destination)
        self.write_defaults()
        self.write("etc/diag.sh", "set_state() { :; }\n")
        self.write("tmp/sysinfo/board_name", "xiaomi,be5000\n")
        self.write("proc/cmdline", "")
        self.write("proc/modules", "")
        self.write("proc/mounts", "")
        self.write("proc/meminfo", "MemTotal: 10240 kB\n")
        self.write("proc/sys/vm/drop_caches", "")
        self.write("proc/sysrq-trigger", "")
        self.write("proc/mtd", 'dev: size erasesize name\nmtd8: 01800000 00020000 "firmware"\n'
                                    'mtd9: 05d20000 00020000 "ubi-data"\n')
        for number, offset, size in ((8, 786432, 25165824), (9, 25952256, 97648640)):
            for name, value in (("offset", offset), ("size", size), ("erasesize", 131072),
                                ("writesize", 2048)):
                self.write(f"sys/class/mtd/mtd{number}/{name}", f"{value}\n")
        self.write("sys/class/ubi/ubi0/mtd_num", "9\n")
        self.write("sys/class/ubi/ubi0/ro_mode", "0\n")
        self.write("sys/class/ubi/ubi0/volumes_count", "1\n")
        for key, value in {"name": "rootfs_data", "type": "dynamic", "corrupted": 0,
                           "upd_marker": 0}.items():
            self.write(f"sys/class/ubi/ubi0_0/{key}", f"{value}\n")
        self.write(OLD, "unselected old upper\n")
        self.write("storage/work/workfile", "")
        self.fit = bytes.fromhex("d00dfeed") + b"synthetic FIT\n"
        self.write("tmp/image", self.fit)
        self.write("state/faults", "")
        self.write("state/log", "")
        self.write("state/jshn.sh", "# JSON functions are unused on the tested paths.\n")
        self.write("mock/dispatch", MOCK)
        (self.root / "mock/dispatch").chmod(0o755)
        commands = ("ubus", "sleep", "killall", "logger", "sync", "reboot", "rmmod",
                    "mtd", "mount", "umount", "ubimkvol", "ubirmvol", "dd", "mv",
                    "rm", "tar", "chroot", "mount_root")
        for name in commands:
            (self.root / "mock" / name).symlink_to("dispatch")
        self.write("state/shims", "".join(
            f'{name}() {{ /mock/{name} "$@"; }}\n' for name in commands
        ))
        self.make_backup()

    def write_defaults(self):
        for path, value in FILES.items():
            self.write(path, value)

    def write(self, path, value):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(value, str):
            target.write_text(value)
        else:
            target.write_bytes(value)

    def make_backup(self):
        with tarfile.open(self.root / "tmp/backup", "w:gz") as archive:
            for name, contents in (
                ("etc/config/system", BACKUP),
                ("etc/passwd", b"root:x:0:0:saved:/root:/bin/ash\n"),
                ("etc/group", b"root:x:0:\n"),
                ("etc/shadow", b"root:*:0:0:99999:7:::\n"),
            ):
                entry = tarfile.TarInfo(name)
                entry.size = len(contents)
                archive.addfile(entry, BytesIO(contents))

    def shell(self, code, *, keep=True, fail=()):
        self.write("state/faults", "".join(f"{name}\n" for name in fail))
        self.write("state/log", "")
        self.write("state/run", SETUP + code)
        command = [
            "bwrap", "--unshare-all", "--die-with-parent", "--uid", "0", "--gid", "0",
            "--clearenv", "--bind", str(self.root), "/", "--ro-bind", "/usr", "/usr", "--tmpfs", "/usr/share",
            "--ro-bind", str(self.root / "state/jshn.sh"), "/usr/share/libubox/jshn.sh",
            "--ro-bind", "/usr/lib/x86_64-linux-gnu", "/lib/x86_64-linux-gnu",
            "--dev", "/dev", "--setenv", "PATH", "/mock:/usr/bin",
            "--setenv", "UPGRADE_BACKUP", "/tmp/backup" if keep else "",
            "--", "/usr/bin/busybox", "ash", "/state/run",
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        self.log = (self.root / "state/log").read_text().splitlines()
        self.output = f"{result.stdout}\n{result.stderr}"
        return result.returncode

    def assert_ok(self, status):
        self.assertEqual(status, 0, self.output)

    def assert_blocked(self, status):
        self.assertEqual(status, 1, self.output)
        self.assertFalse(any(event.startswith("mtd ") for event in self.log), self.log)
        self.assertNotIn("ubirmvol", self.log)

    def assert_archive(self):
        self.assertEqual((self.root / ARCHIVE).read_bytes(),
                         (self.root / "tmp/backup").read_bytes())

    def loaded(self):
        self.write("proc/modules", "mt7996e 123456 0 - Live 0x0\n")
        (self.root / "sys/module/mt7996e").mkdir()

    def fresh(self):
        shutil.rmtree(self.root / "storage")
        (self.root / "storage").mkdir()
        shutil.rmtree(self.root / "sys/class/ubi/ubi0_0")
        self.write("sys/class/ubi/ubi0/volumes_count", "0\n")

    def test_first_stage_failed_removal_stops_before_stage2(self):
        self.loaded()
        self.assert_blocked(self.shell(UPGRADE, fail=("rmmod",)))
        self.assertEqual(self.log, ["rmmod mt7996e"])
        self.assertIn("Platform pre-upgrade check failed", self.output)

    def test_rmmod_success_without_removing_module_is_rejected(self):
        self.loaded()
        self.assert_blocked(self.shell(UPGRADE, fail=("module_still_loaded",)))
        self.assertEqual(self.log, ["rmmod mt7996e"])

    def test_first_stage_unloads_module_before_staging_and_writing(self):
        self.loaded()
        self.assert_ok(self.shell(UPGRADE))
        self.assertEqual(self.log[0], "rmmod mt7996e")
        self.assertLess(self.log.index("mount ro"), self.log.index("mtd write - /dev/mtd8"))

    def test_other_board_retains_nonfatal_pre_hook_behavior(self):
        self.write("tmp/sysinfo/board_name", "airoha,an7563-evb\n")
        self.write("lib/upgrade/zz-peer-prehook.sh", "platform_pre_upgrade() { return 1; }\n")
        self.assert_ok(self.shell(UPGRADE, keep=False))
        self.assertIn("mtd write - firmware", self.log)

    def test_failsafe_handoff_supplies_config_without_environment(self):
        self.write("tmp/sysupgrade", "failsafe handoff")
        shutil.copyfile(self.root / "tmp/backup", self.root / "tmp/sysupgrade.tgz")
        self.assert_ok(self.shell(UPGRADE, keep=False))
        self.assert_archive()

    def test_direct_write_does_not_bypass_quiesce_guard(self):
        self.loaded()
        self.assert_blocked(self.shell(DIRECT))

    def test_absent_module_and_keep_preserves_old_before_clean_restore(self):
        self.assert_ok(self.shell(UPGRADE))
        self.assertNotIn("rmmod mt7996e", self.log)
        self.assert_archive()
        self.assertIn("writer saw intact armed archive", self.log)
        self.assertEqual((self.root / "state/written-image").read_bytes(), self.fit)
        self.assertTrue((self.root / OLD).is_file())
        self.assertNotIn("ubirmvol", self.log)
        self.assert_ok(self.shell(BOOT))
        self.assertEqual((self.root / "etc/config/system").read_bytes(), BACKUP)
        self.assertIn("root:x:0:0:saved", (self.root / "etc/passwd").read_text())
        self.assertEqual((self.root / "etc/board-default").read_text(), "image default\n")
        self.assertFalse((self.root / OLD).exists())
        self.assertFalse((self.root / JOURNAL).exists())

    def test_write_failure_retains_archive_and_old_overlay(self):
        self.assertNotEqual(self.shell(UPGRADE, fail=("writer",)), 0, self.output)
        self.assertIn("mtd write - /dev/mtd8", self.log)
        self.assertNotIn("ubirmvol", self.log)
        self.assertNotIn("reboot", self.log)
        self.assert_archive()
        self.assertTrue((self.root / OLD).is_file())
        self.assert_ok(self.shell(BOOT))
        self.assertEqual((self.root / "etc/config/system").read_bytes(), BACKUP)

    def test_failed_archive_write_and_publish_do_not_erase(self):
        for failure in ("stage_dd", "publish"):
            with self.subTest(failure=failure):
                self.assert_blocked(self.shell(UPGRADE, fail=(failure,)))
                self.assertIn("archive fsync", self.log)
                self.assertIn("could not stage and verify", self.output)
                self.assertFalse((self.root / JOURNAL).exists())
                self.assertTrue((self.root / OLD).is_file())

    def test_unmount_failure_blocks_fit_with_old_files_intact(self):
        self.assert_blocked(self.shell(UPGRADE, fail=("unmount",)))
        self.assert_archive()
        self.assertFalse((self.root / JOURNAL / "armed").exists())
        self.assertTrue((self.root / OLD).exists())

    def test_legacy_flat_rootfs_data_is_not_treated_as_empty(self):
        self.fresh()
        self.write("sys/class/ubi/ubi0/volumes_count", "1\n")
        for key, value in {"name": "rootfs_data", "type": "dynamic", "corrupted": 0,
                           "upd_marker": 0}.items():
            self.write(f"sys/class/ubi/ubi0_0/{key}", f"{value}\n")
        self.write("storage/etc/config/legacy", "unexpected flat overlay")
        self.assert_blocked(self.shell(UPGRADE))
        self.assert_blocked(self.shell(UPGRADE, keep=False))

    def test_durable_readback_corruption_does_not_erase_or_arm(self):
        self.assert_blocked(self.shell(UPGRADE, fail=("corrupt_after_stage",)))
        self.assertFalse((self.root / JOURNAL / "armed").exists())
        self.assert_ok(self.shell(BOOT))
        self.assertNotIn("extract archive", self.log)
        self.assertTrue((self.root / OLD).is_file())

    def test_volume_layout_corrupt_read_only_foreign_or_interrupted_blocks_upgrade(self):
        for path, invalid in (("ubi0/ro_mode", "1\n"), ("ubi0_0/type", "static\n"),
                              ("ubi0/volumes_count", "2\n"),
                              ("ubi0_0/corrupted", "1\n"), ("ubi0_0/upd_marker", "1\n")):
            with self.subTest(path=path):
                path = f"sys/class/ubi/{path}"
                current = (self.root / path).read_text()
                self.write(path, invalid)
                self.assert_blocked(self.shell(UPGRADE))
                self.write(path, current)

    def test_incomplete_overlay_and_legacy_archive_block_write(self):
        shutil.rmtree(self.root / "storage/work")
        self.assert_blocked(self.shell(UPGRADE))
        (self.root / "storage/work").mkdir()
        self.write("storage/sysupgrade.tgz", "legacy archive")
        self.assert_blocked(self.shell(UPGRADE, keep=False))

    def test_failed_rotation_keeps_old_dir_and_recovers_on_next_boot(self):
        self.assert_ok(self.shell(UPGRADE))
        self.assert_ok(self.shell(BOOT, fail=("rotate_work",)))
        self.assertIn("mount_root ram", self.log)
        self.assert_archive()
        self.assertTrue((self.root / JOURNAL / "upper/unselected").is_file())
        self.assertTrue((self.root / "storage/work/workfile").is_file())
        self.assert_ok(self.shell(BOOT))
        self.assertIn("extract archive", self.log)
        self.assertFalse((self.root / JOURNAL).exists())

    def test_restore_failure_keeps_archive_and_old_dir(self):
        self.assert_ok(self.shell(UPGRADE))
        self.assert_ok(self.shell(BOOT, fail=("restore",)))
        self.assertIn("extract archive", self.log)
        self.assertIn("mount_root ram", self.log)
        self.assertNotIn("commit restore", self.log)
        self.assert_archive()
        self.assertTrue((self.root / "storage/upper/etc/failed-partial").is_file())
        self.assertFalse((self.root / "etc/failed-partial").exists())
        self.assertTrue((self.root / JOURNAL / "upper/unselected").is_file())
        self.assert_ok(self.shell(BOOT))
        self.assertIn("commit restore", self.log)
        self.assertFalse((self.root / JOURNAL).exists())
        self.assertFalse((self.root / "storage/upper/etc/failed-partial").exists())

    def test_unexpected_root_mount_cannot_consume_archive(self):
        self.assert_ok(self.shell(UPGRADE))
        self.assert_ok(self.shell(BOOT, fail=("mount_root_fallback",)))
        self.assertIn("extract archive", self.log)
        completed = self.root / "storage/.be5000-upgrade-completed/sysupgrade.tgz"
        self.assertEqual(completed.read_bytes(), (self.root / "tmp/backup").read_bytes())
        self.assertFalse((self.root / "etc/config/system").exists())
        self.assert_ok(self.shell(BOOT))
        self.assertNotIn("extract archive", self.log)
        self.assertFalse(completed.exists())

    def test_commit_failure_retains_last_verified_archive(self):
        self.assert_ok(self.shell(UPGRADE))
        self.assert_ok(self.shell(BOOT, fail=("commit",)))
        self.assert_archive()
        self.assertTrue((self.root / JOURNAL / "upper/unselected").exists())

    def test_interrupted_completed_cleanup_retries_without_restoring(self):
        self.assert_ok(self.shell(UPGRADE))
        self.assert_ok(self.shell(BOOT, fail=("cleanup",)))
        self.assertIn("commit restore", self.log)
        self.assertTrue((self.root / "storage/.be5000-upgrade-completed").exists())
        self.assert_ok(self.shell(BOOT))
        self.assertNotIn("extract archive", self.log)
        self.assertFalse((self.root / "storage/.be5000-upgrade-completed").exists())

    def test_fresh_volume_is_initialized_before_keep_write(self):
        self.fresh()
        self.assert_ok(self.shell(UPGRADE))
        self.assertLess(self.log.index("ubimkvol"), self.log.index("mtd write - /dev/mtd8"))
        self.assert_archive()
        self.assert_ok(self.shell(BOOT))
        self.assertIn("commit restore", self.log)

    def test_no_keep_resets_only_after_fit_write(self):
        self.assert_ok(self.shell(UPGRADE, keep=False))
        self.assertLess(self.log.index("mtd write - /dev/mtd8"), self.log.index("ubirmvol"))
        self.assertNotIn("publish archive", self.log)
        self.assertFalse((self.root / OLD).exists())

    def test_no_keep_writer_failure_keeps_existing_data(self):
        self.assertNotEqual(self.shell(UPGRADE, keep=False, fail=("writer",)), 0, self.output)
        self.assertNotIn("ubirmvol", self.log)
        self.assertTrue((self.root / OLD).is_file())

    def test_fresh_no_keep_creates_overlay_after_fit(self):
        self.fresh()
        self.assert_ok(self.shell(UPGRADE, keep=False))
        self.assertLess(self.log.index("mtd write - /dev/mtd8"), self.log.index("ubimkvol"))
        self.assertNotIn("ubirmvol", self.log)

    def test_interrupted_unarmed_staging_is_retryable(self):
        self.write("storage/.be5000-upgrade-staging/sysupgrade.tgz", b"partial")
        self.write(f"{JOURNAL}/sysupgrade.tgz", b"previous unarmed copy")
        self.write(f"{JOURNAL}/sha256", b"unused")
        self.assert_ok(self.shell(UPGRADE))
        self.assert_archive()
        self.assertTrue((self.root / OLD).exists())
        self.assertFalse((self.root / "storage/.be5000-upgrade-staging").exists())

    def test_unarmed_journal_with_retired_upper_is_ambiguous(self):
        self.write(f"{JOURNAL}/upper/unselected", "unexpected retired file")
        self.assert_blocked(self.shell(UPGRADE))
        self.assertTrue((self.root / f"{JOURNAL}/upper/unselected").exists())

    def test_pending_transaction_blocks_subsequent_upgrade(self):
        self.assert_ok(self.shell(UPGRADE))
        for keep in (True, False):
            with self.subTest(keep=keep):
                self.assert_blocked(self.shell(UPGRADE, keep=keep))
                self.assert_archive()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tree", type=Path)
    args = parser.parse_args()
    TREE = args.tree.resolve()
    unittest.main(argv=[__file__, "-v"])
