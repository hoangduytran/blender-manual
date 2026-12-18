#!/bin/zsh
# Per-document fallback increment 3: the authoritative Git environment lane (owner 16:06 UTC, item 3).
# Soak (30 rounds, restart, Git-disabled rollback), oracle with served Find, then kill-and-restart.
export BF_LIVEHTML_MIHR_MARKERS=1
export BF_LIVEHTML_PARALLEL_LANGUAGES=1
export BF_LIVEHTML_MIHR_PARTITION=1
E=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE
T=/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test
R=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
B=/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench
PAGES=files/blend/open_save,interface/selecting,interface/undo_redo
REFUSE=interface/undo_redo
W=$E/partition-auth/workloads-seed.json
M=$E/partition-auth/${1:-run1}
mkdir -p $M
cd $R
/bin/zsh $E/run-smoke.sh $M/smoke --rounds 30 --idle 10 --pause 1 --page $PAGES --per-page 2 --workloads $W --refuse-page $REFUSE
(cd $T && $PY $R/tests/conductor/oracle_check.py $T $B $M/oracle --page $PAGES --per-page 2 --workloads $W --refuse-page $REFUSE > $M/oracle.out 2>&1)
( cd $T && env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 $PY -B tools/launcher.py build --build-root build/tests --langs en,vi,fr --jobs auto --local ) > $M/interrupt-warm-build.log 2>&1
(cd $T && $PY $R/tests/conductor/partition_interrupt.py $T $B $M/interrupt --page $PAGES --refuse-page $REFUSE --workloads $W) > $M/interrupt.out 2>&1
(cd $T && shasum -a 256 -c $E/test-po.sha256) > $M/po-final.log 2>&1
echo done > $M.DONE
