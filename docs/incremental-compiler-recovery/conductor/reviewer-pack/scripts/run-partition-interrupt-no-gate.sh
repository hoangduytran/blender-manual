#!/bin/zsh
# Mixed-generation interruption: SIGKILL at each phase, restart, check pages and Find (owner, 16:06 UTC).
export BF_LIVEHTML_MIHR_MARKERS=1
export BF_LIVEHTML_PARALLEL_LANGUAGES=1
export BF_LIVEHTML_MIHR_PARTITION=1
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
T=/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test
R=/private/tmp/claude-501/s/796286061145/scratchpad/negative-control-no-gate
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
M=$E/partition-interrupt/${1:-run1}; shift
mkdir -p $M
( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > $M/warm-build.log 2>&1
(cd $T && $PY $R/tests/conductor/partition_interrupt.py $T $B $M --page files/blend/open_save,interface/selecting,interface/undo_redo --refuse-page interface/undo_redo --workloads $E/partition-interrupt/workloads-seed.json --non-authoritative "$@") > $M/interrupt.out 2>&1
(cd $T && shasum -a 256 -c $E/test-po.sha256) > $M/po-final.log 2>&1
echo done > $M.DONE
