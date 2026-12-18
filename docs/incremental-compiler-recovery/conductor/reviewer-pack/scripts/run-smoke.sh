#!/bin/zsh
# Reduced Manual soak smoke: startup, 10 rounds, restart, Git-disabled rollback.
set -u
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3; T=/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test; R=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual
OUT=$1; shift
mkdir -p "$OUT/private"
( cd $T && /usr/bin/time -p env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > "$OUT/warm-build.log" 2>&1
$PY $R/tests/conductor/soak_sampler.py "$OUT/samples.jsonl" "$OUT/sampler.stop" "$T" --interval 5 --measure "$OUT/private" &
sampler=$!
$PY $R/tests/conductor/soak.py $T /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench "$OUT" --build-root build/tests --locale-dir tests/locale --page addons/rigify/bone_positioning --workloads /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/workloads-bone_positioning-baseline.json "$@" > "$OUT/soak.out" 2>&1
rc=$?
touch "$OUT/sampler.stop"; wait $sampler
$PY $R/tests/conductor/maintenance_interrupt.py "$OUT/private" "$OUT/receipts-before-rollback" "$OUT/maintenance" $(cat "$OUT/last-pins.txt" 2>/dev/null) > "$OUT/maintenance.out" 2>&1
(cd $T && shasum -a 256 -c /Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE/test-po.sha256) > "$OUT/po-after.log" 2>&1
echo "done $rc" > "$OUT/DONE"
