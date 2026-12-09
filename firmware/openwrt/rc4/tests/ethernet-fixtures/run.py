#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile each host harness against functions extracted from the prepared build."""
import re, subprocess, sys, tempfile
from pathlib import Path
kernel, radio = (Path(a) for a in sys.argv[1:])
files = [kernel/'drivers/net/ethernet/airoha'/f for f in ('airoha_eth.c','an7552_npu.c')]
files += [radio/'mt7996'/f for f in ('pci.c','mac.c')]
code = '\n'.join(f.read_text() for f in files)
def extract(match):
    signature = match[1]
    stub = signature.startswith('STUB ')
    signature = signature.removeprefix('STUB ')
    pattern = '^'+re.escape(signature)+r'[^;{]*\n\{'
    (start,) = re.finditer(pattern, code, flags=re.M)
    end = code.index('\n}', start.end()) + 2
    if stub:
        result = 'return -EIO;' if ' int ' in signature else ''
        return start[0] + 'calls++;' + result + '}'
    return code[start.start():end]
with tempfile.TemporaryDirectory() as tmp:
    for test in sorted(Path(__file__).parent.glob('*.c.in')):
        path = Path(tmp)/'test.c'
        path.write_text(re.sub(r'/\* SOURCE (.*?) \*/',extract,test.read_text()))
        binary = Path(tmp)/'test'
        subprocess.run(['cc','-std=gnu11','-O2','-pthread','-Werror=implicit-function-declaration',str(path),'-o',str(binary)],check=True)
        subprocess.run([binary],check=True,timeout=30)
        print(f'PASS {test.name.removesuffix(".c.in")}',flush=True)
