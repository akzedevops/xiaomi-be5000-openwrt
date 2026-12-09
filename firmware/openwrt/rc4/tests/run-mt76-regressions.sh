#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 4 ]]; then
    printf 'Usage: %s PREPARED_MT76 PREPARED_LINUX MT76_PACKAGE OUTPUT_DIRECTORY\n' "$0" >&2
    exit 2
fi

mt76=$(realpath -- "$1")
linux=$(realpath -- "$2")
package=$(realpath -- "$3")
out=$(realpath -m -- "$4")
tests=$(dirname -- "$(realpath -- "$0")")
mkdir -p "$out/tmp"
export TMPDIR="$out/tmp"
export LC_ALL=C
fixtures="$tests/ethernet-fixtures"
l1=$tests/l1-tests.py

printf 'Host compiler: '
cc -dumpfullversion
sha256sum "$mt76"/{dma.c,mac80211.c,mt76.h,npu.c,mt7996/{dma.c,init.c,mac.c,mmio.c,mt7996.h,npu.c,pci.c}} \
    "$linux/drivers/net/ethernet/airoha/"{airoha_eth.c,an7552_npu.c,an7552_npu_fw.h} \
    "$l1" "$tests/dma-tests.py" \
    "$tests/irq-tests.py" "$tests/rx-tests.py" \
    "$package/tests/rx-skip-frags.py" "$fixtures/run.py" "$fixtures/"*.c.in > "$out/sources.sha256"

result=0
run() {
    local suite=$1
    shift
    if "$@" > "$out/$suite.log" 2>&1; then
        printf 'PASS %s\n' "$suite"
        tail -n 4 "$out/$suite.log"
    else
        printf 'FAIL %s\n' "$suite"
        tail -n 16 "$out/$suite.log"
        result=1
    fi
}

run l1 python3 "$l1" "$mt76" "$linux"
run dma python3 "$tests/dma-tests.py" "$mt76"
run irq python3 "$tests/irq-tests.py" "$mt76"
run shutdown python3 "$fixtures/run.py" "$linux" "$mt76"
run mlo959 python3 "$tests/rx-tests.py" "$mt76/mt7996/mac.c"
run mpdu991 python3 "$package/tests/rx-skip-frags.py" "$mt76/dma.c"

negative=$(mktemp -d "$TMPDIR/negative-XXXXXXXX")
python3 - "$mt76" "$negative" <<'PY'
from pathlib import Path
import sys

source, out = map(Path, sys.argv[1:])
original = (source / "mt7996/mac.c").read_text()
for scenario in ("early-dma", "fall-through"):
    location = out / scenario / "mt7996"
    location.mkdir(parents=True)
    (location / "dma.c").symlink_to(source / "mt7996/dma.c")
    if scenario == "early-dma":
        # Model pre-995 ordering while retaining the later abort-on-error change.
        start = "\t/* enable DMA Rx/Tx and interrupt */\n\tmt7996_dma_start(dev, false, false);\n\n"
        before = "\t/* The AN7552 NPU replaces the RRO, TXFREE and data TX rings that the\n"
        assert original.count(start) == original.count(before) == 1
        altered = original.replace(start, "").replace(before, start + before)
    else:
        # Model the failure branch before 999-zzzzz.
        error = '\t\tdev_err(dev->mt76.dev, "NPU recovery failed: %d\\n", ret);\n'
        branch = error + "\t\tgoto abort;\n"
        assert original.count(branch) == 1
        altered = original.replace(branch, error)
    (location / "mac.c").write_text(altered)
PY

if python3 "$l1" "$negative/early-dma" "$linux" > "$out/995-negative.log" 2>&1; then
    printf 'FAIL 995 negative control accepted early radio DMA\n'
    result=1
elif grep -Eq 'successful-l1: assertion at line [[:digit:]]+: !radio_l1 \|\| !radio_dma$' "$out/995-negative.log"; then
    printf 'PASS 995 negative control rejected early radio DMA before native rings\n'
else
    printf 'FAIL 995 negative control failed for a different reason\n'
    tail -n 12 "$out/995-negative.log"
    result=1
fi

run l1-abort-negative python3 "$l1" "$negative/fall-through" "$linux" --parent
exit "$result"
