#!/usr/bin/env python3
"""Build a minimal initramfs without root, boot UML with no external network."""
import gzip
import os
from pathlib import Path
import re
import subprocess
import sys

root = Path(__file__).resolve().parent
os.chdir(root)
dirs = set()
entries = {}
def add_dirs(name):
    for parent in Path(name).parents:
        if str(parent) != '/':
            dirs.add(str(parent))
def add_file(name, src, mode="755"):
    add_dirs(name)
    entries[name] = f'file {name} {Path(src).resolve()} {mode} 0 0'
def with_deps(name, src):
    add_file(name, src)
    deps = subprocess.run(['ldd', str(src)], capture_output=True, text=True).stdout
    for dep in re.findall(r'(/[^\s]+)\s+\(0x', deps):
        add_file(dep, dep)
subprocess.run(['cc', '-Wall', '-Werror', '-O2', '-static', 'stream.c', '-o', 'stream'], check=True)
subprocess.run(['cc', '-Wall', '-Werror', '-O2', '-static', 'observe.c', '-o', 'observe'], check=True)
for name in ('/proc', '/sys', '/tmp', '/dev', '/run', '/etc', '/etc/netns', '/var', '/mnt'):
    dirs.add(name)
entries['/dev/console']='nod /dev/console 600 0 0 c 5 1'
entries['/dev/null']='nod /dev/null 666 0 0 c 1 3'
entries['/var/run']='slink /var/run /run 777 0 0'
for app in ('sh', 'mount', 'cat', 'sync', 'poweroff', 'insmod', 'uname', 'awk', 'sleep'):
    name='/bin/'+app
    entries[name]=f'slink {name} /bin/busybox 777 0 0'
add_file('/bin/busybox', '/usr/bin/busybox')
add_file('/init', 'init')
add_file('/test/stream', 'stream')
add_file('/test/observe', 'observe')
add_file('/test/amneziawg.ko', 'awg/src/amneziawg.ko', '644')
with_deps('/sbin/ip','/usr/sbin/ip')
with_deps('/sbin/ethtool','/usr/sbin/ethtool')
with_deps('/bin/awg',root/'tools/src/wg')
spec = [f'dir {d} 755 0 0' for d in sorted(dirs,key=lambda d: (d.count('/'),d))]
Path('archive.spec').write_text('\n'.join(spec+list(entries.values()))+'\n')
generator=root/'linux/usr/gen_init_cpio'
if not generator.exists():
    subprocess.run(['cc','-O2','linux/usr/gen_init_cpio.c','-o',str(generator)],check=True)
archive = subprocess.check_output([str(generator),'archive.spec'])
Path('initramfs.gz').write_bytes(gzip.compress(archive))
tmp=root/'uml-tmp'
tmp.mkdir(exist_ok=True)
env={**os.environ,'TMPDIR':str(tmp)}
cmd=['timeout','200',str(root/'linux/linux'),'mem=192M','initrd='+str(root/'initramfs.gz'),'rootfstype=ramfs','rdinit=/init','con0=fd:0,fd:1','con=none','ssl=none','umid=rc5awg','uml_dir='+str(tmp)]
guest = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
sys.stdout.buffer.write(guest.stdout)
passed = b'RESULT=pass' in guest.stdout and b'RESULT=failed' not in guest.stdout
sys.exit(0 if guest.returncode == 0 and passed else 1)
